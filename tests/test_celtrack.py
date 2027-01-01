import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.celtrack import Cel, gather


INK = (31, 72, 143, 191)
GUIDE = (89, 15, 110, 0)


def rgba(size, marks):
    image = Image.new("RGBA", size)
    for position, color in marks.items():
        image.putpixel(position, color)
    return image


class CelTrackTests(unittest.TestCase):
    def assert_canvas(self, image, size, marks):
        self.assertEqual((image.mode, image.size), ("RGBA", size))
        self.assertEqual(image.tobytes(), rgba(size, marks).tobytes())

    def test_different_windows_merge_only_at_the_same_registered_position(self):
        wide = rgba((6, 5), {(3, 1): INK})
        wide_guide = rgba(wide.size, {(5, 0): GUIDE})
        tight = rgba((4, 3), {(1, 2): INK})
        tight_guide = rgba(tight.size, {(3, 1): GUIDE})
        cels = (
            Cel(wide, (-5, 3), (wide_guide,)),
            Cel(tight, (-3, 2), (tight_guide,)),
            Cel(tight, (-1, 5), (tight_guide,)),
        )

        roll = gather(iter(cels), iter((17, 23, 31)), border=2)

        self.assertEqual((roll.at, roll.xy(0, 0)), ((-4, 1), (4, -1)))
        self.assertEqual((roll.holds, roll.starts, roll.lookup), ((40, 31), (0, 2), (0, 0, 1)))
        self.assert_canvas(roll.paint[0], (9, 9), {(2, 3): INK})
        self.assert_canvas(roll.paint[1], (9, 9), {(4, 6): INK})
        self.assert_canvas(roll.guides[0][0], (9, 9), {(4, 2): GUIDE})
        self.assert_canvas(roll.guides[0][1], (9, 9), {(6, 5): GUIDE})

    def test_transparent_guide_bytes_distinguish_exposures_and_keep_plane_order(self):
        next_guide = (90, 15, 110, 0)
        paint = rgba((2, 1), {})
        first = rgba(paint.size, {(1, 0): GUIDE})
        second = rgba(paint.size, {(1, 0): next_guide})
        reference = rgba(paint.size, {(0, 0): INK})
        roll = gather(
            (Cel(paint, guides=(first, reference)), Cel(paint, guides=(second, reference))),
            (7, 13),
            border=0,
        )

        self.assertEqual(roll.lookup, (0, 1))
        self.assertEqual(roll.holds, (7, 13))
        first_plane, second_plane = roll.guides
        for i, guide in enumerate((GUIDE, next_guide)):
            with self.subTest(exposure=i):
                self.assert_canvas(roll.paint[i], (2, 1), {})
                self.assert_canvas(first_plane[i], (2, 1), {(1, 0): guide})
                self.assert_canvas(second_plane[i], (2, 1), {(0, 0): INK})

    def test_fences_split_painted_and_rest_exposures_at_the_requested_indices(self):
        mark = rgba((1, 1), {(0, 0): INK})
        guide = rgba((1, 1), {(0, 0): GUIDE})
        painted = Cel(mark, (-3, 1), (guide,))
        blank = rgba((3, 2), {})
        empty = Cel(blank, (201, -120), (blank,))

        roll = gather(
            (None, painted, painted, painted, None, empty, None, painted),
            (5, 11, 23, 37, 41, 43, 47, 53),
            fences=(2, 6),
            border=0,
        )

        self.assertEqual(roll.at, (-3, 1))
        self.assertEqual(roll.starts, (0, 1, 2, 4, 6, 7))
        self.assertEqual(roll.lookup, (0, 1, 2, 2, 3, 3, 4, 5))
        self.assertEqual(roll.holds, (5, 11, 60, 84, 47, 53))
        for i, has_mark in enumerate((False, True, True, False, False, True)):
            with self.subTest(exposure=i):
                self.assert_canvas(roll.paint[i], (1, 1), {(0, 0): INK} if has_mark else {})
                self.assert_canvas(roll.guides[0][i], (1, 1), {(0, 0): GUIDE} if has_mark else {})

    def test_long_identical_runs_keep_the_native_hold_limit(self):
        mark = Cel(rgba((1, 1), {(0, 0): INK}))
        roll = gather((mark,) * 4, (599999, 1, 2, 3))

        self.assertEqual(roll.holds, (600000, 5))
        self.assertEqual(roll.starts, (0, 2))
        self.assertEqual(roll.lookup, (0, 0, 1, 1))

    def test_output_planes_and_fenced_cels_are_independently_editable(self):
        source = rgba((1, 1), {(0, 0): INK})
        cel = Cel(source, guides=(source,))
        roll = gather((cel, cel), (19, 21), fences=(1,), border=0)

        source.putpixel((0, 0), GUIDE)
        self.assertEqual(roll.paint[0].getpixel((0, 0)), INK)
        roll.paint[0].putpixel((0, 0), (0, 0, 0, 0))
        for image in (roll.paint[1], *roll.guides[0]):
            self.assertEqual(image.getpixel((0, 0)), INK)
        self.assertEqual(source.getpixel((0, 0)), GUIDE)

    def test_rejects_mismatched_cels_and_exposure_metadata(self):
        square = rgba((2, 2), {})
        plain = Cel(square)
        guided = Cel(square, guides=(square,))
        cases = {
            "no exposures": ((), (), {}),
            "missing hold": ((plain, plain), (1,), {}),
            "extra hold": ((plain,), (1, 2), {}),
            "unregistered image": ((square,), (1,), {}),
            "RGB paint": ((Cel(Image.new("RGB", (2, 2))),), (1,), {}),
            "different guide dimensions": ((Cel(square, guides=(rgba((1, 1), {}),)),), (1,), {}),
            "guide count change": ((plain, guided), (1, 1), {}),
            "fractional origin": ((Cel(square, at=(0, 1.5)),), (1,), {}),
            "zero hold": ((plain,), (0,), {}),
            "overlong hold": ((plain,), (600001,), {}),
            "noninteger hold": ((plain,), (True,), {}),
            "negative fence": ((plain,), (1,), {"fences": (-1,)}),
            "fence past the final exposure": ((plain,), (1,), {"fences": (1,)}),
            "negative border": ((plain,), (1,), {"border": -1}),
        }
        for case, (cels, holds, options) in cases.items():
            with self.subTest(case=case), self.assertRaises(ValueError):
                gather(cels, holds, **options)

    def test_rejects_a_registered_union_wider_than_the_canvas_limit(self):
        mark = rgba((1, 1), {(0, 0): INK})
        with self.assertRaisesRegex(ValueError, "width"):
            gather((Cel(mark), Cel(mark, at=(8192, 0))), (1, 1), border=0)

    def test_applies_the_pixel_budget_when_guides_first_appear_on_a_merged_rest(self):
        blank = rgba((2, 2), {})
        cels = (None, Cel(blank, (20, 17), (blank,)))
        with patch("wet_pixels.drawing.PIXEL_BUDGET", 18):
            roll = gather(cels, (1, 2))
        self.assertEqual((roll.at, roll.holds, roll.lookup), ((-1, -1), (3,), (0, 0)))
        self.assert_canvas(roll.paint[0], (3, 3), {})
        self.assert_canvas(roll.guides[0][0], (3, 3), {})

        with patch("wet_pixels.drawing.PIXEL_BUDGET", 17):
            with self.assertRaisesRegex(ValueError, "smaller assets or clips"):
                gather(cels, (1, 2))

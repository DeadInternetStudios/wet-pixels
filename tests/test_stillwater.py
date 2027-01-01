"""Check waterline reflection on small synthetic RGBA cels."""

import sys
import unittest
from dataclasses import replace
from math import inf, nan
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.stillwater import Mirror, Swell

try:
    import numpy as np
except ImportError:
    np = None


def marked_cel(size):
    width, height = size
    cel = Image.new("RGBA", size)
    cel.putdata(
        [
            (16 * x + 7, 16 * y + 11, 233 - 8 * x - 4 * y, 255 - 9 * x - 7 * y)
            for y in range(height)
            for x in range(width)
        ]
    )
    return cel


class StillwaterSettingsTests(unittest.TestCase):
    def test_swell_requires_finite_real_components(self):
        wave = Swell(0.125, -0.25, -2, 1, -0.5)
        for field in ("across", "down", "travel", "shake", "fold", "phase"):
            for value in (nan, inf, True, "0.5"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    replace(wave, **{field: value})

    def test_mirror_requires_positive_reach_and_swell_components(self):
        for reach in (0, -1, nan, inf, True):
            with self.subTest(reach=reach), self.assertRaises(ValueError):
                Mirror((), reach=reach)
        with self.assertRaises(ValueError):
            Mirror((Swell(0, 0, 0, 1, 1), None))


@unittest.skipIf(np is None, "Optional stillwater calculations require NumPy")
class MirrorTests(unittest.TestCase):
    def test_flat_bank_reflects_exactly_across_the_half_row(self):
        cel = marked_cel((2, 7))
        mirror = Mirror(())
        x, y, wet = mirror.coordinates(cel.size, 3)

        np.testing.assert_array_equal(wet[:, 0], [False] * 3 + [True] * 4)
        np.testing.assert_array_equal(wet[:, 1], wet[:, 0])
        np.testing.assert_array_equal(x[wet], [0, 1] * 4)
        np.testing.assert_array_equal(y[wet], [2, 2, 1, 1, 0, 0, -1, -1])

        expected = np.zeros((7, 2, 4), dtype=np.uint8)
        expected[3:6] = np.asarray(cel)[2::-1]
        result = mirror.reflect(cel, 3)
        self.assertEqual((result.mode, result.size), ("RGBA", cel.size))
        np.testing.assert_array_equal(result, expected)

    def test_each_column_reflects_from_its_own_water_row(self):
        cel = marked_cel((3, 6))
        source = np.asarray(cel)
        expected = np.zeros_like(source)
        expected[1, 0] = source[0, 0]
        expected[3:6, 1] = source[2::-1, 1]
        expected[2:4, 2] = source[1::-1, 2]

        np.testing.assert_array_equal(Mirror(()).reflect(cel, [1, 3, 2]), expected)

    def test_waves_and_slide_keep_contacts_pinned_across_stretches(self):
        cel = marked_cel((4, 7))
        edge = np.array([2, 3, 4, 3])
        columns = np.arange(cel.width)
        slide = np.full((2, cel.height, cel.width), 3.0)
        mirror = Mirror((Swell(0, 0, 1, 6, -5, phase=0.25),), reach=2)

        for stretch in (0.5, 1.75):
            with self.subTest(stretch=stretch):
                x, y, wet = mirror.coordinates(cel.size, edge, 0.125, stretch=stretch, slide=slide)
                np.testing.assert_array_equal(x[edge, columns], columns)
                np.testing.assert_array_equal(y[edge, columns], edge - 1)
                self.assertTrue(wet[edge, columns].all())
                self.assertFalse(wet[edge - 1, columns].any())
                self.assertTrue((x[edge + 1, columns] > columns + 1).all())

                result = np.asarray(mirror.reflect(cel, edge, 0.125, stretch=stretch, slide=slide))
                np.testing.assert_array_equal(result[edge, columns], np.asarray(cel)[edge - 1, columns])

    def test_displaced_samples_keep_exact_rgba_and_round_half_up(self):
        cel = marked_cel((4, 6))
        cel.putpixel((1, 1), (200, 17, 220, 0))
        original = cel.tobytes()
        source = np.asarray(cel)
        mirror = Mirror((Swell(0, 0, 0, 1, -0.5, phase=0.25),), reach=1)
        slide = np.zeros((2, cel.height, cel.width))
        slide[0, 4, 1] = -2
        slide[1, 4, 2] = 1.5

        expected = np.zeros_like(source)
        expected[3] = source[2]
        expected[4, :3] = source[[1, 1, 2], [1, 1, 3]]
        expected[5, :3] = source[0, 1:4]

        np.testing.assert_array_equal(mirror.reflect(cel, 3, slide=slide), expected)
        self.assertEqual(cel.tobytes(), original)

    def test_sloping_bank_checks_the_displaced_source_column(self):
        cel = marked_cel((4, 7))
        edge = [5, 3, 2, 2]
        mirror = Mirror((Swell(0, 0, 0, 2, 0, phase=0.25),), reach=1)
        x, y, _ = mirror.coordinates(cel.size, edge)
        self.assertEqual((x[6, 0], y[6, 0]), (1, 3))

        result = mirror.reflect(cel, edge)
        self.assertEqual(result.getpixel((0, 6)), (0, 0, 0, 0))
        self.assertEqual(result.getpixel((1, 4)), cel.getpixel((2, 1)))

    def test_origin_aligns_crop_on_common_valid_samples(self):
        cel = marked_cel((9, 12))
        edge = np.array([4, 5, 5, 6, 6, 5, 5, 6, 6])
        mirror = Mirror(
            (Swell(0.13, 0.21, 1, 2.1, 1.05, 0.08), Swell(-0.2, 0.17, -2, 1.3, -1.7, -0.31)), reach=2
        )
        box = (2, 1, 8, 11)
        left, top, right, bottom = box
        bounds = np.s_[top:bottom, left:right]
        origin = (-3, 4)
        crop = cel.crop(box)
        crop_edge = edge[left:right] - top
        crop_origin = (origin[0] + left, origin[1] + top)

        x, y, wet = mirror.coordinates(cel.size, edge, 0.375, origin=origin)
        crop_x, crop_y, crop_wet = mirror.coordinates(crop.size, crop_edge, 0.375, origin=crop_origin)
        np.testing.assert_array_equal(crop_wet, wet[bounds])
        np.testing.assert_allclose(crop_x[crop_wet] + left, x[bounds][crop_wet], rtol=0, atol=1e-12)
        np.testing.assert_allclose(crop_y[crop_wet] + top, y[bounds][crop_wet], rtol=0, atol=1e-12)

        sx = np.floor(x[bounds] + 0.5)
        sy = np.floor(y[bounds] + 0.5)
        common = crop_wet & (left <= sx) & (sx < right) & (top <= sy) & (sy < bottom)
        full = np.asarray(mirror.reflect(cel, edge, 0.375, origin=origin))[bounds]
        partial = np.asarray(mirror.reflect(crop, crop_edge, 0.375, origin=crop_origin))
        self.assertTrue(full[common, 3].any())
        self.assertTrue((crop_wet & ~common).any())
        np.testing.assert_array_equal(partial[common], full[common])

    def test_integer_travel_loops_with_continuous_addresses(self):
        cel = marked_cel((5, 8))
        waves = (
            Swell(0.125, 0.25, 1, 2, -1, 0.125),
            Swell(-0.25, 0.125, -2, 3, 0.5, 0.5),
        )
        mirror = Mirror(waves, reach=1)
        x, y, _ = mirror.coordinates(cel.size, 3)
        # The two components are at opposite crests at this point.
        np.testing.assert_allclose((x[4, 1], y[4, 1]), (0.5, 0.25), rtol=0, atol=1e-12)
        first = mirror.reflect(cel, 3).tobytes()

        for time in (-1, 1, 2):
            with self.subTest(time=time):
                loop_x, loop_y, _ = mirror.coordinates(cel.size, 3, time)
                np.testing.assert_allclose((loop_x, loop_y), (x, y), rtol=0, atol=1e-12)
                self.assertEqual(mirror.reflect(cel, 3, time).tobytes(), first)

        before = mirror.coordinates(cel.size, 3, 1 - 1e-6)[:2]
        after = mirror.coordinates(cel.size, 3, 1e-6)[:2]
        np.testing.assert_allclose(before, after, rtol=0, atol=2e-4)
        later_x, _, _ = mirror.coordinates(cel.size, 3, 0.25)
        self.assertGreater(np.max(np.abs(later_x - x)), 0.25)

    def test_off_canvas_samples_are_transparent(self):
        cel = marked_cel((3, 5))
        slide = np.zeros((2, cel.height, cel.width))
        slide[0, 3] = [-4, 4, 0]
        source = np.asarray(cel)
        expected = np.zeros_like(source)
        expected[2] = source[1]
        expected[3, 2] = source[0, 2]

        np.testing.assert_array_equal(Mirror((), reach=1).reflect(cel, 2, slide=slide), expected)

    def test_rejects_invalid_canvas_edge_and_displacement_inputs(self):
        mirror = Mirror(())
        valid = {"size": (2, 2), "edge": 1}
        for invalid in (
            {"size": (0, 2)},
            {"size": (True, 2)},
            {"size": (2.0, 2)},
            {"edge": 1.0},
            {"edge": [1]},
            {"edge": [1.0, 1.0]},
            {"origin": (0,)},
            {"origin": (0, nan)},
            {"time": inf},
            {"stretch": 0},
            {"stretch": -1},
            {"slide": np.zeros((2, 2))},
            {"slide": np.full((2, 2, 2), nan)},
            {"slide": np.full((2, 2, 2), "0")},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                mirror.coordinates(**(valid | invalid))

    def test_reflect_requires_an_rgba_image(self):
        mirror = Mirror(())
        for cel in (None, Image.new("RGB", (2, 2))):
            with self.subTest(cel=cel), self.assertRaises(ValueError):
                mirror.reflect(cel, 1)

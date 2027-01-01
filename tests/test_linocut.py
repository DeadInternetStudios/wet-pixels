"""Check stamp coverage and exact paint replacement on synthetic cels."""

import sys
import unittest
from itertools import product
from pathlib import Path
from random import Random

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.brush import CLEAR, Brush
from wet_pixels.linocut import imprint
from wet_pixels.peg import Peg

BACKGROUND = (27, 49, 71, 218)
SOLID = (200, 39, 51, 255)
TRANSLUCENT = (37, 75, 181, 128)
TRANSPARENT = (33, 99, 164, 0)


def make_brush(image=None):
    if image is None:
        image = Image.new("RGBA", (8, 7), BACKGROUND)
    return Brush(image, {"a": SOLID, "ink": TRANSLUCENT, "ghost": TRANSPARENT})


class ImprintTests(unittest.TestCase):
    def test_brush_matches_rows_with_a_ragged_string_pattern(self):
        base = Image.new("RGBA", (8, 7), BACKGROUND)
        base.putpixel((3, 2), TRANSPARENT)
        actual = make_brush(base.copy())
        expected = make_brush(base.copy())
        pattern = "\na. b\n\n~g\n"
        key = {"b": "ink", "g": "ghost", ".": "a", " ": "a", "~": "a"}

        imprint(actual, 2, 2, pattern, key=key)
        expected.rows(2, 2, pattern, key=key)

        self.assertEqual(actual.image.tobytes(), expected.image.tobytes())
        self.assertEqual(actual.at(3, 2), TRANSPARENT)
        self.assertEqual(actual.at(5, 2), TRANSLUCENT)
        self.assertEqual(actual.at(2, 4), CLEAR)
        self.assertEqual(actual.at(3, 4), TRANSPARENT)

    def test_random_child_stamp_matches_peg_rows_in_all_orientations(self):
        rng = Random(2601)
        size = (11, 10)
        base = Image.frombytes("RGBA", size, rng.randbytes(4 * size[0] * size[1]))
        pattern = ["a b~g.", "", *["".join(rng.choices("abg.~ ", k=width)) for width in (2, 5, 3)]]
        key = {"b": "ink", "g": "ghost"}

        for turns, mirror in product(range(4), (False, True)):
            with self.subTest(turns=turns, mirror=mirror):
                actual = make_brush(base.copy())
                expected = make_brush(base.copy())
                target = Peg(actual, (4, 6), turns=1, mirror=True).child(1, -1, turns=turns, mirror=mirror)
                reference = Peg(expected, (4, 6), turns=1, mirror=True).child(
                    1, -1, turns=turns, mirror=mirror
                )

                imprint(target, -2, -1, pattern, key=key)
                reference.rows(-2, -1, pattern, key=key)

                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_default_rejects_clipping_of_the_full_footprint(self):
        brush = make_brush()
        before = brush.image.tobytes()
        peg = Peg(brush, (4, 4), turns=1)
        for target, position in ((brush, (6, 1)), (peg, (0, 0))):
            with self.subTest(target=type(target).__name__):
                with self.assertRaises(ValueError):
                    imprint(target, *position, ("a~..", ""))
                self.assertEqual(brush.image.tobytes(), before)

    def test_optional_clipping_matches_independent_dots(self):
        pattern = ("a~.", " bg", "~a.")
        key = {"b": "ink", "g": "ghost"}
        dots = (
            ("a", (0, 0)),
            (None, (1, 0)),
            ("ink", (1, 1)),
            ("ghost", (2, 1)),
            (None, (0, 2)),
            ("a", (1, 2)),
        )
        for origin in ((1, 1), (12, 12)):
            with self.subTest(origin=origin):
                actual = make_brush()
                expected = make_brush()
                target = Peg(actual, origin, turns=1, mirror=True)
                reference = Peg(expected, origin, turns=1, mirror=True)
                for color, position in dots:
                    reference.dot(color, position)

                imprint(target, 0, 0, pattern, key=key, clip=True)

                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_invalid_pattern_or_color_never_partly_writes(self):
        brush = make_brush()
        before = brush.image.tobytes()
        for pattern, clip in product(("", [], ["", ""], ["a", 1], "a~q"), (False, True)):
            with self.subTest(pattern=pattern, clip=clip):
                with self.assertRaises(ValueError):
                    imprint(brush, 0, 0, pattern, key={"q": "#broken"}, clip=clip)
                self.assertEqual(brush.image.tobytes(), before)

        with self.assertRaises(ValueError):
            imprint(brush, 7, 0, "aq", clip=True)
        self.assertEqual(brush.image.tobytes(), before)

    def test_repeated_pattern_uses_current_swatch_and_key(self):
        brush = make_brush()
        key = {"x": "ink"}
        imprint(brush, 0, 0, "x", key=key)
        brush.palette["ink"] = TRANSPARENT
        imprint(brush, 1, 0, "x", key=key)
        key["x"] = "a"
        imprint(brush, 2, 0, "x", key=key)

        self.assertEqual(tuple(brush.at(x, 0) for x in range(3)), (TRANSLUCENT, TRANSPARENT, SOLID))

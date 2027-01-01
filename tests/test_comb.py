"""Check Comb's material coordinates against synthetic Peg transforms."""

import sys
import unittest
from itertools import repeat
from math import dist, inf, nan, pi, sqrt
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.brush import Brush
from wet_pixels.comb import Comb
from wet_pixels.peg import Peg


class CombTests(unittest.TestCase):
    def setUp(self):
        self.brush = Brush(Image.new("RGBA", (24, 24)), {})
        self.peg = Peg(self.brush, (14, 12))

    def assert_point(self, actual, expected):
        self.assertAlmostEqual(actual[0], expected[0])
        self.assertAlmostEqual(actual[1], expected[1])

    def test_empty_and_straight_guides_keep_material_coordinates(self):
        for angles in ((), (0, 0, 0)):
            guide = Comb.bend(self.peg, (-3, 5), iter(angles))
            for x, y in ((-6, -7), (0, 5), (-3, 6), (0, 7), (5, 15)):
                with self.subTest(angles=angles, point=(x, y)):
                    self.assertEqual(guide.local(x, y), (x, y))
                    self.assertEqual(guide.xy(x, y), (14 + x, 12 + y))

    def test_constant_angles_rotate_the_cross_section_and_extrapolate(self):
        for direction in (1, -1):
            with self.subTest(direction=direction):
                guide = Comb.bend(self.peg, (4, 3), (direction * pi / 6,) * 2)
                self.assertEqual(guide.local(6, 2), (6, 2))
                self.assertEqual(guide.local(6, 3), (6, 3))
                self.assert_point(guide.local(4, 4), (4 - direction / 2, 3 + sqrt(3) / 2))
                self.assert_point(guide.local(6, 5), (4 - direction + sqrt(3), 3 + sqrt(3) + direction))
                self.assert_point(
                    guide.local(2, 8), (4 - 2.5 * direction - sqrt(3), 3 + 2.5 * sqrt(3) - direction)
                )

    def test_curved_guide_uses_each_rows_direction(self):
        guide = Comb.bend(self.peg, (4, 3), (0, pi / 2, pi, -pi / 2))
        centers = ((4, 3), (4, 4), (3, 4), (3, 3), (4, 3), (5, 3), (6, 3))
        edges = ((6, 3), (6, 4), (3, 6), (1, 3), (4, 1), (5, 1), (6, 1))
        for y, (center, edge) in enumerate(zip(centers, edges), start=3):
            with self.subTest(row=y):
                self.assert_point(guide.local(4, y), center)
                self.assert_point(guide.local(6, y), edge)

    def test_bending_preserves_centerline_length_and_cross_section_width(self):
        angles = (0.1, 0.75, -0.5, -0.9, 1.1, 1.6)
        guide = Comb.bend(self.peg, (2, -3), angles)
        center = [guide.local(2, y) for y in range(-3, 7)]
        steps = [dist(start, end) for start, end in zip(center, center[1:])]
        self.assertAlmostEqual(sum(steps), 9)
        self.assertLess(dist(center[0], center[-1]), 9)
        for i, step in enumerate(steps):
            y = i - 2
            with self.subTest(row=y):
                self.assertAlmostEqual(step, 1)
                left, right = guide.local(-1, y), guide.local(5, y)
                self.assertAlmostEqual(dist(left, right), 6)
                self.assert_point(tuple((a + b) / 2 for a, b in zip(left, right)), center[i + 1])
                (x0, y0), (x1, y1) = center[i : i + 2]
                cross_x, cross_y = right[0] - left[0], right[1] - left[1]
                self.assertAlmostEqual(cross_x * (x1 - x0) + cross_y * (y1 - y0), 0)

    def test_nested_rotated_and_mirrored_peg_maps_shape_points(self):
        parent = Peg(self.brush, (14, 12), turns=1, mirror=True)
        child = parent.child(2, -3, turns=2)
        guide = Comb.bend(child, (1, 2), (pi / 6, pi / 3))
        material = ((1, 1), (2, 4), (2, 5), (0, 3))
        canvas = ((18, 11), (21, 10), (22, 9), (19, 10))
        self.assertEqual(tuple(guide.xy(*point) for point in material), canvas)
        for method, options in (("dot", {}), ("line", {"width": 2}), ("poly", {})):
            with self.subTest(method=method):
                self.brush.image.paste((0, 0, 0, 0), (0, 0, 24, 24))
                expected = Brush(Image.new("RGBA", (24, 24)), {})
                getattr(guide, method)("#e03010", *material, **options)
                getattr(expected, method)("#e03010", *canvas, **options)
                self.assertEqual(self.brush.image.tobytes(), expected.image.tobytes())

    def test_invalid_guides_raise_before_use(self):
        with self.assertRaisesRegex(TypeError, "Attach the guide to a peg"):
            Comb.bend(None, (0, 0), ())
        for pin in ((0,), (True, 1), (0, 32768)):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                Comb.bend(self.peg, pin, ())
        for angle in (inf, -inf, nan):
            with self.subTest(angle=angle), self.assertRaisesRegex(ValueError, "finite guide angles"):
                Comb.bend(self.peg, (0, 0), (0, angle))
        with self.assertRaisesRegex(ValueError, "at most 32767"):
            Comb.bend(self.peg, (0, 0), repeat(0, 32768))


if __name__ == "__main__":
    unittest.main()

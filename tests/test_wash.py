"""Check stroke heights on both sides of a flat water surface."""

import math
import unittest

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.immersion import Glass, wash


@unittest.skipIf(np is None, "Surface tools require numpy")
class WashTests(unittest.TestCase):
    def test_refraction_bends_a_stroke_at_the_waterline(self):
        # This index halves the apparent elevation of points below the surface.
        glass = Glass(3 / 5, math.sqrt(52) / 5)
        stroke = [(0, 0, 5), (8, 0, -5)]
        # The dry piece projects from (0, -4) to (4, 0), the wet piece to (8, 2).
        # Each pair samples a midpoint and a perpendicular offset from it.
        pixels = [(2, -2), (1.5, -1.5), (6, 1), (5.5, 2), (4, 0), (-1, -5), (9, 2.5)]
        expected = [2.5, 2.5, -2.5, -2.5, 0, 5, -5]
        for endpoints in (stroke, stroke[::-1]):
            with self.subTest(endpoints=endpoints):
                np.testing.assert_allclose(wash(glass, [endpoints], pixels), expected, rtol=0, atol=1e-12)

    def test_folded_stroke_uses_both_projected_pieces(self):
        glass = Glass(3 / 5, math.sqrt(52) / 5)
        stroke = [(0, 5, 5), (0, -10, -10)]
        # Both pieces extend toward negative screen y. Only the wet piece reaches -2.
        pixels = [(0, 0), (0, -0.5), (0.25, -0.5), (0, -1.5), (0, -3)]
        expected = [0, 2.5, 2.5, -7.5, -10]
        for endpoints in (stroke, stroke[::-1]):
            with self.subTest(endpoints=endpoints):
                np.testing.assert_allclose(wash(glass, [endpoints], pixels), expected, rtol=0, atol=1e-12)

    def test_equal_screen_distances_choose_the_frontmost_stroke(self):
        glass = Glass(3 / 5)
        back = [(0, 0, 5), (8, 0, 5)]
        front = [(0, 10, 2.5), (8, 10, 2.5)]
        # The strokes project to y = -4 and y = 4, with depths 3 and 9.5.
        pixels = [(4, -1), (4, 0), (4, 1)]
        for segments in ([back, front], [front, back]):
            with self.subTest(segments=segments):
                np.testing.assert_array_equal(wash(glass, segments, pixels), [5, 2.5, 2.5])

    def test_collapsed_projection_chooses_the_frontmost_endpoint(self):
        glass = Glass(1)
        stroke = [(5, 3, -4), (5, 3, -1)]
        for endpoints in (stroke, stroke[::-1]):
            with self.subTest(endpoints=endpoints):
                np.testing.assert_array_equal(wash(glass, [endpoints], [(5, 3), (4, 3)]), [-1, -1])

    def test_pixel_array_keeps_its_leading_dimensions(self):
        glass = Glass(1)
        stroke = [[(0, 0, -12), (8, 0, -4)]]
        pixels = np.array([[(-1, 0), (1, 3), (2, -1)], [(4, 1), (7, -3), (9, 2)]])
        result = wash(glass, stroke, pixels[:, ::-1])
        np.testing.assert_array_equal(result, [[-10, -11, -12], [-4, -5, -8]])
        point = wash(glass, stroke, [2, -1])
        self.assertEqual(point.shape, ())
        self.assertEqual(point.item(), -10)
        for shape in ((0, 2), (2, 0, 3, 2)):
            with self.subTest(shape=shape):
                self.assertEqual(wash(glass, stroke, np.empty(shape)).shape, shape[:-1])

    def test_requires_finite_segment_and_pixel_coordinates(self):
        glass = Glass(1)
        stroke = [[(0, 0, 0), (1, 1, 1)]]
        for segments in (np.empty((0, 2, 3)), stroke[0], [[(0, 0), (1, 1)]], [[(0, 0, np.nan), (1, 1, 1)]]):
            with self.subTest(segments=segments), self.assertRaises(ValueError):
                wash(glass, segments, [(0, 0)])
        for pixels in ([], 0, [0, 0, 0], [(0, np.inf)]):
            with self.subTest(pixels=pixels), self.assertRaises(ValueError):
                wash(glass, stroke, pixels)

    def test_pixel_batches_preserve_order_and_heights(self):
        segments = [[(0, 0, 32), (256, 0, 288)], [(0, 1, 600), (256, 1, 344)]]
        indices = np.arange(150_003)
        x = indices % 257
        y = indices % 2
        pixels = np.column_stack((x, y))
        expected = np.where(y == 0, 32 + x, 600 - x)

        np.testing.assert_array_equal(wash(Glass(1), segments, pixels), expected)

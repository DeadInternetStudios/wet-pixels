"""Check staggered scale coverage and bevel slopes in material coordinates."""

import sys
import unittest
from math import floor, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.shingles import scales

try:
    import numpy as np
except ImportError:
    np = None


def brute_force_scale(u, v, reach, radius):
    def arc(course):
        candidates = [(v - (lane + (course % 2) / 2), lane) for lane in range(floor(v) - 1, floor(v) + 2)]
        across, lane = min(candidates, key=lambda candidate: (abs(candidate[0]), -candidate[1]))
        edge = course + reach * sqrt(radius**2 - across**2) / radius
        return lane, across, edge

    for course in range(floor(u - reach) - 1, floor(u) + 2):
        lane, across, edge = arc(course)
        if u <= edge:
            _, _, previous_edge = arc(course - 1)
            return course, lane, across, edge - u, u - previous_edge
    raise AssertionError(f"No scale found at ({u}, {v})")


@unittest.skipIf(np is None, "Optional shingle calculations require NumPy")
class ShingleTests(unittest.TestCase):
    def test_curved_coverage_matches_course_by_course_search(self):
        u = np.linspace(-6.375, 6.125, 97)
        v = np.array((-2.49, -1.73, -1.5, -1.13, -0.77, -0.5, -0.27, 0, 0.21, 0.49, 0.5, 0.61, 1.13))
        for reach, radius in ((0.76, 0.84), (1.48, 0.646), (8.125, 1.25)):
            with self.subTest(reach=reach, radius=radius):
                result = scales(u[:, None], v, reach=reach, radius=radius)
                expected = np.array([[brute_force_scale(x, y, reach, radius) for y in v] for x in u])
                course, lane, across, lip, heel = expected.transpose(2, 0, 1)

                np.testing.assert_array_equal(result.course, course)
                np.testing.assert_array_equal(result.lane, lane)
                np.testing.assert_allclose(result.across, across, rtol=0, atol=1e-12)
                np.testing.assert_allclose(result.lip, lip, rtol=0, atol=1e-12)
                np.testing.assert_allclose(result.heel, heel, rtol=0, atol=1e-12)
                np.testing.assert_allclose(result.fraction, heel / (lip + heel), rtol=0, atol=1e-12)

    def test_translation_preserves_the_surface_with_the_course_stagger(self):
        u = np.array((-4.6875, -1.5625, 0.0625, 1.3125, 2.25))[:, None]
        v = np.array((-2.125, -0.9375, -0.5625, -0.1875, 0.25, 0.375, 3.1875))
        original = scales(u, v)
        original_centers = original.lane + (original.course % 2) / 2

        for along, across in ((2, 0), (0, -3), (1, 0.5), (-3, -0.5)):
            with self.subTest(along=along, across=across):
                result = scales(u + along, v + across)
                centers = result.lane + (result.course % 2) / 2

                np.testing.assert_array_equal(result.course, original.course + along)
                np.testing.assert_array_equal(centers, original_centers + across)
                for field in ("across", "lip", "heel", "end_slope", "start_slope", "fraction"):
                    np.testing.assert_allclose(
                        getattr(result, field), getattr(original, field), rtol=0, atol=1e-12
                    )

    def test_lip_tie_belongs_to_the_earlier_negative_course(self):
        step = 2.0**-20
        result = scales(-1.75 + np.array((-step, 0, step)), -0.5, reach=1.25, radius=0.625)

        np.testing.assert_array_equal(result.course, (-3, -3, -2))
        np.testing.assert_array_equal(result.lane, (-1, -1, 0))
        np.testing.assert_allclose(result.lip, (step, 0, 0.5 - step), rtol=0, atol=1e-12)
        np.testing.assert_allclose(result.heel, (1.5 - step, 1.5, step), rtol=0, atol=1e-12)
        self.assertEqual(result.fraction[1], 1)

    def test_rounded_lip_keeps_the_tie_but_releases_the_next_sample(self):
        x = 3.0 + 1.48
        brush = scales([np.nextafter(x, 0.0), x, np.nextafter(x, 5.0)], 0.5)
        np.testing.assert_array_equal(brush.course, [3, 3, 4])
        self.assertEqual(brush.lip[1], 0.0)
        self.assertGreater(brush.lip[0], 0.0)

    def test_lane_seams_change_lanes_and_keep_lip_and_heel_continuous(self):
        step = 2.0**-20
        for course, seam, right_lane in ((-2, -0.5, 0), (-1, -1.0, -1)):
            with self.subTest(course=course):
                v = seam + np.array((-step, 0, step))
                result = scales(course + 0.5, v, reach=1.25, radius=0.625)

                np.testing.assert_array_equal(result.course, (course,) * 3)
                np.testing.assert_array_equal(result.lane, (right_lane - 1, right_lane, right_lane))
                np.testing.assert_array_equal(result.across, (0.5 - step, -0.5, -0.5 + step))
                for distance in (result.lip, result.heel):
                    self.assertAlmostEqual(distance[0], distance[2], places=12)
                    self.assertAlmostEqual(distance[1], 0.25, places=12)
                    self.assertLess(abs(distance[0] - distance[1]), 3 * step)

    def test_scalar_sampling_matches_broadcasted_coordinates(self):
        u = np.array((-0.8125, 0.25, 1.375))[:, None, None]
        v = ((-1.8125, -0.375, 0.5, 0.625), (-1.5, -0.0625, 0.125, 1.1875))
        fields = ("course", "lane", "across", "lip", "heel", "end_slope", "start_slope", "fraction")
        result = scales(u, v)
        self.assertEqual(result.course.shape, (3, 2, 4))
        for index in np.ndindex(result.course.shape):
            layer, row, column = index
            with self.subTest(index=index):
                scalar = scales(float(u[layer, 0, 0]), v[row][column])
                self.assertEqual(np.shape(scalar.across), ())
                for field in fields:
                    self.assertEqual(getattr(result, field)[index], getattr(scalar, field), field)

    def test_bevel_matches_centered_differences_inside_each_scale(self):
        u = np.array((-3.17, -1.71, -0.09, 0.32, 0.88, 2.19))[:, None]
        v = np.array((-1.87, -0.78, -0.44, 0.06, 0.19, 0.65))
        step = 1e-5
        result = scales(u, v)
        along_low, along_high = scales(u - step, v), scales(u + step, v)
        across_low, across_high = scales(u, v - step), scales(u, v + step)
        for sample in (along_low, along_high, across_low, across_high):
            np.testing.assert_array_equal(sample.course, result.course)
            np.testing.assert_array_equal(sample.lane, result.lane)

        def elevation(sample, rise, crown):
            q = sample.fraction
            return rise * q + 4 * crown * (q * (1 - q) - sample.across**2)

        for rise, crown in ((0.23, 0), (0, 0.12), (0.19, -0.05)):
            with self.subTest(rise=rise, crown=crown):
                actual = result.bevel(rise=rise, crown=crown)
                for slope, low, high in zip(actual, (along_low, across_low), (along_high, across_high)):
                    delta = elevation(high, rise, crown) - elevation(low, rise, crown)
                    np.testing.assert_allclose(slope, delta / (2 * step), rtol=0, atol=2e-8)

    def test_rejects_invalid_arc_geometry(self):
        for options in (
            {"reach": 0},
            {"reach": -1},
            {"reach": np.nan},
            {"radius": 0.5},
            {"radius": np.inf},
            {"reach": 8, "radius": 0.6},
            {"reach": 2.0**41, "radius": 2.0**22},
        ):
            with self.subTest(**options), self.assertRaises(ValueError):
                scales(0, 0, **options)

    def test_rejects_invalid_coordinates_and_bevel(self):
        for u, v in (([0, np.nan], 0), (0, np.inf), (2.0**41, 0), (0, -(2.0**41)), ([0, 1], [0, 1, 2])):
            with self.subTest(u=u, v=v), self.assertRaises(ValueError):
                scales(u, v)

        result = scales(0, 0)
        for options in ({"rise": -np.inf}, {"crown": np.nan}):
            with self.subTest(**options), self.assertRaises(ValueError):
                result.bevel(**options)

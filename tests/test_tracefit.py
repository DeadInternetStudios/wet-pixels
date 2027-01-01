"""Check timed stroke simplification with synthetic coordinates."""

import sys
import unittest
from itertools import combinations
from math import inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.tracefit import thin

try:
    import numpy as np
except ImportError:
    np = None


def interpolation_error(times, points, knots):
    knots = list(knots)
    fitted = np.column_stack([np.interp(times, times[knots], axis[knots]) for axis in points.T])
    return np.abs(fitted - points)


def shortest_size(times, points, tolerance, keep):
    required = {0, len(times) - 1, *keep}
    optional = [i for i in range(len(times)) if i not in required]
    for count in range(len(optional) + 1):
        for extra in combinations(optional, count):
            knots = sorted(required.union(extra))
            if np.all(interpolation_error(times, points, knots) <= tolerance):
                return len(knots)
    raise AssertionError("Keeping every sample gives an exact fit")


@unittest.skipIf(np is None, "Optional trace fitting requires NumPy")
class TraceFitTests(unittest.TestCase):
    def test_irregular_time_axis_keeps_endpoints_and_pins(self):
        times = np.array([4.0, 4.125, 5.0, 6.25, 8.0, 12.0])
        points = np.column_stack((2 * times + 1, -times / 2 + 3))

        np.testing.assert_array_equal(thin(times, points, 0), [0, 5])
        keep = (4, np.int64(2), 0, 2, 5)
        np.testing.assert_array_equal(thin(times, points, 0, keep=keep), [0, 2, 4, 5])
        np.testing.assert_array_equal(thin([times[0]], points[:1], 0, keep=(0,)), [0])

    def test_stationary_trace_and_collinear_pauses_and_reversals(self):
        times = [0, 1, 2, 3]
        for points, expected in (
            ([[1], [1], [1], [1]], [0, 3]),
            ([[0], [1], [1], [2]], [0, 1, 2, 3]),
            ([[0], [2], [1], [3]], [0, 1, 2, 3]),
        ):
            with self.subTest(points=points):
                np.testing.assert_array_equal(thin(times, points, 0.1), expected)

    def test_tolerance_is_inclusive_and_applied_per_coordinate(self):
        times = [0, 1, 2]
        points = [[0, 0, 0], [0.5, 1, 0.25], [0, 0, 0]]

        np.testing.assert_array_equal(thin(times, points, 1), [0, 2])
        np.testing.assert_array_equal(thin(times, points, [0.5, 1, 0.25]), [0, 2])
        for tolerance in ([0.49, 1, 0.25], [0.5, 0.99, 0.25], [0.5, 1, 0.24]):
            with self.subTest(tolerance=tolerance):
                np.testing.assert_array_equal(thin(times, points, tolerance), [0, 1, 2])

    def test_choosing_the_farthest_feasible_knot_can_cost_an_extra_knot(self):
        times = [4, 5, 10, 11, 13]
        points = [[2], [3], [1], [-3], [-3]]
        np.testing.assert_array_equal(thin(times, points, 2), [0, 1, 4])

    def test_tied_shortest_fits_choose_the_earlier_predecessor(self):
        times = [0, 1, 2, 3]
        points = [[0], [2], [2], [0]]
        np.testing.assert_array_equal(thin(times, points, 1), [0, 1, 3])

    def test_small_fits_are_feasible_and_match_exhaustive_search(self):
        rng = np.random.default_rng(59)
        tolerance = [1.31, 2.27]
        for sample in range(12):
            times = np.cumsum(rng.integers(1, 4, size=7))
            points = rng.integers(-4, 5, size=(len(times), 2))
            for keep in ((), (2, 5)):
                with self.subTest(sample=sample, keep=keep):
                    knots = thin(times, points, tolerance, keep=keep)
                    self.assertEqual((knots[0], knots[-1]), (0, len(times) - 1))
                    self.assertTrue(np.all(knots[1:] > knots[:-1]))
                    self.assertTrue(set(keep).issubset(knots))
                    np.testing.assert_array_equal(
                        interpolation_error(times, points, knots) <= tolerance, True
                    )
                    self.assertEqual(len(knots), shortest_size(times, points, tolerance, keep))

    def test_rejects_malformed_times_and_points(self):
        times = [0, 1]
        points = [[1, 2], [3, 4]]
        for invalid in ([], [[0, 1]], [0, 0], [1, 0], [0, inf], [0, nan]):
            with self.subTest(times=invalid), self.assertRaises(ValueError):
                thin(invalid, points)
        for invalid in ([], [1, 2], [[1, 2]], [[], []], [[1, 2], [3, inf]], [[1, 2], [3, nan]]):
            with self.subTest(points=invalid), self.assertRaises(ValueError):
                thin(times, invalid)

    def test_rejects_malformed_tolerances_and_pins(self):
        times = [0, 1]
        points = [[1, 2], [3, 4]]
        for tolerance in (-1, inf, nan, [0, -1], [0, 1, 2], [[0, 1]]):
            with self.subTest(tolerance=tolerance), self.assertRaises(ValueError):
                thin(times, points, tolerance)
        for pin in (-1, 2, 1.0, "1", True, np.bool_(False)):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                thin(times, points, keep=(pin,))


if __name__ == "__main__":
    unittest.main()

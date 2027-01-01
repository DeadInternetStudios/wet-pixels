"""Check silhouette clearance against small analytic examples."""

import sys
import unittest
from math import inf, nan, sqrt, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.clearance import Clearance

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional clearance calculations require NumPy")
class ClearanceTests(unittest.TestCase):
    def test_directions_evenly_sample_the_circle(self):
        self.assertEqual(Clearance().axes.shape, (48, 2))
        for sides in (4, 8, 10, 48, 4096):
            with self.subTest(sides=sides):
                axes = Clearance(sides).axes
                self.assertEqual(axes.shape, (sides, 2))
                angles = np.mod(np.arctan2(axes[:, 1], axes[:, 0]), tau)
                np.testing.assert_allclose(angles, np.linspace(0, tau, sides, endpoint=False), atol=1e-12)
                np.testing.assert_allclose(np.linalg.norm(axes, axis=1), 1.0, rtol=0, atol=1e-12)
                np.testing.assert_array_equal(axes[: sides // 2], -axes[sides // 2 :])

    def test_support_includes_square_corners_relative_to_an_offset_anchor(self):
        clearance = Clearance(8)
        cloud = [(2, 1), (2, 3)]

        support = clearance.support(cloud)

        np.testing.assert_allclose(support[::2], [2.5, 3.5, -1.5, -0.5])
        self.assertAlmostEqual(support[1], 6 / sqrt(2))
        self.assertAlmostEqual(clearance.support(cloud, half=0)[1], 5 / sqrt(2))
        self.assertAlmostEqual(clearance.support(cloud, half=0.25)[1], 5.5 / sqrt(2))

    def test_reanchoring_the_clouds_preserves_room_between_world_pixels(self):
        clearance = Clearance(8)
        first = np.array([(2, 1), (2, 3)])
        second = np.array([(-1, 2)])
        centers = np.array([(6, -1)])

        for first_shift, second_shift in (([0, 0], [0, 0]), ([1, 2], [-2, 1])):
            with self.subTest(first_shift=first_shift, second_shift=second_shift):
                exclusion = clearance.exclusion(
                    clearance.support(first - first_shift), clearance.support(second - second_shift)
                )
                gaps, normals = clearance.distance(
                    centers + np.subtract(second_shift, first_shift), exclusion
                )
                np.testing.assert_allclose(gaps, [2])
                np.testing.assert_allclose(normals, [[1, 0]], atol=1e-12)

    def test_reversing_contact_order_reverses_the_axis_and_preserves_each_gap(self):
        clearance = Clearance(8)
        first = clearance.support([(0, 0), (1, 0), (1, 1)])
        second = np.array([clearance.support([(0, 0), (0, 1)]), clearance.support([(1, -1), (1, 0)])])
        centers = np.array([(4, 0), (0, 6)])

        gaps, normals = clearance.distance(centers, clearance.exclusion(first, second))
        reversed_gaps, reversed_normals = clearance.distance(-centers, clearance.exclusion(second, first))

        np.testing.assert_allclose(gaps, [2, 3])
        np.testing.assert_allclose(normals, [[1, 0], [0, 1]], atol=1e-12)
        np.testing.assert_allclose(reversed_gaps, gaps)
        np.testing.assert_allclose(reversed_normals, -normals, atol=1e-12)

    def test_signed_gap_certifies_a_lower_bound_on_exact_pixel_distance(self):
        clearance = Clearance(8)
        cases = (
            ("diagonal squares", [(0, 0), (0, 1)], [(0, 0), (1, 0)], (4, 5), (0.25, 0.75), sqrt(18)),
            ("between directions", [(0, 0), (0, -1)], [(0, 0), (0, 1)], (5, 2), (0, 0), 5),
            ("inside hull", [(0, 0), (8, 0), (0, 8)], [(2, 2)], (0, 0), (0.5, 0.5), -3),
        )
        for label, first, second, center, (first_half, second_half), expected_gap in cases:
            with self.subTest(label=label):
                exclusion = clearance.exclusion(
                    clearance.support(first, half=first_half), clearance.support(second, half=second_half)
                )
                (gap,), (axis,) = clearance.distance([center], exclusion)

                # Each pair of squares is exactly this far apart along each coordinate.
                deltas = np.asarray(second)[None, :, :] + center - np.asarray(first)[:, None, :]
                half = first_half + second_half
                pair_distances = np.linalg.norm(np.maximum(np.abs(deltas) - half, 0), axis=2)
                exact_distance = pair_distances.min()
                projected_gap = np.min(deltas @ axis) - half * np.sum(np.abs(axis))

                self.assertGreater(exact_distance, 0)
                self.assertLessEqual(gap, exact_distance + 1e-12)
                self.assertAlmostEqual(gap, projected_gap)
                self.assertAlmostEqual(gap, expected_gap)

    def test_rejects_invalid_directions_and_clouds(self):
        for sides in (True, 2, 5, 8.0, 4098):
            with self.subTest(sides=sides), self.assertRaises(ValueError):
                Clearance(sides)

        clearance = Clearance(8)
        for cloud in (np.empty((0, 2)), [0, 0], [[0, 0, 0]], [[0, inf]], [[nan, 0]]):
            with self.subTest(cloud=cloud), self.assertRaises(ValueError):
                clearance.support(cloud)
        for half in (-0.5, inf, nan):
            with self.subTest(half=half), self.assertRaises(ValueError):
                clearance.support([(0, 0)], half=half)

    def test_rejects_invalid_support_vectors_and_center_deltas(self):
        clearance = Clearance(8)
        for support in (0, np.zeros(7), np.full(8, nan)):
            with self.subTest(support=support), self.assertRaises(ValueError):
                clearance.exclusion(support, support)

        valid = {"centers": [(2, 0), (3, 0)], "exclusion": np.zeros(8)}
        invalid = {
            "centers": (np.empty((0, 2)), [2, 0], [(2, 0, 0)], [(inf, 0)]),
            "exclusion": (np.zeros(7), np.zeros((3, 8)), np.full(8, nan)),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    clearance.distance(**(valid | {field: value}))


@unittest.skipIf(np is None, "Optional clearance calculations require NumPy")
class ClearanceFitTests(unittest.TestCase):
    def setUp(self):
        self.clearance = Clearance(8)
        pixel = self.clearance.support([(0, 0)])
        self.exclusion = self.clearance.exclusion(pixel, pixel)

    def test_fit_uses_only_editable_controls_and_reports_the_soft_gap(self):
        centers = [(1.5, 0), (4, 0)]
        basis = np.zeros((2, 2, 2))
        basis[0, 0, 0] = 0.5

        fit = self.clearance.fit(centers, self.exclusion, basis, gap=1.5, penalty=12)

        # The editable control minimizes x² + 12(1 - 0.5x)² in the active range.
        np.testing.assert_allclose(fit.controls, [1.5, 0])
        np.testing.assert_allclose(fit.gaps, [1.25, 3])
        measured, _ = self.clearance.distance(centers + basis @ fit.controls, self.exclusion)
        np.testing.assert_allclose(fit.gaps, measured)
        self.assertFalse(fit.met)

    def test_shared_control_improves_two_poses_with_distinct_requested_gaps(self):
        centers = [(1.5, 0), (-2, 0)]
        basis = [[[1], [0]], [[-2], [0]]]

        fit = self.clearance.fit(centers, self.exclusion, basis, gap=[1.5, 3], penalty=3)

        np.testing.assert_allclose(fit.controls, [15 / 16])
        np.testing.assert_allclose(fit.gaps, [0.5 + 15 / 16, 1 + 30 / 16])
        self.assertFalse(fit.met)

    def test_shared_control_balances_opposing_contacts(self):
        centers = [(1.5, 0), (-1.5, 0)]
        basis = [[[1], [0]], [[1], [0]]]

        fit = self.clearance.fit(centers, self.exclusion, basis, gap=[1.5, 1], penalty=4)

        np.testing.assert_allclose(fit.controls, [2 / 9])
        np.testing.assert_allclose(fit.gaps, [0.5 + 2 / 9, 0.5 - 2 / 9])
        self.assertFalse(fit.met)

    def test_choose_an_axis_which_can_be_moved(self):
        fit = self.clearance.fit([(0.75, 0)], self.exclusion, [[[0], [1]]], gap=0.25)
        self.assertAlmostEqual(abs(fit.controls[0]), 1.25 * 256 / 257)
        self.assertGreater(fit.gaps[0], 0.24)

    def test_locked_overlap_remains_unresolved(self):
        fit = self.clearance.fit([(0.75, 0)], self.exclusion, np.zeros((1, 2, 1)), gap=0)

        np.testing.assert_array_equal(fit.controls, [0])
        np.testing.assert_allclose(fit.gaps, [-0.25])
        self.assertFalse(fit.met)

    def test_satisfied_fit_leaves_controls_unchanged(self):
        centers = [(2, 0), (-4, 0)]
        basis = [[[1, 0], [0, 1]], [[0, 1], [1, 0]]]

        fit = self.clearance.fit(centers, self.exclusion, basis, gap=[1, 2])

        np.testing.assert_array_equal(fit.controls, [0, 0])
        np.testing.assert_allclose(fit.gaps, [1, 3])
        self.assertTrue(fit.met)

    def test_rejects_invalid_fit_inputs(self):
        valid = {"centers": [(2, 0), (3, 0)], "exclusion": self.exclusion, "basis": np.ones((2, 2, 1))}
        invalid = {
            "basis": (
                np.zeros((2, 2)),
                np.zeros((1, 2, 1)),
                np.zeros((2, 2, 0)),
                np.zeros((2, 2, 513)),
                np.full((2, 2, 1), inf),
            ),
            "gap": ([1, 2, 3], inf, [1, nan]),
            "penalty": (0, -1, inf, nan),
            "steps": (0, 1025, 1.5, True),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.clearance.fit(**(valid | {field: value}))

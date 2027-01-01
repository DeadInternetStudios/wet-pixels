"""Check snow transport and coating on small synthetic height fields."""

import sys
import unittest
from math import inf, nan, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.snowbank import settle

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional snow settling requires NumPy")
class SnowbankTests(unittest.TestCase):
    def test_flat_closed_field_keeps_uniform_snow(self):
        result = settle(np.full((3, 5), -2.0), 0.75, drain=False)

        np.testing.assert_array_equal(result.depth, np.full((3, 5), 0.75))
        np.testing.assert_array_equal(result.spill, np.zeros((3, 5)))
        self.assertEqual((result.steps, result.peak), (1, 0.0))

    def test_centered_mound_spreads_symmetrically_in_one_step(self):
        base = np.zeros((5, 5))
        snow = np.zeros_like(base)
        snow[2, 2] = 2.0

        result = settle(base, snow, repose=0.0, steps=1)

        depth = result.depth
        np.testing.assert_allclose(depth, np.rot90(depth), rtol=0, atol=1e-12)
        np.testing.assert_allclose(depth, depth.T, rtol=0, atol=1e-12)
        np.testing.assert_array_equal(depth[[0, -1], :], 0.0)
        np.testing.assert_array_equal(depth[:, [0, -1]], 0.0)
        self.assertGreater(depth[1, 2], depth[1, 1])
        self.assertGreater(depth[1, 1], 0.0)
        self.assertAlmostEqual(depth.sum(), snow.sum(), places=12)
        self.assertAlmostEqual(result.peak, snow[2, 2] - depth[2, 2], places=12)
        self.assertEqual(result.steps, 1)
        np.testing.assert_array_equal(result.spill, 0.0)

    def test_diagonal_repose_uses_diagonal_run(self):
        base = [[0.0, -inf], [-inf, 0.0]]
        for rise in (1.25, sqrt(2.0), 1.5):
            with self.subTest(rise=rise):
                result = settle(base, [[rise, 0.0], [0.0, 0.0]], repose=1.0, steps=1, drain=False)

                received = result.depth[1, 1]
                if rise <= sqrt(2.0):
                    self.assertEqual(received, 0.0)
                else:
                    self.assertGreater(received, 0.0)
                self.assertAlmostEqual(result.depth[0, 0] + received, rise, places=12)

    def test_fall_on_relief_equals_final_depth_plus_spill(self):
        base = np.array([[2.0, 0.0, -inf, 1.0], [0.0, -2.0, 4.0, 1.0], [1.0, 3.0, 0.0, -inf]])
        snow = np.array([[1.0, 0.0, 3.0, 0.25], [0.5, 1.0, 2.0, 0.0], [0.25, 0.5, 0.1, 8.0]])
        solid = np.isfinite(base)
        cling = 0.125

        for drain in (False, True):
            for steps in (1, 24):
                with self.subTest(drain=drain, steps=steps):
                    result = settle(base, snow, cling=cling, steps=steps, drain=drain)

                    self.assertEqual(result.depth.shape, base.shape)
                    self.assertEqual(result.spill.shape, base.shape)
                    np.testing.assert_array_equal(result.depth[~solid], 0.0)
                    np.testing.assert_array_equal(result.spill[~solid], 0.0)
                    self.assertTrue(np.all(result.depth[solid] >= np.minimum(snow[solid], cling) - 1e-12))
                    self.assertTrue(np.all(result.spill >= 0.0))
                    self.assertAlmostEqual(
                        result.depth.sum() + result.spill.sum(), snow[solid].sum(), places=12
                    )
                    if drain:
                        self.assertGreater(result.spill.sum(), 0.0)
                    else:
                        np.testing.assert_array_equal(result.spill, 0.0)

    def test_coating_holds_existing_and_received_snow(self):
        result = settle(
            [[6.0, 3.0, 0.0]], [[1.0, 0.2, 0.0]], cling=[[0.6, 0.4, 0.4]], steps=160, drain=False
        )

        np.testing.assert_allclose(result.depth, [[0.6, 0.4, 0.2]], rtol=0, atol=1e-8)
        np.testing.assert_array_equal(result.spill, 0.0)
        self.assertLess(result.steps, 160)

    def test_isolated_column_spills_only_mobile_snow(self):
        island = np.full((3, 3), -inf)
        island[1, 1] = 0.0
        for name, base, column in (("perimeter", [[0.0]], (0, 0)), ("openings", island, (1, 1))):
            with self.subTest(edge=name):
                first = settle(base, 1.0, cling=0.25, steps=1)
                result = settle(base, 1.0, cling=0.25)

                self.assertGreater(first.spill[column], 0.0)
                self.assertEqual(first.peak, first.spill[column])
                self.assertGreater(result.spill[column], first.spill[column])
                self.assertAlmostEqual(result.depth[column], 0.25, places=8)
                self.assertAlmostEqual(result.spill[column], 0.75, places=8)
                self.assertAlmostEqual(result.depth.sum() + result.spill.sum(), 1.0, places=12)

    def test_insulated_openings_and_perimeter_do_not_connect_shelves(self):
        result = settle([[0.0, -inf, 3.0]], [[0.0, 2.0, 0.5]], repose=0.0, drain=False)

        np.testing.assert_array_equal(result.depth, [[0.0, 0.0, 0.5]])
        np.testing.assert_array_equal(result.spill, 0.0)
        self.assertEqual((result.steps, result.peak), (1, 0.0))

    def test_all_missing_relief_keeps_shape(self):
        result = settle(np.full((2, 3), -inf), 1.0)

        np.testing.assert_array_equal(result.depth, np.zeros((2, 3)))
        np.testing.assert_array_equal(result.spill, np.zeros((2, 3)))
        self.assertEqual((result.steps, result.peak), (1, 0.0))

    def test_zero_steps_reports_initial_depth_on_relief(self):
        result = settle([[4.0, -inf, 0.0]], [[1.0, 9.0, 0.25]], steps=0)

        np.testing.assert_array_equal(result.depth, [[1.0, 0.0, 0.25]])
        np.testing.assert_array_equal(result.spill, 0.0)
        self.assertEqual((result.steps, result.peak), (0, 0.0))

    def test_scalar_grids_match_explicit_maps(self):
        base = np.array([[0.0, 3.0, 0.0], [1.0, -inf, 2.0]])
        scalar = settle(base, 1.0, cling=0.375, steps=6)
        mapped = settle(base, np.full_like(base, 1.0), cling=np.full_like(base, 0.375), steps=6)

        np.testing.assert_array_equal(scalar.depth, mapped.depth)
        np.testing.assert_array_equal(scalar.spill, mapped.spill)
        self.assertEqual((scalar.steps, scalar.peak), (mapped.steps, mapped.peak))

    def test_rejects_empty_or_invalid_relief(self):
        for base in (1.0, [0.0, 1.0], [[[0.0]]], np.empty((0, 2)), np.empty((2, 0)), [[inf]], [[nan]]):
            with self.subTest(base=base), self.assertRaises(ValueError):
                settle(base, 1.0)

    def test_rejects_invalid_depths(self):
        base = [[0.0, -inf], [1.0, 0.0]]
        for field in ("snow", "cling"):
            for value in (-1.0, inf, nan, [[0.0, 0.0]], [[0.0, -inf], [0.0, 0.0]]):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    settle(base, **({"snow": 1.0} | {field: value}))

    def test_rejects_invalid_controls(self):
        for settings in (
            {"repose": -0.5},
            {"repose": inf},
            {"repose": nan},
            {"steps": -1},
            {"steps": 1.0},
            {"steps": True},
            {"drain": 1},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                settle([[0.0]], 1.0, **settings)

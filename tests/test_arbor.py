"""Check optimal junctions, certified costs and conserved flows."""

import sys
import unittest
from math import dist, inf, nan, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.arbor import sprout

try:
    import numpy as np
except ImportError:
    np = None


ORIGIN = (1, 2, 0)
BUDS = ((-7, 1, 1), (8, 2, -1), (-7, 1, 3), (8, 3, -2))
WEIGHTS = (4, 1, 9, 2)


@unittest.skipIf(np is None, "Optional arbor solver requires NumPy")
class ArborTests(unittest.TestCase):
    def test_equilateral_steiner_tree_has_its_junction_at_the_center(self):
        buds = ((2, 0), (1, sqrt(3)))
        crown = sprout((0, 0), buds, exponent=0, tolerance=1e-10)

        np.testing.assert_array_equal(crown.parent, (-1, 0, 1, 1))
        np.testing.assert_allclose(crown.points[1], (1, sqrt(3) / 3), rtol=0, atol=1e-5)
        self.assertAlmostEqual(crown.price, 2 * sqrt(3), delta=1e-9)
        self.assertAlmostEqual(crown.lower, 2 * sqrt(3), delta=1e-9)

    def test_weighted_y_brackets_the_known_optimum_at_the_iteration_limit(self):
        # At (3, 0), the outward unit directions scaled by 5, 3 and 4
        # sum to zero. Convexity makes that junction a global minimum.
        buds = ((6, 4), (11, -6))
        options = dict(weights=(9, 16), exponent=0.5, tolerance=1e-10)
        optimum = 5 * 3 + 3 * 5 + 4 * 10
        limited = sprout((0, 0), buds, limit=9, **options)
        converged = sprout((0, 0), buds, **options)

        self.assertEqual(limited.steps, 9)
        for result in (limited, converged):
            with self.subTest(steps=result.steps):
                self.assertGreater(result.lower, 0)
                self.assertLessEqual(result.lower, optimum + 1e-10)
                self.assertGreaterEqual(result.price, optimum - 1e-10)
        np.testing.assert_allclose(converged.points[1], (3, 0), rtol=0, atol=1e-5)
        self.assertLessEqual(converged.price - converged.lower, options["tolerance"] * converged.price)

    def test_linear_flow_cost_matches_the_sum_of_direct_delivery_costs(self):
        # The cost is a sum of weighted root-to-bud path lengths.
        # Each path is shortest when all free junctions are at the root.
        optimum = sum(w * dist(ORIGIN, bud) for w, bud in zip(WEIGHTS, BUDS, strict=True))
        tolerance = 1e-9
        crown = sprout(ORIGIN, BUDS, WEIGHTS, exponent=1, tolerance=tolerance)

        self.assertLessEqual(crown.lower, optimum + 1e-10)
        self.assertGreaterEqual(crown.price, optimum - 1e-10)
        self.assertLessEqual(crown.price - crown.lower, tolerance * crown.price)

    def test_collinear_weighted_fork_collapses_to_the_nearer_bud(self):
        # The optimum along the line is at the weighted median of 0, 1, 3.
        crown = sprout((0, 0), ((1, 0), (3, 0)), (1, 4), exponent=0.5, tolerance=1e-10)
        optimum = sqrt(5) + 2 * 2

        np.testing.assert_allclose(crown.points[1], (1, 0), rtol=0, atol=1e-8)
        self.assertAlmostEqual(crown.price, optimum, delta=1e-8)
        self.assertAlmostEqual(crown.lower, optimum, delta=1e-8)

    def test_coincident_origin_and_buds_have_zero_cost(self):
        origin = (2, -1)
        crown = sprout(origin, (origin, origin, origin), (1, 2, 3))

        np.testing.assert_array_equal(crown.points, (origin,) * 6)
        self.assertEqual((crown.price, crown.lower, crown.steps), (0, 0, 0))

    def test_single_tip_preserves_its_coordinates_and_has_exact_cost(self):
        origin = (1000, 7, -3)
        bud = (0.01, 7, 42)
        crown = sprout(origin, (bud,), (9,), exponent=0.5)

        np.testing.assert_array_equal(crown.points, (origin, bud))
        np.testing.assert_array_equal(crown.parent, (-1, 0))
        np.testing.assert_array_equal(crown.tips, (1,))
        np.testing.assert_array_equal(crown.flow, (9, 9))
        self.assertEqual(crown.steps, 0)
        self.assertEqual(crown.lower, crown.price)
        self.assertAlmostEqual(crown.price, 3 * dist(origin, bud), delta=1e-10)

    def test_branch_flow_is_conserved_and_tip_order_matches_input(self):
        origin, buds, weights = map(np.array, (ORIGIN, BUDS, WEIGHTS))
        exponent = 0.64
        crown = sprout(origin, buds, weights, exponent=exponent)

        self.assertEqual(crown.parent[0], -1)
        self.assertTrue(np.all(crown.parent[1:] >= 0))
        np.testing.assert_array_less(crown.parent[1:], np.arange(1, len(crown.parent)))
        np.testing.assert_array_equal(crown.points[0], ORIGIN)
        np.testing.assert_array_equal(crown.points[crown.tips], BUDS)
        np.testing.assert_array_equal(crown.flow[crown.tips], WEIGHTS)
        self.assertEqual(crown.flow[0], sum(WEIGHTS))
        incoming = np.bincount(crown.parent[1:], weights=crown.flow[1:], minlength=len(crown.points))
        forks = np.ones(len(crown.points), dtype=bool)
        forks[crown.tips] = False
        np.testing.assert_array_equal(incoming[forks], crown.flow[forks])
        np.testing.assert_array_equal(incoming[crown.tips], np.zeros(len(BUDS)))
        lengths = np.linalg.norm(crown.points[1:] - crown.points[crown.parent[1:]], axis=1)
        self.assertAlmostEqual(crown.price, sum(lengths * crown.flow[1:] ** exponent))
        np.testing.assert_array_equal(origin, ORIGIN)
        np.testing.assert_array_equal(buds, BUDS)
        np.testing.assert_array_equal(weights, WEIGHTS)

    def test_rotating_scaling_and_translating_the_input_transforms_the_crown(self):
        scale = 2.5
        offset = (2**20, -(2**20), 2**19)

        def transformed(points):
            return scale * np.asarray(points)[..., [1, 2, 0]] + offset

        baseline = sprout(ORIGIN, BUDS, WEIGHTS)
        moved = sprout(transformed(ORIGIN), transformed(BUDS), WEIGHTS)

        np.testing.assert_array_equal(moved.parent, baseline.parent)
        np.testing.assert_array_equal(moved.tips, baseline.tips)
        np.testing.assert_array_equal(moved.flow, baseline.flow)
        np.testing.assert_allclose(moved.points, transformed(baseline.points), rtol=0, atol=1e-8)
        self.assertAlmostEqual(moved.price, scale * baseline.price, delta=1e-8)
        self.assertAlmostEqual(moved.lower, scale * baseline.lower, delta=1e-8)

    def test_rejects_bad_positions_demands_and_solver_options(self):
        valid = dict(origin=(0, 0), buds=((1, 2), (3, 4)))
        invalid = (
            {"origin": (0,)},
            {"origin": (0, inf)},
            {"buds": ()},
            {"buds": (1, 2)},
            {"buds": ((1, 2, 3),)},
            {"buds": ((1, nan),)},
            {"weights": (1,)},
            {"weights": (0, 1)},
            {"weights": (1, -2)},
            {"weights": (inf, 1)},
            {"exponent": -0.5},
            {"exponent": 1.5},
            {"exponent": nan},
            {"tolerance": 0},
            {"tolerance": inf},
            {"limit": 0},
            {"limit": 2.5},
            {"limit": True},
        )
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                sprout(**(valid | options))

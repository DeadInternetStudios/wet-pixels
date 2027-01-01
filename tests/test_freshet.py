"""Check shallow-water flow and parcel impacts on synthetic pools."""

import sys
import unittest
from math import exp, inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.freshet import Pool

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional shallow-water simulation requires NumPy")
class FreshetTests(unittest.TestCase):
    def test_outside_parcel_cannot_contaminate_the_near_hit(self):
        pool = Pool(np.ones((2, 2)))
        with np.errstate(all="raise"):
            result = pool.pour([[0.0, 0.0], [3.25, 3.25]], [0.2, 0.2], spread=[0.0, 1.6e308])
        np.testing.assert_array_equal(result, [True, False])
        np.testing.assert_array_equal(pool.velocity, np.zeros((2, 2, 2)))
        self.assertAlmostEqual(pool.volume, 4.2)

    def test_still_water_is_preserved_over_an_uneven_bed(self):
        bed = np.array([[0.5, 3.0, 0.0, 8.0], [1.0, 0.25, 4.0, 0.1], [6.0, 0.0, 0.75, 2.0]])
        pool = Pool(bed, spacing=0.8, gravity=12.0, friction=0.3, exchange=[0.0, 0.2, 0.8, 0.1])

        self.assertEqual(pool.advance(1.7), 0.0)
        np.testing.assert_array_equal(pool.depth, bed)
        np.testing.assert_array_equal(pool.surface, np.zeros_like(bed))
        np.testing.assert_array_equal(pool.velocity, np.zeros((*bed.shape, 2)))
        self.assertAlmostEqual(pool.volume, bed.sum() * 0.8**2, delta=1e-12)

    def test_closed_perimeter_reflects_an_incident_wave(self):
        pool = Pool(np.ones((1, 21)), gravity=9.0)
        pool.pour([[17.0, 0.0]], 0.75, (2.0, 0.0), spread=1.0)
        volume = pool.volume

        self.assertEqual(pool.surface[0, -2], 0.0)
        self.assertEqual(pool.advance(0.6), 0.0)
        self.assertGreater(pool.surface[0, -2], 0.05)
        self.assertGreater(pool.velocity[0, -2, 0], 0.1)
        self.assertEqual(pool.advance(0.9), 0.0)
        self.assertLess(pool.velocity[0, -2, 0], -0.05)
        np.testing.assert_array_equal(pool.velocity[..., 1], np.zeros((1, 21)))
        self.assertAlmostEqual(pool.volume, volume, delta=1e-11)

    def test_an_interior_wall_isolates_the_adjacent_basin(self):
        bed = np.tile([0.25, 1.0, 3.0, 7.0, 8.0, 0.0, 1.0, 2.0, 5.0, 5.0, 6.0], (5, 1))
        spacing = 0.8
        pool = Pool(bed, spacing=spacing, gravity=12.0)
        pool.pour(np.array([[3.3, 1.3]]) * spacing, 1.4, (4.0, -0.8), spread=3.0)

        self.assertEqual(pool.advance(0.6), 0.0)
        self.assertGreater(np.max(np.abs(pool.surface[:, 4])), 0.01)
        np.testing.assert_array_equal(pool.depth[:, 5:], bed[:, 5:])
        np.testing.assert_array_equal(pool.velocity[:, 5:], np.zeros((5, 6, 2)))
        left_volume = pool.depth[:, :5].sum() * spacing**2
        self.assertAlmostEqual(left_volume, bed[:, :5].sum() * spacing**2 + 1.4, delta=1e-11)

    def test_spread_conserves_each_parcel_with_full_and_clipped_support(self):
        bed = np.ones((6, 7))
        bed[0, 1] = 0.0
        spacing = 1.5
        pool = Pool(bed, spacing=spacing)
        volumes = np.array([0.56, 1.12])
        velocities = np.array([[1.25, -2.5], [-0.4, 1.35]])
        speeds = [4.0, 7.0]
        hits = pool.pour(np.array([[0.0, 0.0], [4.0, 3.0]]) * spacing, volumes, velocities, spread=speeds)

        np.testing.assert_array_equal(hits, [True, True])
        self.assertEqual(hits.dtype, np.dtype(bool))
        corner_weights = np.array([[36, 0], [6, 1]]) / 43
        axis_weights = np.array([1, 6, 1]) / 8
        expected = np.zeros_like(bed)
        expected[:2, :2] = volumes[0] * corner_weights
        expected[2:5, 3:6] = volumes[1] * np.outer(axis_weights, axis_weights)
        added_volume = pool.surface * spacing**2
        np.testing.assert_allclose(added_volume, expected, rtol=0.0, atol=1e-14)
        self.assertAlmostEqual(pool.volume, bed.sum() * spacing**2 + volumes.sum(), delta=1e-12)

        momentum = pool.depth[..., None] * pool.velocity * spacing**2
        deposited = np.array([momentum[:2, :2].sum(axis=(0, 1)), momentum[2:5, 3:6].sum(axis=(0, 1))])
        np.testing.assert_allclose(deposited, volumes[:, None] * velocities, rtol=0.0, atol=1e-13)
        np.testing.assert_array_equal(momentum[0, 1], [0.0, 0.0])
        self.assertLess(momentum[3, 3, 0] / added_volume[3, 3], velocities[1, 0])
        self.assertGreater(momentum[3, 5, 0] / added_volume[3, 5], velocities[1, 0])
        self.assertLess(momentum[0, 0, 1] / added_volume[0, 0], velocities[0, 1])
        self.assertGreater(momentum[1, 0, 1] / added_volume[1, 0], velocities[0, 1])

    def test_missed_hits_leave_volume_and_momentum_with_the_caller(self):
        bed = np.zeros((5, 5))
        bed[:2, :2] = 1.0
        pool = Pool(bed)
        positions = [[-1.25, 0.0], [-1.5, 0.0], [4.0, 4.0], [1000.0, 1.0]]
        velocities = [[0.4, -0.8], [2.0, 1.0], [3.0, -1.0], [-2.0, 0.0]]
        hits = pool.pour(positions, [0.4, 10.0, 20.0, 30.0], velocities, spread=5.0)

        np.testing.assert_array_equal(hits, [True, False, False, False])
        self.assertAlmostEqual(pool.volume, 4.4, delta=1e-12)
        momentum = (pool.depth[..., None] * pool.velocity).sum(axis=(0, 1))
        np.testing.assert_allclose(momentum, [0.16, -0.32], rtol=0.0, atol=1e-13)
        np.testing.assert_array_equal(pool.surface[bed == 0.0], 0.0)
        empty = pool.pour(np.empty((0, 2)), 1.0)
        np.testing.assert_array_equal(empty, np.empty(0, dtype=bool))

    def test_transposing_bed_and_impacts_transposes_the_flow(self):
        bed = np.array([[1.5, 0.6, 0.0, 0.35, 1.1], [2.0, 1.4, 3.0, 1.25, 2.1], [0.2, 0.7, 1.0, 2.0, 0.0]])
        friction = np.arange(bed.size).reshape(bed.shape) / 17
        exchange = friction[::-1] / 2
        spacing = 0.75
        original = Pool(bed, spacing=spacing, gravity=9.0, friction=friction, exchange=exchange)
        transposed = Pool(bed.T, spacing=spacing, gravity=9.0, friction=friction.T, exchange=exchange.T)
        xy = np.array([[-0.17, 0.23], [3.25, 0.78], [2.25, 1.69], [5.8, 0.2]]) * spacing
        velocity = np.array([[0.4, 1.2], [-3.1, 0.6], [1.3, -1.9], [0.0, 0.0]])
        volume = [0.3, 0.8, 1.25, 5.0]
        spread = [0.1, 4.0, 2.0, 0.0]

        received = original.pour(xy, volume, velocity, spread=spread)
        changed = transposed.pour(xy[:, ::-1], volume, velocity[:, ::-1], spread=spread)
        np.testing.assert_array_equal(changed, received)
        self.assertAlmostEqual(transposed.advance(0.87), original.advance(0.87), delta=1e-12)
        np.testing.assert_allclose(transposed.depth, original.depth.T, rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(
            transposed.velocity, original.velocity.transpose(1, 0, 2)[..., ::-1], rtol=0.0, atol=1e-12
        )

    def test_incident_wave_stays_stable_across_a_steep_depth_change(self):
        row, column = np.indices((9, 25))
        bed = 0.002 + 0.03 * row + 0.04 * (column % 4) + 1.5 * (column < 12)
        spacing = 0.7
        pool = Pool(bed, spacing=spacing, gravity=20.0)
        pool.pour(np.array([[5.3, 4.2]]) * spacing, 5.2, (11.0, -1.3), spread=9.0)
        volume = pool.volume

        np.testing.assert_array_equal(pool.surface[:, 12:], 0.0)
        for seconds in (0.15, 0.3, 0.65, 0.7, 1.2):
            with self.subTest(seconds=seconds):
                self.assertEqual(pool.advance(seconds), 0.0)
                self.assertTrue(np.all(np.isfinite(pool.depth)))
                self.assertTrue(np.all(np.isfinite(pool.velocity)))
                self.assertGreaterEqual(pool.depth.min(), 0.0)
                self.assertAlmostEqual(pool.volume, volume, delta=1e-10)
        self.assertGreater(pool.surface[:, 12:].max(), 0.01)

    def test_exchange_relaxes_an_isolated_cell_and_accounts_for_the_loss(self):
        spacing = 1.5
        exchange = 0.8
        seconds = 0.65
        pool = Pool([[2.0]], spacing=spacing, gravity=9.0, exchange=exchange)
        deposited = 1.125
        pool.pour([[0.0, 0.0]], deposited)
        starting_volume = pool.volume
        starting_depth = pool.depth

        self.assertEqual(pool.advance(0.0), 0.0)
        np.testing.assert_array_equal(pool.depth, starting_depth)
        lost = pool.advance(seconds)
        excess = deposited * exp(-exchange * seconds)
        self.assertAlmostEqual(pool.volume, 2.0 * spacing**2 + excess, delta=1e-12)
        self.assertAlmostEqual(lost, deposited - excess, delta=1e-12)
        self.assertAlmostEqual(pool.volume + lost, starting_volume, delta=1e-12)

    def test_exchange_supplies_water_to_a_local_drawdown(self):
        rates = np.zeros(11)
        rates[4] = 2.0
        pool = Pool(np.ones((1, 11)), gravity=9.0, exchange=rates)
        pool.pour([[5.0, 0.0]], 0.15, (10.0, 0.0))
        starting_volume = pool.volume

        lost = pool.advance(0.3)
        self.assertLess(pool.surface[0, 4], 0.0)
        self.assertLess(lost, 0.0)
        self.assertGreater(pool.volume, starting_volume)
        self.assertAlmostEqual(pool.volume + lost, starting_volume, delta=1e-12)

    def test_rejects_invalid_depth_guides_and_controls(self):
        for bed in ([], [1.0], [[]], [[0.0]], [[1.0, -0.1]], [[1.0, inf]], [[1.0, nan]]):
            with self.subTest(bed=bed), self.assertRaises(ValueError):
                Pool(bed)
        for field in ("spacing", "gravity", "friction", "exchange"):
            for value in (-1.0, inf, nan):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    Pool([[1.0]], **{field: value})
        for settings in (
            {"spacing": 0.0},
            {"gravity": 0.0},
            {"friction": [0.0, 0.1]},
            {"exchange": [0.0, 0.1]},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                Pool([[1.0]], **settings)

    def test_invalid_deposits_and_durations_leave_the_pool_unchanged(self):
        pool = Pool([[1.0, 1.0], [1.0, 0.0]])
        pool.pour([[0.0, 0.0]], 0.6, (1.0, 2.0))
        depth, velocity = pool.depth, pool.velocity
        valid = dict(xy=[[0.0, 0.0], [1.0, 0.0]], volume=0.2, velocity=(1.0, -1.0), spread=1.0)
        for settings in (
            {"xy": [0.0, 0.0]},
            {"xy": [[0.0, 0.0], [nan, 1.0]]},
            {"volume": [0.2, -0.1]},
            {"volume": inf},
            {"volume": [0.1, 0.2, 0.3]},
            {"velocity": (1.0, inf)},
            {"velocity": (0.1, 0.2, 0.3)},
            {"spread": [0.0, -1.0]},
            {"spread": nan},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                pool.pour(**(valid | settings))
        for seconds in (-0.1, inf, nan):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                pool.advance(seconds)
        np.testing.assert_array_equal(pool.depth, depth)
        np.testing.assert_array_equal(pool.velocity, velocity)

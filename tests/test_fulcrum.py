"""Check rigid reaches and periodic joint fitting on synthetic poses."""

import sys
import unittest
from itertools import product
from math import dist, sqrt, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.fulcrum import _seed, guard, reach

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional fulcrum calculations require NumPy")
class FulcrumTests(unittest.TestCase):
    def assert_link_lengths(self, joint, root, tip, upper, lower):
        np.testing.assert_allclose(np.linalg.norm(joint - root, axis=1), upper, rtol=0, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(joint - tip, axis=1), lower, rtol=0, atol=1e-12)

    def test_independent_exposures_project_onto_the_joint_circles(self):
        count = 8
        phase = tau * np.arange(count) / count
        axis = np.column_stack((np.ones(count), np.cos(phase), np.sin(phase))) / sqrt(2)
        normal = np.column_stack((np.zeros(count), -np.sin(phase), np.cos(phase)))
        root = np.array((1, -2, 4))
        tip = root + 3 * axis
        guide = root + 8 * axis + 9 * normal

        path = reach(root, tip, 5, 4, guide, rate=8, speed=0, acceleration=0, divisions=5)

        np.testing.assert_allclose(path.joint, root + 3 * axis + 4 * normal, rtol=0, atol=1e-12)
        self.assert_link_lengths(path.joint, root, tip, 5, 4)
        self.assertEqual(path.clearance.shape, (count, 0))
        self.assertAlmostEqual(path.energy, 50 * count)
        self.assertEqual(path.iterations, 0)

    def test_fully_extended_and_folded_exposures_lock_the_joint(self):
        root = (0, 0, 0)
        tip = np.array(((9, 0, 0), (3, 0, 0), (0, 1, 0), (0, 0, 3), (0, 0, -9)))

        path = reach(root, tip, 5, 4, (1, 2, 3), rate=16)

        np.testing.assert_allclose(path.joint[[0, 2, 4]], ((5, 0, 0), (0, 5, 0), (0, 0, -5)), atol=1e-12)
        self.assert_link_lengths(path.joint, root, tip, 5, 4)

    def test_signed_sphere_clearances_and_soft_avoidance(self):
        tip = np.tile((6, 0, 0), (5, 1))
        guide = (3, 4, 0)
        fixed = np.array(((3, 4, 0, 4), (3, -12, 0, 1.5)))
        moving = np.broadcast_to(fixed, (len(tip), 2, 4)).copy()
        moving[:, 0, 3] = (1, 2, 3, 4, 5)
        moving[:, 1, 0] += np.arange(len(tip))
        avoidance = 3

        for spheres in (fixed, moving):
            with self.subTest(sphere_dimensions=spheres.ndim):
                path = reach(
                    (0, 0, 0),
                    tip,
                    5,
                    5,
                    guide,
                    rate=8,
                    speed=0,
                    acceleration=0,
                    obstacles=spheres,
                    avoidance=avoidance,
                )
                centres = np.broadcast_to(spheres, moving.shape)
                radii = centres[:, :, 3]
                measured = np.linalg.norm(path.joint[:, None, :] - centres[:, :, :3], axis=2) - radii

                self.assert_link_lengths(path.joint, (0, 0, 0), tip, 5, 5)
                np.testing.assert_allclose(path.clearance, measured, rtol=0, atol=1e-12)
                # The guide is the first sphere's centre, so each exposure
                # minimizes d² + avoidance * (d - radius)² inside the sphere.
                np.testing.assert_allclose(
                    path.clearance[:, 0], -radii[:, 0] / (1 + avoidance), rtol=0, atol=1e-7
                )
                self.assertTrue(np.all(path.clearance[:, 1] > 0))
                self.assertAlmostEqual(path.energy, avoidance / (1 + avoidance) * np.sum(radii[:, 0] ** 2))

    def test_signed_bar_clearances_follow_spheres_in_input_order(self):
        tip = ((6, 0, 0),) * 5
        spheres = ((3, 4, 4, 2), (3, 4, 0, 2))
        bars = (
            (3, 1, -7, 3, 1, -4, 2),  # Closest to the end.
            (3, 7, 4, 3, 7, 8, 6),  # Closest to the start.
            (1, 1, 4, 7, 1, 4, 5),  # Closest to the interior.
        )

        path = reach((0, 0, 0), tip, 5, 5, (3, 4, 0), rate=8, obstacles=spheres, bars=bars, avoidance=0)

        np.testing.assert_allclose(path.clearance, [(2, -2, 3, -1, 0)] * len(tip), rtol=0, atol=1e-12)

    def test_bar_avoidance_guides_the_seed_and_refinement(self):
        root = (0, 0, 0)
        tip = ((6, 0, 0),) * 5
        guide = (3, 4, 0)
        radii = np.linspace(3, 5, len(tip))
        bars = np.array([[(2, 4, 0, 5, 4, 0, radius)] for radius in radii])
        avoidance = 3
        controls = dict(rate=8, speed=0, acceleration=0, divisions=12, bars=bars)

        baseline = reach(root, tip, 5, 5, guide, passes=0, avoidance=0, **controls)
        seed = reach(root, tip, 5, 5, guide, passes=0, avoidance=avoidance, **controls)
        path = reach(root, tip, 5, 5, guide, avoidance=avoidance, **controls)

        # The guide is the closest point of the segment from every possible joint position.
        # Each exposure minimizes d² + avoidance * (d - radius)² inside the capsule.
        np.testing.assert_allclose(baseline.clearance[:, 0], -radii, rtol=0, atol=1e-12)
        self.assertTrue(np.all(seed.clearance > baseline.clearance))
        self.assertLess(path.energy, seed.energy)
        np.testing.assert_allclose(path.clearance[:, 0], -radii / (1 + avoidance), rtol=0, atol=1e-7)
        self.assertAlmostEqual(path.energy, avoidance / (1 + avoidance) * np.sum(radii**2))
        self.assert_link_lengths(path.joint, root, tip, 5, 5)

    def test_moving_zero_length_bars_match_moving_spheres(self):
        root, tip, guide, spheres, controls = self.smooth_fixture()
        moving = np.tile(spheres, (len(tip), 1, 1))
        moving[:, 0, :3] += root
        bars = np.concatenate((moving[..., :3], moving), axis=-1)

        sphere_path = reach(root, tip, 5, 4, guide, obstacles=moving, **controls)
        bar_path = reach(root, tip, 5, 4, guide, bars=bars, **controls)

        np.testing.assert_allclose(bar_path.joint, sphere_path.joint, rtol=0, atol=1e-7)
        np.testing.assert_allclose(bar_path.clearance, sphere_path.clearance, rtol=0, atol=1e-7)
        self.assertAlmostEqual(bar_path.energy, sphere_path.energy)

    def test_per_exposure_translations_preserve_bar_clearance_and_avoidance(self):
        root = (0, 0, 0)
        tip = np.tile((6, 0, 0), (5, 1))
        guide = (3, 4, 0)
        bars = np.array(((2, 4, 1, 5, 4, 1, 3),))
        offset = np.array(((0, 0, 0), (2, -3, 1), (-1, 5, 0), (1, 3, 2), (4, 1, -5)))
        moving = np.tile(bars, (len(tip), 1, 1))
        moving[:, :, :3] += offset[:, None, :]
        moving[:, :, 3:6] += offset[:, None, :]
        controls = dict(rate=8, speed=0, acceleration=0, avoidance=3, divisions=12)

        path = reach(root, tip, 5, 5, guide, bars=bars, **controls)
        moved = reach(root + offset, tip + offset, 5, 5, guide + offset, bars=moving, **controls)

        np.testing.assert_allclose(moved.joint, path.joint + offset, rtol=0, atol=1e-7)
        np.testing.assert_allclose(moved.clearance, path.clearance, rtol=0, atol=1e-7)
        self.assertAlmostEqual(moved.energy, path.energy)

    def test_guard_dilates_bars_for_fixed_and_moving_anchors(self):
        bars = np.array(((2, 4, 0, 5, 4, 0, 1), (0, 3, 5, 0, 3, 5, 0)))
        anchors = ((6, 0, 0), (0, 6, 0))
        first = np.array(((-2, 8, 0, 4, 8, 0, 3), (-6, 6, 10, -6, 6, 10, 1)))
        second = np.array(((4, 2, 0, 10, 2, 0, 3), (0, 0, 10, 0, 0, 10, 1)))
        offset = np.array((1, -2, 3, 1, -2, 3, 0))
        moving = np.stack((bars, bars + offset))

        np.testing.assert_array_equal(guard(bars, anchors[0], 0), bars)
        np.testing.assert_array_equal(guard(bars, anchors[0], 0.5, margin=0.5), first)
        np.testing.assert_array_equal(guard(bars, anchors, 0.5, margin=0.5), (first, second))
        np.testing.assert_array_equal(
            guard(moving, anchors[0], 0.5, margin=0.5), (first, first + 2 * offset)
        )
        np.testing.assert_array_equal(guard(moving, anchors, 0.5, margin=0.5), (first, second + 2 * offset))

    def test_guard_preserves_signed_clearance_at_the_link_fraction(self):
        hand = (6, 0, 0)
        tip = (hand,) * 5
        fraction = 0.5
        margin = 0.25
        # Halfway from the guided joint to the hand, (4.5, 2, 0) is on the
        # interior of the first bar's axis and three units from the second's cap centre.
        bars = ((2, 2, 0, 7, 2, 0, 1), (4.5, 2, 3, 4.5, 2, 7, 2))
        guarded = guard(bars, hand, fraction, margin=margin)

        path = reach((0, 0, 0), tip, 5, 5, (3, 4, 0), rate=8, bars=guarded, avoidance=0)

        expected = [(-1 - margin, 1 - margin)] * len(tip)
        np.testing.assert_allclose((1 - fraction) * path.clearance, expected, rtol=0, atol=1e-12)

    def test_guard_rejects_malformed_inputs(self):
        bar = (1, 2, 3, 4, 5, 6, 1)
        options = dict(bars=(bar,), anchor=(0, 0, 0), fraction=0.5)
        invalid = (
            {"bars": bar},
            {"bars": (bar[:-1],)},
            {"bars": ((1, 2, 3, 4, np.nan, 6, 1),)},
            {"bars": ((1, 2, 3, 4, 5, 6, -1),)},
            {"bars": ((1, 2, 3, 4, 5, 6, np.inf),)},
            {"bars": ((bar,),) * 2, "anchor": ((0, 0, 0),) * 3},
            {"anchor": (0, 0)},
            {"anchor": (0, 0, np.inf)},
            {"fraction": -0.1},
            {"fraction": 1},
            {"fraction": np.nan},
            {"margin": -0.1},
            {"margin": np.inf},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                guard(**(options | overrides))

    def test_lattice_seed_matches_exhaustive_search_with_the_loop_edge(self):
        samples = np.zeros((5, 3, 3))
        samples[:, :, 0] = ((-1, 1, 3), (1, 3, -1), (3, -1, 1), (1, -1, 3), (-1, 3, 1))
        cost = np.array(((0, 5, 12), (2, 10, 0), (8, 0, 2), (2, 0, 6), (6, 5, 0)))
        paths = list(product(range(samples.shape[1]), repeat=len(samples)))

        def score(indices, weight, *, closed=True):
            points = samples[np.arange(len(samples)), indices]
            travel = sum(dist(a, b) ** 2 for a, b in zip(points, points[1:]))
            if closed:
                travel += dist(points[-1], points[0]) ** 2
            return sum(cost[np.arange(len(samples)), indices]) + weight * travel

        closed = min(paths, key=lambda indices: score(indices, 1))
        open_ended = min(paths, key=lambda indices: score(indices, 1, closed=False))
        self.assertNotEqual(closed, open_ended)
        for weight in (0, 0.5, 1):
            with self.subTest(weight=weight):
                expected = min(paths, key=lambda indices: score(indices, weight))
                np.testing.assert_array_equal(_seed(samples, cost, weight), expected)

    def smooth_fixture(self):
        phase = tau * np.arange(9) / 9
        root = np.column_stack((0.3 * np.sin(phase), 0.2 * np.cos(phase), 0.15 * np.sin(2 * phase)))
        tip = root + np.column_stack(
            (6 + 0.8 * np.cos(phase), 0.4 * np.sin(phase), 0.7 * np.cos(2 * phase))
        )
        guide = root + np.column_stack(
            (
                3 + 0.2 * np.sin(phase),
                4 * np.cos(phase) + 0.4 * np.sin(3 * phase),
                4 * np.sin(phase) + 0.5 * np.cos(2 * phase),
            )
        )
        spheres = np.array(((3, 2.4, 1, 1.8),))
        controls = dict(rate=8, speed=0.12, acceleration=0.1, avoidance=5, divisions=12)
        return root, tip, guide, spheres, controls

    def test_refinement_lowers_the_full_periodic_objective(self):
        root, tip, guide, spheres, controls = self.smooth_fixture()
        seed, first, final = (
            reach(root, tip, 5, 4, guide, obstacles=spheres, passes=passes, **controls)
            for passes in (0, 1, 30)
        )

        def objective(joint):
            loop = np.vstack((joint[-1:], joint, joint[:1]))
            change = np.diff(loop[:-1], axis=0)
            bend = np.diff(loop, n=2, axis=0)
            gap = np.linalg.norm(joint[:, None, :] - spheres[:, :3], axis=2) - spheres[:, 3]
            return (
                np.sum((joint - guide) ** 2)
                + (controls["rate"] * controls["speed"]) ** 2 * np.sum(change**2)
                + (controls["rate"] * controls["acceleration"]) ** 4 * np.sum(bend**2)
                + controls["avoidance"] * np.sum(np.minimum(gap, 0) ** 2)
            )

        self.assertEqual(seed.iterations, 0)
        self.assertEqual(first.iterations, 1)
        self.assertLess(final.energy, first.energy)
        self.assertLess(first.energy, seed.energy)
        self.assertGreater(final.iterations, first.iterations)
        self.assertLessEqual(final.iterations, 30)
        for path in (seed, first, final):
            self.assertAlmostEqual(path.energy, objective(path.joint), places=11)
            self.assert_link_lengths(path.joint, root, tip, 5, 4)

    def test_common_rotation_and_translation_preserve_a_refined_solution(self):
        root, tip, guide, spheres, controls = self.smooth_fixture()
        rotation = np.array(((1, 2, 2), (2, 1, -2), (-2, 2, -1))) / 3
        offset = (3.25, -2, 7.5)

        def move(points):
            return points @ rotation.T + offset

        moved_spheres = spheres.copy()
        moved_spheres[:, :3] = move(spheres[:, :3])
        path = reach(root, tip, 5, 4, guide, obstacles=spheres, **controls)
        moved = reach(move(root), move(tip), 5, 4, move(guide), obstacles=moved_spheres, **controls)

        np.testing.assert_allclose(moved.joint, move(path.joint), rtol=0, atol=1e-7)
        np.testing.assert_allclose(moved.clearance, path.clearance, rtol=0, atol=1e-7)
        self.assertAlmostEqual(moved.energy, path.energy)

    def test_rejects_unreachable_or_coincident_grips_at_their_exposure(self):
        for grip in ((9.5, 0, 0), (0.5, 0, 0), (0, 0, 0)):
            tip = ((3, 0, 0),) * 2 + (grip,) + ((3, 0, 0),) * 2
            with self.subTest(grip=grip), self.assertRaisesRegex(ValueError, "exposure 2"):
                reach((0, 0, 0), tip, 5, 4, (3, 4, 0), rate=8)

    def test_rejects_malformed_inputs(self):
        options = dict(root=(0, 0, 0), tip=((3, 0, 0),) * 5, upper=5, lower=4, pole=(3, 4, 0), rate=8)
        bar = (1, 2, 3, 4, 5, 6, 1)
        invalid = (
            {"root": (0, 0)},
            {"tip": ((3, 0, 0),) * 4},
            {"pole": (3, np.nan, 0)},
            {"pole": ((3, 4, 0),) * 6},
            {"upper": 0},
            {"lower": -1},
            {"rate": np.inf},
            {"speed": -0.01},
            {"acceleration": np.nan},
            {"avoidance": -1},
            {"divisions": 3},
            {"passes": -1},
            {"obstacles": (3, 4, 0, 1)},
            {"obstacles": ((3, 4, 0, -1),)},
            {"obstacles": ((3, 4, 0, np.inf),)},
            {"bars": bar},
            {"bars": (bar[:-1],)},
            {"bars": ((bar,),) * 6},
            {"bars": ((1, 2, 3, 4, np.nan, 6, 1),)},
            {"bars": ((1, 2, 3, 4, 5, 6, -1),)},
            {"bars": ((1, 2, 3, 4, 5, 6, np.inf),)},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                reach(**(options | overrides))

from math import inf, nan, sqrt
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ImportError:
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.tresses import _slide, settle


@unittest.skipIf(np is None, "Optional tress calculations require NumPy")
class TressesGroundTests(unittest.TestCase):
    def test_distant_ground_preserves_the_unconstrained_solution(self):
        origins = np.array((((0.0, 0.0),), ((0.2, 0.1),), ((-0.1, 0.2),), ((0.0, -0.1),)))
        options = dict(
            origins=origins,
            angles=((0.2, -0.4),),
            lengths=(1.25, 2.0),
            period=2.0,
            stiffness=(60.0, 45.0),
            drive=((0.1,), (-0.15,), (-0.1,), (0.15,)),
            acceleration=(1.0, 3.0),
            friction=8.0,
        )
        free = settle(**options)
        for ground in (10.0, ((10.0,), (11.0,), (12.0,), (9.0,))):
            with self.subTest(ground=ground):
                bounded = settle(**options, ground=ground)
                self.assertEqual((bounded.cycles, bounded.closure), (free.cycles, free.closure))
                np.testing.assert_array_equal(bounded.angles, free.angles)
                for time in (0.0, 0.19, 0.5, 1.09, 1.95):
                    np.testing.assert_array_equal(bounded.at(time), free.at(time))

    def test_scalar_ground_holds_links_on_their_approach_sides(self):
        roots = ((2.0, -1.0), (-3.0, -0.5))
        lengths = ((2.5,), (1.75,))
        bundle = settle(
            np.broadcast_to(roots, (4, 2, 2)),
            ((0.3,), (-0.35,)),
            lengths,
            period=2.0,
            stiffness=20.0,
            acceleration=(0.0, 4.0),
            ground=0.5,
        )

        # With one link, the floor and the circle around the root intersect at the contact point.
        for time, override in (
            (0.0, None),
            (0.22, None),
            (1.96, None),
            (0.22, ((3.0, 0.25), (-5.0, -0.25))),
        ):
            with self.subTest(time=time, override=override):
                current_roots = roots if override is None else override
                points = bundle.at(time, roots=override)
                np.testing.assert_array_equal(points[:, 0], current_roots)
                for lock, ((x, y), (length,), side) in enumerate(zip(current_roots, lengths, (1, -1))):
                    expected = (x + side * sqrt(length**2 - (0.5 - y) ** 2), 0.5)
                    np.testing.assert_allclose(points[lock, 1], expected, rtol=0, atol=1e-10)

    def test_ground_can_support_an_interior_point_with_a_free_tip(self):
        options = dict(
            origins=np.zeros((4, 1, 2)),
            angles=((0.3, 2.8),),
            lengths=(2.0, 2.0),
            period=2.0,
            stiffness=20.0,
            acceleration=(0.0, 0.0),
            friction=8.0,
        )
        free_y = settle(**options).at(0.125)[0, :, 1]
        self.assertGreater(free_y[1], 1.0)
        self.assertLess(free_y[2], 1.0)

        points = settle(**options, ground=1.0).at(0.125)[0]
        self.assertAlmostEqual(points[1, 1], 1.0, places=9)
        self.assertLess(points[2, 1], 0.5)
        lengths = np.linalg.norm(np.diff(points, axis=0), axis=1)
        np.testing.assert_allclose(lengths, (2.0, 2.0), rtol=0, atol=1e-12)

    def test_moving_ground_constrains_each_lock_through_the_loop(self):
        origins = np.array(
            (
                ((0.0, 0.0), (4.0, -0.25)),
                ((0.05, 0.05), (4.1, -0.23)),
                ((-0.1, -0.05), (4.2, -0.25)),
                ((0.0, 0.0), (4.0, -0.27)),
            )
        )
        lengths = np.array(((1.5, 1.4), (1.2, 1.4)))
        ground = np.array(((1.8, 2.25), (2.6, 1.65), (1.8, 2.25), (2.6, 1.65)))
        bundle = settle(
            origins,
            ((0.45, -0.08), (-0.50, 0.12)),
            lengths,
            period=2.0,
            stiffness=(50.0, 35.0),
            acceleration=(0.0, 4.0),
            friction=8.0,
            tolerance=1e-9,
            ground=ground,
        )

        self.assertLessEqual(bundle.closure, 1e-9)
        solved_y = origins[..., 1, None] + np.cumsum(lengths * np.cos(bundle.angles), axis=2)
        self.assertLessEqual(np.max(solved_y - ground[..., None]), 1e-10)
        self.assertLess(ground[0, 0] - solved_y[0, 0, -1], 1e-5)
        self.assertGreater(ground[0, 1] - solved_y[0, 1, -1], 0.05)

        # Alternating extrema give each lock the same midpoint bound in either direction.
        mid_ground = (2.2, 1.95)
        for index, key_ground in enumerate(ground):
            key = index * 0.5
            np.testing.assert_array_equal(bundle.at(key)[:, 0], origins[index])
            for time, bound in ((key, key_ground), (key + 0.25, mid_ground)):
                with self.subTest(time=time):
                    points = bundle.at(time)
                    self.assertLessEqual(np.max(points[..., 1] - np.asarray(bound)[:, None]), 1e-10)
                    measured = np.linalg.norm(np.diff(points, axis=1), axis=2)
                    np.testing.assert_allclose(measured, lengths, rtol=0, atol=1e-12)
                    np.testing.assert_allclose(bundle.at(time + 2.0), points, rtol=0, atol=1e-12)
            np.testing.assert_allclose(bundle.at(key + 0.25)[:, -1, 1], mid_ground, rtol=0, atol=1e-10)
            np.testing.assert_allclose(bundle.at(key - 1e-8), bundle.at(key + 1e-8), rtol=0, atol=1e-6)

    def test_interpolation_preserves_ground_bounds_and_root_feasibility(self):
        origins = np.zeros((4, 2, 2))
        origins[2:, 1, 1] = -1.0
        ground = ((0.0, 0.0), (0.0, 0.0), (1.0, 0.0), (1.0, 0.0))
        bundle = settle(
            origins,
            ((0.4,), (-0.4,)),
            1.0,
            period=1.0,
            stiffness=10.0,
            acceleration=(0.0, 0.0),
            friction=8.0,
            ground=ground,
        )

        # At this midpoint, the unconstrained cubic puts the first lock's ground at
        # y = -1/8 and the second lock's implicit root at y = +1/8.
        points = bundle.at(0.125)
        np.testing.assert_array_equal(points[:, 0], np.zeros((2, 2)))
        self.assertLessEqual(np.max(points[..., 1]), 1e-10)
        lengths = np.linalg.norm(points[:, 1] - points[:, 0], axis=1)
        np.testing.assert_allclose(lengths, (1.0, 1.0), rtol=0, atol=1e-12)

        roots = ((2.0, 0.0), (-2.0, -0.25))
        np.testing.assert_array_equal(bundle.at(0.125, roots=roots)[:, 0], roots)
        for override in (((2.0, 0.01), roots[1]), (roots[0], (-2.0, 0.01))):
            with self.subTest(roots=override), self.assertRaises(ValueError):
                bundle.at(0.125, roots=override)

    def test_rejects_invalid_ground_shapes_heights_and_sample_roots(self):
        options = dict(
            origins=np.zeros((4, 2, 2)),
            angles=((0.4,), (-0.4,)),
            lengths=1.0,
            period=1.0,
            stiffness=10.0,
            acceleration=(0.0, 0.0),
        )
        invalid = (nan, inf, -inf, (1.0, nan), np.zeros((3, 2)), np.zeros((4, 2, 1)))
        for ground in invalid:
            with self.subTest(ground=ground), self.assertRaises(ValueError):
                settle(**options, ground=ground)

        ground = np.ones((4, 2))
        ground[-1, 1] = -0.25
        with self.assertRaises(ValueError):
            settle(**options, ground=ground)


@unittest.skipIf(np is None, "Optional tress calculations require NumPy")
class TressesProjectionTests(unittest.TestCase):
    def assert_projection(self, matrix, jacobian, clearance, direction, expected, active):
        point = _slide(matrix, direction, np.diag(jacobian), clearance)
        np.testing.assert_allclose(point, expected, rtol=0, atol=1e-12)

        # Recover reactions from the returned point to check the optimality conditions.
        reaction = np.zeros(len(clearance))
        gradient = matrix @ (point - direction)
        if active:
            reaction[active] = np.linalg.lstsq(jacobian[active].T, -gradient, rcond=None)[0]
        gap = clearance - jacobian @ point
        self.assertGreaterEqual(gap.min(), -1e-12)
        self.assertGreaterEqual(reaction.min(), -1e-12)
        np.testing.assert_allclose(gradient + jacobian.T @ reaction, 0.0, rtol=0, atol=1e-12)
        np.testing.assert_allclose(gap * reaction, 0.0, rtol=0, atol=1e-12)

    def test_projection_preserves_a_feasible_direction(self):
        matrix = np.array(((2.0, 1.0), (1.0, 2.0)))
        jacobian = np.array(((1.0, 0.0), (1.0, 1.0)))
        clearance = np.array((0.3, 0.25))
        direction = np.array((0.2, -0.5))
        self.assert_projection(matrix, jacobian, clearance, direction, direction, [])

    def test_projection_releases_a_contact_with_a_tensile_reaction(self):
        matrix = np.array(((2.0, 1.0), (1.0, 2.0)))
        jacobian = np.array(((1.0, 0.0), (1.0, 1.0)))
        direction = np.array((2.0, 4.0))
        clearance = np.array((1.0, 3.5))
        # The ray hits the first row at 1/2. The optimum binds only the second row.
        self.assert_projection(matrix, jacobian, clearance, direction, (0.75, 2.75), [1])

    def test_projection_handles_two_contacts_with_mixed_tangent_signs(self):
        matrix = np.array(((4.0, 1.0, 1.0), (1.0, 3.0, 0.0), (1.0, 0.0, 2.0)))
        jacobian = np.array(((2.0, 0.0, 0.0), (2.0, -1.0, 0.0), (2.0, -1.0, 0.5)))
        clearance = np.array((0.5, 1.3, 1.5))
        direction = np.array((1.25, -1.0, 0.625))
        self.assert_projection(matrix, jacobian, clearance, direction, (0.25, -0.5, 1.0), [0, 2])

    def test_release_waits_for_a_clear_path_through_vertical(self):
        motion = settle(
            np.zeros((4, 1, 2)),
            ((0.0,),),
            1.0,
            period=1.0,
            stiffness=400.0,
            acceleration=(0.0, 0.0),
            friction=10.0,
            tolerance=1.0e-10,
            max_cycles=50,
            ground=((0.25,), (1.25,), (0.25,), (1.25,)),
            drive=((1.2,), (-1.2,), (-1.2,), (1.2,)),
        )
        # A nearest-angle clamp used to switch branches before the root
        # had room to swing, a jump of almost a whole link in a tenth of a ms.
        pts = np.array([motion.at(t)[0, 1] for t in np.arange(0.0, 1.0, 0.0005)])
        self.assertGreater(motion.at(0.1465)[0, 1, 0], 0.46)
        self.assertLess(motion.at(0.204)[0, 1, 0], -0.15)
        self.assertLess(np.linalg.norm(pts - np.roll(pts, 1, axis=0), axis=-1).max(), 0.085)
        np.testing.assert_allclose(np.linalg.norm(pts, axis=-1), 1.0, atol=1.0e-12)

"""Verify motion along a sampled seam and the flight after release."""

import unittest
from math import inf, nan, sqrt

from wet_pixels.runnel import Runnel

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional runnel calculations require NumPy")
class RunnelTests(unittest.TestCase):
    def test_constant_speed_release_and_out_of_order_seeking(self):
        seconds = (4, 4.25, 4.5, 5, 5.5)
        seam = ((0, 0), (2, 0), (6, 0))
        runnel = Runnel(seconds, (seam,) * len(seconds), gravity=(0, 0), start=0.5, speed=4, drag=0)

        self.assertAlmostEqual(runnel.release, 5.25)
        np.testing.assert_allclose(runnel.velocity, (4, 0), rtol=0, atol=1e-12)
        for time, attached, address, x in (
            (6, False, 2, 9),
            (4.125, True, 0.75, 1.5),
            (5.25, False, 2, 6),
            (5.125, True, 1.875, 5.5),
            (4, True, 0.5, 1),
            (4.125, True, 0.75, 1.5),
        ):
            with self.subTest(time=time):
                bead = runnel.at(time)
                self.assertEqual(bead.attached, attached)
                self.assertAlmostEqual(bead.address, address)
                np.testing.assert_allclose(bead.point, (x, 0), rtol=0, atol=1e-12)

    def test_seeking_preserves_speed_through_unequal_edges_at_a_corner(self):
        seam = ((0, 0), (2, 0), (2, 6))
        runnel = Runnel((0, 1, 3), (seam,) * 3, gravity=(0, 0), speed=4, drag=0)

        for time, address, point in (
            (0.25, 0.5, (1, 0)),
            (0.5, 1, (2, 0)),
            (0.75, 1 + 1 / 6, (2, 1)),
        ):
            with self.subTest(time=time):
                bead = runnel.at(time)
                self.assertTrue(bead.attached)
                self.assertAlmostEqual(bead.address, address)
                np.testing.assert_allclose(bead.point, point, rtol=0, atol=1e-12)
        self.assertAlmostEqual(runnel.release, 2)
        np.testing.assert_allclose(runnel.velocity, (0, 4), rtol=0, atol=1e-12)

    def test_gravity_accelerates_along_the_seam(self):
        seam = ((0, 0), (6, 8))
        runnel = Runnel((0, 0.5, 1, 2), (seam,) * 4, gravity=(0, 10), start=0.1, drag=0)

        # Gravity projects to 8 px/s² along the edge, with 9 px left to travel.
        bead = runnel.at(0.5)
        self.assertTrue(bead.attached)
        self.assertAlmostEqual(bead.address, 0.2)
        np.testing.assert_allclose(bead.point, (1.2, 1.6), rtol=0, atol=1e-12)
        self.assertAlmostEqual(runnel.release, 1.5)
        np.testing.assert_allclose(runnel.velocity, (7.2, 9.6), rtol=0, atol=1e-12)

    def test_support_acceleration_acts_opposite_gravity_in_the_seam_frame(self):
        seconds = (0, 0.25, 0.5, 0.75, 1)
        for gravity, acceleration, address, y in ((8, 8, 0.5, 9), (0, 8, 0.4375, 8), (0, -8, 0.5625, 8)):
            with self.subTest(gravity=gravity, acceleration=acceleration):
                offsets = [0.5 * acceleration * time**2 for time in seconds]
                seams = [((0, offset), (0, offset + 16)) for offset in offsets]
                runnel = Runnel(seconds, seams, gravity=(0, gravity), start=0.5, drag=0)

                bead = runnel.at(0.5)
                self.assertTrue(bead.attached)
                self.assertAlmostEqual(bead.address, address)
                np.testing.assert_allclose(bead.point, (0, y), rtol=0, atol=1e-12)
                self.assertIsNone(runnel.landing(y))

    def test_material_address_maps_onto_held_integer_knots(self):
        seconds = (0, 0.25, 0.5)
        seams = [((0, 0), (3 + t, 0), (11 + t, 0)) for t in seconds]
        runnel = Runnel(seconds, seams, gravity=(0, 0), start=1.25, drag=0)

        bead = runnel.at(0.5)
        self.assertAlmostEqual(bead.address, 1.25)
        np.testing.assert_allclose(bead.point, (5.5, 0), rtol=0, atol=1e-12)
        np.testing.assert_allclose(bead.on(((50, 8), (2, 10), (10, 6))), (4, 9), rtol=0, atol=1e-12)
        np.testing.assert_allclose(bead.on(((50, 8), (2, 10), (2, 10))), (2, 10), rtol=0, atol=1e-12)
        with self.assertRaises(ValueError):
            bead.on(((2, 10), (10, 6)))

    def test_release_inherits_the_velocity_of_the_moving_tip(self):
        seconds = (0, 0.25, 0.5, 0.75)
        seams = [((-5, 0), (3 * t, -4 * t**2), (4 + 3 * t, -4 * t**2)) for t in seconds]
        runnel = Runnel(seconds, seams, gravity=(0, 0), start=1.25, speed=8, drag=0)

        self.assertAlmostEqual(runnel.release, 0.375)
        np.testing.assert_allclose(runnel.velocity, (11, -3), rtol=0, atol=1e-12)
        np.testing.assert_allclose(runnel.at(runnel.release).point, (5.125, -0.5625), rtol=0, atol=1e-12)
        bead = runnel.at(0.625)
        self.assertFalse(bead.attached)
        np.testing.assert_allclose(bead.point, (7.875, -1.3125), rtol=0, atol=1e-12)
        self.assertEqual(bead.on(((0, 0), (1, 1), (2, 2))), bead.point)

    def test_negative_speed_carries_through_a_corner_to_the_first_tip(self):
        seam = ((0, 0), (0, 4), (8, 4))
        runnel = Runnel((0, 0.25, 0.5, 1), (seam,) * 4, gravity=(0, 0), start=1.25, speed=-8, drag=0)

        bead = runnel.at(0.5)
        self.assertTrue(bead.attached)
        self.assertAlmostEqual(bead.address, 0.5)
        np.testing.assert_allclose(bead.point, (0, 2), rtol=0, atol=1e-12)
        self.assertAlmostEqual(runnel.release, 0.75)
        np.testing.assert_allclose(runnel.velocity, (0, -8), rtol=0, atol=1e-12)
        self.assertAlmostEqual(runnel.at(1).address, 0)

    def test_gravity_can_move_a_stationary_bead_backward_from_an_internal_knot(self):
        seam = ((0, 0), (2, 0), (4, 0))
        runnel = Runnel((0, 0.25, 0.5), (seam,) * 3, gravity=(-4, 0), start=1, drag=0)

        bead = runnel.at(0.25)
        self.assertTrue(bead.attached)
        self.assertAlmostEqual(bead.address, 0.9375)
        np.testing.assert_allclose(bead.point, (1.875, 0), rtol=0, atol=1e-12)

    def test_releases_at_first_crossing_even_if_acceleration_reverses_the_bead(self):
        seam = ((0, 0), (10, 0))
        runnel = Runnel((0, 1, 2), (seam,) * 3, gravity=(-12, 0), start=0.9, speed=6, drag=0)

        # 9 + 6t - 6t² reaches the tip before turning back during the first step.
        self.assertIsNotNone(runnel.release)
        self.assertAlmostEqual(runnel.release, (3 - sqrt(3)) / 6)
        np.testing.assert_allclose(runnel.velocity, (2 * sqrt(3), 0), rtol=0, atol=1e-12)
        self.assertFalse(runnel.at(0.5).attached)

    def test_landing_selects_the_downward_ballistic_crossing(self):
        seam = ((0, 4), (0, 0))
        runnel = Runnel((0, 0.25, 0.75), (seam,) * 3, gravity=(0, 4), start=0.625, speed=4, drag=0)

        self.assertAlmostEqual(runnel.release, 0.5)
        np.testing.assert_allclose(runnel.velocity, (0, -2), rtol=0, atol=1e-12)
        self.assertAlmostEqual(runnel.at(0.75).point[1], -0.375)
        self.assertAlmostEqual(runnel.landing(-0.375), 1.25)
        self.assertAlmostEqual(runnel.at(1.25).point[1], -0.375)
        self.assertAlmostEqual(runnel.landing(0), 1.5)
        self.assertIsNone(runnel.landing(-0.75))
        self.assertIsNone(runnel.landing(-0.5))

    def test_motion_up_from_rest_is_not_a_landing(self):
        seam = ((0, 0), (1, 0))
        runnel = Runnel((0, 0.25, 0.5), (seam,) * 3, speed=4, gravity=(0, -4), drag=0)
        self.assertIsNone(runnel.landing(0))

    def test_rejects_invalid_times_seams_and_parameters(self):
        seam = ((0, 0), (4, 0))
        options = dict(seconds=(0, 0.25, 0.5), seams=(seam,) * 3, drag=0)
        invalid = (
            {"seconds": (0, 0.25)},
            {"seconds": (0, 0.25, 0.25)},
            {"seconds": (0, 0.5, 0.25)},
            {"seconds": (0, 0.25, inf)},
            {"seams": (seam,) * 2},
            {"seams": (seam, seam, ((0, 0), (4, 0), (6, 0)))},
            {"seams": (seam, seam, ((0, 0), (0, 0)))},
            {"seams": (seam, seam, ((0, 0), (nan, 0)))},
            {"start": -0.1},
            {"start": 1.1},
            {"speed": True},
            {"drag": -1},
            {"pinning": -1},
            {"gravity": (0, inf)},
        )
        for override in invalid:
            with self.subTest(override=override), self.assertRaises(ValueError):
                Runnel(**(options | override))

    def test_seek_requires_finite_time_within_the_attached_history(self):
        seam = ((0, 0), (4, 0))
        runnel = Runnel((1, 1.25, 1.5), (seam,) * 3, gravity=(0, 0), start=0.5, drag=0)

        self.assertTrue(runnel.at(1.5).attached)
        for time in (0.999, 1.501, nan, inf):
            with self.subTest(time=time), self.assertRaises(ValueError):
                runnel.at(time)

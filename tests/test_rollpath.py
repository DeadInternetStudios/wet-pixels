"""Check periodic roll fitting on synthetic poses with known solutions."""

import sys
import unittest
from dataclasses import replace
from math import cos, sin, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.limb import joint
from wet_pixels.rollpath import Rolls, ease

try:
    import numpy
except ImportError:
    numpy = None


class RollSamplingTests(unittest.TestCase):
    def test_interpolates_across_the_loop_seam_in_either_direction(self):
        path = Rolls((-0.75, 0.25, 1.0, 0.5), rate=4.0, residual=0.0, iterations=0)
        samples = ((0.0, -0.75), (0.25, 0.25), (0.125, -0.25), (0.375, 0.625), (0.875, -0.125))
        for time, expected in samples:
            for cycles in (-2, -1, 0, 1, 2):
                with self.subTest(time=time, cycles=cycles):
                    self.assertAlmostEqual(path.at(time + cycles), expected)

    def test_rejects_nonfinite_times(self):
        path = Rolls((0.0, 0.25, 0.5), rate=4.0, residual=0.0, iterations=0)
        for time in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(time=time), self.assertRaises(ValueError):
                path.at(time)


@unittest.skipIf(numpy is None, "Optional roll fitting requires NumPy")
class RollFittingTests(unittest.TestCase):
    def setUp(self):
        self.bend = joint((0, 0), (6, 0), 5, 5)

    def test_zero_widths_project_each_pole_onto_its_bounded_segment(self):
        bends = (
            self.bend,
            joint((10, 20), (10, 26), 5, 5),
            joint((0, 0), (6, 0), 5, 5, sign=-1),
            joint((0, 0), (12, 0), 5, 5),
        )
        poles = ((17, 7), (15, 99), (-13, -1), (0, 2))

        path = ease(iter(bends), iter(poles), rate=4.0, speed=0.0, acceleration=0.0, limit=0.5)

        self.assertEqual(path.cosines, (0.5, -0.5, 0.25, 0.0))
        self.assertEqual(path.residual, 0.0)
        self.assertEqual(path.iterations, 0)

    def test_zero_limit_locks_every_elbow_to_its_axis(self):
        path = ease((self.bend,) * 3, ((3, 5), (3, -5), (3, 1)), rate=12.0, limit=0.0)

        self.assertEqual(path.cosines, (0.0, 0.0, 0.0))

    def test_applying_roll_at_an_intermediate_time_keeps_endpoints_pinned(self):
        path = ease(
            (self.bend,) * 4,
            ((3, 3), (3, 0), (3, -3), (3, 1)),
            rate=4.0,
            speed=0.0,
            acceleration=0.0,
        )
        reachable = joint((10, 20), (10, 26), 5, 5)
        extended = joint((10, 20), (10, 33), 5, 5)

        for pose, expected_joint in ((reachable, (8.0, 23.0)), (extended, (10.0, 25.0))):
            with self.subTest(pose=pose):
                rolled = pose.rolled(path.at(-0.125))
                self.assertEqual(rolled.root, pose.root)
                self.assertEqual(rolled.tip, pose.tip)
                self.assertEqual(rolled.miss, pose.miss)
                self.assertEqual(rolled.joint, expected_joint)

    def test_smoothing_preserves_a_constant_projected_target(self):
        path = ease((self.bend,) * 5, ((-7, 1.5),) * 5, rate=20.0, speed=0.08, acceleration=0.06)

        numpy.testing.assert_allclose(path.cosines, (0.375,) * 5, rtol=0, atol=1e-10)

    def test_smoothing_attenuates_each_fourier_mode_by_its_difference_penalty(self):
        count, rate = 9, 12.0
        speed, acceleration = 0.12, 0.085
        low = [0.4 * cos(tau * i / count + 0.37) for i in range(count)]
        high = [0.25 * sin(3 * tau * i / count) for i in range(count)]
        poles = [(3, 4 * (0.15 + first + third)) for first, third in zip(low, high)]
        low_penalty = 2 - 2 * cos(tau / count)
        high_penalty = 2 - 2 * cos(3 * tau / count)
        low_gain, high_gain = (
            1 / (1 + (rate * speed) ** 2 * penalty + (rate * acceleration) ** 4 * penalty**2)
            for penalty in (low_penalty, high_penalty)
        )
        expected = [0.15 + low_gain * first + high_gain * third for first, third in zip(low, high)]

        path = ease(
            (self.bend,) * count,
            poles,
            rate=rate,
            speed=speed,
            acceleration=acceleration,
            tolerance=1e-10,
        )

        self.assertEqual(path.rate, rate)
        numpy.testing.assert_allclose(path.cosines, expected, rtol=0, atol=1e-9)

    def test_converges_to_the_bounded_minimum_and_respects_the_pass_budget(self):
        bends = (self.bend,) * 4
        poles = ((3, 8), (3, 0), (3, -0.5), (3, 0))
        tolerance = 1e-10
        options = dict(rate=4.0, speed=0.25, acceleration=0.0, limit=0.5, tolerance=tolerance)

        early = ease(bends, poles, passes=1, **options)
        path = ease(bends, poles, passes=200, **options)

        self.assertEqual(early.iterations, 1)
        self.assertGreater(early.residual, tolerance)
        self.assertTrue(all(abs(value) <= 0.5 for value in early.cosines))
        self.assertGreater(path.iterations, early.iterations)
        self.assertLess(path.iterations, 200)
        self.assertLessEqual(path.residual, tolerance)
        # With y0 fixed at 2, the free coordinates satisfy y1 = y3,
        # 3*y1 - y2 = 2 and 3*y2 - 2*y1 = -1/2.
        numpy.testing.assert_allclose(path.cosines, (0.5, 11 / 56, 5 / 56, 11 / 56), rtol=0, atol=1e-9)

    def test_common_translation_preserves_the_solution(self):
        roots = ((0, 0), (10, 20), (-6, -4), (7, -5))
        tips = ((6, 0), (10, 26), (-12, -4), (7, -11))
        poles = ((3, 7), (2, 19), (-9, -6), (0, -8))
        bends = [joint(root, tip, 5, 5) for root, tip in zip(roots, tips)]

        def translate(point):
            return point[0] + 2**35, point[1] - 2**34

        translated_bends = [joint(translate(root), translate(tip), 5, 5) for root, tip in zip(roots, tips)]
        path = ease(bends, poles, rate=18.0, tolerance=1e-8)
        moved = ease(translated_bends, map(translate, poles), rate=18.0, tolerance=1e-8)

        numpy.testing.assert_allclose(moved.cosines, path.cosines, rtol=0, atol=1e-10)

    def test_rejects_invalid_solver_parameters(self):
        bends, poles = (self.bend,) * 3, ((3, 0),) * 3
        invalid = (
            {"rate": 0},
            {"rate": True},
            {"rate": float("inf")},
            {"speed": -0.01},
            {"speed": 1e50},
            {"acceleration": float("nan")},
            {"acceleration": -0.01},
            {"limit": -0.1},
            {"limit": 1.1},
            {"passes": 0},
            {"passes": 1.0},
            {"passes": True},
            {"tolerance": 0.0},
        )
        for parameters in invalid:
            with self.subTest(parameters=parameters), self.assertRaises(ValueError):
                ease(bends, poles, **({"rate": 12.0} | parameters))

    def test_rejects_missing_malformed_or_nonfinite_pose_data(self):
        bends, poles = (self.bend,) * 3, ((3, 0),) * 3
        invalid = (
            (bends[:2], poles[:2]),
            ((*bends[:2], (0, 0)), poles),
            ((*bends[:2], replace(self.bend, joint=(float("inf"), 4))), poles),
            (bends, poles[:2]),
            (bends, ((3, 0, 0),) * 3),
            (bends, (*poles[:2], (3, float("nan")))),
            (bends, (*poles[:2], (3, 1e91))),
        )
        for pose_rows, pole_rows in invalid:
            with self.subTest(bends=pose_rows, poles=pole_rows), self.assertRaises(ValueError):
                ease(pose_rows, pole_rows, rate=12.0)

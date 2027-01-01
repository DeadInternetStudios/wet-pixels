from math import inf, nan
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.gait import Leg, Touch, step


def curve(progress):
    return 32.0 * progress * (1.0 - progress), 8.0 * progress * progress


class GaitTests(unittest.TestCase):
    def test_seek_resamples_the_same_pose_on_coarse_and_fine_grids(self):
        legs = (Leg(2, -1, 0), Leg(-3, 1, 0.5))
        coarse = [step(curve, index / 8, legs, cycles=2.75) for index in range(9)]
        fine = {index: step(curve, index / 64, legs, cycles=2.75) for index in reversed(range(65))}

        for index, expected in enumerate(coarse):
            with self.subTest(progress=index / 8):
                self.assertEqual(fine[index * 8], expected)
                self.assertEqual(step(curve, index / 8, legs, cycles=2.75), expected)

    def test_staggered_stance_locks_through_a_curve_and_direction_reversal(self):
        legs = (Leg(2, -1, 0), Leg(-3, 1, 0.5))
        for beats, stance, expected in (
            ((0.375, 0.5, 0.625), 1, Touch(3, 1.5, 0, True)),
            ((0.875, 1.0, 1.125), 0, Touch(10, 1, 0, True)),
            ((1.375, 1.5, 1.625), 1, Touch(3, 5.5, 0, True)),
        ):
            for beat in beats:
                with self.subTest(beat=beat):
                    body, feet = step(curve, (beat + 1) / 4, legs, cycles=2, duty=0.5)
                    self.assertEqual(body, curve(beat / 2))
                    self.assertEqual(feet[stance], expected)
                    swing = 1 - stance
                    self.assertFalse(feet[swing].planted)
                    self.assertGreater(feet[swing].lift, 0)
                    self.assertLessEqual(feet[swing].lift, legs[swing].clearance)

    def test_contacts_follow_input_order_and_use_wrapped_phases(self):
        legs = (Leg(3, -2, 0.75), Leg(-1, 4, 0), Leg(0, -3, 0.125))
        reordered_legs = iter((Leg(0, -3, 2.125), legs[1], Leg(3, -2, -0.25)))
        body, feet = step(curve, 0.5, legs, cycles=2.5)

        self.assertEqual(step(curve, 0.5, reordered_legs, cycles=2.5), (body, feet[::-1]))
        self.assertEqual(len(set(feet)), len(legs))

    def test_route_endpoints_have_every_foot_in_rest_stance(self):
        def route(progress):
            self.assertGreaterEqual(progress, 0)
            self.assertLessEqual(progress, 1)
            return 12 - 20 * progress, -3 + 16 * progress

        legs = (Leg(2, -1, 0.125), Leg(-3, 1, 0.5), Leg(4, 3, -0.125, 0))
        for cycles in (0.375, 2.75, 4):
            for progress, body in ((0, (12, -3)), (1, (-8, 13))):
                with self.subTest(cycles=cycles, progress=progress):
                    feet = tuple(Touch(body[0] + leg.x, body[1] + leg.y, 0, True) for leg in legs)
                    self.assertEqual(step(route, progress, legs, cycles=cycles), (body, feet))

    def test_duty_boundaries_are_grounded_with_lift_during_the_swing(self):
        def route(progress):
            return 8 * progress, 3

        legs = (Leg(1, -2, 0, 0.75),)
        for progress, expected in (
            (7 / 16, Touch(5, 1, 0, True)),
            (9 / 16, Touch(5, 1, 0, True)),
            (10 / 16, Touch(7, 1, 0.75, False)),
            (11 / 16, Touch(9, 1, 0, True)),
        ):
            with self.subTest(progress=progress):
                _, (foot,) = step(route, progress, legs, cycles=2, duty=0.5)
                self.assertEqual(foot, expected)

        for progress in (9 / 16 + 1 / 4096, 11 / 16 - 1 / 4096):
            with self.subTest(progress=progress):
                _, (foot,) = step(route, progress, legs, cycles=2, duty=0.5)
                self.assertFalse(foot.planted)
                self.assertGreater(foot.lift, 0)
                self.assertLess(foot.lift, legs[0].clearance)

    def test_decimal_stance_transitions_are_planted(self):
        for beat in (1.2 + 0.59 / 2, 2.2 - 0.59 / 2):
            _, (foot,) = step(
                lambda u: (8 * u, 0), (beat + 1.0) / (4.75 + 2.0), (Leg(0, 0, 0.2),), cycles=4.75
            )
            self.assertTrue(foot.planted)
            self.assertEqual(foot.lift, 0.0)

    def test_step_rejects_invalid_timing_and_leg_collections(self):
        defaults = {"progress": 0.5, "legs": (Leg(0, 0, 0),), "cycles": 2, "duty": 0.5}
        for name, values in (
            ("progress", (-0.01, 1.01, inf, nan)),
            ("cycles", (-1, 0, inf, nan)),
            ("duty", (-0.01, 0, 1, inf, nan)),
            ("legs", ((), (Leg(0, 0, 0), object()))),
        ):
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    step(curve, **(defaults | {name: value}))

    def test_step_rejects_nonfinite_route_points(self):
        def route(progress):
            if progress == 0.5:
                return 0, inf
            return curve(progress)

        legs = (Leg(0, 0, 0),)
        for progress in (0.5, 9 / 16):
            with self.subTest(progress=progress), self.assertRaises(ValueError):
                step(route, progress, legs, cycles=2, duty=0.5)

    def test_leg_rejects_nonfinite_values_and_negative_clearance(self):
        for values in ((nan, 0, 0, 2), (0, inf, 0, 2), (0, 0, -inf, 2), (0, 0, 0, nan), (0, 0, 0, -1)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Leg(*values)

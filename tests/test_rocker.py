from math import exp, inf, nan
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.rocker import rock


class RockerTests(unittest.TestCase):
    def test_constant_torque_balances_the_spring_at_neutral_offset(self):
        neutral, stiffness, tolerance = 0.125, 16.0, 1e-9
        for force in (0.0, 2.0, -3.0):
            with self.subTest(force=force):
                response = rock(
                    (force,) * 4,
                    1.25,
                    inertia=1.5,
                    stiffness=stiffness,
                    damping=6.0,
                    neutral=neutral,
                    tolerance=tolerance,
                )
                self.assertGreaterEqual(response.error, 0.0)
                self.assertLessEqual(response.error, tolerance)
                for angle in response.turns:
                    self.assertAlmostEqual(angle, neutral + force / stiffness, delta=1e-8)

    def test_sustained_torques_pin_the_rocker_at_either_stop(self):
        limits = (-0.11, 0.23)
        for force, expected in zip((-18.0, 18.0), limits):
            with self.subTest(force=force):
                response = rock((force,) * 4, 1.25, stiffness=20.0, neutral=0.05, limits=limits)
                for angle in response.turns:
                    self.assertAlmostEqual(angle, expected, delta=1e-7)

    def test_static_friction_holds_at_threshold_and_releases_above_it(self):
        neutral, friction = 0.125, 0.75
        settings = {"neutral": neutral, "friction": friction, "stiffness": 8.0, "damping": 6.0}
        resting = rock((friction, -friction, 0.3, -0.4), 2.0, **settings)
        for angle in resting.turns:
            self.assertAlmostEqual(angle, neutral, delta=1e-9)
        moving = rock((1.75, 1.75, -1.75, -1.75), 2.0, **settings)
        self.assertGreater(max(moving.turns) - min(moving.turns), 0.04)

    def test_reflection_preserves_motion_with_asymmetric_stops_and_friction(self):
        torque = (14.0, 5.0, -15.0, -12.0, 0.0, 12.0, 2.0, 0.0)
        kicks = (0.18, 0.0, -0.27, 0.0, 0.0, 0.0, 0.03, 0.0)
        settings = {"stiffness": 20.0, "damping": 4.0, "friction": 0.12, "restitution": 0.25}
        response = rock(torque, 1.6, kicks=kicks, neutral=0.02, limits=(-0.09, 0.14), **settings)
        reflected = rock(
            tuple(-value for value in torque),
            1.6,
            kicks=tuple(-value for value in kicks),
            neutral=-0.02,
            limits=(-0.14, 0.09),
            **settings,
        )
        self.assertGreater(max(response.turns) - min(response.turns), 0.10)
        for angle, mirror in zip(response.turns, reflected.turns):
            self.assertGreaterEqual(angle, -0.09)
            self.assertLessEqual(angle, 0.14)
            self.assertAlmostEqual(mirror, -angle, delta=1e-8)

    def test_square_wave_matches_critical_damping_at_sample_starts(self):
        response = rock((2.0, 2.0, -2.0, -2.0), 2.0, inertia=2.0, stiffness=8.0, damping=8.0)
        self.assertIsInstance(response.turns, tuple)
        self.assertEqual(len(response.turns), 4)
        # Sum the alternating critical step-response tails over earlier half-periods.
        decay = exp(-2.0)
        for index, time in enumerate((0.0, 0.5)):
            tail = (1.0 + 2.0 * time) / (1.0 + decay) - 2.0 * decay / (1.0 + decay) ** 2
            expected = 0.25 * (1.0 - 2.0 * exp(-2.0 * time) * tail)
            with self.subTest(time=time):
                self.assertAlmostEqual(response.turns[index], expected, delta=1e-6)
                self.assertAlmostEqual(response.turns[index + 2], -expected, delta=1e-6)

    def test_periodic_kick_matches_sum_of_critical_impulse_responses(self):
        response = rock(
            (0.0,) * 4, 2.0, inertia=2.0, stiffness=8.0, damping=8.0, kicks=[0.8, 0.0, 0.0, 0.0]
        )
        decay = exp(-4.0)
        for index, time in enumerate((0.0, 0.5, 1.0, 1.5)):
            expected = 0.4 * exp(-2.0 * time) * (time / (1.0 - decay) + 2.0 * decay / (1.0 - decay) ** 2)
            with self.subTest(time=time):
                self.assertAlmostEqual(response.turns[index], expected, delta=1e-6)

    def test_kick_hits_a_stop_between_samples_and_rebounds_by_restitution(self):
        # Critical damping gives x(t) = kick * t * exp(-2t) before impact.
        # This kick reaches the upper stop at t=0.1 with angular speed 0.8.
        kick = exp(0.2)
        after_impact = 0.25 - 0.1
        for restitution in (0.0, 0.5):
            with self.subTest(restitution=restitution):
                response = rock(
                    (0.0,) * 48,
                    12.0,
                    stiffness=4.0,
                    damping=4.0,
                    kicks=(kick,) + (0.0,) * 47,
                    limits=(-1.0, 0.1),
                    restitution=restitution,
                )
                expected = exp(-2.0 * after_impact) * (0.1 + (0.2 - 0.8 * restitution) * after_impact)
                self.assertAlmostEqual(response.turns[1], expected, delta=1e-6)

    def test_angle_interpolates_in_both_directions_across_the_period_boundary(self):
        period, step = 2.0, 0.5
        response = rock((2.0, 2.0, -2.0, -2.0), period, inertia=2.0, stiffness=8.0, damping=8.0)
        for index, angle in enumerate(response.turns):
            following = response.turns[(index + 1) % len(response.turns)]
            for fraction in (0.0, 0.375, 0.875):
                expected = angle * (1.0 - fraction) + following * fraction
                for cycle in (0, -3, 4):
                    time = (index + fraction) * step + cycle * period
                    with self.subTest(time=time):
                        self.assertAlmostEqual(response.angle(time), expected, places=12)
        for time in (nan, inf, -inf):
            with self.subTest(time=time), self.assertRaises(ValueError):
                response.angle(time)

    def test_rejects_invalid_torque_and_kick_samples(self):
        for torque in ((), (1.0,), (0.0, nan), (inf, 1.0), (0.0, -inf), None):
            with self.subTest(torque=torque), self.assertRaises(ValueError):
                rock(torque, 1.0)
        for kicks in ((), (0.0,), (0.0, 0.0, 0.0), (nan, 1.0), (0.0, inf), (0.0, -inf), 1.0):
            with self.subTest(kicks=kicks), self.assertRaises(ValueError):
                rock((0.0, 0.0), 1.0, kicks=kicks)

    def test_rejects_invalid_mechanical_and_solver_settings(self):
        defaults = {"period": 1.0}
        for option in ("period", "inertia", "stiffness", "damping", "tolerance"):
            for value in (0.0, -1.0, nan, inf):
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    rock((0.0, 0.0), **(defaults | {option: value}))
        for option, values in (
            ("neutral", (-1.0, 1.0, nan, inf)),
            ("limits", ((1.0, -1.0), (-1.0, -1.0), (-1.0,), (-1.0, 1.0, 2.0), (nan, 1.0), (-1.0, inf))),
            ("friction", (-0.1, nan, inf)),
            ("restitution", (-0.1, 1.0, nan, inf)),
            ("max_cycles", (True, 1.0, 0, 1001)),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    rock((0.0, 0.0), 1.0, **{option: value})

    def test_rejects_a_loop_that_does_not_close_within_cycle_limit(self):
        with self.assertRaises(ValueError):
            rock((2.0, 2.0, -2.0, -2.0), 2.0, inertia=2.0, stiffness=8.0, damping=8.0, max_cycles=1)

    def test_alternate_contacts_are_a_real_second_beat(self):
        opts = dict(damping=1.0, limits=(-0.16, 0.19), restitution=0.43, max_cycles=88, tolerance=1.0e-10)
        with self.assertRaises(ValueError):
            rock([0.0] * 4, 0.62, kicks=[4.0, 0.0, 0.0, 0.0], **opts)
        for rate in [1, 3]:
            model = rock(
                [0.0] * (4 * rate), 0.62, kicks=[4.0] + [0.0] * (4 * rate - 1), max_multiple=3, **opts
            )
            self.assertEqual(model.loops, 2)
            self.assertEqual(model.period, 1.24)
            self.assertEqual(len(model.turns), 8 * rate)
            self.assertGreater(abs(model.angle(0) - model.angle(0.62)), 0.12)
            self.assertAlmostEqual(model.angle(0.2), model.angle(1.44), places=12)
            self.assertAlmostEqual(model.angle(0.155), -0.11403009, places=6)

    def test_vanishing_rebound_settles_without_roundoff_chatter(self):
        opts = dict(
            limits=(-0.21, 0.19), restitution=0.34526488, damping=5.0, friction=1.7531424, tolerance=1.0e-10
        )
        for n in (1, 7):
            model = rock([100.0] * n + [-132.0] * n, 1.0, **opts)
            self.assertAlmostEqual(model.angle(0.0), -0.21, places=14)
            self.assertAlmostEqual(model.angle(0.5), 0.19, places=14)
            self.assertEqual(model.speed[n], 0.0)
            self.assertGreater(sum(abs(v) for v in model.reactions), 8.0)

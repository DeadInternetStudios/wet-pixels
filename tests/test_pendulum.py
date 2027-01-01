from math import atan2, cos, dist, exp, hypot, inf, nan, sin, tau
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.pendulum import hang


PERIOD = 1.25
LENGTH = 12.0


def still_pin(_time):
    return (5.0, -3.0)


def moving_pin(time):
    phase = tau * time / PERIOD
    return (2.0 + 0.8 * cos(phase), -3.0 + 0.55 * sin(2 * phase))


def moving_wind(time):
    return 12.0 + 36.0 * sin(tau * time / PERIOD)


class PendulumTests(unittest.TestCase):
    def test_static_equilibrium_aligns_with_gravity_and_constant_wind(self):
        gravity = 300.0
        for force in (0.0, 180.0, -180.0):
            with self.subTest(force=force):
                swing = hang(still_pin, PERIOD, LENGTH, gravity=gravity, wind=lambda _: force)
                x, y = still_pin(0.0)
                scale = LENGTH / hypot(force, gravity)
                expected_bob = (x + force * scale, y + gravity * scale)
                for time in (0.0, 0.17, 0.483, 1.11):
                    self.assertAlmostEqual(swing.angle(time), atan2(force, gravity))
                    self.assertAlmostEqual(dist(swing.bob((x, y), time), expected_bob), 0.0)

    def test_bob_preserves_rod_length_and_reflects_with_mirrored_drive(self):
        def reflected_pin(time):
            x, y = moving_pin(time)
            return (-x, y)

        swing = hang(moving_pin, PERIOD, LENGTH, wind=moving_wind)
        reflected = hang(reflected_pin, PERIOD, LENGTH, wind=lambda time: -moving_wind(time))
        offsets = []
        for time in (0.0, 0.13, 0.35, 0.57, 0.78, 1.06):
            with self.subTest(time=time):
                driver_x, driver_y = moving_pin(time)
                pin = (driver_x + 3.5, driver_y - 0.75)
                x, y = swing.bob(pin, time)
                reflected_x, reflected_y = reflected.bob((-pin[0], pin[1]), time)
                self.assertAlmostEqual(dist(pin, (x, y)), LENGTH, places=12)
                self.assertAlmostEqual(reflected.angle(time), -swing.angle(time), places=11)
                self.assertAlmostEqual(reflected_x, -x, places=11)
                self.assertAlmostEqual(reflected_y, y, places=11)
                offsets.append(x - pin[0])
        self.assertGreater(max(offsets) - min(offsets), 1.0)

    def test_seek_wraps_continuously_in_both_directions(self):
        tolerance = 1e-9
        swing = hang(moving_pin, PERIOD, LENGTH, tolerance=tolerance)
        self.assertLessEqual(swing.error, tolerance)
        times = (0.0, 0.071, 0.321, 0.664, 1.02, PERIOD - 0.0002)
        expected = {time: swing.angle(time) for time in times}
        for time in (*reversed(times), 0.321, 1.02, 0.071, 0.321):
            with self.subTest(time=time):
                self.assertEqual(swing.angle(time), expected[time])
                for cycles in (-3, -1, 1, 4):
                    self.assertAlmostEqual(swing.angle(time + cycles * PERIOD), expected[time], places=11)
        self.assertAlmostEqual(swing.angle(-1e-7), swing.angle(1e-7), delta=1e-6)

    def test_small_angle_response_matches_damped_harmonic_solution(self):
        length, gravity, damping = 16.0, 320.0, 3.2
        amplitude = 0.04
        frequency = tau / PERIOD

        def pin(time):
            return (7.0 + amplitude * cos(frequency * time), 3.0)

        swing = hang(
            pin, PERIOD, length, gravity=gravity, damping=damping, blur=0, rate=192, tolerance=1e-10
        )
        # The linearized hinge is forced by the negative horizontal acceleration of the pivot.
        forcing = amplitude * frequency**2 / length
        detuning = gravity / length - frequency**2
        friction = damping * frequency
        scale = forcing / (detuning**2 + friction**2)
        for sample in range(80):
            time = PERIOD * (sample + 0.37) / 80
            phase = frequency * time
            expected = scale * (detuning * cos(phase) + friction * sin(phase))
            with self.subTest(time=time):
                self.assertAlmostEqual(swing.angle(time), expected, delta=2e-6)

    def test_smoothing_attenuates_fast_motion_more_than_slow_motion(self):
        blur = 0.045
        for harmonic in (1, 5):
            frequency = tau * harmonic

            def pin(time):
                return (0.25 * sin(frequency * time), 3.0)

            raw = hang(pin, 1.0, LENGTH, rate=240, blur=0)
            smoothed = hang(pin, 1.0, LENGTH, rate=240, blur=blur)
            raw_span = max(raw.turns) - min(raw.turns)
            smoothed_span = max(smoothed.turns) - min(smoothed.turns)
            with self.subTest(harmonic=harmonic):
                self.assertGreater(raw_span, 0.01)
                self.assertAlmostEqual(
                    smoothed_span / raw_span, exp(-0.5 * (frequency * blur) ** 2), delta=0.01
                )

    def test_rejects_invalid_settings_and_unresolved_loop(self):
        defaults = {"period": PERIOD, "length": LENGTH}
        for options in (
            {"period": 0.0},
            {"length": -1.0},
            {"damping": nan},
            {"blur": -0.01},
            {"rate": 2.0},
            {"max_cycles": True},
            {"gravity": 1e6},
            {"blur": 1.0},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                hang(still_pin, **(defaults | options))
        with self.assertRaisesRegex(ValueError, "periodic solution"):
            hang(moving_pin, PERIOD, LENGTH, max_cycles=1)

    def test_rejects_invalid_driver_positions_wind_and_seek_times(self):
        for point in ((2.0,), (2.0, 3.0, 4.0), (nan, 2.0), (2.0, inf)):
            with self.subTest(point=point), self.assertRaisesRegex(ValueError, "finite pivot positions"):
                hang(lambda _: point, PERIOD, LENGTH)
        with self.assertRaisesRegex(ValueError, "finite pivot positions and wind accelerations"):
            hang(still_pin, PERIOD, LENGTH, wind=lambda _: inf)
        swing = hang(still_pin, PERIOD, LENGTH)
        for time in (nan, inf, -inf):
            with self.subTest(time=time), self.assertRaisesRegex(ValueError, "sample time"):
                swing.angle(time)

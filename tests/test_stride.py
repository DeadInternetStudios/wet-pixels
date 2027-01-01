import sys
import unittest
from dataclasses import replace
from math import inf, nan, nextafter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.stride import Stride


class StrideTests(unittest.TestCase):
    def setUp(self):
        self.stride = Stride(length=16, duty=0.5, height=8, phase=0.25)

    def test_stance_holds_fixed_world_positions_before_and_after_zero(self):
        for step, times, world_x in (
            (-2, (-1.75, -1.625, -1.375), -24.0),
            (1, (1.25, 1.375, 1.625), 24.0),
        ):
            for time in times:
                with self.subTest(time=time):
                    foot = self.stride.at(time)
                    self.assertTrue(foot.planted)
                    self.assertEqual(foot.step, step)
                    self.assertEqual(foot.project((16 * time, 5), (1, 0)), (world_x, 5))

    def test_projection_applies_offset_along_direction_and_lift_upward(self):
        foot = self.stride.at(0.875)
        self.assertEqual(foot.offset, -3.5)
        self.assertEqual(foot.lift, 4.5)
        self.assertEqual(foot.project((12, 20), (0.75, -0.5)), (9.375, 17.25))

    def test_world_velocity_approaches_zero_on_both_sides_of_each_transition(self):
        def world_position(time):
            return self.stride.at(time).project((16 * time, 0), (1, 0))

        spacing = 2**-24
        for transition in (0.75, 1.25):
            contact = world_position(transition)
            for delta in (-spacing, spacing):
                with self.subTest(transition=transition, delta=delta):
                    nearby = world_position(transition + delta)
                    for before, after in zip(contact, nearby):
                        self.assertAlmostEqual((after - before) / delta, 0, delta=1e-4)

    def test_elapsed_resets_and_peak_shifts_clearance_without_shifting_offset(self):
        self.assertEqual(self.stride.at(0.5).elapsed, 0.5)
        self.assertEqual(self.stride.at(0.75).elapsed, 0.0)
        self.assertEqual(self.stride.at(1.25).elapsed, 0.0)
        for peak, elapsed_at_peak in ((0.75, 1 / 3), (0.0, 0.5), (-0.75, 2 / 3)):
            with self.subTest(peak=peak):
                stride = replace(self.stride, peak=peak)
                time = 0.75 + elapsed_at_peak * 0.5
                foot = stride.at(time)
                self.assertFalse(foot.planted)
                self.assertAlmostEqual(foot.elapsed, elapsed_at_peak)
                self.assertAlmostEqual(foot.lift, 8.0)
                self.assertEqual(foot.offset, self.stride.at(time).offset)
                self.assertLess(stride.at(time - 0.0625).lift, foot.lift)
                self.assertLess(stride.at(time + 0.0625).lift, foot.lift)

    def test_fractional_touchdowns_are_included_only_at_the_start_of_the_window(self):
        stride = replace(self.stride, phase=0.1, duty=0.59)
        touchdowns = (-1.9, -0.9, 0.1, 1.1)
        self.assertEqual(stride.strikes(touchdowns[0], touchdowns[-1]), touchdowns[:-1])
        self.assertEqual(stride.strikes(0.1, 0.1), ())
        for step, time in enumerate(touchdowns, start=-2):
            with self.subTest(time=time):
                touchdown = stride.at(time)
                self.assertEqual((touchdown.step, touchdown.phase, touchdown.elapsed), (step, 0, 0))
                self.assertTrue(touchdown.planted)
                lift = stride.at(time + stride.duty)
                self.assertEqual((lift.phase, lift.elapsed, lift.lift), (stride.duty, 0, 0))
                self.assertFalse(lift.planted)

    def test_strikes_respect_window_edges_one_float_past_touchdown(self):
        stride = replace(self.stride, phase=0.1)
        self.assertEqual(stride.strikes(nextafter(0.1, inf), nextafter(1.1, inf)), (1.1,))

    def test_negative_length_reverses_offset_and_retains_timing(self):
        reverse = replace(self.stride, length=-16)
        for time in (-0.625, 0.375, 0.875, 1.25):
            with self.subTest(time=time):
                forward = self.stride.at(time)
                self.assertEqual(reverse.at(time), replace(forward, offset=-forward.offset))
        self.assertEqual(reverse.strikes(-1, 2), (-0.75, 0.25, 1.25))

    def test_rejects_invalid_stride_parameters(self):
        for name, values in (
            ("length", (True, "16", nan, inf, 1e12 + 1)),
            ("duty", (0, 1)),
            ("height", (-1,)),
            ("phase", (-0.01, 1)),
            ("peak", (-1, 1)),
        ):
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    replace(self.stride, **{name: value})

    def test_rejects_invalid_times_windows_and_projection_coordinates(self):
        for time in (True, nan, -inf, 1e12 + 1):
            with self.subTest(time=time), self.assertRaises(ValueError):
                self.stride.at(time)
        for start, stop in ((2, 1), (0, 4097), (0, nan), (-inf, 0)):
            with self.subTest(start=start, stop=stop), self.assertRaises(ValueError):
                self.stride.strikes(start, stop)
        with self.assertRaises(ValueError):
            self.stride.at(0.5).project((0, 0), (inf, 0))

import sys
import unittest
from dataclasses import replace
from math import inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.stride import GridStride, Plant, Stride


class GridStrideTests(unittest.TestCase):
    def test_exact_low_side_of_tie_at_distant_cycle(self):
        step = GridStride((1, 0), 0.75, 0)
        t = 0.5 - 2**-13
        for k in (-(2**39), 2**39):
            self.assertEqual(k + t - k, t)
            self.assertEqual(step.root(k + t), (k, 0))
            self.assertEqual(step.at(k + t, (0, 0)).local, step.at(t, (0, 0)).local)
            self.assertEqual(step.root(k + 0.5), (k + 1, 0))

    def test_local_coordinates_repeat_across_integer_cycles(self):
        anchor = (10.125, -7.625)
        swing = (0.5, -0.75)
        for advance in ((7, -5), (-7, 5), (0, 0)):
            grid = GridStride(advance, duty=0.5, height=6, phase=0.125, peak=-0.5)
            for time in (-0.375, -0.0625, 0, 0.125, 0.25, 0.5, 0.625, 0.75, 0.9375):
                original = grid.at(time, anchor, swing=swing)
                for cycle in (-13, -1, 1, 21):
                    with self.subTest(advance=advance, time=time, cycle=cycle):
                        translated = grid.at(time + cycle, anchor, swing=swing)
                        self.assertEqual(translated.local, original.local)
                        self.assertEqual(
                            translated.foot, replace(original.foot, step=original.foot.step + cycle)
                        )
                        self.assertEqual(
                            translated.root, tuple(x + v * cycle for x, v in zip(original.root, advance))
                        )
                        self.assertEqual(
                            translated.world, tuple(x + v * cycle for x, v in zip(original.world, advance))
                        )

    def test_decimal_times_repeat_at_root_half_pixel_ties(self):
        grid = GridStride((5, -5), duty=0.5, height=0)
        for cycle in (-10, -1, 0, 1, 10):
            with self.subTest(cycle=cycle):
                sample = grid.at(cycle + 0.1, (0, 0))
                self.assertEqual(sample.root, (5 * cycle + 1, -5 * cycle))
                self.assertEqual(sample.local, (0, -1))

    def test_decimal_times_repeat_at_swing_half_pixel_ties(self):
        grid = GridStride((5, -5), duty=0.4, height=0, phase=0.1)
        for cycle in (-3, -1, 0, 1, 2):
            with self.subTest(cycle=cycle):
                sample = grid.at(cycle + 0.8, (0.5, 0.5))
                self.assertFalse(sample.foot.planted)
                self.assertEqual(sample.root, (5 * cycle + 4, -5 * cycle - 4))
                self.assertEqual(sample.local, (1, 1))

    def test_stance_locks_world_address_while_root_and_swing_change(self):
        grid = GridStride((9, -7), duty=0.5, height=3, phase=0.75)
        anchor = (2.5, -1.5)
        for step, world in ((-2, (-6, 6)), (0, (12, -8)), (3, (39, -29))):
            for time, swing in (
                (0.75, (0, 0)),
                (0.875, (3.25, -5.75)),
                (1, (-7500, 900)),
                (1.125, (30, 70)),
                (1.1875, (-1, -0.125)),
            ):
                with self.subTest(step=step, time=time):
                    sample = grid.at(step + time, anchor, swing=swing)
                    self.assertTrue(sample.foot.planted)
                    self.assertEqual(sample.foot.step, step)
                    self.assertEqual(sample.world, world)

    def test_root_and_world_address_round_half_pixels_toward_positive_infinity(self):
        moving = GridStride((3, -1), duty=0.5, height=0)
        self.assertEqual(moving.root(0.5), (2, 0))
        self.assertEqual(moving.root(-0.5), (-1, 1))

        stationary = GridStride((0, 0), duty=0.5, height=0)
        for anchor, expected in (
            ((-2.5, -1.5), (-2, -1)),
            ((-0.5, 0.5), (0, 1)),
            ((1.5, 2.5), (2, 3)),
            ((-0.5 - 1 / 1024, 0.5 - 1 / 1024), (-1, 0)),
            ((-0.5 + 1 / 1024, 0.5 + 1 / 1024), (0, 1)),
        ):
            with self.subTest(anchor=anchor):
                sample = stationary.at(0, anchor)
                self.assertEqual(sample.local, expected)
                self.assertEqual(sample.world, expected)

    def test_large_signed_world_offsets_keep_integer_registration(self):
        grid = GridStride((1_000_000, -999_999), duty=0.5, height=8, phase=0.25)
        for cycle in (-999_999_999_999, 999_999_999_999):
            with self.subTest(cycle=cycle):
                sample = grid.at(cycle + 0.625, (0.5, 0))
                self.assertIsInstance(sample, Plant)
                self.assertTrue(sample.foot.planted)
                self.assertEqual(sample.root, (1_000_000 * cycle + 625_000, -999_999 * cycle - 624_999))
                self.assertEqual(sample.local, (-124_999, 125_000))
                self.assertEqual(sample.world, (1_000_000 * cycle + 500_001, -999_999 * cycle - 499_999))
                for point in (sample.root, sample.local, sample.world):
                    self.assertTrue(all(type(coordinate) is int for coordinate in point))

    def test_swing_matches_analytic_projection_away_from_half_pixels(self):
        advance = (-13, 9)
        rule = Stride(length=1, duty=0.375, height=5.5, phase=0.25, peak=0.5)
        grid = GridStride(advance, duty=rule.duty, height=rule.height, phase=rule.phase, peak=rule.peak)
        anchor = (1.375, -3.125)
        swing = (0.1875, -1.3125)
        for time in (-2.3125, 0.8125, 3.0625):
            with self.subTest(time=time):
                foot = rule.at(time)
                origin = tuple(x + v * time + d for x, v, d in zip(anchor, advance, swing))
                world = foot.project(origin, advance)
                self.assertTrue(all(abs(x - round(x)) < 0.49 for x in world))
                sample = grid.at(time, anchor, swing=swing)
                self.assertFalse(sample.foot.planted)
                self.assertEqual(sample.foot, foot)
                self.assertEqual(sample.world, tuple(round(x) for x in world))

    def test_rejects_invalid_parameters(self):
        grid = GridStride((5, -5), duty=0.5, height=1)
        for name, values in (
            ("advance", (None, (1,), (1, 2, 3), (1.0, 2), (1, True), (1, -1_000_001))),
            ("duty", (0, 1, True)),
            ("height", (-1, inf)),
            ("phase", (-0.01, 1)),
            ("peak", (-1, 1, nan)),
        ):
            for value in values:
                with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                    replace(grid, **{name: value})

    def test_rejects_invalid_times_anchors_and_swing(self):
        grid = GridStride((5, -5), duty=0.5, height=1)
        for time in (True, nan, -inf, 1e12 + 1):
            with self.subTest(time=time):
                with self.assertRaises(ValueError):
                    grid.root(time)
                with self.assertRaises(ValueError):
                    grid.at(time, (0, 0))
        for point in (None, (0,), (0, 1, 2), (False, 0), (0, nan), (0, 1e12 + 1)):
            with self.subTest(point=point):
                with self.assertRaises(ValueError):
                    grid.at(0, point)
                with self.assertRaises(ValueError):
                    grid.at(0.75, (0, 0), swing=point)

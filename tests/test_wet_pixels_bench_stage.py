"""Check timing and image comparisons for the stage benchmark."""

import unittest

from PIL import Image

from tools.bench_stage import cpu_summary, difference, slope_ms
from tools.verify_ranks import frame_error


class StageBenchTests(unittest.TestCase):
    def test_rank_error_includes_unchanged_pixels_and_uses_the_worst_channel(self):
        baseline = Image.new("RGB", (10, 10))
        after = baseline.copy()
        after.putpixel((8, 1), (6, 0, 9))
        after.putpixel((9, 2), (0, 3, 0))
        stats = frame_error(baseline, after)
        self.assertEqual(stats, {"changed": 2, "fraction": 0.02, "mean": 0.12, "p99": 3, "max": 9})

    def test_cpu_uses_all_frames_and_reports_the_slow_tail(self):
        samples = [1.0, 3.0] * 285 + [8.0] * 30
        summary = cpu_summary(samples)
        self.assertAlmostEqual(summary["mean_ms"], 2.3)
        self.assertEqual(summary["median_ms"], 3.0)
        self.assertEqual(summary["p99_ms"], 8.0)
        self.assertEqual(summary["max_ms"], 8.0)
        for bad in (samples[:-1], samples + [2], samples[:-1] + [-1], samples[:-1] + [float("inf")]):
            with self.assertRaises(ValueError):
                cpu_summary(bad)

    def test_slope_fits_one_median_per_viewport_count(self):
        samples = {
            4: [90.0, 22.0, 24.0, 3.0],
            1: [100.0, 10.0, 7.0],
            2: [19.0],
        }
        # The least-squares slope of (1, 10), (2, 19), (4, 23) is 4 ms per viewport.
        self.assertAlmostEqual(slope_ms(samples), 4.0)

    def test_slope_accepts_zero_and_preserves_a_decreasing_trend(self):
        self.assertAlmostEqual(slope_ms({1: [6.0], 3: [0.0]}), -3.0)

    def test_slope_rejects_fewer_than_two_viewport_counts(self):
        for samples in ({}, {1: [1.0, 2.0]}):
            with self.subTest(samples=samples), self.assertRaises(ValueError):
                slope_ms(samples)

    def test_slope_rejects_empty_or_invalid_timings(self):
        for times in ([], [2.0, 3.0, float("nan")], [2.0, 3.0, float("inf")], [2.0, 3.0, -1.0]):
            with self.subTest(times=times), self.assertRaises(ValueError):
                slope_ms({1: [1.0], 2: times})

    def test_difference_averages_peak_channel_errors_of_changed_rgb_pixels(self):
        before = Image.new("L", (3, 1), 20)
        after = Image.new("RGBA", (3, 1))
        after.putdata([(17, 24, 19, 255), (20, 20, 20, 0), (20, 21, 17, 255)])
        self.assertEqual(difference(before, after), {"changed": 2, "maximum": 4, "mean": 3.5})

    def test_difference_is_zero_for_equal_rgb_pixels(self):
        before = Image.new("RGBA", (1, 1), (12, 34, 56, 255))
        after = Image.new("RGBA", (1, 1), (12, 34, 56, 0))
        self.assertEqual(difference(before, after), {"changed": 0, "maximum": 0, "mean": 0})

    def test_difference_rejects_mismatched_sizes(self):
        with self.assertRaises(ValueError):
            difference(Image.new("RGB", (1, 3)), Image.new("RGB", (3, 1)))

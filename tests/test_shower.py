"""Verify the timing and contact geometry of a repeating shower."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.shower import Ledge, Shower


def _shower(ledges=(), **overrides):
    options = dict(left=0, right=8, top=0, bottom=8, count=1, period=2, vx=(0, 0), vy=(2, 2))
    options.update(overrides)
    return Shower(ledges, **options)


def _ordered(drops):
    return sorted(drops, key=lambda drop: (drop.index, drop.age))


class ShowerTests(unittest.TestCase):
    def assertPointAlmostEqual(self, point, expected):
        self.assertIsInstance(point, tuple)
        self.assertEqual(len(point), 2)
        for coordinate, expected_coordinate in zip(point, expected):
            self.assertAlmostEqual(coordinate, expected_coordinate)

    def test_seeded_tracks_keep_their_sampled_speeds(self):
        options = dict(count=16, period=1, vx=(-2, 1), vy=(1, 3))
        shower = _shower(seed=7, **options)
        samples = _ordered(shower.at(0.125))
        shower.at(-8.5)
        self.assertEqual(samples, _ordered(shower.at(0.125)))
        self.assertEqual(samples, _ordered(_shower(seed=7, **options).at(0.125)))
        self.assertNotEqual(samples, _ordered(_shower(seed=8, **options).at(0.125)))

        speeds = {}
        for drop in samples:
            if drop.age >= 0:
                continue
            vx = (drop.hit[0] - drop.head[0]) / -drop.age
            vy = (drop.hit[1] - drop.head[1]) / -drop.age
            start_x = drop.hit[0] - 8 * vx / vy
            with self.subTest(index=drop.index, age=drop.age):
                self.assertLessEqual(-2, vx)
                self.assertLessEqual(vx, 1)
                self.assertLessEqual(1, vy)
                self.assertLessEqual(vy, 3)
                self.assertLessEqual(0, start_x)
                self.assertLessEqual(start_x, 8)
                self.assertEqual(drop.hit[1], 8)
                self.assertIsNone(drop.tag)
                if drop.index in speeds:
                    self.assertPointAlmostEqual((vx, vy), speeds[drop.index])
                speeds[drop.index] = (vx, vy)

        self.assertEqual(set(speeds), set(range(options["count"])))
        self.assertGreater(len({round(vy, 6) for _, vy in speeds.values()}), 1)
        self.assertLess(min(vx for vx, _ in speeds.values()), 0)
        self.assertGreater(max(vx for vx, _ in speeds.values()), 0)

    def test_first_contact_follows_the_slanted_path(self):
        lower = Ledge(0, 8, 7, "lower")
        upper = Ledge(2, 5.5, 4, "upper")
        decoy = Ledge(0, 0.5, 2, "miss")
        shower = _shower((lower, upper, decoy), count=32, period=1, vx=(1, 1))

        seen = set()
        for drop in shower.at(0):
            if drop.age >= 0:
                continue
            start_x = drop.head[0] - drop.head[1] / 2
            with self.subTest(index=drop.index, age=drop.age):
                if start_x <= 3.5:
                    hit_y, tag = upper.y, upper.tag
                elif start_x <= 4.5:
                    hit_y, tag = lower.y, lower.tag
                else:
                    hit_y, tag = 8, None
                self.assertEqual(drop.tag, tag)
                self.assertPointAlmostEqual(drop.hit, (start_x + hit_y / 2, hit_y))
                seen.add(drop.tag)

        self.assertEqual(seen, {"upper", "lower", None})

    def test_ledge_includes_both_endpoints(self):
        x, _ = next(iter(_shower(seed=11).at(0))).hit
        ledge = Ledge(x, x, 6, "point")
        drops = tuple(_shower((ledge,), seed=11).at(0))

        self.assertTrue(drops)
        for drop in drops:
            self.assertEqual(drop.hit, (x, 6))
            self.assertEqual(drop.tag, "point")
        with self.assertRaises(AttributeError):
            ledge.y = 5
        with self.assertRaises(AttributeError):
            drops[0].age = 0

    def test_trail_clips_at_top_and_collapses_during_linger(self):
        vx, vy = -1.5, 2
        shower = _shower(top=1, bottom=9, vx=(vx, vx), vy=(vy, vy))
        falling = min(shower.at(0), key=lambda drop: drop.age)
        flight = 4
        contact = -falling.age
        birth = contact - flight
        start_x = falling.hit[0] - flight * vx

        for elapsed, tail_elapsed in ((0.125, 0), (0.375, 0.125)):
            with self.subTest(elapsed=elapsed):
                drops = shower.at(birth + elapsed, trail=0.25)
                drop = min(drops, key=lambda item: item.age)
                self.assertAlmostEqual(drop.age, elapsed - flight)
                self.assertPointAlmostEqual(drop.head, (start_x + elapsed * vx, 1 + elapsed * vy))
                self.assertPointAlmostEqual(drop.tail, (start_x + tail_elapsed * vx, 1 + tail_elapsed * vy))

        splashes = [drop for drop in shower.at(contact + 0.125, linger=0.25) if drop.age >= 0]
        self.assertEqual(len(splashes), 1)
        self.assertAlmostEqual(splashes[0].age, 0.125)
        self.assertEqual(splashes[0].head, falling.hit)
        self.assertEqual(splashes[0].tail, falling.hit)
        self.assertTrue(all(drop.age < 0 for drop in shower.at(contact + 0.375, linger=0.25)))
        self.assertTrue(all(drop.age < 0 for drop in shower.at(contact + 0.125, linger=0)))

    def test_period_repeats_across_zero_with_overlapping_copies(self):
        shower = _shower(bottom=5, period=1)
        reference = _ordered(shower.at(-0.25, linger=0.75))
        self.assertGreaterEqual(len(reference), 3)
        self.assertEqual({drop.index for drop in reference}, {0})
        for earlier, later in zip(reference, reference[1:]):
            self.assertAlmostEqual(later.age - earlier.age, 1)
        for seconds in (0.75, 4.75):
            with self.subTest(seconds=seconds):
                self.assertEqual(reference, _ordered(shower.at(seconds, linger=0.75)))

        before = min(shower.at(-0.001), key=lambda drop: abs(drop.age + 1.25))
        after = min(shower.at(0.001), key=lambda drop: abs(drop.age - before.age))
        self.assertLess(after.age, 0)
        self.assertAlmostEqual(after.age - before.age, 0.002)
        self.assertAlmostEqual(after.head[1] - before.head[1], 0.004)

    def test_rejects_invalid_ledges(self):
        for coordinates in ((2, 1, 0), (float("nan"), 1, 0), (0, float("inf"), 1), (0, 1, "2")):
            with self.subTest(coordinates=coordinates), self.assertRaises(ValueError):
                Ledge(*coordinates, tag="shelf")

    def test_rejects_invalid_shower_configurations(self):
        for overrides in (
            {"left": float("-inf")},
            {"right": 0},
            {"top": 9},
            {"bottom": float("nan")},
            {"count": 0},
            {"count": 1.0},
            {"count": True},
            {"period": 0},
            {"period": float("inf")},
            {"vx": (1, -1)},
            {"vx": (-1,)},
            {"vx": (0, float("nan"))},
            {"vy": (0, 1)},
            {"vy": (-2, -1)},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                _shower(**overrides)

    def test_rejects_invalid_sample_arguments(self):
        shower = _shower()
        for overrides in (
            {"seconds": float("nan")},
            {"seconds": float("inf")},
            {"trail": -0.1},
            {"trail": float("inf")},
            {"linger": -0.1},
            {"linger": float("nan")},
        ):
            options = {"seconds": 0, **overrides}
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                tuple(shower.at(**options))

from math import dist, pi, sin, tau

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.flexure import cane, lag, thread


class FlexureTests(unittest.TestCase):
    def test_bow_preserves_each_link_and_grip(self):
        for j in range(13):
            pole = cane((3, -2), pi / 2, 36.0, sweep=sin(j), segments=12, anchor=(j - 4, 24), reach=j * 2.0)
            self.assertEqual(pole.points[0], (3, -2))
            self.assertAlmostEqual(pole.points[1][0], 3.0)
            self.assertAlmostEqual(pole.points[1][1], 1.0)
            for a, b in zip(pole.points, pole.points[1:]):
                self.assertAlmostEqual(dist(a, b), 3.0)
            self.assertAlmostEqual(pole.miss, max(0.0, dist(pole.tip, (j - 4, 24)) - 2 * j))

    def test_reaches_and_relaxes_or_discloses_deficit(self):
        loose = cane((0, 0), 0, 100.0, anchor=(101.0, -1.0), reach=20.0)
        self.assertEqual(loose.bend, 0.0)
        self.assertAlmostEqual(loose.tip[0], 100.0)
        self.assertEqual(loose.miss, 0.0)
        for sign in (-1, 1):
            target = 99.0, 40.0 * sign
            taut = cane((0, 0), 0, 100.0, anchor=target, reach=25.0)
            self.assertAlmostEqual(dist(taut.tip, target), 25.0)
            self.assertGreater(sign * taut.bend, 0.0)
            short = cane((0, 0), 0, 100.0, anchor=target, reach=1.0, limit=0.12)
            self.assertGreater(short.miss, 20.0)
            self.assertAlmostEqual(short.bend, 0.12 * sign)

    def test_short_thread_pulls_straight_and_reports_exact_ends(self):
        pts = thread((1, 2), (4, 6), 4.0, segments=5)
        self.assertEqual(pts[0], (1, 2))
        self.assertEqual(pts[-1], (4, 6))
        for x, y in zip(pts, pts[1:]):
            self.assertAlmostEqual(dist(x, y), 1.0)

    def test_arc_length_even_for_plumb_and_coincident_anchors(self):
        for direction in ((1.0, 1.0), (0.0, 1.0), (-5.0, 0.0)):
            for b in ((5.0, 6.0), (0.0, 8.0), (0.0, 0.0)):
                for n in (3, 15, 32):
                    pts = thread((0.0, 0.0), b, 24.0, down=direction, segments=n)
                    self.assertEqual(len(pts), n + 1)
                    self.assertAlmostEqual(sum(dist(a, c) for a, c in zip(pts, pts[1:])), 24.0, places=6)

    def test_lag_has_no_precession_at_rest_and_respects_period(self):
        self.assertEqual(lag(lambda t: 66.0, 3.7, 2.0, 4.0), 0.0)

        def a(t):
            return sin(t * tau / 3)

        self.assertAlmostEqual(lag(a, -0.42, 3.0, 4.0), lag(a, 2.58, 3.0, 4.0))
        self.assertLess(lag(a, 0.0, 2.0, 8.0), 0.0)
        for n in (16, 32):
            self.assertAlmostEqual(
                lag(a, 0.34, 2.0, 8.0, samples=n), lag(a, 0.34, 2.0, 8.0, samples=256), delta=0.0011
            )

    def test_malformed_geometry(self):
        with self.assertRaises(ValueError):
            thread((0, 0), (1, 1), 2.0, down=(0.0, 0.0))
        with self.assertRaises(ValueError):
            thread((0, 0), (1, 1), 2.0, segments=1)
        with self.assertRaises(ValueError):
            cane((0.0, 0.0), 0.0, -1.0)
        with self.assertRaises(ValueError):
            lag(lambda t: 0.0, 1.0, 0.0, 1.0)

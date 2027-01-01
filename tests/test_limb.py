from math import dist, pi, sin

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.limb import Cycle, Surface, exposures, joint, scatter, streamer


class LimbTests(unittest.TestCase):
    def test_exact_reach_and_rolling_about_the_contact_axis(self):
        a, b = (2.0, 4.0), (8.0, -4.0)
        q = joint(a, b, 13.0, 8.0, 1)
        self.assertAlmostEqual(q.miss, 0.0)
        self.assertAlmostEqual(dist(q.tip, b), 0.0)
        self.assertAlmostEqual(dist(q.root, q.joint), 13.0)
        self.assertAlmostEqual(dist(q.joint, q.tip), 8.0)
        self.assertAlmostEqual(dist(q.rolled(-1).joint, joint(a, b, 13.0, 8.0, -1).joint), 0.0)
        edge = q.rolled(0.0)
        x, y = edge.joint
        self.assertAlmostEqual(8 * (x - 2) + 6 * (y - 4), 0.0)
        self.assertEqual(q.tip, edge.tip)
        self.assertEqual(q.root, edge.root)

    def test_too_near_too_far_and_coincident(self):
        for p, a, b, extra in [((0, 0), 4, 4, 0), ((0, 0), 8, 3, 5), ((1, 0), 3, 9, 5), ((6, 8), 2, 3, 5)]:
            k = joint((0, 0), p, a, b)
            self.assertAlmostEqual(k.miss, extra)
            self.assertAlmostEqual(dist(k.joint, k.root), a)
            self.assertAlmostEqual(dist(k.joint, k.tip), b)
            self.assertAlmostEqual(dist(k.tip, p), extra)

    def test_seek_across_offzero_first_pose(self):
        c = Cycle([[0.12, -4.0, 2.0], [0.63, 2.0, 5.0], [1.42, 8.0, -9.0]], period=2.1, tension=0.6)
        for t, x, y in c.rows:
            self.assertAlmostEqual(dist(c.at(t), (x, y)), 0.0)
            self.assertAlmostEqual(dist(c.at(t + 2.1), (x, y)), 0.0)
            h = 0.00001
            for i, origin in enumerate((x, y)):
                left = (origin - c.at(t - h)[i]) / h
                right = (c.at(t + h)[i] - origin) / h
                self.assertAlmostEqual(left, right, delta=0.003)
        self.assertAlmostEqual(dist(c.at(-0.03), c.at(2.07)), 0.0)

    def test_exposures_hit_boundaries_and_loop_seam(self):
        times, holds = exposures([(-0.18, 0.0, 24), (0.0, 0.965, 60), (0.965, 4.14, 21.0)])
        self.assertAlmostEqual(times[0], -0.18)
        self.assertIn(0.965, times)
        self.assertEqual(sum(holds), 4320)
        for t, q, n in zip(times, times[1:] + [4.14], holds):
            self.assertEqual(round(1000 * (q - t)), n)
            self.assertGreater(n, 0)

    def test_constant_length_during_a_turn(self):
        def tie(t):
            return 15.0 * sin(t * pi), 6.0 * sin(t * pi * 4)

        for t in (0.0, 0.13, 0.37, 0.45, 0.87, 1.56, 2.1):
            scarf = streamer(tie, t, 23.0, segments=15, flow=(-34.0, 21.0))
            self.assertEqual(scarf[0], tie(t))
            for a, b in zip(scarf, scarf[1:]):
                self.assertAlmostEqual(dist(a, b), 23.0 / 15)
            for a, b in zip(scarf, streamer(tie, t + 2.0, 23.0, segments=15, flow=(-34.0, 21.0))):
                self.assertLess(dist(a, b), 1.0e-7)
        self.assertEqual(
            streamer(lambda t: (3.0, 5.0), 0.0, 9.0, segments=3, flow=(0.0, 0.0)),
            [(3.0, 5.0), (3.0, 8.0), (3.0, 11.0), (3.0, 14.0)],
        )

    def test_a_chip_can_clear_a_board_on_the_second_impact(self):
        plank = Surface(-3.0, 3.0, 3.0, "plank", 0.5, 0.1)
        pool = Surface(-10.0, 10.0, 10.0, "pool")
        first, second = scatter((0.0, -2.0), (2.0, 0.0), 10.0, [pool, plank], rest=0.0)
        self.assertEqual(first.landing, plank)
        self.assertEqual(first.contact, (2.0, 3.0))
        self.assertEqual(first.position(4.0), first.contact)
        self.assertEqual(second.position(0.0), first.contact)
        self.assertEqual(second.landing, pool)
        self.assertEqual(second.velocity, (1.8, -5.0))
        self.assertAlmostEqual(dist(second.contact, second.position(second.end)), 0.0)
        self.assertGreater(second.contact[0], 3.0)

    def test_bad_geometry(self):
        with self.assertRaises(ValueError):
            exposures([(0, 1, 25), (2, 3, 25)])
        with self.assertRaises(ValueError):
            Cycle([(0, 2.0), (0.1, 2.0, 3.0)])
        with self.assertRaises(ValueError):
            Cycle([(0, 0.0), (0, 1.0)])
        with self.assertRaises(ValueError):
            joint((0, 0), (1, 1), 2.0, 2.0).rolled(1.03)
        with self.assertRaises(ValueError):
            scatter((0, 0), (1, 0), 9.0, [])

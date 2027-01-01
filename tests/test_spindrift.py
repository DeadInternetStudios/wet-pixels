from math import dist

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.spindrift import Crown


class SpindriftTests(unittest.TestCase):
    def test_return_contacts_and_unbroken_apex(self):
        crown = Crown((4.0, 9.0), 4.0, 38.0, 107.0, 410.0, drift=(1.0, -3.0), seed=181)
        for i, (r, hit) in enumerate(zip(crown.ribs, crown.impacts)):
            self.assertAlmostEqual(hit.time, 2.0 * r.lift / 410.0)
            self.assertIsNone(crown.sample(hit.time)[i])
            before = crown.sample(hit.time - 1.0e-7)[i]
            self.assertLess(dist(before.top, hit.point), 0.0001)
            self.assertEqual(before.strength, 0.0)
            t = hit.time * 0.5
            top = crown.sample(t)[i].top
            a = crown.sample(0.0)[i]
            self.assertAlmostEqual(top[0], 0.5 * (hit.point[0] + a.top[0]))
            self.assertAlmostEqual(top[1], 0.5 * (hit.point[1] + a.top[1]) - 0.5 * r.lift**2 / 410.0)
            self.assertEqual(a.previous, a.top)
            self.assertEqual(a.strength, 1.0)

    def test_time_and_shutter(self):
        c = Crown((0.0, 0.0), 2.0, 28.0, 87.0, 245.0, rays=13)
        self.assertEqual(c.sample(-1.0), (None,) * 13)
        self.assertEqual(c.sample(77.0), (None,) * 13)
        for a, b in zip(c.sample(0.06, shutter=0.04), c.sample(0.02)):
            self.assertAlmostEqual(dist(a.previous, b.top), 0.0)
            self.assertLessEqual(a.strength, b.strength)

    def test_projection_and_seed(self):
        def build(pitch):
            return Crown((-8.0, 3.0), 4.0, 22.0, 67.0, 300.0, seed=890, pitch=pitch)

        self.assertEqual(build(0.0).impacts, build(0.0).impacts)
        for a, b in zip(build(0.0).impacts, build(0.49).impacts):
            self.assertEqual(a.point[0], b.point[0])
            self.assertEqual(a.point[1], 3.0)
            self.assertEqual(a.time, b.time)
            self.assertEqual(a.speed, b.speed)

    def test_bad_arguments(self):
        for errors in (dict(pitch=1.5), dict(seed=0.2), dict(drift=(2.0,)), dict(rays=True), dict(rays=0)):
            with self.assertRaises(ValueError):
                Crown((1.0, 1.0), 0.0, 44.0, 91.0, 213.0, **errors)

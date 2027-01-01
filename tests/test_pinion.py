from math import dist, hypot

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.pinion import View, Pinion


class PinionTests(unittest.TestCase):
    def test_joints_and_camera_are_rigid_in_space(self):
        rig = Pinion(6.0, 8.5, 9.0, feathers=11)
        view = View(yaw=-1.42, pitch=0.16, look_down=0.66, roll=0.84)
        for side in (-1, 1):
            wing = rig.extend((3.0, -4.0, 2.0), side, (-0.76, 0.17, 0.83), (-0.38, 0.35, 0.82), curl=0.8)
            self.assertEqual(len(wing.primaries), 11)
            self.assertEqual(wing.primaries[0], wing.tip)
            joints = wing.root, wing.elbow, wing.wrist, wing.tip
            for a, b, n in zip(joints, joints[1:], (6.0, 8.5, 9.0)):
                self.assertAlmostEqual(dist(a, b), n)
                self.assertAlmostEqual(dist(view(a), view(b)), n)
                self.assertLessEqual(dist(view.plane(a), view.plane(b)), n + 0.0000001)
                self.assertAlmostEqual(hypot(*a), hypot(*view(a)))

    def test_mirrored_feathers_with_no_view_rotation(self):
        def wing(d):
            return Pinion(5.0, 3.0, 7.0).extend(
                (2.0, 1.0, d * 3.0), d, (1.0, 0.75, 0.34), (0.4, -0.14, 0.36), fan=0.82
            )

        a, b = wing(-1), wing(1)
        for p, q in zip(a.primaries, b.primaries):
            self.assertEqual(p[:2], q[:2])
            self.assertEqual(p[2], -q[2])
        self.assertAlmostEqual(dist(a.wrist, a.primaries[-1]), 0.59 * 7)

    def test_invalid_fan(self):
        with self.assertRaises(ValueError):
            Pinion(-1.0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            Pinion(2.0, 2.0, 2.0, feathers=1)
        with self.assertRaises(ValueError):
            Pinion(2.0, 2.0, 2.0).extend((0.0, 0.0, 0.0), 0, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0))

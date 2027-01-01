from dataclasses import replace
from math import dist, inf, nan
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.pinion import Pinion, Wing
from wet_pixels.quills import comb


def stroke(side=1, offset=(0.0, 0.0, 0.0)):
    rig = Pinion(6.0, 8.5, 9.0, feathers=5)
    x, y, z = offset
    current = rig.extend((3.0 + x, y - 4.0, 2.0 * side + z), side, (-0.3, 0.4, 0.8), (0.2, 0.3, 0.5))
    previous = rig.extend((2.0 + x, y - 3.0, 2.0 * side + z), side, (-0.8, -0.5, -0.4), (0.1, 0.2, 0.4))
    return current, previous


class QuillsTests(unittest.TestCase):
    def test_curved_shafts_keep_their_roots_and_link_lengths(self):
        wing, previous = stroke()
        fan = comb(wing, previous, secondaries=4, segments=8)
        rest = comb(wing, wing, secondaries=4, segments=8)
        self.assertEqual(len(fan.outer), len(wing.primaries))
        self.assertEqual(len(fan.inner), 4)

        for path, tip in zip(fan.outer, wing.primaries, strict=True):
            self.assertEqual(path[0], wing.wrist)
            self.assertGreater(dist(path[-1], tip), 0.001)
            self.assert_link_lengths(path, dist(wing.wrist, tip))

        for index, (path, straight) in enumerate(zip(fan.inner, rest.inner, strict=True), start=1):
            fraction = index / 4
            anchor = tuple((1.0 - fraction) * a + fraction * b for a, b in zip(wing.wrist, wing.elbow))
            self.assertLess(dist(path[0], anchor), 1e-12)
            self.assertGreater(dist(path[-1], straight[-1]), 0.001)
            self.assert_link_lengths(path, dist(straight[0], straight[-1]))

    def assert_link_lengths(self, path, length):
        self.assertEqual(len(path), 9)
        for a, b in zip(path, path[1:]):
            self.assertAlmostEqual(dist(a, b), length / 8, places=12)

    def test_translating_the_poses_preserves_the_shaft_shapes(self):
        wing, previous = stroke()
        baseline = comb(wing, previous)
        offset = (10.0, -6.0, 3.0)
        moved_wing, moved_previous = stroke(offset=offset)
        moved = comb(moved_wing, moved_previous)
        for original, shifted in zip(
            baseline.outer + baseline.inner, moved.outer + moved.inner, strict=True
        ):
            for point, moved_point in zip(original, shifted, strict=True):
                expected = tuple(value + delta for value, delta in zip(point, offset))
                self.assertLess(dist(moved_point, expected), 1e-12)

    def test_mirrored_poses_mirror_every_station(self):
        near = comb(*stroke(side=1))
        far = comb(*stroke(side=-1))
        for original, reflected in zip(near.outer + near.inner, far.outer + far.inner, strict=True):
            for (x, y, z), point in zip(original, reflected, strict=True):
                self.assertLess(dist(point, (x, y, -z)), 1e-12)

    def test_identical_pose_and_zero_lag_produce_straight_shafts(self):
        wing = Wing(
            (-5.0, 2.0, 1.0),
            (-3.0, 2.0, 1.0),
            (1.0, 2.0, 1.0),
            (5.0, 2.0, 1.0),
            ((5.0, 2.0, 1.0), (1.0, 6.0, 1.0)),
        )
        previous = replace(wing, tip=(1.0, 2.0, 5.0), primaries=((1.0, 2.0, 5.0), (-3.0, 2.0, 1.0)))
        expected = (
            tuple((1.0 + i, 2.0, 1.0) for i in range(5)),
            tuple((1.0, 2.0 + i, 1.0) for i in range(5)),
        )
        rest = comb(wing, wing, segments=4)
        no_lag = comb(wing, previous, lag=0.0, segments=4)
        self.assertEqual(rest.outer, expected)
        self.assertEqual(no_lag.outer, expected)
        self.assertEqual(comb(wing, wing, secondaries=0).inner, ())
        for straight, path in zip(rest.inner, no_lag.inner, strict=True):
            start, end = straight[0], straight[-1]
            for index, (still, moving) in enumerate(zip(straight, path, strict=True)):
                expected_point = tuple(a + (b - a) * index / 4 for a, b in zip(start, end))
                self.assertLess(dist(still, expected_point), 1e-12)
                self.assertLess(dist(moving, expected_point), 1e-12)

    def test_rejects_invalid_wings(self):
        wing, previous = stroke()
        one_primary = replace(wing, primaries=(wing.tip,))
        opposite = tuple(2 * a - b for a, b in zip(wing.wrist, wing.primaries[0]))
        invalid = {
            "missing wing": (None, previous),
            "different primary counts": (one_primary, previous),
            "too few primaries": (one_primary, one_primary),
            "nonfinite station": (wing, replace(previous, tip=(nan, 0.0, 0.0))),
            "non-3D station": (replace(wing, elbow=(0.0, 0.0)), previous),
            "zero-length shaft": (replace(wing, primaries=(wing.wrist,) + wing.primaries[1:]), previous),
            "half turn": (wing, replace(wing, primaries=(opposite,) + wing.primaries[1:])),
        }
        for label, (current, old) in invalid.items():
            with self.subTest(case=label), self.assertRaises(ValueError):
                comb(current, old)

    def test_rejects_invalid_options(self):
        wing, previous = stroke()
        invalid = {
            "segments": (0, 129, True, 2.5),
            "secondaries": (-1, 65, False, 2.5),
            "lag": (-0.1, 1.1, inf, nan),
        }
        for option, values in invalid.items():
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    comb(wing, previous, **{option: value})

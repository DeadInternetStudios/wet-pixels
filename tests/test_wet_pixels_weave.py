"""An opening order shared by all poses, even when the path to ink changes."""

import itertools
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.hinge import Hinge, Tilt
from wet_pixels.wick import Wick


def crossing():
    # A..B      A..B
    # .C..  ->  ..C.
    a = Image.new("L", (4, 2))
    b = a.copy()
    ImageDraw.Draw(b).point([(0, 0), (3, 0), (1, 1)], fill=255)
    arm = Hinge(Image.new("RGBA", b.size), degrees=1)
    w, h = arm.size
    shear = tuple(int(i > arm.margin) for i in range(h))
    arm.turns = {0: arm.turns[0], 1: Tilt(shear, (0,) * w, (0,) * h)}
    return a, b, arm


def field(a, b, c):
    return Image.frombytes("L", (4, 2), bytes((a, 0, 0, b, 0, c, 0, 0)))


class WeaveTest(unittest.TestCase):
    def test_pivot_uses_two_different_parents(self):
        a, b, h = crossing()
        normal = Wick(a, b, slope=3, guide=field(8, 20, 11))
        plan = Wick(a, b, slope=3, guide=field(8, 20, 11), hinge=h)
        self.assertEqual(normal.error, 0)
        self.assertEqual(plan.poses, 2)
        self.assertEqual(plan.max_slope, 127)
        self.assertEqual(plan.path((1, 1)), ((1, 1), (0, 0)))
        self.assertEqual(plan.error, 8)
        out = plan.texture().getchannel("R")
        t = out.getpixel((1, 1))
        self.assertGreaterEqual(t, out.getpixel((0, 0)) + 3)
        self.assertGreaterEqual(t, out.getpixel((3, 0)) + 6)
        self.assertEqual(list(plan.automatic), [(0, 0), (3, 0)])
        self.assertEqual(plan.mask(0), a)
        self.assertEqual(plan.mask(255), b)
        with self.assertRaisesRegex(ValueError, "127"):
            Wick(a, b, slope=128, hinge=h)

    def test_brute_force_minimax_over_both_poses(self):
        a, b, h = crossing()
        for k in (0, 1, 2):
            for x, y, z in itertools.product((0, 4, 8), repeat=3):
                best = min(
                    max(abs(s - x), abs(t - y), abs(u - z))
                    for s in range(1, 9)
                    for t in range(1, 9)
                    for u in range(max(s + k, t + 2 * k), 9 + 2 * k)
                )
                p = Wick(a, b, hinge=h, slope=k, seeds=((0, 0), (3, 0)), guide=field(x, y, z))
                tex = p.texture().getchannel("R")
                points = ((0, 0), (3, 0), (1, 1))
                worst = max(abs(tex.getpixel(q) - target) for q, target in zip(points, (x, y, z)))
                self.assertEqual((p.error, worst), (best, best), (x, y, z, k))

    def test_guard_accounts_for_missing_parent_in_a_later_pose(self):
        a, b, h = crossing()
        p = Wick(a, b, slope=3, hinge=h)
        hard = field(255, 0, 255)
        self.assertEqual(p.check(hard).breaks, 1)
        self.assertEqual(p.mask(hard).getpixel((1, 1)), 255)
        self.assertEqual(p.mask(hard, guard=True), field(255, 0, 0))
        for t in range(5, 253):
            f = field(t - 3, t - 5, t)
            self.assertEqual(p.check(f).breaks, 0)
            self.assertEqual(p.mask(f, guard=True), p.mask(f))

    def test_impossible_and_misaligned_turns_fail_explicitly(self):
        a, b, h = crossing()
        b.putpixel((3, 0), 0)
        with self.assertRaisesRegex(ValueError, "support"):
            Wick(a, b, hinge=h)
        with self.assertRaisesRegex(ValueError, "registered"):
            Wick(a, b, hinge=Hinge(Image.new("RGBA", (1, 1))))
        plan = Wick(a, b, hinge=h, seeds=[(0, 0), (1, 1)])
        self.assertEqual(plan.max_slope, 255)
        self.assertEqual(plan.depth, 0)
        fixed = Wick(b, b, hinge=h)
        self.assertEqual(fixed.changes, 0)
        self.assertEqual(fixed.mask(0), b)

    def test_permanent_ink_as_a_different_anchor_in_each_pose(self):
        a, b, h = crossing()
        a = b.copy()
        a.putpixel((1, 1), 0)
        p = Wick(a, b, hinge=h, slope=255, guide=field(217, 215, 255))
        self.assertEqual(p.error, 0)
        self.assertEqual(p.path((1, 1)), ((1, 1),))
        self.assertEqual(p.mask(254), a)
        self.assertEqual(p.mask(255), b)

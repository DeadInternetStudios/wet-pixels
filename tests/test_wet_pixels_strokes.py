"""Audit source identities independently of the visible island count."""

from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.hinge import Hinge, Tilt
from wet_pixels.strokes import labels, seam_costs, survey


def example():
    # A thin diagonal on the left and two separate marks on the right. One
    # row step causes a split and a join simultaneously. The count stays three.
    size = 10, 4
    m = Image.new("L", size)
    ImageDraw.Draw(m).point([(0, 1), (1, 2), (9, 1), (7, 2)], fill=255)
    arm = Hinge(Image.new("RGBA", size), degrees=1)
    w, h = arm.size
    rest = arm.turns[0]
    dx = tuple(int(i >= arm.margin + 2) for i in range(h))
    arm.turns = {0: rest, 1: Tilt(dx, (0,) * w, (0,) * h)}
    return arm, m


class StrokesTest(unittest.TestCase):
    def test_simultaneous_split_and_join(self):
        arm, mask = example()
        facts = survey(arm, mask)
        self.assertFalse(facts.intact)
        self.assertEqual(facts.components, 3)
        still, step = facts.frames
        self.assertEqual(still.splits + still.joins, 0)
        self.assertEqual((step.splits, step.detached, step.joins), (1, 1, 1))
        self.assertEqual(step.first_split, (1, 2))
        self.assertEqual(set(step.first_join), {(9, 1), (7, 2)})
        self.assertFalse(facts.suggestions)

    def test_stitch_is_a_source_pixel_and_keeps_strokes_apart(self):
        arm, mask = example()
        facts = survey(arm, mask, suggest=True)
        self.assertEqual(len(facts.suggestions), 1)
        p = facts.suggestions[0]
        self.assertIn(p, {(0, 2), (1, 1)})
        self.assertEqual(mask.getpixel(p), 0)
        mask.putpixel(p, 255)
        after = survey(arm, mask, suggest=True)
        self.assertEqual(after.components, 3)
        self.assertEqual(after.frames[1].splits, 0)
        self.assertEqual(after.frames[1].joins, 1)
        self.assertFalse(after.suggestions)

    def test_steps_direction_and_bit_packing(self):
        _, mask = example()
        for border in (1, 3, 5, 6, 8, 29):
            groups = labels(mask, mask.size, border)
            self.assertEqual(sum(seam_costs(groups, 1)), 8 + 40)
            self.assertEqual(sum(seam_costs(groups, -1)), 0)
            flip = groups.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            self.assertEqual(seam_costs(groups, 1), seam_costs(flip, -1))

    def test_empty_and_bad_masks(self):
        arm, m = example()
        blank = Image.new("L", m.size)
        data = survey(arm, blank, suggest=True)
        self.assertTrue(data.intact)
        self.assertEqual(data.components, 0)
        self.assertFalse(data.suggestions)
        for mask in ("ink", m.convert("RGB"), Image.new("L", m.size, 1), Image.new("L", (4, 10))):
            with self.assertRaises(ValueError):
                survey(arm, mask)
            with self.assertRaises(ValueError):
                Hinge(Image.new("RGBA", m.size), protect=mask)

    def test_protected_rigid_round_trip(self):
        im = Image.new("RGBA", (30, 30))
        pen = ImageDraw.Draw(im)
        pen.line([(2, 1), (25, 24), (28, 17)], "#ffbb55")
        pen.line([(0, 2), (23, 25)], "#aaaaee")
        mask = im.getchannel("A")
        h = Hinge(im, (22, 21), protect=mask, degrees=8)
        m = h.pad(im)
        for tilt in h.turns.values():
            self.assertEqual(tilt.paint(tilt.paint(m), undo=True), m)
        facts = survey(h, mask, suggest=True)
        for p in facts.suggestions:
            self.assertEqual(mask.getpixel(p), 0)
            mask.putpixel(p, 255)
        after = survey(h, mask)
        self.assertEqual(facts.components, after.components)
        for f, g in zip(facts.frames, after.frames):
            self.assertLessEqual(g.splits, f.splits)
            self.assertEqual(f.joins, g.joins)

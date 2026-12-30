"""One-to-one copies, contact failures and separate timings for a shared part."""

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.blocking import block


class BlockingTests(unittest.TestCase):
    def setUp(self):
        self.views = Drawing(7, 4, count=3, clip="toe")
        for i, shift in enumerate((0, -1, 1)):
            self.views.frames[i].sockets = {"root": (3, 0), "foot": (3 + shift, 3)}
            self.views.cel(i=i).line("#aaeede", (3, 0), (3 + shift, 3))
            self.views.cel(i=i).dot("#e87332", (3 + shift, 3))

    def pattern(self, offsets, y=0, loop=True):
        doc = Drawing(96, 10, count=len(offsets), loop=loop)
        for i, (cue, shift) in enumerate(zip(doc.frames, offsets)):
            cue.sockets = {"root": (10 + i, y), "foot": (10 + i + shift, y + 3)}
        return doc

    def test_exact_pixel_identity_and_poses_with_no_blending(self):
        line = block(self.views, self.pattern([0, 1, -1]), pin="root", limits={"foot": 0})
        self.assertEqual([x.frame for x in line], [0, 2, 1])
        for i, pos in enumerate(line):
            canvas = Image.new("RGBA", (22, 10))
            pos.stamp(canvas)
            x, y = pos.origin
            self.assertEqual(
                canvas.crop((x, y, x + 7, y + 4)).tobytes(), self.views.flatten(pos.frame).tobytes()
            )
            self.assertEqual(canvas.getpixel(pos.point("foot")), (232, 115, 50, 255))
            self.assertEqual(pos.point("root"), (10 + i, 0))

    def test_exposure_time_and_hard_requirement(self):
        doc = self.pattern([0, 0, 1, 0, 0])

        def solve():
            return [x.frame for x in block(self.views, doc, pin="root", limits={"foot": 1}, change=65)]

        self.assertEqual(solve(), [0] * 5)
        doc.frames[2].ms = 140
        self.assertEqual(solve(), [0, 0, 2, 0, 0])
        doc.frames[2].ms = 1
        self.assertEqual(block(self.views, doc, pin="root", limits={"foot": 0})[2].frame, 2)
        forced = block(self.views, doc, pin="root", limits={"foot": 2}, allowed=[[0], [0], [1], [0], [0]])
        self.assertEqual(forced[2].frame, 1)

    def test_request_a_new_drawing_instead_of_stretching(self):
        doc = self.pattern([0, 1, 3, 0])
        with self.assertRaisesRegex(
            ValueError, r"Missing view on cel 2 .*toe cel 2 misses foot \(-2, \+0\) px"
        ):
            block(self.views, doc, pin="root", limits={"foot": 1})

    def test_one_model_nine_independent_feet(self):
        doc = self.pattern([0] * 9)
        original = self.views.fingerprint()
        stage = [Image.new("RGBA", (96, 8)) for _ in range(9)]
        for leg in range(9):
            for i, cue in enumerate(doc.frames):
                x = 5 + leg * 10
                cue.sockets = {"foot": (x, 6), "root": (x + (i + leg) % 3 - 1, 3)}
            line = block(self.views, doc, pin="foot", limits={"root": 0})
            for im, pos in zip(stage, line):
                pos.stamp(im)
        for im in stage:
            self.assertEqual([x for x in range(96) if im.getpixel((x, 6))[3]], list(range(5, 96, 10))[:9])
            self.assertEqual(im.getchannel("A").histogram()[255], 36)
        self.assertEqual(self.views.fingerprint(), original)

    def test_invalid_or_incomplete_constraints(self):
        doc = self.pattern([0, 0])
        for kwargs in (
            {"limits": {"root": 2}},
            {"limits": {"foot": True}},
            {"limits": {"foot": -1}},
            {"limits": {"heel": 1}},
            {"limits": {}, "allowed": [[0]]},
            {"limits": {}, "allowed": [[0], []]},
            {"limits": {}, "allowed": [[0], [3]]},
            {"limits": {}, "change": -1},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                block(self.views, doc, pin="root", **kwargs)

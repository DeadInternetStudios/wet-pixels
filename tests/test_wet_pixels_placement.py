"""Attachment coordinates, contact drift and clipping policy."""

from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, place


class PlacementTest(unittest.TestCase):
    def setUp(self):
        self.body = Drawing(5, 6, count=2, pivot=(2, 6), clip="wind")
        for i in [0, 1]:
            self.body.frames[i].sockets = {"hand": [4, 3], "toe": [3, 5]}
            self.body.frames[i].contacts["toe"] = [1 + i, 5]
        self.tool = Drawing(5, 2, pivot=(1, 0), clip="lever")
        self.tool.frames[0].sockets = {"jaw": [4, 1]}
        self.tool.cel().line("#cc8822", (1, 0), (4, 0), (4, 1))

    def test_events_follow_edited_exposures(self):
        self.body.frames[0].events = ["strike"]
        self.body.frames[1].events = ["strike", "stop"]
        self.body.insert(1, ms=17, copy_from=0)
        self.body.frames[0].ms = 40
        self.assertEqual([ms for ms, _ in self.body.timeline()], [0, 40, 57])
        self.assertEqual(self.body.event_ms("strike"), 0)
        self.assertEqual(self.body.event_ms("strike", 1), 57)
        self.assertEqual(self.body.event_ms("stop"), 57)
        with self.assertRaises(ValueError):
            self.body.event_ms("strike", 2)
        with self.assertRaises(ValueError):
            self.body.event_ms("absent")
        with self.assertRaises(ValueError):
            self.body.event_ms("strike", -1)

    def test_connected_marks_and_signed_errors(self):
        for i in [0, 1]:
            stance = place(self.body, i, at=(22, 16))
            self.assertEqual(stance.origin, (20, 10))
            self.assertEqual(stance.point("toe"), (23, 15))
            self.assertEqual(stance.point("contact:toe"), (21 + i, 15))
            tip = place(self.tool, at=stance.point("hand"))
            self.assertEqual(tip.point("jaw"), (27, 14))
            self.assertEqual(tip.origin, place(self.tool, pin="jaw", at=(27, 14)).origin)
        with self.assertRaisesRegex(ValueError, r"wind cel 1 contact:toe .*Drift \(\+1, -2\) px"):
            stance.require("contact:toe", (21, 17))
        with self.assertRaisesRegex(ValueError, "No 'missing'"):
            place(self.tool, at=(0, 0), pin="missing")

    def test_refuse_paint_loss_but_accept_empty_margins_and_crops(self):
        image = Image.new("RGBA", (4, 2))
        place(self.tool, at=(0, 0)).stamp(image)
        self.assertEqual(image.tobytes(), self.tool.flatten().crop((1, 0, 5, 2)).tobytes())
        before = image.tobytes()
        unsafe = place(self.tool, at=(-2, 1))
        with self.assertRaisesRegex(ValueError, "would clip"):
            unsafe.stamp(image)
        self.assertEqual(image.tobytes(), before)
        unsafe.stamp(image, clip=True)
        self.assertEqual(image.getpixel((1, 1)), (204, 136, 34, 255))
        self.assertEqual(image.getpixel((2, 1)), (0, 0, 0, 0))

    def test_use_original_layer_without_flattening(self):
        self.tool.add_layer("mask", "mask")
        self.tool.cel("mask").dot("#618aba80", (2, 1))
        image = Image.new("RGBA", (3, 2))
        place(self.tool, at=(0, 0), pin=None).stamp(image, layer="mask")
        self.assertEqual(image.getbbox(), (2, 1, 3, 2))
        self.assertEqual(image.getpixel((2, 1)), (97, 138, 186, 128))
        self.assertEqual(self.tool.cel("ink").image.getbbox(), (1, 0, 5, 2))
        with self.assertRaises(ValueError):
            place(self.tool, at=(1.1, 2))
        with self.assertRaises(ValueError):
            place(self.tool, at=(3, 2)).stamp(image.convert("RGB"))

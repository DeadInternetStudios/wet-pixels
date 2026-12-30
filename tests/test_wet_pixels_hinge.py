"""Reversible, registered rigid motion, including transparent data."""

from collections import Counter
import itertools
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, place
from wet_pixels.hinge import Hinge


class HingeTest(unittest.TestCase):
    def setUp(self):
        self.base = Image.new("RGBA", (16, 23))
        pen = ImageDraw.Draw(self.base)
        pen.polygon([(1, 0), (12, 0), (15, 5), (11, 13), (6, 22), (2, 20)], "#a14851")
        pen.line([(7, 0), (5, 6), (7, 22)], "#eaa459")
        self.arm = Hinge(self.base, (7, 2), degrees=15)

    def test_round_trip_on_unrelated_bytes_with_full_coverage(self):
        data = Image.new("RGBA", self.base.size)
        data.putdata(
            [(x, y, (x + y) * 3, (x * y) % 256) for y in range(data.height) for x in range(data.width)]
        )
        frame = self.arm.pad(data)
        for degrees, pose in self.arm.turns.items():
            shifted = pose.paint(frame)
            self.assertEqual(pose.turn(self.arm.center), self.arm.center)
            self.assertEqual(frame.tobytes(), pose.paint(shifted, undo=True).tobytes(), degrees)
            self.assertEqual(Counter(frame.getcolors(4096)), Counter(shifted.getcolors(4096)))
        self.assertEqual(frame.tobytes(), self.arm.turns[0].paint(frame).tobytes())

    def test_all_pixels_including_corners_and_offsets_texture(self):
        offsets = self.arm.texture()
        m = self.arm.margin
        for row, (_, pose) in enumerate(sorted(self.arm.turns.items())):
            seen = set()
            for u, v in itertools.product(range(m, m + 16), range(m, m + 23)):
                p = (u, v)
                q = x, y = pose.turn(p)
                self.assertNotIn(q, seen)
                seen.add(q)
                self.assertEqual(pose.source(q), p)
                # Reconstruct independently, as the Godot shader does.
                x -= offsets.getpixel((y, row))[2] - 128
                y -= offsets.getpixel((x, row))[1] - 128
                x -= offsets.getpixel((y, row))[0] - 128
                self.assertEqual((x, y), p)
            self.assertIsNone(pose.source((1, -1)))
            with self.assertRaises(ValueError):
                pose.turn((-1, 1))

    def test_step_motion_does_not_reverse_mid_swing(self):
        for side in (-1, 1):
            last = self.arm.turns[0]
            for i in range(1, self.arm.degrees + 1):
                current = self.arm.turns[i * side]
                for name in ("first", "columns", "last"):
                    offsets = getattr(current, name)
                    previous = getattr(last, name)
                    self.assertTrue(all(abs(a) <= abs(b) for a, b in zip(previous, offsets)))
                    self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(offsets, offsets[1:])))
                last = current
        blank = Hinge(Image.new("RGBA", self.base.size), (7, 2), degrees=15)
        self.assertNotEqual(blank.texture().tobytes(), self.arm.texture().tobytes())

    def test_rest_registration_roundtrip(self):
        doc = Drawing(16, 23, count=2, pivot=(7, 3), clip="knot", loop=False)
        doc.frames[0].sockets["braid"] = [5, 6]
        doc.frames[1].contacts["hook"] = [2, 20]
        doc.frames[0].boxes["body"] = (2, 4, 10, 10)
        doc.frames[1].ms = 71
        doc.frames[1].events = ["chime"]
        doc.cel().image.paste(self.base)
        doc.add_layer("guide", "guide")
        doc.cel("guide").dot("#bb0011", (15, 22))
        branch = self.arm.plate(doc)
        m = self.arm.margin
        self.assertEqual(branch.frames[0].boxes["body"], (2 + m, 4 + m, 10, 10))
        self.assertEqual(branch.duration, doc.duration)
        self.assertEqual(branch.loop, doc.loop)
        self.assertEqual(branch.event_ms("chime"), doc.event_ms("chime"))
        self.assertEqual(branch.flatten().tobytes(), self.arm.pad(self.base).tobytes())
        for i, locator in [(0, "braid"), (1, "contact:hook")]:
            a, b = [place(clip, i, at=(100, 100)).point(locator) for clip in (doc, branch)]
            self.assertEqual(a, b)
        branch.frames[1].events.clear()
        self.assertEqual(doc.frames[1].events, ["chime"])

    def test_subdegree_motion_has_integer_pixels_and_exact_inverse(self):
        arm = Hinge(self.base, (7, 2), degrees=4, steps_per_degree=4)
        self.assertEqual(len(arm.turns), 33)
        self.assertIs(arm.at(0.125), arm.turns[0.25])
        self.assertIs(arm.at(-0.125), arm.turns[-0.25])
        self.assertIs(arm.at(-0.1249), arm.turns[0])
        self.assertIs(arm.at(-1), arm.turns[-1])
        paint = arm.pad(self.base)
        table = arm.texture()
        for i in range(-16, 17):
            turn = arm.at(i / 4)
            self.assertEqual(turn.paint(turn.paint(paint), undo=True), paint)
            self.assertEqual(turn.turn(arm.center), arm.center)
            mx = arm.margin + 2
            my = arm.margin + 19
            x, y = mx, my
            x += table.getpixel((y, 16 + i))[0] - 128
            y += table.getpixel((x, 16 + i))[1] - 128
            x += table.getpixel((y, 16 + i))[2] - 128
            self.assertEqual(turn.turn((mx, my)), (x, y))
        for bad in (0, 3, -2, True, 16):
            with self.assertRaises(ValueError):
                Hinge(self.base, steps_per_degree=bad)
        for bad in (-4.25, 4.1, float("nan"), True):
            with self.assertRaises(ValueError):
                arm.at(bad)

    def test_padding_and_input_errors(self):
        for kwargs in ({"center": [16, 3]}, {"degrees": True}, {"degrees": 31}, {"margin": 1}):
            with self.assertRaises(ValueError):
                Hinge(self.base, **kwargs)
        with self.assertRaises(ValueError):
            self.arm.pad(Image.new("RGBA", (32, 32)))
        with self.assertRaises(ValueError):
            self.arm.plate(Drawing(24, 16))
        with self.assertRaises(ValueError):
            self.arm.turns[0].paint(self.base)
        for size in [(1, 1), (3, 21), (32, 1)]:
            data = Image.new("RGBA", size, "#fedcab")
            arm = Hinge(data, (0, 0), degrees=30)
            full = arm.pad(data)
            for tilt in arm.turns.values():
                self.assertEqual(tilt.paint(tilt.paint(full), undo=True).tobytes(), full.tobytes())

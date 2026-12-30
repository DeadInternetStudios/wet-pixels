"""Read the actual ink under a point, including one-frame slips."""

import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.exposure import exposure


class ExposureMapTests(unittest.TestCase):
    def setUp(self):
        self.walk = Drawing(7, 3, count=2, palette={"a": "#2871be", "b": "#55e9fa", "c": "#0088ff01"})
        self.walk.cel().rows(0, 0, ["a.....a", "aac.a.a", "aaabbcc"])
        self.walk.cel(i=1).rows(0, 0, ["aa..a..", ".ab.aaa", ".aaab.."])
        self.walk.frames[0].sockets["shoe"] = [1, 2]
        self.walk.frames[1].sockets["shoe"] = [2, 2]
        self.walk.frames[0].ms = 1
        self.walk.frames[1].ms = 600000

    def test_exact_intervals_for_shortest_hold(self):
        im, data = exposure(self.walk, row=1, scale=3)
        self.assertEqual(im.size, (21, 9))
        self.assertEqual(data["scan"]["always"], [[1, 2], [4, 4], [6, 6]])
        self.assertEqual(data["scan"]["frames"][0]["runs"], [[0, 2], [4, 4], [6, 6]])
        self.assertEqual(data["always"], 9)
        self.assertEqual(data["identical"], 7)
        # Union by row contains four, six, then seven distinct locations.
        self.assertEqual(data["ever"], 4 + 6 + 7)

        def pixel(x):
            return im.getpixel((x * 3, 3))

        self.assertNotEqual(pixel(0), pixel(3))
        self.assertNotEqual(pixel(5), pixel(1))
        self.assertEqual(pixel(2), (255, 133, 75))
        self.assertEqual(pixel(1), (255, 241, 188))
        self.assertLess(pixel(0)[1], pixel(5)[1])

    def test_relative_column_pad_and_threshold(self):
        _, data = exposure(self.walk, column=0, pin="shoe", region=(-2, -3, 6, 6), threshold=255)
        self.assertEqual(data["scan"]["always"], [[-1, 0]])
        _, data = exposure(self.walk, column=2, threshold=2)
        self.assertEqual(data["scan"]["always"], [[2, 2]])
        _, data = exposure(self.walk, row=1, threshold=255, frames=[0])
        self.assertEqual(data["scan"]["always"], [[0, 1], [4, 4], [6, 6]])
        self.assertEqual(data["ever"], data["identical"])

    def test_window_restrictions_and_absent_pins(self):
        for args in (
            {"frames": [0, 0]},
            {"frames": []},
            {"row": -1},
            {"column": 7},
            {"row": 0, "column": 1},
            {"pin": "claw"},
            {"region": [0, 0, 5000, 5000]},
        ):
            with self.subTest(args=args), self.assertRaises(ValueError):
                exposure(self.walk, **args)

import sys
import unittest
from pathlib import Path
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.brush import Brush, CLEAR


class TestPixelGrid(unittest.TestCase):
    def setUp(self):
        self.b = Brush(Image.new("RGBA", (7, 5)), {"a": "#795844", "b": "#4798a1", "white": "#ffffff"})
        self.b.rows(1, 1, ["aa..b", ".a.ab", "..aab"])

    def test_multiline_stamp_ignores_wrapping_crlf_without_trimming_spaces(self):
        self.b.rows(0, 3, "\r\n a\r\nb.\r\n")
        self.assertEqual(self.b.at(1, 3), self.b.color("a"))
        self.assertEqual(self.b.at(0, 4), self.b.color("b"))

    def test_roundtrip(self):
        for i in range(7):
            self.b.image.putpixel((i, 0), (i, i * 23, 200, i**2))
        p = self.b.grid()
        new = Brush(Image.new("RGBA", (7, 5)), {})
        new.rows(0, 0, p["rows"], key=p["key"])
        self.assertEqual(self.b.image.tobytes(), new.image.tobytes())
        before = self.b.image.tobytes()
        self.b.patch(p)
        self.assertEqual(self.b.image.tobytes(), before)

    def test_edits_are_local(self):
        p = self.b.grid(1, 1, 2, 2)
        self.assertEqual(p["rows"], ["aa", "~a"])
        self.b.dot("white", (5, 4))
        p["rows"] = ["~.", "Za"]
        p["key"]["Z"] = "#c0de52"
        self.b.patch(p)
        self.assertEqual(self.b.at(1, 1), CLEAR)
        self.assertEqual(self.b.at(2, 1), self.b.color("a"))
        self.assertEqual(self.b.at(1, 2), self.b.color("#c0de52"))
        self.assertEqual(self.b.at(5, 4), self.b.color("white"))
        with self.assertRaisesRegex(ValueError, "changed"):
            self.b.patch(p)

    def test_bad_rows_do_not_partly_paint(self):
        p = self.b.grid()
        before = self.b.image.tobytes()
        p["rows"][-1] = "abzzabz"
        with self.assertRaisesRegex(ValueError, "Define"):
            self.b.patch(p)
        p["rows"][-1] = "a"
        with self.assertRaisesRegex(ValueError, "exactly"):
            self.b.patch(p)
        self.assertEqual(self.b.image.tobytes(), before)

    def test_cluster_clip_and_remap(self):
        self.assertEqual(self.b.cluster(1, 1).box, (1, 1, 3, 3))
        self.assertEqual(self.b.cluster(1, 1, diagonal=True).box, (1, 1, 5, 4))
        all_ink = self.b.cluster(5, 1, opaque=True)
        self.assertEqual(all_ink.box, (3, 1, 6, 4))
        self.b.remap({"b": "a", "a": "b"}, all_ink)
        self.assertEqual(self.b.at(1, 1), self.b.color("a"))
        self.assertEqual(self.b.at(5, 1), self.b.color("a"))
        self.assertEqual(self.b.at(4, 2), self.b.color("b"))
        before = self.b.image.tobytes()
        with self.assertRaises(ValueError):
            self.b.move(1, 1, -2, 0)
        self.assertEqual(self.b.image.tobytes(), before)
        self.b.move(1, 1, -1, 0)
        self.assertEqual(self.b.at(2, 2), CLEAR)
        self.assertEqual(self.b.at(0, 1), self.b.color("a"))

    def test_many_colors(self):
        canvas = Image.new("RGBA", (30, 24))
        for i in range(720):
            canvas.putpixel((i % 30, i // 30), (i >> 8, i % 256, 17, 255))
        b = Brush(canvas, {"a": "#ffffff"})
        p = b.grid()
        self.assertEqual(len(p["key"]), 720)
        b.patch(p)

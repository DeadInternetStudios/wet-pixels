"""Check read-only swatch audits against raw paint across layers and cels."""

import json
import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))

from wet_pixels.drawing import Drawing
from wet_pixels.swatches import MAX_DISTINCT, audit


class SwatchAuditTests(unittest.TestCase):
    def test_empty_paint_and_palette(self):
        drawing = Drawing(2, 2, palette={"local": "#abcdef"})
        empty = {
            "painted": 0,
            "distinct": 0,
            "partial": 0,
            "off_palette": 0,
            "distinct_off_palette": 0,
            "missing": [],
            "unused": [],
        }
        self.assertEqual(audit(drawing, {}), empty)
        self.assertEqual(audit(drawing, {"game": "#fedcba"}), {**empty, "unused": ["#fedcba"]})

    def test_counts_raw_ink_and_reports_exact_first_locations(self):
        drawing = Drawing(4, 2, count=2, palette={"local": "#213141"})
        ink, second = drawing.layer("ink").images
        cover = drawing.add_layer("cover").images[0]
        ink.putpixel((0, 0), (33, 49, 65, 0))
        ink.putpixel((2, 0), (33, 49, 65, 1))
        ink.putpixel((1, 1), (33, 49, 65, 255))
        ink.putpixel((3, 1), (18, 52, 86, 255))
        second.putpixel((0, 0), (33, 49, 65, 255))
        second.putpixel((2, 0), (18, 52, 86, 17))
        second.putpixel((3, 0), (8, 8, 8, 255))
        second.putpixel((1, 1), (0, 0, 0, 255))
        cover.putpixel((2, 0), (18, 52, 86, 255))
        cover.putpixel((1, 0), (16, 16, 16, 255))
        for role in ("guide", "mask", "normal", "specular"):
            drawing.add_layer(role, role).images[0].putpixel((3, 1), (77, 12, 31, 100))

        allowed = {
            "shade": "#FEDCBA",
            "base": (18, 52, 86, 30),
            "base_alias": "#123456",
            "clear": None,
            "accent": [1, 2, 3],
            "accent_alias": "#01020380",
        }
        before = drawing.fingerprint()
        original_allowed = json.dumps(allowed)
        expected = {
            "painted": 9,
            "distinct": 5,
            "partial": 2,
            "off_palette": 6,
            "distinct_off_palette": 4,
            "missing": [
                {"color": "#213141", "count": 3, "first": {"layer": "ink", "frame": 0, "x": 2, "y": 0}},
                {"color": "#000000", "count": 1, "first": {"layer": "ink", "frame": 1, "x": 1, "y": 1}},
                {"color": "#080808", "count": 1, "first": {"layer": "ink", "frame": 1, "x": 3, "y": 0}},
                {"color": "#101010", "count": 1, "first": {"layer": "cover", "frame": 0, "x": 1, "y": 0}},
            ],
            "unused": ["#010203", "#fedcba"],
        }

        self.assertEqual(audit(drawing, allowed), expected)
        for limit in (0, 2, 4, 10):
            with self.subTest(limit=limit):
                result = audit(drawing, allowed, limit=limit)
                self.assertEqual(
                    json.loads(json.dumps(result)), {**expected, "missing": expected["missing"][:limit]}
                )
        self.assertEqual(drawing.fingerprint(), before)
        self.assertEqual(json.dumps(allowed), original_allowed)

    def test_rejects_bad_drawing_palette_and_limit(self):
        drawing = Drawing(1, 1)
        with self.assertRaisesRegex(ValueError, "Drawing"):
            audit(None, {})
        for allowed in (None, [], {"": "#ff0088"}, {"swatch": "blue"}, {"swatch": [256, 0, 0]}):
            with self.subTest(allowed=allowed), self.assertRaises(ValueError):
                audit(drawing, allowed)
        for limit in (False, -1, 1.0, "2", None):
            with self.subTest(limit=limit), self.assertRaisesRegex(ValueError, "limit"):
                audit(drawing, {}, limit=limit)
        drawing.layer("ink").images[0] = Image.new("RGB", (1, 1))
        with self.assertRaisesRegex(ValueError, "RGBA"):
            audit(drawing, {})

    def test_colour_inventory_is_bounded_even_with_no_sample(self):
        drawing = Drawing(512, 512)
        raw = b"".join(rgb.to_bytes(3, "big") + b"\xff" for rgb in range(MAX_DISTINCT))
        image = drawing.layer("ink").images[0]
        image.frombytes(raw.ljust(4 * drawing.width * drawing.height, b"\0"))

        result = audit(drawing, {})
        self.assertEqual(result["painted"], MAX_DISTINCT)
        self.assertEqual(result["distinct_off_palette"], MAX_DISTINCT)
        self.assertEqual([row["color"] for row in result["missing"]], [f"#{rgb:06x}" for rgb in range(32)])

        image.putpixel((511, 511), (*MAX_DISTINCT.to_bytes(3, "big"), 255))
        with self.assertRaisesRegex(ValueError, "65,536 painted RGBs"):
            audit(drawing, {}, limit=0)

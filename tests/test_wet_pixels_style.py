import json
import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels.style import check_image, load_style, parse_style, select_kind


class StyleTests(unittest.TestCase):
    def setUp(self):
        self.style = {
            "palette": ["#a33844", "#1F5078"],
            "notes": {"pose": "Épée"},
            "kinds": {
                "tile": {"size": [2, 2], "pixel_scale": "flexible", "alpha": "opaque"},
                "actor": {
                    "size": [4, 4],
                    "pixel_scale": 2,
                    "alpha": "binary",
                    "palette": ["#A33844"],
                    "bounds": {"left": [0, 0]},
                    "ground": [1, 1],
                },
            },
        }

    def test_in_memory_and_bom_style_have_the_same_rules(self):
        kinds = parse_style(self.style)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "style.json"
            path.write_text(json.dumps(self.style, ensure_ascii=False), encoding="utf-8-sig")
            self.assertEqual(load_style(path), kinds)

        self.assertEqual(kinds["tile"].palette, {(163, 56, 68), (31, 80, 120)})
        self.assertEqual(kinds["actor"].palette, {(163, 56, 68)})
        self.assertEqual(kinds["actor"].size, (4, 4))
        self.assertEqual(kinds["actor"].bounds, {"left": (0, 0)})
        self.assertEqual(kinds["actor"].ground, (1, 1))

    def test_select_kind_matches_pact(self):
        kinds = parse_style(self.style)
        self.assertEqual(select_kind(kinds, "tile"), "tile")
        self.assertEqual(select_kind({"actor": kinds["actor"]}, None), "actor")
        with self.assertRaisesRegex(ValueError, r"Use --kind to choose one of 'actor', 'tile'\."):
            select_kind(kinds, None)
        with self.assertRaisesRegex(ValueError, r"Unknown kind 'prop'\. Choose one of 'actor', 'tile'\."):
            select_kind(kinds, "prop")

    def test_parse_style_rejects_invalid_decoded_documents(self):
        with self.assertRaisesRegex(ValueError, "Style must be a JSON object"):
            parse_style([])
        self.style["kinds"]["actor"]["pixel_scale"] = True
        with self.assertRaisesRegex(
            ValueError, r"kinds\['actor'\]\.pixel_scale must be a positive integer"
        ):
            parse_style(self.style)

    def test_size_returns_before_pixel_rules(self):
        kind = parse_style(self.style)["actor"]
        with Image.new("RGB", (4, 3)) as image:
            [issue] = check_image(image, kind)
        self.assertEqual(
            asdict(issue),
            {"rule": "size", "message": "Expected 4x4 px. Found 4x3 px.", "pixel": None},
        )

    def test_checks_in_memory_pixels_and_returns_serializable_issues(self):
        kind = parse_style(self.style)["actor"]
        with Image.new("RGBA", (4, 4), (0, 255, 0, 0)) as image:
            image.putpixel((1, 0), (31, 80, 120, 120))
            before = image.tobytes()
            issues = [asdict(issue) for issue in check_image(image, kind)]
            self.assertEqual(image.tobytes(), before)
        self.assertEqual(
            issues,
            [
                {"rule": "alpha", "message": "Found alpha 120. Expected 0 or 255.", "pixel": (1, 0)},
                {
                    "rule": "palette",
                    "message": "#1F5078 is outside the approved palette.",
                    "pixel": (1, 0),
                },
                {
                    "rule": "grid",
                    "message": "Found #1F5078 at alpha 120 in a 2x2 block with transparent at its origin (0, 0).",
                    "pixel": (1, 0),
                },
                {
                    "rule": "bounds",
                    "message": "Occupied left is 1. Expected 0 to 0 inclusive.",
                    "pixel": None,
                },
                {
                    "rule": "ground",
                    "message": "Occupied ground row is 0. Expected 1 to 1 inclusive.",
                    "pixel": None,
                },
            ],
        )

    def test_respects_indexed_transparency(self):
        kind = parse_style(self.style)["actor"]
        with Image.new("P", (4, 4)) as image:
            image.putpalette([0, 255, 0, 163, 56, 68])
            image.info["transparency"] = 0
            image.paste(1, (0, 0, 2, 2))
            self.assertEqual(check_image(image, kind), [])


if __name__ == "__main__":
    unittest.main()

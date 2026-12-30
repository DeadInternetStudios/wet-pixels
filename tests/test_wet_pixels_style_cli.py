"""One style document per game. Keep frame errors traceable to real pixels."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.cli import main


class StyleCLITests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = self.root = Path(work.name)
        self.style = root / "rules.json"
        self.style.write_text(
            json.dumps(
                {
                    "palette": ["#ffffff"],
                    "kinds": {"meter": {"size": [2, 1], "alpha": "binary", "pixel_scale": 1}},
                }
            )
        )
        doc = Drawing(2, 1, count=3)
        doc.cel("ink", 1).image.putpixel((1, 0), (0, 0, 0, 210))
        doc.add_layer("overlay")
        doc.cel("overlay", 1).image.putpixel((1, 0), (255, 255, 255, 255))
        self.base = root / "meter"
        doc.save(self.base)

    def cli(self, status, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            self.assertEqual(main(["style", *map(str, args)]), status, err.getvalue())
        return out.getvalue() if status != 2 else err.getvalue()

    def test_composite_and_layer(self):
        self.assertTrue(json.loads(self.cli(0, self.style, self.base))["ok"])
        self.assertTrue(
            json.loads(self.cli(0, self.style, self.base, "--layer", "ink", "--frames", 0, 2))["ok"]
        )
        report = self.root / "audit.json"
        self.cli(1, self.style, self.base, "--layer", "ink", "-o", report)
        data = json.loads(report.read_text())
        self.assertFalse(data["ok"])
        self.assertEqual(data["kind"], "meter")
        row = data["files"][0]
        self.assertEqual(row["checked"], 3)
        self.assertEqual([x["frame"] for x in row["failed"]], [1])
        self.assertEqual(
            [(i["rule"], i["pixel"]) for i in row["failed"][0]["issues"]],
            [("alpha", [1, 0]), ("palette", [1, 0])],
        )
        self.assertIn("frame", self.cli(2, self.style, self.base, "--frames", 3))
        self.assertIn("kind", self.cli(2, self.style, self.base, "--kind", "missing"))

    def test_mix_layers_and_static_png(self):
        single = self.root / "tile.png"
        Drawing(3, 5).flatten().save(single)
        result = json.loads(self.cli(1, self.style, single, self.base))
        self.assertEqual(result["files"][0]["failed"][0]["issues"][0]["rule"], "size")
        self.assertEqual(result["files"][1]["failed"], [])


if __name__ == "__main__":
    unittest.main()

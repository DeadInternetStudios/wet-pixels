"""Exercise the local refine command with synthetic sources and ramps."""

import json
import subprocess
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels.drawing import Drawing


NUMPY = find_spec("numpy") is not None
SOURCE_INK = (32, 48, 64)
PAINT = (64, 80, 96)
RAMP = {"shade": "#101820", "paint": "#405060", "light": "#90a0b0"}
EXACT = ("--no-detail", "--no-thin", "--no-diagonals")


class RefineCliTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.png = self.root / "input sheet.png"
        source = Image.new("RGBA", (4, 2))
        source.putpixel((0, 0), (*SOURCE_INK, 127))
        source.putpixel((3, 1), (*SOURCE_INK, 255))
        source.save(self.png)
        self.ramps = self.root / "ramps.json"
        self.ramps.write_text(json.dumps({"#203040": RAMP}), encoding="utf-8")

    def invoke(self, status, *args):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "pixel.py"), *map(str, args)],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def refine(self, status, source, out, *options):
        return self.invoke(status, "refine", source, "--ramps", self.ramps, "-o", out, *options)

    def test_refine_help_and_existing_commands_work_without_loading_numpy(self):
        help_text = self.invoke(0, "refine", "--help").stdout
        for flag in ("--ramps", "--cell", "--allow-unlisted", *EXACT):
            self.assertIn(flag, help_text)
        info = json.loads(self.invoke(0, "info", self.png).stdout)
        self.assertEqual(info["size"], [4, 2])

    @unittest.skipIf(NUMPY, "This check needs an environment without NumPy")
    def test_missing_numpy_explains_how_to_enable_refine(self):
        out = self.root / "refined.png"
        error = self.refine(2, self.png, out).stderr
        self.assertIn("requires NumPy", error)
        self.assertIn("python -m pip install numpy", error)
        self.assertFalse(out.exists())

    @unittest.skipUnless(NUMPY, "Refine requires NumPy")
    def test_reinks_a_png_sheet_to_a_new_file(self):
        original = self.png.read_bytes()
        out = self.root / "refined sheet.png"

        result = self.refine(0, self.png, out, "--cell", 2, 2, *EXACT)

        self.assertEqual(result.stdout.strip(), str(out))
        expected = Image.new("RGBA", (8, 4))
        expected.paste((*PAINT, 127), (0, 0, 2, 2))
        expected.paste((*PAINT, 255), (6, 2, 8, 4))
        with Image.open(out) as doubled:
            self.assertEqual((doubled.format, doubled.mode, doubled.size), ("PNG", "RGBA", (8, 4)))
            self.assertEqual(doubled.tobytes(), expected.tobytes())
        self.assertEqual(self.png.read_bytes(), original)

    @unittest.skipUnless(NUMPY, "Refine requires NumPy")
    def test_publishes_an_editable_drawing_with_timing_marks_and_layers(self):
        doc = Drawing(2, 3, count=2, pivot=(1, 2), palette={"tone": "#2030407f"}, clip="step", loop=False)
        doc.frames[1].ms = 37
        doc.frames[1].sockets["hand"] = (1, -2)
        doc.frames[1].events.append("tap")
        doc.cel(i=1).image.putpixel((1, 0), (*SOURCE_INK, 127))
        guide = doc.add_layer("reference", "guide", before="ink")
        guide.images[1].putpixel((0, 2), (55, 66, 77, 255))
        source = self.root / "drawing"
        doc.save(source)
        out = self.root / "refined drawing"

        self.refine(0, source, out)

        result = Drawing.load(out)
        self.assertEqual((result.size, result.pivot, result.count), ((4, 6), (2, 4), 2))
        self.assertEqual((result.clip, result.loop, result.duration), ("step", False, 137))
        self.assertEqual(result.event_ms("tap"), 100)
        self.assertEqual(tuple(result.frames[1].sockets["hand"]), (2, -4))
        self.assertEqual(result.palette, {"tone": "#4050607f"})
        self.assertEqual(result.info()["layers"], doc.info()["layers"])
        self.assertEqual(result.cel(i=1).image.getpixel((3, 1)), (*PAINT, 127))
        self.assertEqual(result.cel("reference", i=1).image.getpixel((1, 5)), (55, 66, 77, 255))
        self.assertEqual(Drawing.load(source).fingerprint(), doc.fingerprint())

        self.assertIn("already exists", self.refine(2, source, out).stderr)
        self.assertEqual(Drawing.load(out).fingerprint(), result.fingerprint())

    @unittest.skipUnless(NUMPY, "Refine requires NumPy")
    def test_unlisted_inks_require_explicit_permission_to_stay_flat(self):
        unlisted = (17, 34, 51, 255)
        source = Image.new("RGBA", (2, 2), (*SOURCE_INK, 255))
        source.putpixel((0, 0), unlisted)
        source.save(self.png)
        out = self.root / "refined.png"

        error = self.refine(2, self.png, out).stderr
        self.assertIn("Missing ramp for #112233", error)
        self.assertIn("--allow-unlisted", error)
        self.assertFalse(out.exists())

        self.refine(0, self.png, out, "--allow-unlisted")
        with Image.open(out) as refined:
            self.assertEqual(refined.crop((0, 0, 2, 2)).tobytes(), bytes(unlisted) * 4)

    def test_malformed_tables_never_publish_an_output(self):
        out = self.root / "refined.png"
        cases = (
            ([], "map source #RRGGBB"),
            ({"#203040": {"paint": "#405060"}}, "needs shade, paint and light"),
            ({"#203040": {**RAMP, "paint": "#405060ff"}}, "paint must be a #RRGGBB string"),
            ({"#203040": {**RAMP, "fixed": 1}}, "fixed must be a boolean"),
            ({"#203040": {**RAMP, "fiexed": True}}, "optional contour and fixed"),
            ({"#2030af": RAMP, "#2030AF": RAMP}, "Duplicate source ink"),
        )
        for table, message in cases:
            with self.subTest(table=table):
                self.ramps.write_text(json.dumps(table), encoding="utf-8")
                self.assertIn(message, self.refine(2, self.png, out).stderr)
                self.assertFalse(out.exists())

    @unittest.skipUnless(NUMPY, "Refine requires NumPy")
    def test_bad_grid_and_existing_png_leave_files_intact(self):
        original = self.png.read_bytes()
        out = self.root / "refined.png"
        self.assertIn("Cell dimensions", self.refine(2, self.png, out, "--cell", 3, 1).stderr)
        self.assertFalse(out.exists())
        self.assertIn("already exists", self.refine(2, self.png, self.png).stderr)
        self.assertEqual(self.png.read_bytes(), original)

    def test_png_outputs_require_png_suffix_and_drawings_reject_sheet_cells(self):
        out = self.root / "wrong.gif"
        self.assertIn("Choose a .png output", self.refine(2, self.png, out).stderr)
        self.assertFalse(out.exists())

        drawing = self.root / "drawing"
        Drawing(2, 2).save(drawing)
        out = self.root / "refined drawing"
        self.assertIn("Use --cell for PNG sheets", self.refine(2, drawing, out, "--cell", 1, 1).stderr)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()

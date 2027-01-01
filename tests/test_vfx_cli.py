"""Exercise the effect catalog and file outputs through the Wet Pixels launcher."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

LAUNCHER = Path(__file__).resolve().parents[1] / "pixel.py"


class VfxCliTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", LAUNCHER, *map(str, args)],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_list_effects_and_named_variants(self):
        catalog = json.loads(self.run_cli("vfx", "list", "--json"))
        effects = {entry["kind"]: entry for entry in catalog}
        self.assertEqual(len(catalog), 25)
        self.assertEqual(len(effects), 25)
        self.assertIn("falling-leaves", effects)
        self.assertEqual(set(effects["movement"]["variants"]), {"dash", "blink"})
        self.assertIn("mana", effects["heal"]["variants"])

        listing = self.run_cli("vfx", "list").splitlines()
        self.assertEqual({line.split()[0] for line in listing}, effects.keys())
        self.assertRegex(next(line for line in listing if line.startswith("heal ")), r"\bmana\b")

    def test_render_editable_drawing_and_preserve_existing_output(self):
        output = self.root / "beam drawing"
        args = (
            "vfx",
            "energy",
            "--variant",
            "beam",
            "--size",
            120,
            80,
            "--at",
            40,
            56,
            "--lift",
            4,
            "--to",
            28,
            -4,
            "--seed",
            0,
            "--duration-ms",
            300,
            "--fps",
            20,
            "--scale",
            1.25,
            "--intensity",
            0.75,
            "-o",
            output,
        )
        self.assertIsInstance(json.loads(self.run_cli(*args)), dict)
        drawing = json.loads(self.run_cli("info", output))
        self.assertEqual(drawing["size"], [120, 80])
        self.assertEqual(len(drawing["frames"]), 6)
        self.assertEqual(sum(frame["ms"] for frame in drawing["frames"]), 300)

        before = {path: path.read_bytes() for path in output.rglob("*") if path.is_file()}
        self.assertIn("already exists", self.run_cli(*args, status=2))
        self.assertEqual({path: path.read_bytes() for path in output.rglob("*") if path.is_file()}, before)

    def test_render_png_snapshot_and_preserve_existing_file(self):
        palette = ["#1b1323", "#514366", "#a46387", "#ec9a82", "#fff1bd"]
        output = self.root / "impact.png"
        args = (
            "vfx",
            "impact",
            "--variant",
            "hit",
            "--at-ms",
            60,
            "--angle",
            -5.5,
            "--flip",
            "--wind",
            0.25,
            "--palette",
            *palette,
            "-o",
            output,
        )
        self.assertIsInstance(json.loads(self.run_cli(*args)), dict)
        with Image.open(output) as image:
            self.assertEqual((image.format, image.size, image.n_frames), ("PNG", (192, 128), 1))
            self.assertIsNotNone(image.convert("RGBA").getchannel("A").getbbox())

        before = output.read_bytes()
        self.assertIn("already exists", self.run_cli(*args, status=2))
        self.assertEqual(output.read_bytes(), before)

    def test_invalid_options_create_no_output(self):
        cases = (
            (("list", "-o", "untouched"), "only accepts --json"),
            (("list", "--size", 192, 128), "only accepts --json"),
            (("list", "--seed", 0), "only accepts --json"),
            (("impact",), "-o/--out"),
            (("impact", "--json", "-o", "untouched"), "--json"),
            (("impact", "--at-ms", 0, "-o", "untouched.gif"), "at-ms"),
            (("impact", "--variant", "unknown", "-o", "untouched"), "variant"),
            (("impact", "--scale", "nan", "-o", "untouched"), "scale"),
            (("impact", "--palette", "#000000", "-o", "untouched"), "--palette"),
        )
        for args, error in cases:
            with self.subTest(args=args):
                self.assertIn(error, self.run_cli("vfx", *args, status=2).lower())
                self.assertEqual(list(self.root.iterdir()), [])

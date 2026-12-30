"""Exercise the steady command through the Wet Pixels launcher."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing


class SteadyCLITests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "two cels"
        self.crop = ("--region", -1, 0, 2, 1, "--pin", "peg")

        doc = Drawing(5, 1, count=2, ms=75, clip="sample")
        doc.add_layer("cover")
        for i, x, color in [(0, 1, "#ff0000"), (1, 3, "#0000ff")]:
            doc.frames[i].sockets = {"peg": [x, 0]}
            doc.cel("ink", i).dot(color, (x - 1, 0))
            doc.cel("cover", i).dot("#ffffff", (x - 1, 0))
        doc.cel("ink", 1).dot("#0000ff", (4, 0))
        doc.save(self.source)

    def run_steady(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, ROOT / "pixel.py", "steady", self.source, *map(str, args)],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status == 2:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)

    def test_registered_comparison_of_selected_layers_in_frame_order(self):
        report = self.run_steady(*self.crop, "--frames", 1, 0, "--layers", "ink", status=1)

        self.assertIs(report["ok"], False)
        self.assertEqual(report["clip"], "sample")
        self.assertEqual(report["model"], 1)
        self.assertEqual(report["pin"], "peg")
        self.assertEqual(report["layers"], ["ink"])
        self.assertEqual(report["region"], [-1, 0, 2, 1])
        self.assertEqual(report["failed"], [0])
        self.assertEqual(
            report["comparisons"],
            [
                {
                    "frame": 0,
                    "at_ms": 0,
                    "changed": 1,
                    "lost": 0,
                    "gained": 0,
                    "recolored": 1,
                    "local_bounds": [-1, 0, 1, 1],
                    "canvas_bounds": [0, 0, 1, 1],
                }
            ],
        )

        report = self.run_steady(*self.crop, "--frames", 1, 0, "--layers", "ink", "cover")
        self.assertIs(report["ok"], True)
        self.assertEqual(report["layers"], ["ink", "cover"])
        self.assertEqual(report["failed"], [])

    def test_budget_and_shape_can_accept_a_recolor(self):
        budget = self.run_steady(*self.crop, "--layers", "ink", "--budget", 1)
        self.assertIs(budget["ok"], True)
        self.assertEqual((budget["budget"], budget["peak"]), (1, 1))

        shape = self.run_steady(*self.crop, "--layers", "ink", "--shape")
        self.assertIs(shape["ok"], True)
        self.assertIs(shape["shape"], True)
        self.assertEqual((shape["budget"], shape["peak"]), (0, 0))

        wider_crop = ("--region", -1, 0, 3, 1, "--pin", "peg")
        shape = self.run_steady(*wider_crop, "--layers", "ink", "--shape", status=1)
        self.assertIs(shape["ok"], False)
        self.assertEqual(shape["comparisons"][0]["gained"], 1)

    def test_invalid_input_creates_no_output(self):
        proof = self.root / "unwritten" / "proof.png"
        for args, error in [
            ((), "--region"),
            ((*self.crop, "--frames", 0, 0), "distinct cel"),
            ((*self.crop, "--frames", 0, 2), "frame index"),
            ((*self.crop, "--layers", "missing"), "Unknown layer"),
        ]:
            with self.subTest(args=args):
                self.assertIn(error, self.run_steady(*args, "-o", proof, status=2))
                self.assertFalse(proof.parent.exists())

    def test_png_output_keeps_json_stdout_and_refuses_existing_path(self):
        proof = self.root / "proofs" / "check.png"
        report = self.run_steady(*self.crop, "--layers", "ink", "-o", proof, status=1)
        self.assertIs(report["ok"], False)
        self.assertEqual(report["proof"], str(proof))
        before = proof.read_bytes()
        self.assertTrue(before.startswith(b"\x89PNG\r\n\x1a\n"))

        error = self.run_steady(*self.crop, "--scale", 2, "--out", proof, status=2)
        self.assertIn("already exists", error)
        self.assertEqual(proof.read_bytes(), before)

    def test_non_png_output_is_rejected(self):
        path = self.root / "unwritten" / "report.json"
        self.assertIn(".png", self.run_steady(*self.crop, "-o", path, status=2))
        self.assertFalse(path.parent.exists())

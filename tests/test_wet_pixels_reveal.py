"""Check reveal reports against placed holes and the shipped maple."""

import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills" / "pixel" / "scripts"), str(ROOT)]

from examples.wharf import maple
from wet_pixels import Drawing, cli
from wet_pixels.reveal import reveal

TRACKS = {"tip": [[0, 1], [0, 1], [0, 0]]}


def open_stem():
    doc = Drawing(7, 7)
    base = doc.layer("ink").images[0]
    base.putpixel((2, 3), (192, 192, 192, 255))
    base.putpixel((4, 3), (192, 192, 192, 255))
    base.paste((32, 32, 32, 255), (2, 4, 5, 5))
    tip = doc.add_layer("tip").images[0]
    tip.putpixel((3, 1), (64, 64, 64, 255))
    return doc


class RevealTests(unittest.TestCase):
    def test_solid_block_has_no_regions(self):
        doc = Drawing(5, 5)
        doc.layer("ink").images[0].paste((60, 75, 120, 255), (1, 1, 4, 4))
        _, report = reveal(doc, {"ink": [(0, 0)] * 2}, levels=1, budget=0)
        for field in ("affected", "peak_extra", "rest_small", "region_arrangements"):
            self.assertEqual(report[field], 0)
        self.assertEqual(report["arrangements"], 1)
        self.assertEqual(report["regions"], [])
        self.assertEqual(report["votes"], [])
        self.assertIs(report["ok"], True)

    def test_maple_reports_net_increases_and_individual_regions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            maple(root)
            doc = Drawing.load(root / "maple-source")
            motion = json.loads((root / "maple-motion.json").read_text(encoding="utf-8"))
            _, report = reveal(doc, motion["tracks"])

        self.assertEqual(report["arrangements"], 39)
        self.assertEqual(report["affected"], 17)
        self.assertEqual(report["peak_extra"], 6)
        self.assertEqual(report["rest_small"], 27)
        self.assertEqual(report["region_arrangements"], 34)
        self.assertEqual(len(report["regions"]), 232)
        self.assertIs(report["ok"], True)

    def test_one_new_hole_votes_once_per_pose_at_source_coordinates(self):
        doc, tracks = open_stem(), deepcopy(TRACKS)
        fingerprint = doc.fingerprint()
        image, report = reveal(doc, tracks, levels=1, budget=0)

        self.assertEqual(report["arrangements"], 2)
        self.assertEqual(report["affected"], 1)
        self.assertEqual(report["peak_extra"], 1)
        self.assertEqual(report["rest_small"], 0)
        self.assertEqual(report["region_arrangements"], 1)
        self.assertEqual(report["regions"], [{"arrangement": 0, "pixels": [[3, 3]]}])
        self.assertCountEqual(
            report["votes"],
            [
                {"part": "ink", "at": [3, 3], "votes": 4, "ink": "#c0c0c0"},
                {"part": "tip", "at": [3, 2], "votes": 4, "ink": "#404040"},
            ],
        )
        self.assertIs(report["ok"], False)
        self.assertEqual(doc.fingerprint(), fingerprint)
        self.assertEqual(tracks, TRACKS)

        repeat_image, repeat_report = reveal(doc, tracks, levels=1, budget=0)
        self.assertEqual(repeat_report, report)
        self.assertEqual(repeat_image.tobytes(), image.tobytes())

    def test_votes_rank_by_total_and_break_ink_ties_with_the_darker_neighbor(self):
        doc = open_stem()
        doc.layer("ink").images[0].putpixel((2, 3), (96, 96, 96, 255))
        doc.layer("tip").images[0].paste((64, 64, 64, 255), (2, 1, 5, 2))
        _, report = reveal(doc, {"tip": [(1, 1)]}, levels=1)

        highest, *others = report["votes"]
        self.assertEqual(highest, {"part": "ink", "at": [3, 3], "votes": 2, "ink": "#202020"})
        self.assertCountEqual(
            others,
            [
                {"part": "tip", "at": [2, 2], "votes": 1, "ink": "#404040"},
                {"part": "tip", "at": [4, 2], "votes": 1, "ink": "#404040"},
            ],
        )

    def test_size_counts_pixels_and_budget_counts_regions(self):
        doc = Drawing(8, 7)
        base = doc.layer("ink").images[0]
        base.paste((32, 32, 32, 255), (2, 4, 6, 5))
        for x in (2, 5):
            base.putpixel((x, 3), (32, 32, 32, 255))
        doc.add_layer("tip").images[0].paste((64, 64, 64, 255), (3, 1, 5, 2))

        _, narrow = reveal(doc, TRACKS, levels=1, size=1, budget=0)
        self.assertEqual(narrow["regions"], [])
        self.assertIs(narrow["ok"], True)

        _, wide = reveal(doc, TRACKS, levels=1, size=2, budget=1)
        self.assertEqual(wide["regions"], [{"arrangement": 0, "pixels": [[3, 3], [4, 3]]}])
        self.assertIs(wide["ok"], True)

    def test_holes_sharing_an_edge_with_rest_holes_are_excluded(self):
        doc = Drawing(8, 7)
        base = doc.layer("ink").images[0]
        base.paste((32, 32, 32, 255), (2, 2, 6, 5))
        base.paste((0, 0, 0, 0), (3, 3, 5, 4))
        doc.add_layer("tip").images[0].putpixel((4, 3), (64, 64, 64, 255))
        _, report = reveal(doc, {"tip": [(1, 0)]}, levels=1)

        self.assertEqual(report["arrangements"], 3)
        self.assertEqual(report["rest_small"], 1)
        self.assertEqual(report["regions"], [])
        self.assertEqual(report["votes"], [])

    def test_larger_rest_holes_are_also_excluded(self):
        doc = Drawing(8, 7)
        base = doc.layer("ink").images[0]
        base.paste((32, 32, 32, 255), (2, 2, 7, 5))
        base.paste((0, 0, 0, 0), (3, 3, 6, 4))
        doc.add_layer("tip").images[0].putpixel((4, 1), (64, 64, 64, 255))
        _, report = reveal(doc, {"tip": [(0, 2)]}, levels=1, size=1, budget=0)

        self.assertEqual(report["rest_small"], 0)
        self.assertEqual(report["affected"], 1)
        self.assertEqual(report["peak_extra"], 2)
        self.assertEqual(report["regions"], [])
        self.assertIs(report["ok"], True)

    def test_invalid_budget_size_and_levels_are_rejected(self):
        doc = open_stem()
        for field in ("budget", "size", "levels"):
            for value in (-1, 1.5, True):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    reveal(doc, TRACKS, **{field: value})


class RevealCLITests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.doc = open_stem()
        self.source = self.root / "stem source"
        self.doc.save(self.source)
        self.motion = self.root / "stem motion.json"
        self.motion.write_text(json.dumps({"tracks": TRACKS, "levels": 1}), encoding="utf-8")

    def run_reveal(self, proof, report, *, budget=0, status):
        args = ("reveal", self.source, "--clusters", self.motion, "-o", proof, "--json", report)
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            result = cli.main([*map(str, args), "--budget", str(budget)])
        self.assertEqual(result, status, out.getvalue() + err.getvalue())
        return err.getvalue()

    def test_over_budget_still_writes_proof_and_json(self):
        proof, report_file = self.root / "proof.png", self.root / "report.json"
        fingerprint = self.doc.fingerprint()
        motion_before = self.motion.read_bytes()
        self.run_reveal(proof, report_file, status=1)

        report = json.loads(report_file.read_text(encoding="utf-8"))
        expected_image, expected_report = reveal(self.doc, TRACKS, levels=1, budget=0)
        self.assertEqual({key: report[key] for key in expected_report}, expected_report)
        self.assertIs(report["ok"], False)
        with Image.open(proof) as image:
            self.assertEqual(image.format, "PNG")
            self.assertGreaterEqual(image.width, self.doc.width * 3)
            self.assertGreaterEqual(image.height, self.doc.height * 3)
            self.assertEqual(image.size, expected_image.size)
            self.assertEqual(image.tobytes(), expected_image.tobytes())
        self.assertEqual(Drawing.load(self.source).fingerprint(), fingerprint)
        self.assertEqual(self.motion.read_bytes(), motion_before)

    def test_at_budget_exits_successfully(self):
        proof, report_file = self.root / "proof.png", self.root / "report.json"
        self.run_reveal(proof, report_file, budget=1, status=0)
        self.assertIs(json.loads(report_file.read_text(encoding="utf-8"))["ok"], True)

    def test_invalid_tracks_leave_outputs_unwritten(self):
        self.motion.write_text(json.dumps({"tracks": {"absent": [[0, 1]]}}), encoding="utf-8")
        proof, report_file = self.root / "proof.png", self.root / "report.json"
        self.assertIn("absent", self.run_reveal(proof, report_file, status=2))
        self.assertFalse(proof.exists())
        self.assertFalse(report_file.exists())

    def test_existing_destinations_are_preserved_before_publishing_either_output(self):
        for existing in ("proof.png", "report.json"):
            with self.subTest(existing=existing):
                folder = self.root / existing
                folder.mkdir()
                proof, report_file = folder / "proof.png", folder / "report.json"
                old_output = folder / existing
                old_output.write_bytes(b"existing output")

                error = self.run_reveal(proof, report_file, status=2)
                self.assertIn("already exists", error)
                self.assertEqual(old_output.read_bytes(), b"existing output")
                self.assertEqual(list(folder.iterdir()), [old_output])

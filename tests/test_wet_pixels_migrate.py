"""Migrate legacy retouches through the public Wet Pixels CLI."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))

from wet_pixels import Drawing, ledger, wind
from wet_pixels.brush import rgba
from wet_pixels.vault import read_json, write_json

TIP_INK = "#bf4730"
NEW_INK = "#8d2834"


class MigrateRetouchTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.record = self.root / "old-retouch.json"
        self.output = self.root / "maple.fixes.json"

        doc = Drawing(11, 8)
        doc.layers.clear()
        doc.add_layer("bough").images[0].paste(rgba("#613e36"), (4, 5, 7, 6))
        doc.add_layer("tips").images[0].paste(rgba(TIP_INK), (4, 2, 7, 5))
        self.save_bank(doc, "maple")

    def save_bank(self, doc, name, dx=1):
        self.source = self.root / f"{name}-source"
        self.bank = self.root / name
        self.motion = self.root / f"{name}-motion.json"
        motion = {"tracks": {"tips": [[dx, 0]]}, "levels": 1}
        doc.save(self.source)
        write_json(self.motion, motion, expected=None)
        wind.clusters(doc, **motion).save(self.bank)

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, ROOT / "pixel.py", *map(str, args)],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status:
            self.assertTrue(result.stderr.startswith("pixel: "), result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def make_record(self, changes, *, bank=None):
        bank = self.bank if bank is None else bank
        edited = Drawing.load(bank)
        for pose, cell, color in changes:
            edited.cel("tips", pose).dot(color, cell)
        edited_path = self.root / "edited-bank"
        edited.save(edited_path)
        self.run_cli("retouch", bank, edited_path, "-o", self.record)
        return edited

    def migrate(self, *, bank=None, out=None, status=0):
        return self.run_cli(
            "fix",
            "migrate",
            self.record,
            "--bank",
            self.bank if bank is None else bank,
            "--source",
            self.source,
            "--clusters",
            self.motion,
            "-o",
            self.output if out is None else out,
            status=status,
        )

    def input_contents(self):
        paths = (self.record, self.motion, *self.source.rglob("*"), *self.bank.rglob("*"))
        return {path: path.read_bytes() for path in paths if path.is_file()}

    def assert_migrated_pose(self, edited, pose):
        path = self.root / f"migrated-{pose}.png"
        self.run_cli(
            "fix",
            "pose",
            self.source,
            "--clusters",
            self.motion,
            "--pose",
            pose,
            "--fixes",
            self.output,
            "-o",
            path,
        )
        with Image.open(path) as image:
            self.assertEqual(image.tobytes(), edited.flatten(pose).tobytes())

    def test_migration_combines_source_ink_and_reports_every_old_cell(self):
        # The same source tip moves from (4, 3) to (6, 3). The erasure at the joint stays local.
        edited = self.make_record(((0, (4, 3), NEW_INK), (2, (6, 3), NEW_INK), (2, (6, 4), "#00000000")))
        self.assertEqual(read_json(self.record)["schema"], 1)
        original = self.input_contents()

        report = json.loads(self.migrate())
        saved = ledger.load(self.output)
        self.assertEqual(saved["source"], self.source.name)
        ink, overlap = sorted(ledger.active(saved), key=lambda entry: entry["scope"])
        self.assertEqual(
            (ink["scope"], ink["part"], ink["at"], ink["before"], ink["after"]),
            ("ink", "tips", [5, 3], TIP_INK, NEW_INK),
        )
        self.assertEqual(
            (
                overlap["scope"],
                overlap["over"],
                overlap["under"],
                overlap["delta"],
                overlap["at"],
                overlap["after"],
            ),
            ("overlap", "tips", "bough", [1, 0], [5, 4], None),
        )
        self.assertCountEqual(
            [(p["pose"], p["cell"], p["scope"], p["id"]) for p in report["pixels"]],
            [
                (0, [4, 3], "ink", ink["id"]),
                (2, [6, 3], "ink", ink["id"]),
                (2, [6, 4], "overlap", overlap["id"]),
            ],
        )

        edited.cel("tips", 1).dot(NEW_INK, (5, 3))
        for pose in range(edited.count):
            with self.subTest(pose=pose):
                self.assert_migrated_pose(edited, pose)
        self.assertEqual(self.input_contents(), original)

    def test_migration_rejects_ink_extension_outside_full_travel(self):
        doc = Drawing(10, 8)
        doc.add_layer("tips").images[0].putpixel((7, 3), rgba(TIP_INK))
        self.save_bank(doc, "edge", dx=2)
        # This calm edit fits in the baked cel. At full right the added ink would land at x=10.
        self.make_record(((1, (8, 3), NEW_INK),))
        original = self.input_contents()

        self.assertRegex(self.migrate(status=2), r"(?i)travel|outside|out of bounds")
        self.assertFalse(self.output.exists())
        self.assertEqual(self.input_contents(), original)

    def test_migration_combines_erasures_across_different_underpaint(self):
        doc = Drawing(11, 8)
        bough = doc.add_layer("bough").images[0]
        bough.putpixel((4, 3), rgba("#613e36"))
        bough.putpixel((6, 3), rgba("#ecad50"))
        doc.add_layer("tips").images[0].paste(rgba(TIP_INK), (4, 2, 7, 5))
        self.save_bank(doc, "layered")
        edited = self.make_record(((0, (4, 3), "#00000000"), (2, (6, 3), "#00000000")))
        original = self.input_contents()

        self.migrate()
        (entry,) = ledger.active(ledger.load(self.output))
        self.assertEqual(
            (entry["scope"], entry["part"], entry["at"], entry["after"]), ("ink", "tips", [5, 3], None)
        )
        for pose in (0, 2):
            with self.subTest(pose=pose):
                self.assert_migrated_pose(edited, pose)
        self.assertEqual(self.input_contents(), original)

    def test_one_layer_erasure_does_not_bake_the_lower_color_into_the_source(self):
        doc = Drawing(11, 8)
        doc.add_layer("bough").images[0].putpixel((5, 3), rgba("#613e36"))
        doc.add_layer("tips").images[0].paste(rgba(TIP_INK), (4, 2, 7, 5))
        self.save_bank(doc, "layered")
        edited = self.make_record(((1, (5, 3), "#00000000"),))
        self.migrate()
        (entry,) = ledger.active(ledger.load(self.output))
        self.assertEqual((entry["scope"], entry["after"]), ("ink", None))
        self.assert_migrated_pose(edited, 1)

    def test_migration_refuses_conflicting_colors_for_one_source_texel(self):
        self.make_record(((0, (4, 3), NEW_INK), (2, (6, 3), "#ecad50")))
        original = self.input_contents()

        self.assertRegex(self.migrate(status=2), r"(?i)conflict|contradict")
        self.assertFalse(self.output.exists())
        self.assertEqual(self.input_contents(), original)

    def test_migration_checks_the_bank_against_the_source_and_motion(self):
        forged = Drawing.load(self.bank)
        forged.cel("tips", 0).dot("#ecad50", (4, 3))
        forged_path = self.root / "forged-maple"
        forged.save(forged_path)
        self.make_record(((0, (4, 3), NEW_INK),), bank=forged_path)
        self.assertEqual(read_json(self.record)["source"], forged.fingerprint())

        self.assertRegex(self.migrate(bank=forged_path, status=2), r"(?i)bank|arrangement")
        self.assertFalse(self.output.exists())

    def test_migration_refuses_to_overwrite_a_ledger_or_the_retouch_record(self):
        self.make_record(((0, (4, 3), NEW_INK),))
        write_json(self.output, {"schema": 1, "source": self.source.name, "entries": []}, expected=None)

        for path in (self.output, self.record):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                self.assertRegex(self.migrate(out=path, status=2), r"(?i)already exists|overwrite")
                self.assertEqual(path.read_bytes(), original)

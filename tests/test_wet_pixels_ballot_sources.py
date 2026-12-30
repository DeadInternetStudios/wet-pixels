"""Exercise local pair-plan paths using disposable artwork fixtures."""

import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.ballot_sources import read_pairs


class BallotSourceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.plan = self.root / "pairs.json"
        self.png = self.root / "image.png"
        self.png.write_bytes(b"not decoded")
        self.ora = self.root / "edit.ora"
        self.ora.write_bytes(b"not decoded")
        self.pair = {"id": "comparison", "a": self.png.name, "b": self.ora.name}

    def write(self, records):
        self.plan.write_text(json.dumps(records), encoding="utf-8")

    def read_pair(self, **changes):
        self.write([{**self.pair, **changes}])
        return read_pairs(self.plan)

    def test_resolves_sources_and_preserves_labels(self):
        asset_dir = self.root / "Art studies"
        asset_dir.mkdir()
        webp = asset_dir / " café.WEBP"
        webp.write_bytes(b"not decoded")
        drawing = asset_dir / "ink"
        drawing.mkdir()
        (drawing / "drawing.json").write_bytes(b"\xff")
        webp_label = "./Art studies/ café.WEBP"
        drawing_label = "Art studies/ink"
        records = [
            self.pair,
            {
                "id": " second ",
                "a": webp_label,
                "b": drawing_label,
                "question": " Outline?\n",
                "expected": "b",
            },
            {"id": "reuse", "a": self.png.name, "b": drawing_label},
        ]
        self.write(records)
        pairs, sources = read_pairs(self.plan)
        self.assertEqual(pairs, [{"question": "", **record} for record in records])
        self.assertEqual(
            sources,
            {self.png.name: self.png, self.ora.name: self.ora, webp_label: webp, drawing_label: drawing},
        )

    def test_rejects_malformed_pairs_and_duplicate_json_fields(self):
        with self.assertRaisesRegex(ValueError, "recognized fields"):
            self.read_pair(left="a")
        document = '[{"id":"comparison","a":"image.png","a":"other.png","b":"edit.ora"}]'
        self.plan.write_text(document, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            read_pairs(self.plan)

    def test_rejects_absolute_paths_and_traversal(self):
        (self.root / "nested").mkdir()
        for label in (
            str(self.png),
            "../image.png",
            "nested/../image.png",
            r"nested\..\image.png",
            r"nested\.. \image.png",
            r"C:\image.png",
            "C:image.png",
            r"\image.png",
            r"\\server\art\image.png",
            ".",
            "image\0.png",
        ):
            with (
                self.subTest(label=label),
                self.assertRaisesRegex(ValueError, "inside the pair plan directory"),
            ):
                self.read_pair(a=label)

    def test_rejects_missing_unsupported_and_reserved_sources(self):
        (self.root / "empty").mkdir()
        (self.root / "bad-drawing" / "drawing.json").mkdir(parents=True)
        (self.root / "image.jpeg").touch()
        for label, message in (
            ("missing.png", "source 'a'"),
            ("empty", "drawing.json"),
            ("bad-drawing", "regular drawing.json"),
            ("image.jpeg", "regular .png"),
            ("NUL.png", "device names"),
            ("nested/COM¹/image.png", "device names"),
            ("image.png:layer.png", "alternate data streams"),
        ):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, message):
                self.read_pair(a=label)

    def test_rejects_symlinked_art_paths_and_manifest(self):
        assets = self.root / "art"
        assets.mkdir()
        (assets / "image.png").touch()
        drawing = self.root / "drawing"
        drawing.mkdir()
        try:
            (self.root / "linked-art").symlink_to(assets, target_is_directory=True)
            (self.root / "linked.png").symlink_to(self.png)
            (drawing / "drawing.json").symlink_to(self.png)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        for label in ("linked-art/image.png", "linked.png", "drawing"):
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, "symlink"):
                self.read_pair(a=label)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO creation unavailable")
    def test_rejects_special_file_without_opening_it(self):
        os.mkfifo(self.root / "pipe.png")
        with self.assertRaisesRegex(ValueError, "regular .png"):
            self.read_pair(a="pipe.png")

    def test_rejects_distinct_labels_for_the_same_file_in_one_pair(self):
        with self.assertRaisesRegex(ValueError, "distinct sources"):
            self.read_pair(b=f"./{self.png.name}")
        linked = self.root / "hard-link.png"
        os.link(self.png, linked)
        with self.assertRaisesRegex(ValueError, "distinct sources"):
            self.read_pair(b=linked.name)

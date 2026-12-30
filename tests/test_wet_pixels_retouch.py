"""Drawing and retouch round trips using temporary PNG and JSON files."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels import retouch
from wet_pixels.drawing import Drawing
from wet_pixels.vault import read_json, write_json


class DrawingStorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "drawing"
        self.manifest = self.path / "drawing.json"

        self.drawing = Drawing(
            4, 3, count=3, ms=75, pivot=(-1, 3), palette={"sample": "#2a587c92"}, clip="sample", loop=False
        )
        self.drawing.add_layer("paper", before="ink")
        self.drawing.add_layer("guide", "guide")
        self.drawing.cel("paper").dot("sample", (0, 0))
        self.drawing.cel("ink", 0).dot("sample", (0, 0))
        self.drawing.cel("ink", 1).dot("#12335500", (1, 0))
        self.drawing.cel("ink", 2).dot("sample", (0, 0))
        self.drawing.cel("guide", 1).dot("#e33a89", (0, 2))
        frame = self.drawing.frames[2]
        frame.ms = 121
        frame.sockets = {"mark": [-1, 2]}
        frame.contacts = {"base": [2, 3]}
        frame.boxes = {"area": [-1, 0, 3, 2]}
        frame.events = ["read"]
        self.drawing.save(self.path)

    def test_roundtrip_preserves_metadata_and_exact_rgba(self):
        loaded = Drawing.load(self.path)
        self.assertEqual(loaded.info(), self.drawing.info())
        self.assertEqual(loaded.frames, self.drawing.frames)
        self.assertEqual(loaded.fingerprint(), self.drawing.fingerprint())
        for source_layer in self.drawing.layers:
            for index, source_image in enumerate(source_layer.images):
                with self.subTest(layer=source_layer.name, frame=index):
                    loaded_image = loaded.cel(source_layer.name, index).image
                    self.assertEqual(loaded_image.tobytes(), source_image.tobytes())
        self.assertEqual(loaded.cel("ink", 1).at(1, 0), (18, 51, 85, 0))

    def test_shared_png_cels_and_layers_are_independently_editable(self):
        ink = next(layer for layer in read_json(self.manifest)["layers"] if layer["name"] == "ink")
        self.assertEqual(ink["cels"], [0, 1, 0])
        self.assertEqual(
            sorted(path.name for path in (self.path / "layers" / "ink").glob("*.png")),
            ["0000.png", "0001.png"],
        )

        loaded = Drawing.load(self.path)
        loaded.cel("ink", 2).dot("#444444", (0, 0))
        self.assertEqual(loaded.cel("ink", 2).at(0, 0), (68, 68, 68, 255))
        self.assertEqual(loaded.cel("ink", 0).at(0, 0), (42, 88, 124, 146))
        self.assertEqual(loaded.cel("paper", 0).at(0, 0), (42, 88, 124, 146))
        loaded.cel("paper", 0).dot("#00ffaa", (0, 0))
        self.assertEqual(loaded.cel("ink", 0).at(0, 0), (42, 88, 124, 146))
        self.assertEqual(loaded.cel("ink", 2).at(0, 0), (68, 68, 68, 255))

    def test_save_cannot_overwrite_an_existing_drawing(self):
        original_files = {file: file.read_bytes() for file in self.path.rglob("*") if file.is_file()}
        with self.assertRaises(ValueError):
            Drawing(1, 1).save(self.path)
        self.assertEqual(
            {file: file.read_bytes() for file in self.path.rglob("*") if file.is_file()}, original_files
        )

    def test_load_rejects_missing_or_unsupported_schema_and_malformed_metadata(self):
        valid = read_json(self.manifest)
        cases = {
            "legacy schema": {**valid, "schema": 0},
            "missing schema": {key: value for key, value in valid.items() if key != "schema"},
            "boolean schema": {**valid, "schema": True},
            "float schema": {**valid, "schema": 1.0},
            "string schema": {**valid, "schema": "1"},
            "wrong root type": [],
            "wrong frame type": {**valid, "frames": {}},
            "invalid loop flag": {**valid, "loop": "false"},
        }
        for name, manifest in cases.items():
            with self.subTest(case=name):
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError):
                    Drawing.load(self.path)

    def test_load_rejects_malformed_cel_references(self):
        valid = read_json(self.manifest)
        cases = {
            "short table": [0, 1],
            "forward reference": [1, 1, 0],
            "indirect reference": [0, 0, 1],
            "boolean index": [0, 1, False],
        }
        for name, cels in cases.items():
            with self.subTest(case=name):
                manifest = deepcopy(valid)
                ink = next(layer for layer in manifest["layers"] if layer["name"] == "ink")
                ink["cels"] = cels
                self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError):
                    Drawing.load(self.path)


class RetouchTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.base_path = root / "base"
        self.done_path = root / "done"
        self.record_path = root / "retouch.json"

        base = Drawing(4, 2, count=2)
        base.add_layer("paper", before="ink")
        base.cel().dot("#102030", (0, 0))
        base.cel().dot("#141e2800", (1, 0))
        base.cel().dot("#1e325020", (2, 0))
        base.save(self.base_path)

        done = Drawing.load(self.base_path)
        done.cel().dot(None, (0, 0))
        done.cel().dot("#5a1e3c00", (1, 0))
        done.cel().dot("#1e325080", (2, 0))
        done.cel("ink", 1).dot("#302010", (0, 0))
        done.cel("paper", 0).dot("#605040", (0, 0))
        done.save(self.done_path)

        self.base = Drawing.load(self.base_path)
        self.done = Drawing.load(self.done_path)
        self.record = retouch.make(self.base, self.done)

    def test_json_roundtrip_preserves_erasures_and_transparent_rgb(self):
        write_json(self.record_path, self.record, expected=None)
        record = read_json(self.record_path)
        self.assertEqual(record, self.record)
        self.assertEqual(record["source"], self.base.fingerprint())
        edits = {(edit["layer"], edit["frame"]): edit["pixels"] for edit in record["edits"]}
        self.assertEqual(
            edits,
            {
                ("ink", 0): [
                    [0, 0, "#102030", "#00000000"],
                    [1, 0, "#141e2800", "#5a1e3c00"],
                    [2, 0, "#1e325020", "#1e325080"],
                ],
                ("ink", 1): [[0, 0, "#00000000", "#302010"]],
                ("paper", 0): [[0, 0, "#00000000", "#605040"]],
            },
        )

        before = self.base.fingerprint()
        candidate, conflicts = retouch.apply(self.base, record)
        self.assertEqual(conflicts, [])
        self.assertEqual(candidate.fingerprint(), self.done.fingerprint())
        self.assertEqual(candidate.cel().at(0, 0), (0, 0, 0, 0))
        self.assertEqual(candidate.cel().at(1, 0), (90, 30, 60, 0))
        self.assertEqual(self.base.fingerprint(), before)

    def test_unrelated_pixel_patch_survives_retouch(self):
        cel = self.base.cel()
        patch = cel.grid(3, 0, 1, 1)
        patch["rows"] = ["p"]
        patch["key"] = {"p": "#29415b"}
        cel.patch(patch)
        self.done.cel().dot("#29415b", (3, 0))

        before = self.base.fingerprint()
        self.assertNotEqual(before, self.record["source"])
        candidate, conflicts = retouch.apply(self.base, self.record)
        self.assertEqual(conflicts, [])
        self.assertEqual(candidate.fingerprint(), self.done.fingerprint())
        self.assertEqual(self.base.fingerprint(), before)

    def test_changed_underpaint_reports_conflict_without_mutating_base(self):
        self.base.cel().dot("#be506240", (0, 0))
        self.base.cel().dot("#5a1e3c00", (1, 0))
        before = self.base.fingerprint()

        candidate, conflicts = retouch.apply(self.base, self.record)
        self.assertEqual(
            conflicts,
            [
                {
                    "frame": 0,
                    "layer": "ink",
                    "at": [0, 0],
                    "under": "#102030",
                    "new": "#be506240",
                    "artist": "#00000000",
                }
            ],
        )
        self.assertEqual(candidate.fingerprint(), self.done.fingerprint())
        self.assertEqual(self.base.fingerprint(), before)

    def test_duplicate_edits_are_rejected_without_mutating_base(self):
        before = self.base.fingerprint()
        within_edit = deepcopy(self.record)
        pixels = within_edit["edits"][0]["pixels"]
        pixels.append(pixels[0].copy())
        across_edits = deepcopy(self.record)
        across_edits["edits"].append(deepcopy(across_edits["edits"][0]))

        for record in (within_edit, across_edits):
            with self.assertRaisesRegex(ValueError, "Duplicate retouch location"):
                retouch.apply(self.base, record)
            self.assertEqual(self.base.fingerprint(), before)

    def test_apply_requires_an_integer_schema_version(self):
        for schema in (True, 1.0, "1", 0):
            with self.subTest(schema=schema):
                record = {**self.record, "schema": schema}
                with self.assertRaises(ValueError):
                    retouch.apply(self.base, record)

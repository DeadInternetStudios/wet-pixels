import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.map_plan import read_plan


class MapPlanTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "plan.json"
        self.art = self.root / "art" / "tile"
        self.art.mkdir(parents=True)
        (self.art / "drawing.json").write_bytes(b"\xff")
        self.layer = {"name": "ground", "art": "art/tile", "rows": [[0, None], [4095, 1]]}
        self.plan = {
            "size": [1, 8192],
            "pitch": [4096, 2],
            "origin": [-32768, 32767],
            "layers": [self.layer],
        }

    def read(self, **changes):
        self.path.write_text(json.dumps({**self.plan, **changes}), encoding="utf-8")
        return read_plan(self.path)

    def test_normalizes_defaults_and_preserves_layer_order(self):
        other = {
            **self.layer,
            "name": "walls",
            "rows": [[0]],
            "start": [32766, -32768],
            "offset": [-32768, 32767],
            "solid": True,
        }
        data = self.read(layers=[other, self.layer])
        self.assertEqual(
            data,
            {
                **self.plan,
                "grid": "diamond",
                "layers": [other, {**self.layer, "start": [0, 0], "offset": [0, 0], "solid": False}],
            },
        )
        self.assertEqual(json.loads(json.dumps(data)), data)
        self.assertEqual(self.read(grid="square")["grid"], "square")
        self.assertEqual(read_plan(str(self.path))["grid"], "square")

    def test_rejects_bad_plan_fields(self):
        for field, value in (
            ("size", [0, 4]),
            ("size", [4, 8193]),
            ("size", [True, 4]),
            ("pitch", [0, 4]),
            ("pitch", [4, 4098]),
            ("pitch", [4, 3]),
            ("pitch", [2.0, 4]),
            ("origin", [0]),
            ("origin", [0, 32768]),
            ("origin", [False, 4]),
            ("grid", "isometric"),
            ("extra", False),
        ):
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                self.read(**{field: value})
        for payload, message in (
            ("[]", "object"),
            ("{}", "missing"),
            ('{"size":0,"size":1}', "duplicate JSON key"),
            ('{"grid":', "map plan"),
        ):
            self.path.write_text(payload, encoding="utf-8")
            with self.subTest(payload=payload), self.assertRaisesRegex(ValueError, message):
                read_plan(self.path)

    def test_rejects_bad_layers(self):
        for layers, message in (
            ([], "1 to 32"),
            ([self.layer] * 33, "1 to 32"),
            ({}, "layers"),
            ([None], "object"),
            ([{"name": "ground", "art": "art/tile"}], "rows"),
            ([self.layer, self.layer], "duplicates"),
            ([{**self.layer, "name": "com1"}], "slug"),
            ([{**self.layer, "name": "First Layer"}], "slug"),
            ([{**self.layer, "solid": 1}], "solid"),
            ([{**self.layer, "offset": None}], "offset"),
            ([{**self.layer, "offset": [-32769, 0]}], "offset"),
            ([{**self.layer, "start": [0, True]}], "start"),
            ([{**self.layer, "start": [32766, 0]}], "width"),
            ([{**self.layer, "start": [0, 32766]}], "height"),
            ([{**self.layer, "extra": 0}], "extra"),
        ):
            with self.subTest(layers=layers), self.assertRaisesRegex(ValueError, message):
                self.read(layers=layers)

    def test_rejects_bad_rows(self):
        for rows, message in (
            ([], "nonempty"),
            ([[]], "nonempty"),
            (["0"], "nonempty"),
            ([[0, 1], [1]], "2 cells"),
            ([[0], 1], "1 cells"),
            ([[None]], "at least one tile"),
            ([[False]], "cel"),
            ([[0.0]], "cel"),
            ([[-1]], "cel"),
            ([[4096]], "cel"),
        ):
            with self.subTest(rows=rows), self.assertRaisesRegex(ValueError, message):
                self.read(layers=[{**self.layer, "rows": rows}])

    def test_matrix_limit_counts_empty_cells_in_all_layers(self):
        rows = [[0] + [None] * 255] + [[None] * 256] * 255
        full = {**self.layer, "rows": rows}
        last = {**self.layer, "name": "last", "rows": [[0]]}
        self.read(layers=[full])
        with self.assertRaisesRegex(ValueError, "65536 matrix cells"):
            self.read(layers=[full, last])

    def test_rejects_bad_art_paths_and_file_types(self):
        (self.root / "drawing.json").write_text("{}", encoding="utf-8")
        (self.root / "empty").mkdir()
        (self.root / "wrong" / "drawing.json").mkdir(parents=True)
        for art in (
            "",
            1,
            "art/\x00",
            ".",
            "missing",
            "empty",
            "wrong",
            "art/tile/drawing.json",
            "art/../art/tile",
            str(self.art),
            "C:/art/tile",
            "C:art/tile",
        ):
            with self.subTest(art=art), self.assertRaisesRegex(ValueError, r"layers\[0\]\.art"):
                self.read(layers=[{**self.layer, "art": art}])

    def test_rejects_symlinked_art_components(self):
        manifest_link = self.root / "manifest-link"
        manifest_link.mkdir()
        try:
            (self.root / "linked-art").symlink_to(self.art, target_is_directory=True)
            (self.root / "linked-parent").symlink_to(self.art.parent, target_is_directory=True)
            (manifest_link / "drawing.json").symlink_to(self.art / "drawing.json")
            (self.root / "dangling").symlink_to(self.root / "missing", target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        for art in ("linked-art", "linked-parent/tile", "manifest-link", "dangling"):
            with self.subTest(art=art), self.assertRaisesRegex(ValueError, r"layers\[0\]\.art"):
                self.read(layers=[{**self.layer, "art": art}])


if __name__ == "__main__":
    unittest.main()

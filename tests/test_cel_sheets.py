import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import Drawing


class CelSheets(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.path = self.root / "drawing"
        self.drawing = Drawing(
            3, 2, count=7, pivot=(-1, 2), palette={"accent": "#296e83"}, clip="step", loop=False
        )
        self.drawing.add_layer("normals", "normal", before="ink")
        for i, frame in enumerate(self.drawing.frames):
            frame.ms = 13 + i * 7
            frame.sockets["hand"] = [i, 1]
            frame.contacts["foot"] = [i - 1, 2]
            frame.boxes["body"] = [i, 0, 2, 1]
            frame.events = ["contact"] if i == 4 else []
            self.drawing.cel(i=i).image.putpixel((0, 0), (12, i, 34, 0))
            self.drawing.cel(i=i).image.putpixel((2, 1), (64, i, 128, 127))
            self.drawing.cel("normals", i).image.putpixel((1, 1), (128, i, 255, 255))
        self.drawing.layer("ink").images[4] = self.drawing.cel().image.copy()

    def manifest(self):
        return json.loads((self.path / "drawing.json").read_text(encoding="utf-8"))

    def write_manifest(self, data):
        (self.path / "drawing.json").write_text(json.dumps(data), encoding="utf-8")

    def page(self, name="ink", index=0):
        return self.path / "layers" / name / f"sheet-{index:04d}.png"

    def test_default_preserves_legacy_cels_and_references(self):
        self.drawing.save(self.path)
        data = self.manifest()
        self.assertEqual(data["schema"], 1)
        self.assertNotIn("grid", data)
        self.assertEqual(data["layers"][1]["cels"], [0, 1, 2, 3, 0, 5, 6])
        self.assertEqual(
            sorted(p.name for p in (self.path / "layers" / "ink").iterdir()),
            ["0000.png", "0001.png", "0002.png", "0003.png", "0005.png", "0006.png"],
        )
        self.assertEqual(Drawing.load(self.path).fingerprint(), self.drawing.fingerprint())

    def test_native_pages_preserve_pixels_metadata_and_layer_order(self):
        self.drawing.save(self.path, sheets=(3, 2))
        data = self.manifest()
        self.assertEqual(data["schema"], 2)
        self.assertEqual(data["grid"], [3, 2])
        self.assertEqual([layer["name"] for layer in data["layers"]], ["normals", "ink"])
        for layer, record in zip(self.drawing.layers, data["layers"]):
            with self.subTest(layer=layer.name):
                self.assertEqual(record["cels"], list(range(7)))
                self.assertEqual(
                    sorted(p.name for p in self.page(layer.name).parent.iterdir()),
                    ["sheet-0000.png", "sheet-0001.png"],
                )
                with Image.open(self.page(layer.name)) as page:
                    self.assertEqual((page.mode, page.size), ("RGBA", (9, 4)))
                    for i, (x, y) in enumerate(((0, 0), (3, 0), (6, 0), (0, 2), (3, 2), (6, 2))):
                        self.assertEqual(
                            page.crop((x, y, x + 3, y + 2)).tobytes(), layer.images[i].tobytes()
                        )
                with Image.open(self.page(layer.name, 1)) as page:
                    self.assertEqual((page.mode, page.size), ("RGBA", self.drawing.size))
                    self.assertEqual(page.tobytes(), layer.images[6].tobytes())
        self.assertEqual(Drawing.load(self.path).fingerprint(), self.drawing.fingerprint())

    def test_editing_one_repeated_cel_keeps_the_other_cel(self):
        self.drawing.save(self.path, sheets=(3, 2))
        with Image.open(self.page()) as source:
            edited = source.copy()
        color = (210, 8, 24, 166)
        edited.putpixel((5, 3), color)
        edited.save(self.page())
        loaded = Drawing.load(self.path)
        self.drawing.cel(i=4).image.putpixel((2, 1), color)
        self.assertEqual(loaded.fingerprint(), self.drawing.fingerprint())

        loaded.cel().image.putpixel((0, 0), (0, 0, 0, 0))
        self.assertEqual(loaded.cel(i=4).image.getpixel((0, 0)), (12, 0, 34, 0))

    def test_automatic_grid_bounds_each_page_and_allows_wide_native_cels(self):
        for size in [(1025, 2), (2, 1025), (2049, 2), (2, 2049)]:
            with self.subTest(size=size):
                self.path = self.root / f"{size[0]}-{size[1]}"
                drawing = Drawing(*size, count=3)
                drawing.save(self.path, sheets=True)
                data = self.manifest()
                self.assertEqual(data["schema"], 2)
                self.assertEqual(len(data["grid"]), 2)
                for cells, pixels in zip(data["grid"], size):
                    self.assertGreaterEqual(cells, 1)
                    self.assertLessEqual(cells * pixels, max(2048, pixels))
                for file in self.page().parent.glob("sheet-*.png"):
                    with Image.open(file) as page:
                        for page_axis, cel_axis in zip(page.size, size):
                            self.assertLessEqual(page_axis, max(2048, cel_axis))
                self.assertEqual(Drawing.load(self.path).fingerprint(), drawing.fingerprint())

    def test_invalid_save_grids_leave_no_directory(self):
        for grid in (1, (0, 1), (-1, 1), (False, 1), (1, True), (1.0, 1), (1,), (683, 1), (1, 1025)):
            with self.subTest(grid=grid):
                with self.assertRaises(ValueError):
                    self.drawing.save(self.path, sheets=grid)
                self.assertFalse(self.path.exists())

    def test_load_rejects_missing_or_invalid_grids(self):
        Drawing(3, 2).save(self.path, sheets=(1, 1))
        data = self.manifest()
        del data["grid"]
        self.write_manifest(data)
        with self.assertRaises(ValueError):
            Drawing.load(self.path)
        for grid in (
            None,
            "1x1",
            [1],
            [1, 1, 1],
            [0, 1],
            [1, 0],
            [True, 1],
            [1, True],
            [1.0, 1],
            [683, 1],
            [1, 1025],
        ):
            with self.subTest(grid=grid):
                self.write_manifest({**data, "grid": grid})
                with self.assertRaises(ValueError):
                    Drawing.load(self.path)

    def test_load_rejects_invalid_cel_indices_and_layer_paths(self):
        self.drawing.save(self.path, sheets=(3, 2))
        data = self.manifest()
        layer = data["layers"][1]
        cels = layer["cels"]
        for invalid in (
            None,
            cels[:-1],
            [False, *cels[1:]],
            [0, 0, *cels[2:]],
            [1, 0, *cels[2:]],
            [*cels[:-1], 7],
        ):
            with self.subTest(cels=invalid):
                layer["cels"] = invalid
                self.write_manifest(data)
                with self.assertRaises(ValueError):
                    Drawing.load(self.path)
        layer.update(cels=cels, name="../normals")
        self.write_manifest(data)
        with self.assertRaises(ValueError):
            Drawing.load(self.path)

    def test_load_rejects_wrong_sheet_size(self):
        self.drawing.save(self.path, sheets=(3, 2))
        Image.new("RGBA", (6, 2)).save(self.page(index=1))
        with self.assertRaises(ValueError):
            Drawing.load(self.path)

    def test_load_rejects_nontransparent_padding_on_the_last_row(self):
        self.drawing.save(self.path, sheets=(2, 2))
        with Image.open(self.page(index=1)) as source:
            self.assertEqual(source.size, (6, 4))
            edited = source.copy()
        edited.putpixel((5, 3), (35, 75, 110, 0))
        edited.save(self.page(index=1))
        self.assertEqual(Drawing.load(self.path).fingerprint(), self.drawing.fingerprint())
        edited.putpixel((5, 3), (35, 75, 110, 1))
        edited.save(self.page(index=1))
        with self.assertRaises(ValueError):
            Drawing.load(self.path)

    def test_load_rejects_symlinked_paths(self):
        for i, relative in enumerate(
            (".", "drawing.json", "layers", "layers/ink", "layers/ink/sheet-0000.png")
        ):
            with self.subTest(relative=relative):
                path = self.root / f"project-{i}"
                self.drawing.save(path, sheets=(3, 2))
                link = path / relative
                target = link.rename(self.root / f"target-{i}")
                try:
                    link.symlink_to(target, target_is_directory=target.is_dir())
                except OSError as error:
                    if os.name != "nt":
                        raise
                    self.skipTest(f"symlink creation unavailable: {error}")
                with self.assertRaises(ValueError):
                    Drawing.load(path)

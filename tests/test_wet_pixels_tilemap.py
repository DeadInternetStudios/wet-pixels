"""Cell ownership, paint coverage, atlas placement and portable tile output."""

import contextlib
import io
import json
from pathlib import Path
import re
import struct
import sys
import unittest
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.cli import main
from wet_pixels.tilemap import Grid, Map


class GridTest(unittest.TestCase):
    def test_exact_paving(self):
        for kind in ("diamond", "square"):
            for w, h in [(2, 2), (4, 6), (16, 16), (18, 12), (32, 16), (64, 32), (30, 14)]:
                with self.subTest(w=w, h=h, kind=kind):
                    grid = Grid((w, h), (-1, 5), kind)
                    stamp = grid.footprint()
                    owners = {}
                    for i in range(-2, 3):
                        for j in range(-2, 3):
                            cx, cy = grid.center((i, j))
                            for x in range(w):
                                for y in range(h):
                                    if not stamp.getpixel((x, y)):
                                        continue
                                    p = (cx + x - w // 2, cy + y - h // 2)
                                    self.assertNotIn(p, owners)
                                    owners[p] = i, j
                    self.assertEqual(len(owners), 25 * w * h // (2 if kind == "diamond" else 1))
                    for y in range(5 - h, 5 + h):
                        for x in range(-1 - w, -1 + w):
                            self.assertEqual(grid.pick((x, y)), owners[(x, y)])

    def test_bad_geometry(self):
        for value in [(0, 2), (2, 3), (4, "5"), (4, 4, 4)]:
            with self.assertRaises(ValueError):
                Grid(value)
        with self.assertRaises(ValueError):
            Grid((8, 8), grid="hex")


class TileTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = self.root / "plan.json"
        art = Drawing(16, 16, count=4, pivot=(8, 4), clip="ice")
        self.grid = Grid((16, 8), (32, 16))
        mask = self.grid.footprint()
        for i, col in enumerate(["#fa3333", "#33ddff", "#3322ff", "#ffaa55"]):
            art.cel("ink", i).image.paste(col, (0, 0, 16, 8), mask)
        art.cel("ink", 3).dot(None, (6, 3))
        art.save(self.root / "ice")
        self.base = dict(art="ice", name="shelf", rows=[[2, 1], [None, 0]], start=[-1, 0], solid=True)
        self.layers = [self.base, dict(art="ice", name="snow", rows=[[2]], offset=[5, -2])]
        self.data = dict(size=[64, 40], origin=[32, 16], pitch=[16, 8], layers=self.layers)

    def plan_file(self):
        self.plan.write_text(json.dumps(self.data), encoding="utf-8")
        return self.plan

    def test_shared_atlas_and_map_cells(self):
        m = Map(self.plan_file())
        out = self.root / "scene"
        self.assertEqual(m.write(out, columns=2), dict(size=[64, 40], tiles=4, layers=2, cells=4))
        scene = (out / "map.tscn").read_text()
        self.assertEqual(scene.count('type="TileMapLayer"'), 2)
        self.assertIn("position = Vector2(29, 10)", scene)
        code = re.findall(r"tile_map_data = PackedByteArray\((.*?)\)", scene)
        cells = bytes(map(int, code[0].split(",")))
        self.assertEqual(cells[:2], b"\x00\x00")
        self.assertEqual(
            list(struct.iter_unpack("<hhHHHH", cells[2:])),
            [(-1, 0, 0, 0, 1, 0), (0, 0, 0, 1, 0, 0), (0, 1, 0, 0, 0, 0)],
        )
        data = json.loads((out / "map.json").read_text())
        self.assertEqual(list(data["atlas"]), ["ice"])
        tiles = (out / "tiles.tres").read_text()
        self.assertIn("tile_layout = 5", tiles)
        self.assertEqual(tiles.count("texture_origin = Vector2i(0, -4)"), 4)
        with Image.open(out / "preview.png") as preview, Image.open(out / "tiles_0.png") as atlas:
            self.assertEqual(preview.tobytes(), m.paint().tobytes())
            self.assertEqual(atlas.size, (32, 32))
            self.assertEqual(preview.getpixel((37, 14)), (51, 34, 255, 255))
        self.assertNotEqual(m.paint(layers=["shelf"]).tobytes(), m.paint().tobytes())
        with self.assertRaisesRegex(ValueError, "Unknown"):
            m.paint(layers=["missing"])
        with self.assertRaises(FileExistsError):
            m.write(out)

    def test_bad_paint_points_to_missing_local_pixel(self):
        self.base["rows"][0][0] = 3
        with self.assertRaisesRegex(ValueError, r"ice cel 3.*\(6, 3\)"):
            Map(self.plan_file())
        self.base["solid"] = False
        self.assertEqual(Map(self.plan_file()).paint().getpixel((22, 11))[3], 0)
        self.base["rows"][0][0] = 5
        with self.assertRaisesRegex(ValueError, "missing cel 5"):
            Map(self.plan_file())

    def test_square_with_overhang_and_portable_export(self):
        self.data.update(grid="square")
        self.base.update(solid=False)
        out = self.root / "portable"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIn(main(["tiles", str(self.plan_file()), "--no-godot", "-o", str(out)]), (None, 0))
        self.assertEqual(sorted(f.name for f in out.iterdir()), ["map.json", "preview.png", "tiles_0.png"])
        with Image.open(out / "preview.png") as art:
            self.assertEqual(art.getpixel((16, 16)), (51, 34, 255, 255))

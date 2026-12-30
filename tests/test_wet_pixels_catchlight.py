"""Lamp-space fields, per-cel atlases and lossless Godot data textures."""

from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, Palette
from wet_pixels.catchlight import Catchlight, OFF, atlas, plane, region, sweep, stack, pack, unpack
from wet_pixels.export import export


def palette():
    return Palette({"#264075": [(v, 2 * v, 3 * v) for v in range(25)]})


class LightingTests(unittest.TestCase):
    def test_converter_preserves_values_below_the_import_alpha_threshold(self):
        field = Image.new("RGBA", (256, 6))
        field.putdata([(x, y * 8, 255 - x, (x + y) % 256) for y in range(6) for x in range(256)])
        texture = pack(field)
        self.assertEqual(texture.size, (256, 8))
        self.assertEqual(texture.mode, "RGB")
        self.assertEqual(texture.getpixel((17, 6)), (17, 19, 21))
        self.assertEqual(texture.getpixel((17, 7)), (18, 20, 22))
        self.assertEqual(unpack(texture).tobytes(), field.tobytes())
        self.assertEqual(unpack(texture.convert("RGBA")).tobytes(), field.tobytes())

    def test_levels_and_coverage(self):
        field = stack(*(plane((4, 1)) for _ in range(3)))
        hit = region((8, 32), (13, 19))
        for x, y in [(0, 0), (1, 1), (2, 0), (2, 1), (3, 0), (3, 2)]:
            field.putpixel((x, y), hit)
        base = Image.new("RGBA", (4, 1), (38, 64, 117, 127))
        base.putpixel((3, 0), (41, 42, 45, 200))
        fx = Catchlight(field, palette(), spacing=(2, 1))
        self.assertEqual(fx.levels((16, 32)), [16, 12, 24, 0])
        self.assertEqual(fx.levels((16, 32), 128), [8, 6, 14, 0])
        self.assertEqual(fx.levels((29, 32)), [0] * 4)
        self.assertEqual(fx.levels((16, 51)), [0] * 4)
        app = fx.paint(base, (16, 32))
        self.assertEqual(app.getpixel((1, 0)), (12, 24, 36, 127))
        self.assertEqual(app.getpixel((3, 0)), base.getpixel((3, 0)))
        self.assertEqual(base.getpixel((1, 0)), (38, 64, 117, 127))

    def test_two_paths_and_the_move_across_the_edge(self):
        target = plane((10, 7))
        sweep(
            target,
            [(2, 3, 18, 21), (8, 3, 34, 27)],
            (2, 7),
            width=4,
            cross=(4, -2),
            origin=(10, 1),
            spacing=(2, 1),
        )
        self.assertEqual(target.getpixel((5, 3)), (8, 23, 2, 7))
        self.assertEqual(target.getpixel((5, 4)), (10, 21, 2, 7))
        self.assertEqual(target.getpixel((5, 0)), OFF)
        with self.assertRaises(ValueError):
            sweep(target, [(1, 2, 5, 6), (1, 2, 7, 9)], 3)
        with self.assertRaises(ValueError):
            sweep(target, [(0, 1, 6, 10), (1, 1, 5, 4)], 3, spacing=(0, 1))

    def test_atlas_uses_the_exported_clip_layout(self):
        doc = Drawing(7, 3, count=5)
        frames = [Image.new("RGBA", (7, 9)) for _ in range(5)]
        for i, field in enumerate(frames):
            for j in range(3):
                field.paste((i, j, 15, 12 + j), (0, 3 * j, 7, 3 * j + 3))
        with TemporaryDirectory() as td:
            clip = export(doc, Path(td) / "actor", columns=2)["clips"]["idle"]
        target = atlas(clip, frames)
        self.assertEqual(target.size, (14, 27))
        for i in range(5):
            for j in range(3):
                self.assertEqual(
                    target.getpixel((i % 2 * 7 + 6, 9 * j + i // 2 * 3 + 2)), (i, j, 15, 12 + j)
                )
        self.assertEqual(target.getpixel((12, 8)), OFF)
        with self.assertRaises(ValueError):
            atlas(clip, frames[1:])
        with self.assertRaises(ValueError):
            atlas(clip, frames + [frames[0]])

    def test_authoring_and_engine_files(self):
        field = stack(*(plane((3, 2)) for _ in range(3)))
        field.putpixel((0, 3), region((48, 74), (6, 2)))
        fx = Catchlight(field, palette())
        with TemporaryDirectory() as td:
            for name, packed in (("slow", False), ("high", True)):
                fx.write(td, name, packed=packed)
                q = Catchlight.load(
                    Path(td) / (name + ".field.png"), Path(td) / (name + ".keys.png"), packed=packed
                )
                self.assertEqual(q.field.tobytes(), field.tobytes())
                self.assertEqual(q.colors.columns, fx.colors.columns)
                with self.assertRaises(FileExistsError):
                    fx.write(td, name, packed=packed)

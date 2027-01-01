import struct
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import ase_data, ase_layers
from wet_pixels.ase_data import (
    Aseprite,
    AsepriteError,
    Cel,
    Frame,
    Layer,
    PaletteColor,
    Tag,
    Tilemap,
    Tileset,
)
from wet_pixels.ase_save import encode_aseprite


CLEAR = (0, 0, 0, 0)
RED = (153, 10, 23, 100)
GREEN = (17, 146, 21, 255)


def sprite(layers, *frames, size=(4, 3), tags=(), tilesets=(), flags=1):
    return Aseprite(*size, 32, 0, flags, tuple(frames), tuple(layers), tags, tilesets)


def layer(
    index,
    name="Paint",
    *,
    kind="image",
    level=0,
    parent=None,
    opacity=255,
    flags=3,
    tileset=None,
    uuid=None,
):
    return Layer(index, name, kind, level, parent, opacity, 0, flags, tileset, uuid)


def cel(index, image, *, pos=(0, 0), opacity=255, link=None):
    return Cel(index, *pos, opacity, 0, link, None, image)


def isolated(doc, index, *, scale=2, columns=None):
    source = ase_layers.sheet(doc, layers=[index], columns=columns)
    return source.resize((source.width * scale, source.height * scale), Image.Resampling.NEAREST)


class AseSaveTests(unittest.TestCase):
    def test_round_trip_groups_tilemaps_padding_and_baked_alpha(self):
        uuids = [bytes([index]) * 16 for index in range(1, 6)]
        layers = (
            layer(0, " Set ", kind="group", uuid=uuids[0]),
            layer(1, "Détail", level=1, parent=0, opacity=85, flags=19, uuid=uuids[1]),
            layer(2, "Hidden", kind="group", level=1, parent=0, flags=34, uuid=uuids[2]),
            layer(3, "Détail", kind="tilemap", level=2, parent=2, flags=7, tileset=13, uuid=uuids[3]),
            layer(4, "Outside", flags=2, uuid=uuids[4]),
        )
        tile_pixels = Image.new("RGBA", (1, 2))
        tile_pixels.putpixel((0, 1), GREEN)
        tileset = Tileset(13, "Tiles", 1, 1, 2, 1, 6, None, None, tile_pixels)
        grid = Tilemap(1, 1, 8, 0x1F, 0x80, 0x40, 0x20, b"\x01")
        tile_cel = Cel(3, 1, 0, 255, 0, None, None, None, grid)
        shared = Image.new("RGBA", (2, 2), RED)
        colors = (None, PaletteColor(RED, "Rød"), None, PaletteColor(GREEN))
        changed = (None, PaletteColor(RED, "Rød"), None, None, PaletteColor(GREEN, ""))
        tags = (
            Tag("All", 0, 2, "forward", 0),
            Tag("Back", 1, 2, "reverse", 65535),
            Tag("Idle", 1, 1, "ping_pong", 3),
            Tag("Return", 0, 2, "ping_pong_reverse", 4),
        )
        doc = sprite(
            layers,
            Frame(53, (cel(1, shared, pos=(-1, 1), opacity=153), tile_cel), colors),
            Frame(0, (cel(4, Image.new("RGBA", (1, 1), GREEN), pos=(3, 2)),), changed),
            Frame(311, (), changed),
            flags=7,
            tags=tags,
            tilesets=(tileset,),
        )
        sheets = {index: isolated(doc, index, columns=2) for index in (1, 3, 4)}
        self.assertEqual(sheets[1].getpixel((0, 2)), (153, 10, 23, 20))
        sheets[1].putpixel((4, 1), (161, 212, 83, 1))
        sheets[1].putpixel((3, 3), (255, 255, 255, 0))
        sheets[4].putpixel((15, 11), (255, 255, 255, 0))
        before = {index: image.tobytes() for index, image in sheets.items()}

        data = encode_aseprite(doc, sheets, columns=2, grid=(-2, 7, 32, 32))
        self.assertEqual(struct.unpack_from("<IHHHHH", data), (len(data), 0xA5E0, 3, 8, 6, 32))
        self.assertEqual(struct.unpack_from("<BBhhHH", data, 34), (1, 1, -2, 7, 32, 32))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "editable.aseprite"
            path.write_bytes(data)
            reloaded = ase_data.read_aseprite(path)

        self.assertEqual(
            reloaded.layers,
            (
                layers[0],
                replace(layers[1], opacity=255),
                layers[2],
                replace(layers[3], kind="image", tileset_index=None),
                layers[4],
            ),
        )
        self.assertEqual((reloaded.header_flags, reloaded.tilesets, reloaded.tags), (7, (), tags))
        self.assertEqual([frame.duration_ms for frame in reloaded.frames], [53, 0, 311])
        self.assertEqual([frame.palette for frame in reloaded.frames], [colors, changed, changed])
        self.assertEqual(ase_layers.visible_layers(reloaded), [1])
        self.assertEqual(reloaded.frames[2].cels, ())
        cropped, baked_tile = reloaded.frames[0].cels
        self.assertEqual((cropped.x, cropped.y, cropped.opacity, cropped.image.size), (0, 1, 255, (5, 5)))
        self.assertEqual((baked_tile.x, baked_tile.y, baked_tile.image.size), (2, 0, (2, 2)))
        for index, image in sheets.items():
            with self.subTest(layer=index):
                expected = Image.new("RGBA", image.size)
                expected.alpha_composite(image)
                actual = ase_layers.sheet(reloaded, layers=[index], columns=2)
                self.assertEqual(actual.tobytes(), expected.tobytes())
                self.assertEqual(image.tobytes(), before[index])
        self.assertEqual(shared.getpixel((0, 0)), RED)

    def test_linked_cels_survive_identical_edits_and_resolve_to_earlier_frames(self):
        shared = Image.new("RGBA", (1, 1), RED)
        doc = sprite(
            (layer(0),),
            Frame(10, (cel(0, shared, link=2),), None),
            Frame(20, (cel(0, shared, pos=(2, 1), link=0),), None),
            Frame(30, (cel(0, shared),), None),
            Frame(40, (cel(0, shared, link=2),), None),
            Frame(50, (cel(0, shared),), None),
            Frame(60, (cel(0, shared, link=3),), None),
            Frame(70, (cel(0, shared, link=2),), None),
            Frame(80, (), None),
        )
        sheet = isolated(doc, 0, scale=1, columns=2)
        sheet.putpixel((0, 3), GREEN)
        sheet.putpixel((0, 9), GREEN)
        sheet.putpixel((4, 9), RED)
        data = encode_aseprite(doc, {0: sheet}, scale=1, columns=2)
        reloaded = ase_data.decode_aseprite(data)
        cels = [frame.cels[0] for frame in reloaded.frames]
        self.assertEqual([cel.linked_frame for cel in cels], [None, 0, None, 0, None, 3, 2, None])
        self.assertIs(cels[0].image, cels[5].image)
        self.assertIs(cels[2].image, cels[6].image)
        self.assertIsNot(cels[0].image, cels[7].image)
        self.assertEqual((cels[1].x, cels[1].y), (2, 1))
        self.assertEqual(ase_layers.sheet(reloaded, columns=2).tobytes(), sheet.tobytes())

    def test_default_columns_use_source_canvas_width(self):
        active = Frame(200, (cel(0, Image.new("RGBA", (1, 1), GREEN), pos=(599, 0)),), None)
        doc = sprite((layer(0),), Frame(15, (), None), active, active, active, size=(600, 1))
        sheet = isolated(doc, 0)
        self.assertEqual(sheet.size, (3600, 4))
        reloaded = ase_data.decode_aseprite(encode_aseprite(doc, {0: sheet}))
        self.assertEqual(reloaded.size, (1200, 2))
        self.assertEqual(ase_layers.sheet(reloaded, columns=3).tobytes(), sheet.tobytes())

    def test_crop_extends_to_a_representable_signed_offset(self):
        doc = sprite((layer(0),), Frame(10, (), None), size=(32770, 1))
        sheet = Image.new("RGBA", doc.size)
        sheet.putpixel((32769, 0), GREEN)
        reloaded = ase_data.decode_aseprite(encode_aseprite(doc, {0: sheet}, scale=1))
        (cel,) = reloaded.frames[0].cels
        self.assertEqual((cel.x, cel.image.size), (32767, (3, 1)))
        self.assertEqual(ase_layers.sheet(reloaded).tobytes(), sheet.tobytes())

    def test_rejects_invalid_sheets_scale_columns_and_grid(self):
        doc = sprite(
            (layer(0, kind="group"), layer(1, level=1, parent=0)),
            Frame(10, (), None),
            Frame(10, (), None),
            Frame(10, (), None),
        )
        sheet = isolated(doc, 1, columns=2)
        with_padding = sheet.copy()
        with_padding.putpixel((15, 11), RED)
        for sheets, options, message in (
            ({}, {}, "one sheet"),
            ({0: sheet, 1: sheet}, {}, "one sheet"),
            ({True: sheet}, {}, "one sheet"),
            ({1: Image.new("RGBA", (1, 1))}, {}, "RGBA sheet"),
            ({1: sheet.convert("RGB")}, {}, "RGBA sheet"),
            ({1: with_padding}, {}, "unused sheet cells"),
            ({1: sheet}, {"scale": 0}, "scale"),
            ({1: sheet}, {"scale": True}, "scale"),
            ({1: sheet}, {"columns": 4}, "column count"),
            ({1: sheet}, {"columns": False}, "column count"),
            ({1: sheet}, {"grid": (0, 0, 32)}, "grid"),
            ({1: sheet}, {"grid": (0, 0, 0, 32)}, "grid width"),
            ({1: sheet}, {"grid": (0, 32768, 32, 32)}, "grid y"),
        ):
            with (
                self.subTest(options=options, message=message),
                self.assertRaisesRegex(AsepriteError, message),
            ):
                encode_aseprite(doc, sheets, **({"columns": 2} | options))
        with self.assertRaisesRegex(AsepriteError, "Oversized output sheet"):
            encode_aseprite(replace(doc, width=2000, height=1500), {}, columns=2)

    def test_rejects_invalid_metadata_and_output_budgets(self):
        paint = layer(0)
        image = Image.new("RGBA", (1, 1), GREEN)
        front = Frame(10, (cel(0, image),), None)
        back = Frame(10, (), None)
        doc = sprite((paint,), front, back)
        sheets = {0: isolated(doc, 0)}
        for source, message in (
            (replace(doc, header_flags=8), "header flags"),
            (replace(doc, layers=(replace(paint, flags=65536),)), "layer flags"),
            (replace(doc, header_flags=5), "layer UUID"),
            (replace(doc, layers=(replace(paint, name="a" * 65536),)), "string exceeds"),
            (replace(doc, tags=(Tag("Invalid", 0, 2, "forward", 0),)), "tag range"),
            (replace(doc, frames=(replace(front, duration_ms=-1), back)), "frame duration"),
            (replace(doc, frames=(Frame(10, (cel(0, image, link=1),), None), back)), "cel link"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(AsepriteError, message):
                encode_aseprite(source, sheets)
        for name, limit, message in (
            ("_MAX_PIXEL_BYTES", 4, "pixel data exceeds"),
            ("_MAX_FILE_BYTES", 156, "file size limit"),
            ("_MAX_CHUNKS", 1, "chunk count limit"),
        ):
            with (
                self.subTest(limit=name),
                patch.object(ase_data, name, limit),
                self.assertRaisesRegex(AsepriteError, message),
            ):
                encode_aseprite(doc, sheets)


if __name__ == "__main__":
    unittest.main()

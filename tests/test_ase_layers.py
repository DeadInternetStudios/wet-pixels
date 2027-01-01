import struct
import sys
import unittest
from dataclasses import replace
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import ase_layers
from wet_pixels.ase_data import Aseprite, AsepriteError, Cel, Frame, Layer, Tilemap, Tileset


CLEAR = (0, 0, 0, 0)
RED = (153, 10, 23, 255)
GREEN = (17, 146, 21, 255)
BLUE = (20, 33, 161, 255)
YELLOW = (199, 183, 15, 255)
X_FLIP = 0x80000000
Y_FLIP = 0x40000000
DIAGONAL_FLIP = 0x20000000


def sprite(layers, *frames, size=(3, 3), tilesets=()):
    return Aseprite(
        width=size[0],
        height=size[1],
        color_depth=32,
        transparent_index=0,
        header_flags=3,
        frames=tuple(Frame(100, tuple(cels), None) for cels in frames),
        layers=tuple(layers),
        tags=(),
        tilesets=tuple(tilesets),
    )


def layer(
    index, name, *, kind="image", parent=None, level=0, visible=True, opacity=255, blend=0, tileset=None
):
    return Layer(index, name, kind, level, parent, opacity, blend, int(visible), tileset)


def image_cel(index, image, *, at=(0, 0), opacity=255, z=0, linked_frame=None):
    return Cel(index, *at, opacity, z, linked_frame, None, image)


def tile_cel(width, height, entries, *, at=(0, 0)):
    grid = Tilemap(width, height, 32, 0x1FFFFFFF, X_FLIP, Y_FLIP, DIAGONAL_FLIP, entries)
    return Cel(0, *at, 255, 0, None, None, None, grid)


def solid(color, size=(1, 1)):
    return Image.new("RGBA", size, color)


def patterned(size, pixels):
    image = Image.new("RGBA", size)
    image.putdata(pixels)
    return image


class AseLayerTests(unittest.TestCase):
    def test_layer_paths_and_visibility_respect_ancestors(self):
        layers = (
            layer(0, "Outfit", kind="group"),
            layer(1, "Normal", kind="group", parent=0, level=1),
            layer(2, "Détail", parent=1, level=2),
            layer(3, "Alternate", kind="group", parent=0, level=1, visible=False),
            layer(4, "Accessory", kind="group", parent=3, level=2),
            layer(5, "Détail", parent=4, level=3),
            layer(6, "Hidden", parent=0, level=1, visible=False),
            layer(7, "Détail"),
        )
        hidden = (21, 51, 151, 191)
        data = sprite(
            layers,
            (
                image_cel(2, solid(RED)),
                image_cel(5, solid(hidden)),
                image_cel(6, solid(GREEN)),
                image_cel(7, solid(BLUE), at=(1, 1)),
            ),
        )
        self.assertEqual(
            ase_layers.layer_names(data),
            [
                "Outfit",
                "Outfit/Normal",
                "Outfit/Normal/Détail",
                "Outfit/Alternate",
                "Outfit/Alternate/Accessory",
                "Outfit/Alternate/Accessory/Détail",
                "Outfit/Hidden",
                "Détail",
            ],
        )
        self.assertEqual(ase_layers.visible_layers(data), [2, 7])
        automatic = ase_layers.sheet(data)
        self.assertEqual(automatic.getpixel((0, 0)), RED)
        self.assertEqual(automatic.getpixel((1, 1)), BLUE)
        explicit = ase_layers.sheet(data, layers=iter((5, 5)))
        self.assertEqual(explicit.getpixel((0, 0)), hidden)
        self.assertEqual(explicit.getpixel((1, 1)), CLEAR)
        self.assertIsNone(ase_layers.sheet(data, layers=()).getbbox())
        self.assertEqual(ase_layers.visible_layers(data), [2, 7])

    def test_signed_offsets_clip_to_canvas_and_preserve_margins(self):
        data = sprite(
            (layer(0, "Lower"), layer(1, "Upper"), layer(2, "Corner"), layer(3, "Outside")),
            (
                image_cel(0, patterned((3, 2), [BLUE, RED, GREEN, BLUE, YELLOW, RED]), at=(-1, 1)),
                image_cel(1, patterned((2, 2), [RED, GREEN, BLUE, YELLOW]), at=(1, -1)),
                image_cel(2, solid(GREEN, (2, 2)), at=(3, 3)),
                image_cel(3, solid(YELLOW), at=(-10, -10)),
            ),
            size=(4, 4),
        )
        rendered = ase_layers.sheet(data)
        expected = patterned(
            (4, 4),
            [
                CLEAR,
                BLUE,
                YELLOW,
                CLEAR,
                RED,
                GREEN,
                CLEAR,
                CLEAR,
                YELLOW,
                RED,
                CLEAR,
                CLEAR,
                CLEAR,
                CLEAR,
                CLEAR,
                GREEN,
            ],
        )
        self.assertEqual(rendered.mode, "RGBA")
        self.assertEqual(rendered.size, (4, 4))
        self.assertEqual(rendered.tobytes(), expected.tobytes())

    def test_layer_order_linked_placement_and_sheet_row_order(self):
        shared = solid(RED)
        data = sprite(
            (layer(0, "Bottom"), layer(1, "Top")),
            (image_cel(1, solid(BLUE)), image_cel(0, shared)),
            (image_cel(0, shared, at=(2, 1), linked_frame=0),),
            (image_cel(0, shared, at=(1, 2), linked_frame=0),),
        )
        rendered = ase_layers.sheet(data, layers=[1, 0], columns=2)
        self.assertEqual(rendered.size, (6, 6))
        self.assertEqual(rendered.getpixel((0, 0)), BLUE)
        self.assertEqual(rendered.getpixel((5, 1)), RED)
        self.assertEqual(rendered.getpixel((1, 5)), RED)
        self.assertEqual(rendered.getpixel((3, 0)), CLEAR)
        self.assertIsNone(rendered.crop((3, 3, 6, 6)).getbbox())
        rendered.putpixel((5, 1), GREEN)
        self.assertEqual(shared.getpixel((0, 0)), RED)
        self.assertEqual(data.frames[1].cels[0].linked_frame, 0)
        self.assertEqual(ase_layers.sheet(data, columns=2).getpixel((5, 1)), RED)

    def test_layer_and_cel_opacity_from_original_alpha(self):
        pixel = (153, 10, 23, 100)
        shared = solid(pixel)
        data = sprite(
            (layer(0, "Opacity", opacity=85),),
            (image_cel(0, shared, opacity=153),),
            (image_cel(0, shared, opacity=0, linked_frame=0),),
        )
        rendered = ase_layers.sheet(data, columns=2)
        self.assertEqual(rendered.getpixel((0, 0)), (153, 10, 23, 20))
        self.assertEqual(rendered.getpixel((3, 0)), CLEAR)
        self.assertEqual(shared.getpixel((0, 0)), pixel)
        self.assertEqual((data.layers[0].opacity, data.frames[0].cels[0].opacity), (85, 153))

    def test_embedded_tile_ids_and_flips(self):
        tiles = patterned((2, 4), [YELLOW] * 4 + [RED, GREEN, BLUE, YELLOW])
        original = tiles.tobytes()
        tileset = Tileset(0, "Tiles", 2, 2, 2, 1, 6, None, None, tiles)
        entries = struct.pack(
            "<6I", X_FLIP, 1, 1 | X_FLIP, 1 | Y_FLIP, 1 | DIAGONAL_FLIP, 1 | DIAGONAL_FLIP | X_FLIP
        )
        data = sprite(
            (layer(0, "Grid", kind="tilemap", tileset=0),),
            (tile_cel(6, 1, entries, at=(1, 0)),),
            size=(14, 2),
            tilesets=(tileset,),
        )
        rendered = ase_layers.sheet(data)
        self.assertEqual(
            [rendered.getpixel((x, 0)) for x in range(14)],
            [
                CLEAR,
                CLEAR,
                CLEAR,
                RED,
                GREEN,
                GREEN,
                RED,
                BLUE,
                YELLOW,
                RED,
                BLUE,
                BLUE,
                RED,
                CLEAR,
            ],
        )
        self.assertEqual(
            [rendered.getpixel((x, 1)) for x in range(14)],
            [
                CLEAR,
                CLEAR,
                CLEAR,
                BLUE,
                YELLOW,
                YELLOW,
                BLUE,
                RED,
                GREEN,
                GREEN,
                YELLOW,
                YELLOW,
                GREEN,
                CLEAR,
            ],
        )
        rendered.putpixel((3, 0), CLEAR)
        self.assertEqual(tiles.tobytes(), original)

    def test_embedded_tileset_with_sparse_id(self):
        tileset = Tileset(81, "After deletion", 2, 2, 2, 1, 6, None, None, solid(RED, (2, 4)))
        data = sprite(
            (layer(0, "Grid", kind="tilemap", tileset=81),),
            (tile_cel(1, 1, struct.pack("<I", 1)),),
            size=(2, 2),
            tilesets=(tileset,),
        )
        self.assertEqual(ase_layers.sheet(data).tobytes(), solid(RED, (2, 2)).tobytes())

    def test_invalid_selection_columns_and_sheet_size(self):
        data = sprite((layer(0, "Group", kind="group"), layer(1, "Image", parent=0, level=1)), (), ())
        for invalid in (0, -1, 2, True, 1.0, "1"):
            with self.subTest(layer=invalid), self.assertRaisesRegex(AsepriteError, "Select paint layer"):
                ase_layers.sheet(data, layers=[invalid])
        for invalid in (0, -1, 3, True, 1.0, "1"):
            with self.subTest(columns=invalid), self.assertRaisesRegex(ValueError, "Invalid column count"):
                ase_layers.sheet(data, columns=invalid)
        oversized = sprite((), (), (), size=(4096, 4096))
        with self.assertRaisesRegex(AsepriteError, "Oversized sheet"):
            ase_layers.sheet(oversized, columns=2)

    def test_unsupported_layer_group_and_cel_stacking(self):
        paint, group = layer(0, "Image"), layer(0, "Group", kind="group")
        cel = image_cel(0, solid(RED))
        for data, message in (
            (sprite((replace(paint, blend_mode=1),), (cel,)), "normal blending"),
            (sprite((replace(group, opacity=128),), ()), "group blending"),
            (sprite((replace(group, blend_mode=2),), ()), "group blending"),
            (sprite((paint,), (replace(cel, z_index=-1),)), "Custom cel stacking"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(AsepriteError, message):
                ase_layers.sheet(data)

    def test_tilemap_bounds_and_unsupported_tilesets(self):
        layers = (layer(0, "Grid", kind="tilemap", tileset=0),)
        tileset = Tileset(0, "Tiles", 2, 2, 2, 1, 6, None, None, solid(RED, (2, 4)))
        single = tile_cel(1, 1, struct.pack("<I", 1))
        invalid_index = tile_cel(1, 1, struct.pack("<I", 2))
        diagonal = tile_cel(1, 1, struct.pack("<I", 1 | DIAGONAL_FLIP))
        rectangular = replace(tileset, tile_height=1, image=solid(RED, (2, 2)))
        large_tiles = replace(tileset, tile_width=128, tile_height=128, image=solid(RED, (128, 256)))
        huge_grid = tile_cel(33, 32, bytes(33 * 32 * 4))
        for grid, tilesets, message in (
            (single, (), "Missing embedded tileset"),
            (single, (replace(tileset, image=None),), "embedded tiles with zero as empty"),
            (single, (replace(tileset, flags=2),), "embedded tiles with zero as empty"),
            (invalid_index, (tileset,), "Tile index outside atlas"),
            (diagonal, (rectangular,), "Only square tiles"),
            (huge_grid, (large_tiles,), "Oversized tile layer"),
        ):
            data = sprite(layers, (grid,), tilesets=tilesets)
            with self.subTest(message=message), self.assertRaisesRegex(AsepriteError, message):
                ase_layers.sheet(data)


if __name__ == "__main__":
    unittest.main()

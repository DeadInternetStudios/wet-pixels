import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import ase_data


def string(value):
    raw = value.encode("utf-8")
    return struct.pack("<H", len(raw)) + raw


def chunk(kind, payload):
    return struct.pack("<IH", 6 + len(payload), kind) + payload


def frame(duration, *chunks, extended=False):
    data = b"".join(chunks)
    old, new = (0xFFFF, len(chunks)) if extended else (len(chunks), 0)
    return struct.pack("<IHHH2xI", 16 + len(data), 0xF1FA, old, duration, new) + data


def document(*frames, size=(2, 2), depth=32, flags=1, speed=0, transparent=0, palette_size=0):
    data = b"".join(frames)
    header = struct.pack(
        "<IHHHHHIH8xB3xH94x",
        128 + len(data),
        0xA5E0,
        len(frames),
        *size,
        depth,
        flags,
        speed,
        transparent,
        palette_size,
    )
    return header + data


def layer(name, *, kind=0, level=0, flags=3, opacity=255, blend=0, tileset=None, uuid=None):
    payload = struct.pack("<HHH4xHB3x", flags, kind, level, blend, opacity) + string(name)
    if tileset is not None:
        payload += struct.pack("<I", tileset)
    if uuid is not None:
        payload += uuid
    return chunk(0x2004, payload)


def cel(index, kind, payload, *, at=(0, 0), opacity=255, z=0):
    return chunk(0x2005, struct.pack("<HhhBHh5x", index, *at, opacity, kind, z) + payload)


def raw_cel(index, pixels, *, size=(1, 1), **options):
    return cel(index, 0, struct.pack("<HH", *size) + pixels, **options)


def compressed_cel(index, encoded, *, size=(1, 1), **options):
    return cel(index, 2, struct.pack("<HH", *size) + encoded, **options)


def link(index, target, **options):
    return cel(index, 1, struct.pack("<H", target), **options)


def tags(*entries):
    payload = struct.pack("<H8x", len(entries))
    for name, first, last, direction, repeat in entries:
        payload += struct.pack("<HHBH10x", first, last, direction, repeat) + string(name)
    return chunk(0x2018, payload)


def palette(size, first, *entries):
    payload = struct.pack("<III8x", size, first, first + len(entries) - 1)
    for rgba, label in entries:
        payload += struct.pack("<HBBBB", bool(label), *rgba)
        if label:
            payload += string(label)
    return chunk(0x2019, payload)


class AseDataTests(unittest.TestCase):
    def test_bytes_like_inputs_and_local_file_limit(self):
        pixels = b"\x19\x33\x65\xff"
        data = document(frame(10, layer("AB"), raw_cel(0, pixels)))
        mutable = bytearray(data)
        spaced = bytearray(2 * len(data))
        spaced[::2] = data
        for source in (mutable, memoryview(data).cast("H"), memoryview(spaced)[::2]):
            with self.subTest(source=type(source)), self.assertRaises(ase_data.AsepriteError):
                # The limit counts bytes, including when a view's elements are larger than one byte.
                with patch.object(ase_data, "_MAX_FILE_BYTES", len(data) - 1):
                    ase_data.decode_aseprite(source)
            cel_image = ase_data.decode_aseprite(source).frames[0].cels[0].image
            self.assertEqual(cel_image.tobytes(), pixels)
        decoded = ase_data.decode_aseprite(mutable)
        mutable[-1] = 0
        self.assertEqual(decoded.frames[0].cels[0].image.tobytes(), pixels)
        invalid_view = memoryview(data)
        invalid_view.release()
        for invalid in ("invalid", None, invalid_view):
            with (
                self.subTest(invalid=type(invalid)),
                self.assertRaisesRegex(ase_data.AsepriteError, "bytes"),
            ):
                ase_data.decode_aseprite(invalid)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "fixture.aseprite"
            path.write_bytes(data)
            for invalid in (root, root / "missing.aseprite"):
                with self.assertRaisesRegex(ase_data.AsepriteError, "local Aseprite file"):
                    ase_data.read_aseprite(invalid)
            with patch.object(ase_data, "_MAX_FILE_BYTES", len(data) - 1):
                with self.assertRaisesRegex(ase_data.AsepriteError, "limited"):
                    ase_data.read_aseprite(path)

    def test_layer_identity_preserves_names_uuids_and_group_opacity(self):
        ids = tuple(bytes([index]) * 16 for index in range(1, 5))
        encoded_layers = (
            layer(" Shared ", kind=1, opacity=123, blend=7, uuid=ids[0]),
            layer("Ink", level=1, opacity=64, blend=1, uuid=ids[1]),
            layer(" Shared ", kind=1, flags=2, uuid=ids[2]),
            layer("Ink", level=1, uuid=ids[3]),
        )
        data = document(frame(10, *encoded_layers), flags=6)
        sprite = ase_data.decode_aseprite(data)
        self.assertEqual([x.uuid for x in sprite.layers], list(ids))
        self.assertEqual([x.index for x in sprite.layers], [0, 1, 2, 3])
        self.assertEqual([x.name for x in sprite.layers], [" Shared ", "Ink", " Shared ", "Ink"])
        self.assertEqual([x.parent_index for x in sprite.layers], [None, 0, None, 2])
        self.assertEqual([x.visible for x in sprite.layers], [True, True, False, True])
        self.assertEqual([(x.opacity, x.blend_mode) for x in sprite.layers[:2]], [(123, 7), (255, 1)])
        with patch.object(ase_data, "_MAX_LAYERS", 3):
            with self.assertRaisesRegex(ase_data.AsepriteError, "layer data exceeds"):
                ase_data.decode_aseprite(data)
        with self.assertRaisesRegex(ase_data.AsepriteError, "Truncated"):
            ase_data.decode_aseprite(document(frame(10, layer("Missing UUID")), flags=4))

    def test_extended_count_without_legacy_count(self):
        layer_data = layer("Layer")
        header = struct.pack("<IHHH2xI", 16 + len(layer_data), 0xF1FA, 0, 10, 1)
        sprite = ase_data.decode_aseprite(document(header + layer_data))
        self.assertEqual(sprite.layers[0].name, "Layer")
        conflicting = struct.pack("<IHHH2xI", 16 + len(layer_data), 0xF1FA, 2, 10, 1)
        with self.assertRaisesRegex(ase_data.AsepriteError, "Conflicting.*chunk counts"):
            ase_data.decode_aseprite(document(conflicting + layer_data))

    def test_image_metadata_and_linked_cels(self):
        pixels = bytes((20, 40, 60, 0, 250, 30, 70, 180))
        extra = chunk(0x2006, struct.pack("<Iiiii16x", 1, -32768, 0, 131072, 65536))
        data = document(
            frame(
                40,
                layer("Background"),
                layer("Hidden", kind=1, flags=2, opacity=103, blend=2),
                layer("Détail", level=1, opacity=90, blend=16),
                layer("Top"),
                tags(
                    ("Sweep", 0, 2, 2, 3),
                    ("Back", 1, 1, 1, 0),
                    ("Step", 1, 2, 0, 1),
                    ("Rebound", 0, 1, 3, 5),
                ),
                chunk(0x9999, b"ignored"),
                raw_cel(0, pixels, size=(2, 1), at=(-2, 3), opacity=83, z=-1),
                extra,
                link(2, 2, at=(-5, 6), opacity=80, z=7),
                extended=True,
            ),
            frame(0, link(0, 0, at=(9, -10)), link(2, 0)),
            frame(215, compressed_cel(2, zlib.compress(pixels), size=(2, 1))),
            size=(8, 6),
            flags=3,
            speed=90,
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.aseprite"
            path.write_bytes(data)
            sprite = ase_data.read_aseprite(path)
            self.assertEqual(path.read_bytes(), data)

        self.assertEqual((sprite.size, sprite.color_depth, sprite.header_flags), ((8, 6), 32, 3))
        self.assertEqual([x.duration_ms for x in sprite.frames], [40, 90, 215])
        self.assertEqual([x.name for x in sprite.layers], ["Background", "Hidden", "Détail", "Top"])
        self.assertEqual([x.parent_index for x in sprite.layers], [None, None, 1, None])
        self.assertEqual([x.visible for x in sprite.layers], [True, False, True, True])
        self.assertEqual(
            [(x.kind, x.opacity, x.blend_mode) for x in sprite.layers[1:3]],
            [("group", 103, 2), ("image", 90, 16)],
        )
        self.assertEqual(
            [(x.name, x.from_frame, x.to_frame, x.direction, x.repeat) for x in sprite.tags],
            [
                ("Sweep", 0, 2, "ping_pong", 3),
                ("Back", 1, 1, "reverse", 0),
                ("Step", 1, 2, "forward", 1),
                ("Rebound", 0, 1, "ping_pong_reverse", 5),
            ],
        )
        raw, ahead = sprite.frames[0].cels
        back, chain = sprite.frames[1].cels
        (source,) = sprite.frames[2].cels
        self.assertEqual((raw.x, raw.y, raw.opacity, raw.z_index), (-2, 3, 83, -1))
        self.assertEqual(raw.precise_bounds, (-0.5, 0, 2, 1))
        self.assertEqual((back.x, back.y, back.linked_frame), (9, -10, 0))
        self.assertEqual(
            (ahead.x, ahead.y, ahead.z_index, ahead.opacity, ahead.linked_frame), (-5, 6, 7, 80, 2)
        )
        self.assertEqual((raw.image.mode, raw.image.size, raw.image.tobytes()), ("RGBA", (2, 1), pixels))
        self.assertIs(back.image, raw.image)
        self.assertIs(chain.image, ahead.image)
        self.assertIs(ahead.image, source.image)
        self.assertEqual(source.image.tobytes(), pixels)
        self.assertIsNone(sprite.palette)

    def test_grayscale_and_old_layer_flags(self):
        sprite = ase_data.decode_aseprite(
            document(
                frame(
                    15,
                    layer("Group", kind=1, opacity=12, blend=2),
                    layer("Gray", level=1, opacity=0, blend=2),
                    compressed_cel(1, zlib.compress(b"\x9c\x00\x40\x80"), size=(2, 1)),
                ),
                depth=16,
                flags=0,
            )
        )
        self.assertEqual([(x.opacity, x.blend_mode) for x in sprite.layers], [(255, 0), (255, 2)])
        image = sprite.frames[0].cels[0].image
        self.assertEqual(image.tobytes(), bytes((156, 156, 156, 0, 64, 64, 64, 128)))

    def test_indexed_palette_changes_on_linked_frames(self):
        initial = palette(3, 0, ((20, 22, 24, 255), "Fill"), ((30, 35, 40, 120), None))
        update = palette(3, 1, ((100, 110, 120, 255), "Accent"))
        ignored_old = chunk(0x0004, b"obsolete palette")
        sprite = ase_data.decode_aseprite(
            document(
                frame(
                    10,
                    layer("Indexed"),
                    layer("Ground", flags=9),
                    raw_cel(0, b"\x00\x01", size=(2, 1)),
                    raw_cel(1, b"\x00"),
                    initial,
                    ignored_old,
                ),
                frame(20, link(0, 0), update),
                frame(30, link(0, 1)),
                depth=8,
            )
        )
        a, b, c = sprite.frames
        self.assertEqual(sprite.palette[0].name, "Fill")
        self.assertEqual(b.palette[1].name, "Accent")
        self.assertIs(b.palette, c.palette)
        self.assertIsNone(a.palette[2])
        self.assertEqual(a.cels[0].image.tobytes(), bytes((20, 22, 24, 0, 30, 35, 40, 120)))
        self.assertEqual(a.cels[1].image.getpixel((0, 0)), (20, 22, 24, 255))
        self.assertEqual(b.cels[0].image.tobytes(), bytes((20, 22, 24, 0, 100, 110, 120, 255)))
        self.assertIs(c.cels[0].image, b.cels[0].image)

    def test_legacy_palettes(self):
        for kind, last_channel in ((0x0004, 63), (0x0011, 255)):
            with self.subTest(kind=kind):
                legacy = chunk(kind, struct.pack("<HBBBBB", 1, 1, 1, 0, 63, 0))
                sprite = ase_data.decode_aseprite(
                    document(
                        frame(10, layer("Old"), legacy, raw_cel(0, b"\x01")),
                        depth=8,
                        palette_size=2,
                    )
                )
                self.assertEqual(sprite.palette, (None, ase_data.PaletteColor((0, last_channel, 0, 255))))
                self.assertEqual(sprite.frames[0].cels[0].image.getpixel((0, 0)), (0, last_channel, 0, 255))

    def test_repeated_palette_updates_count_against_budget(self):
        entry = ((1, 2, 3, 255), None)
        update = palette(2, 0, entry, entry)
        data = document(frame(10, update, update, update))
        with patch.object(ase_data, "_MAX_PALETTE_SLOTS", 7):
            with self.assertRaisesRegex(ase_data.AsepriteError, "palette data exceeds"):
                ase_data.decode_aseprite(data)

    def test_legacy_full_palette_exposes_every_index(self):
        colors = bytes(channel for index in range(256) for channel in (index, 0, 255 - index))
        legacy = chunk(0x0004, struct.pack("<HBB", 1, 0, 0) + colors)
        sprite = ase_data.decode_aseprite(
            document(
                frame(10, layer("Indexed"), legacy, raw_cel(0, bytes(range(256)), size=(16, 16))),
                depth=8,
                transparent=255,
            )
        )
        image = sprite.frames[0].cels[0].image
        self.assertEqual(len(sprite.palette), 256)
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 255, 255))
        self.assertEqual(image.getpixel((15, 15)), (255, 0, 0, 0))

    def test_tilemap_has_original_grid_and_tileset_pixels(self):
        tiles = bytes((0, 0, 0, 0, 150, 25, 30, 255))
        compressed = zlib.compress(tiles)
        tileset = chunk(
            0x2023,
            struct.pack("<IIIHHh14x", 4, 6, 2, 1, 1, 1)
            + string("Tiles")
            + struct.pack("<I", len(compressed))
            + compressed,
        )
        external = chunk(
            0x2023,
            struct.pack("<IIIHHh14x", 5, 1, 10, 8, 8, 1) + string("External") + struct.pack("<II", 32, 88),
        )
        x_flip = 0x80000000
        grid = struct.pack("<HHHIIII10x", 2, 1, 32, 0x1FFFFFFF, x_flip, 0x40000000, 0x20000000)
        sprite = ase_data.decode_aseprite(
            document(
                frame(
                    10,
                    layer("Ground", kind=2, tileset=4),
                    tileset,
                    external,
                    cel(0, 3, grid + zlib.compress(struct.pack("<II", 0, 1 | x_flip)), at=(4, -5)),
                ),
                frame(20, link(0, 0)),
            )
        )
        embedded, reference = sprite.tilesets
        (tile_cel,) = sprite.frames[0].cels
        self.assertEqual(sprite.layers[0].tileset_index, embedded.id)
        self.assertEqual((embedded.image.size, embedded.image.tobytes()), ((1, 2), tiles))
        self.assertEqual((embedded.tile_count, embedded.base_index), (2, 1))
        self.assertEqual((reference.external_file_id, reference.external_tileset_id), (32, 88))
        self.assertIsNone(reference.image)
        self.assertEqual((tile_cel.x, tile_cel.y), (4, -5))
        self.assertIsNone(tile_cel.image)
        self.assertIs(tile_cel.tilemap, sprite.frames[1].cels[0].tilemap)
        self.assertEqual(tile_cel.tilemap.value_at(0, 0), 0)
        self.assertEqual(tile_cel.tilemap.value_at(1, 0) & tile_cel.tilemap.id_mask, 1)
        self.assertEqual(tile_cel.tilemap.value_at(1, 0) & tile_cel.tilemap.x_flip_mask, x_flip)
        with self.assertRaises(IndexError):
            tile_cel.tilemap.value_at(2, 0)
        with self.assertRaises(TypeError):
            tile_cel.tilemap.value_at(1.0, 0)

    def test_tilemap_requires_a_tileset_and_disjoint_masks(self):
        ref = layer("Ground", kind=2, tileset=7)
        with self.assertRaisesRegex(ase_data.AsepriteError, "missing tileset"):
            ase_data.decode_aseprite(document(frame(10, ref)))
        external = chunk(
            0x2023,
            struct.pack("<IIIHHh14x", 7, 1, 2, 8, 8, 1) + string("External") + struct.pack("<II", 20, 42),
        )
        legal = struct.pack("<HHHIIII10x", 1, 1, 8, 0x1F, 0x80, 0x40, 0x20)
        encoded = zlib.compress(b"\x81")
        sprite = ase_data.decode_aseprite(document(frame(10, ref, external, cel(0, 3, legal + encoded))))
        self.assertEqual(sprite.frames[0].cels[0].tilemap.value_at(0, 0), 0x81)
        self.assertIsNone(sprite.tilesets[0].image)
        for masks in (
            (0, 0x80, 0x40, 0x20),
            (0x1FF, 0, 0, 0),
            (0x3F, 0x80, 0x40, 0x20),
            (0x1F, 0x80, 0x80, 0x20),
        ):
            grid = struct.pack("<HHHIIII10x", 1, 1, 8, *masks)
            data = document(frame(10, ref, external, cel(0, 3, grid + encoded)))
            with (
                self.subTest(masks=masks),
                self.assertRaisesRegex(ase_data.AsepriteError, "tile entry masks"),
            ):
                ase_data.decode_aseprite(data)

    def test_precise_bounds_require_one_associated_cel(self):
        extra = chunk(0x2006, struct.pack("<Iiiii16x", 1, 0, 0, 65536, 65536))
        with self.assertRaisesRegex(ase_data.AsepriteError, "no preceding cel"):
            ase_data.decode_aseprite(document(frame(10, extra)))
        data = document(frame(10, layer("Layer"), raw_cel(0, b"\0" * 4), extra, extra))
        with self.assertRaisesRegex(ase_data.AsepriteError, "Duplicate.*cel bounds"):
            ase_data.decode_aseprite(data)

    def test_corrupt_chunk_sizes_and_document_boundaries(self):
        valid = document(frame(10))
        cases = (
            b"",
            valid[:-1],
            valid + b"\0",
            document(frame(10, struct.pack("<IH", 0, 0))),
            document(frame(10, struct.pack("<IH", 1000, 0))),
            document(struct.pack("<IHHH2xI", 16, 0xF1FA, 0xFFFF, 10, 1_000_000)),
            document(frame(10, raw_cel(0, b"\0" * 4))),
            document(frame(10, layer("Parent"), layer("Invalid Child", level=1))),
            document(frame(10, layer("Group", kind=1), raw_cel(0, b"\0" * 4))),
            document(frame(10, layer("Layer"), raw_cel(0, b"\0" * 4), raw_cel(0, b"\0" * 4))),
            document(frame(10, tags(("Invalid", 0, 1, 0, 0)))),
            document(frame(10, tags(("Invalid direction", 0, 0, 4, 0)))),
            document(frame(10, chunk(0x2004, struct.pack("<HHH4xHB3xH", 3, 0, 0, 0, 255, 1) + b"\xff"))),
            document(frame(10, layer("Missing palette"), raw_cel(0, b"\x01")), depth=8),
        )
        for data in cases:
            with self.subTest(data=data[:16].hex()), self.assertRaises(ase_data.AsepriteError):
                ase_data.decode_aseprite(data)

    def test_rejects_missing_and_cyclic_links(self):
        cases = (
            document(frame(10, layer("A"), link(0, 2))),
            document(frame(10, layer("A"), link(0, 1)), frame(20)),
            document(frame(10, layer("A"), link(0, 1)), frame(20, link(0, 0))),
        )
        for index, data in enumerate(cases):
            with self.subTest(index=index), self.assertRaisesRegex(ase_data.AsepriteError, "link"):
                ase_data.decode_aseprite(data)

    def test_pixel_decode_budgets_and_zlib_framing(self):
        correct = zlib.compress(b"\0" * 4)
        cases = (correct[:-1], correct + b"junk", zlib.compress(b"\0" * 5), b"garbage")
        for index, encoded in enumerate(cases):
            data = document(frame(10, layer("A"), compressed_cel(0, encoded)))
            with self.subTest(index=index), self.assertRaisesRegex(ase_data.AsepriteError, "compressed"):
                ase_data.decode_aseprite(data)
        oversized = document(frame(10, layer("A"), compressed_cel(0, correct, size=(65535, 65535))))
        with self.assertRaisesRegex(ase_data.AsepriteError, "pixel dimensions"):
            ase_data.decode_aseprite(oversized)
        data = document(frame(10, layer("A"), compressed_cel(0, correct)), frame(20, raw_cel(0, b"\0" * 4)))
        with patch.object(ase_data, "_MAX_PIXEL_BYTES", 4):
            with self.assertRaisesRegex(ase_data.AsepriteError, "exceeds"):
                ase_data.decode_aseprite(data)


if __name__ == "__main__":
    unittest.main()

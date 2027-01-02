import io
import json
import struct
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import Drawing, cli, sheet_input


class Sheets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        source = Image.new("RGBA", (12, 6), (211, 36, 7, 0))
        source.putpixel((0, 0), (95, 155, 255, 255))
        source.putpixel((6, 4), (255, 255, 255, 255))
        self.png = self.root / "idle.png"
        source.save(self.png)
        self.ase = self.root / "idle.aseprite"
        self.header = struct.pack("<IHHHHH", 160, 0xA5E0, 2, 6, 6, 32).ljust(128, b"\0")
        self.records = b"".join(struct.pack("<IHHH2xI", 16, 0xF1FA, 0, t, 0) for t in (65, 115))
        self.ase.write_bytes(self.header + self.records)

    def invoke(self, code, *argv):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            self.assertEqual(cli.main(list(map(str, argv))), code, stream.getvalue())
        return stream.getvalue()

    def test_selected_pack_keeps_timing_and_pixel_channels(self):
        source = self.root / "archive.zip"
        with ZipFile(source, "w") as z:
            z.write(self.png, "A A/Idle.png")
            z.write(self.ase, "A A/Idle.ase")
            z.writestr("License.txt", "reference")
        before = source.read_bytes()
        index = json.loads(self.invoke(0, "catalog", source))
        self.assertEqual(index["documents"], [{"id": "License.txt", "kind": "license"}])
        self.assertEqual(index["assets"][0]["id"], "A A/Idle.png")
        result = self.root / "output"
        self.invoke(
            0,
            "import",
            source,
            "--member",
            "A A/Idle.png",
            "--timing",
            "A A/Idle.ase",
            "--clip",
            "idle",
            "--pivot",
            "3",
            "5",
            "-o",
            result,
        )
        doc = Drawing.load(result)
        self.assertEqual((doc.size, doc.pivot, doc.duration), ((6, 6), (3, 5), 180))
        self.assertEqual([x.ms for x in doc.frames], [65, 115])
        self.assertEqual(doc.layers[0].images[0].getpixel((4, 1)), (211, 36, 7, 0))
        self.assertEqual(doc.layers[0].images[1].getpixel((0, 4)), (255, 255, 255, 255))
        self.assertEqual(before, source.read_bytes())

    def test_timing_must_describe_the_selected_sheet(self):
        with self.assertRaisesRegex(ValueError, "timing file"):
            sheet_input.load(self.png, timing=self.ase, ms=90)
        with self.assertRaisesRegex(ValueError, "timing file"):
            sheet_input.load(self.png, timing=self.ase, cell=(6, 6))
        self.ase.write_bytes(self.header[:8] + struct.pack("<H", 3) + self.header[10:] + self.records)
        with self.assertRaisesRegex(ValueError, "holds"):
            sheet_input.load(self.png, timing=self.ase)

    def test_legacy_aseprite_header_speed_fills_zero_frame_durations(self):
        header = bytearray(self.header)
        struct.pack_into("<H", header, 18, 90)
        for durations, holds in [((0, 115), [90, 115]), ((0, 0), [90, 90]), ((65, 115), [65, 115])]:
            records = b"".join(struct.pack("<IHHH2xI", 16, 0xF1FA, 0, t, 0) for t in durations)
            self.ase.write_bytes(bytes(header) + records)
            doc = sheet_input.load(self.png, timing=self.ase)
            self.assertEqual([x.ms for x in doc.frames], holds)
        # With no header speed either, a zero duration still has no timing to use.
        records = b"".join(struct.pack("<IHHH2xI", 16, 0xF1FA, 0, t, 0) for t in (0, 115))
        self.ase.write_bytes(self.header + records)
        with self.assertRaisesRegex(ValueError, "Aseprite frame duration"):
            sheet_input.load(self.png, timing=self.ase)

    def test_bad_frame_headers_never_publish_an_import(self):
        out = self.root / "bad"
        for record in [b"", b"0" * 128, self.header + self.records[:16], self.header + b"\0" * 32]:
            with self.subTest(length=len(record)):
                self.ase.write_bytes(record)
                self.invoke(2, "import", self.png, "--timing", self.ase, "-o", out)
                self.assertFalse(out.exists())

    def test_trimmed_json_registration_and_order(self):
        def frame(x, y, duration):
            return {
                "frame": {"x": x, "y": y, "w": 1, "h": 1},
                "sourceSize": {"w": 24, "h": 36},
                "spriteSourceSize": {"x": 7 + x, "y": 12 + y, "w": 1, "h": 1},
                "duration": duration,
                "trimmed": True,
            }

        timing = self.root / "idle.json"
        a, b = frame(0, 0, 45), frame(6, 4, 210)
        for entries in [[a, b], {"z": a, "a": b}]:
            timing.write_text(json.dumps({"frames": entries}))
            doc = sheet_input.load(self.png, timing=timing)
            self.assertEqual((doc.size, doc.duration), ((24, 36), 255))
            self.assertEqual(doc.flatten(0).getbbox(), (7, 12, 8, 13))
            self.assertEqual(doc.flatten(1).getbbox(), (13, 16, 14, 17))
        for bad in [
            {"rotated": True},
            {"duration": 0},
            {"frame": {"x": 12, "y": 0, "w": 1, "h": 1}},
            {"spriteSourceSize": {"x": 0, "y": 0, "w": 2, "h": 1}},
        ]:
            timing.write_text(json.dumps({"frames": [{**a, **bad}]}))
            with self.assertRaises(ValueError):
                sheet_input.load(self.png, timing=timing)

    def test_grid_list_holds_and_no_timing_default(self):
        doc = sheet_input.load(self.png, cell=[6, 6], ms=[35, 95])
        self.assertEqual(doc.duration, 130)
        self.assertEqual(sheet_input.load(self.png, cell=[6, 6]).duration, 200)
        for holds in [[1], [0, 20], [True, 100]]:
            with self.assertRaises(ValueError):
                sheet_input.load(self.png, cell=[6, 6], ms=holds)


def _png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _low_bit_gray_trns_png(depth):
    if depth == 2:
        packed, key = b"\x1b", 1
    else:
        packed, key = b"\x05\xaf", 5
    header = struct.pack(">IIBBBBB", 4, 1, depth, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"tRNS", struct.pack(">H", key))
        + _png_chunk(b"IDAT", zlib.compress(b"\x00" + packed))
        + _png_chunk(b"IEND", b"")
    )


class LowBitGrayscaleTransparencyTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.expected = [
            (0, 0, 0, 255),
            (85, 85, 85, 0),
            (170, 170, 170, 255),
            (255, 255, 255, 255),
        ]

    def assert_imported_pixels(self, doc):
        image = doc.layers[0].images[0]
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual([image.getpixel((x, 0)) for x in range(4)], self.expected)

    def test_direct_import_preserves_grayscale_trns_transparency(self):
        for depth in (2, 4):
            with self.subTest(depth=depth):
                path = self.root / f"gray-{depth}.png"
                path.write_bytes(_low_bit_gray_trns_png(depth))
                self.assert_imported_pixels(sheet_input.load(path))

    def test_zip_member_import_preserves_grayscale_trns_transparency(self):
        for depth in (2, 4):
            with self.subTest(depth=depth):
                archive = self.root / f"gray-{depth}.zip"
                with ZipFile(archive, "w") as pack:
                    pack.writestr("sprite.png", _low_bit_gray_trns_png(depth))
                self.assert_imported_pixels(sheet_input.load(archive, member="sprite.png"))


if __name__ == "__main__":
    unittest.main()

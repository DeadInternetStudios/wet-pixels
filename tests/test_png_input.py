import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from PIL import Image, PngImagePlugin


SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from png_input import read_static_png


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_bytes(bit_depth, color_type, pixel, *, frame_chunks=b""):
    header = struct.pack(">IIBBBBB", 2, 2, bit_depth, color_type, 0, 0, 0)
    scanlines = (b"\0" + pixel * 2) * 2
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", header)
        + frame_chunks
        + png_chunk(b"IDAT", zlib.compress(scanlines))
        + png_chunk(b"IEND", b"")
    )


class PngInputTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.path = self.directory / "input.png"

    def test_decodes_indexed_png_with_palette_and_metadata(self):
        source = Image.frombytes("P", (2, 1), b"\x00\x01")
        source.putpalette([12, 34, 56, 78, 90, 123])
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("Title", "Terracotta")
        source.save(self.path, bits=1, transparency=b"\x00\x80", pnginfo=metadata)

        with read_static_png(str(self.path), modes=iter(["RGB", "P"])) as decoded:
            self.path.unlink()
            self.assertEqual(decoded.mode, "P")
            self.assertEqual(decoded.tobytes(), b"\x00\x01")
            self.assertEqual(decoded.getpalette()[:6], [12, 34, 56, 78, 90, 123])
            self.assertEqual(decoded.info["Title"], "Terracotta")
            self.assertEqual(decoded.info["transparency"], b"\x00\x80")
            self.assertEqual(decoded.convert("RGBA").tobytes(), bytes([12, 34, 56, 0, 78, 90, 123, 128]))

    def test_preserves_rgba_samples_and_rgb_transparency_key(self):
        rgba = (25, 50, 75, 0)
        Image.new("RGBA", (1, 1), rgba).save(self.path)
        with read_static_png(self.path) as decoded:
            self.assertEqual(decoded.mode, "RGBA")
            self.assertEqual(decoded.getpixel((0, 0)), rgba)

        rgb = (25, 50, 75)
        Image.new("RGB", (1, 1), rgb).save(self.path, transparency=rgb)
        with read_static_png(self.path) as decoded:
            self.assertEqual(decoded.mode, "RGB")
            self.assertEqual(decoded.getpixel((0, 0)), rgb)
            self.assertEqual(decoded.info["transparency"], rgb)

    def test_expands_low_bit_grayscale_and_its_transparency_key(self):
        for depth, packed_samples, gray in ((2, b"\x70", 85), (4, b"\x1f", 17)):
            with self.subTest(depth=depth):
                header = struct.pack(">IIBBBBB", 2, 1, depth, 0, 0, 0, 0)
                self.path.write_bytes(
                    b"\x89PNG\r\n\x1a\n"
                    + png_chunk(b"IHDR", header)
                    + png_chunk(b"tRNS", b"\x00\x01")
                    + png_chunk(b"IDAT", zlib.compress(b"\x00" + packed_samples))
                    + png_chunk(b"IEND", b"")
                )
                with read_static_png(self.path, modes=("L",)) as decoded:
                    self.assertEqual(decoded.tobytes(), bytes([gray, 255]))
                    self.assertEqual(decoded.info["transparency"], gray)
                    self.assertEqual(
                        decoded.convert("RGBA").tobytes(),
                        bytes([gray, gray, gray, 0, 255, 255, 255, 255]),
                    )

    def test_rejects_non_png_and_disallowed_mode(self):
        source = Image.new("RGB", (2, 2))
        source.save(self.path, format="BMP")
        with self.assertRaisesRegex(ValueError, "input.png.*PNG header"):
            read_static_png(self.path)

        source.save(self.path)
        with self.assertRaisesRegex(ValueError, "expected one of.*RGBA.*found RGB"):
            read_static_png(self.path, modes=["RGBA"])

    def test_rejects_16_bit_rgb_and_rgba_pngs(self):
        pixel = b"\x12\x23\x34\x45\x56\x67\x78\x89"
        for color_type, mode, samples in ((2, "RGB", pixel[:6]), (6, "RGBA", pixel)):
            with self.subTest(mode=mode):
                self.path.write_bytes(png_bytes(16, color_type, samples))
                with Image.open(self.path) as source:
                    source.load()
                with self.assertRaisesRegex(ValueError, "8 bits per channel"):
                    read_static_png(self.path, modes=[mode])

    def test_rejects_apng_with_one_or_multiple_frames(self):
        control = png_chunk(b"acTL", struct.pack(">II", 1, 0))
        frame = png_chunk(b"fcTL", struct.pack(">IIIIIHHBB", 0, 2, 2, 0, 0, 1, 5, 0, 0))
        self.path.write_bytes(png_bytes(8, 6, b"\x24\x68\x92\xff", frame_chunks=control + frame))
        with Image.open(self.path) as source:
            self.assertEqual(source.get_format_mimetype(), "image/apng")
            self.assertFalse(source.is_animated)
        with self.assertRaisesRegex(ValueError, "animated PNG"):
            read_static_png(self.path)

        first = Image.new("RGBA", (2, 2), "red")
        second = Image.new("RGBA", (2, 2), "green")
        first.save(self.path, save_all=True, append_images=[second])
        with Image.open(self.path) as source:
            self.assertTrue(source.is_animated)
        with self.assertRaisesRegex(ValueError, "animated PNG"):
            read_static_png(self.path)

    def test_rejects_checksum_errors_truncation_and_invalid_pixel_data(self):
        original = png_bytes(8, 6, b"\x24\x68\x92\xff")
        ihdr_end = 33
        idat_end = len(original) - 12
        bad_checksum = bytearray(original)
        bad_checksum[idat_end - 1] ^= 1
        invalid_data = original[:ihdr_end] + png_chunk(b"IDAT", b"invalid") + original[idat_end:]
        for name, data in (
            ("checksum", bad_checksum),
            ("truncation", original[:-1]),
            ("data", invalid_data),
        ):
            with self.subTest(name=name):
                self.path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "input.png.*readable static PNG"):
                    read_static_png(self.path)

    def test_tiles_cli_rejects_16_bit_rgba_without_exporting(self):
        self.path.write_bytes(png_bytes(16, 6, b"\x12\x23\x34\x45\x56\x67\x78\x89"))
        other = self.directory / "valid.png"
        Image.new("RGBA", (2, 2), "red").save(other)
        output = self.directory / "tiles"
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "tiles.py"),
                str(self.path),
                *[str(other)] * 4,
                "-o",
                str(output),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(self.path.name, result.stderr)
        self.assertIn("8 bits per channel", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()

"""Read text palettes as brush swatches without changing the source files."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))

from wet_pixels.brush import swatches
from wet_pixels.color_text import MAX_TEXT_BYTES, load_swatches


class ColorTextTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def test_hex_reads_bom_comments_and_repeated_values(self):
        path = self.folder / "sample.HEX"
        data = b"\xef\xbb\xbf; Preview\r\n\r\n  #AaBBCC \r\n  010203 ; accent\r\naabbcc"
        path.write_bytes(data)
        expected = {"color_001": "#aabbcc", "color_002": "#010203", "color_003": "#aabbcc"}
        self.assertEqual(list(load_swatches(path).items()), list(expected.items()))
        self.assertEqual(path.read_bytes(), data)

    def test_gpl_keeps_named_rows_and_assigns_unique_fallbacks(self):
        path = self.folder / "sample.gpl"
        data = (
            "GIMP Palette\r\nName: Terrain\r\nColumns: 4\r\n# Source colours\r\n"
            "0000 2 255\r\n10 20 30\tCafé au lait\r\n31 20 10 Café au lait\r\n"
            "0 1 2 .\r\n3 4 5 ~\r\n5 6 7 #reserved\r\n255\t0\t128 color_001\r\n"
        ).encode("utf-8-sig")
        path.write_bytes(data)
        expected = {
            "color_002": "#0002ff",
            "Café au lait": "#0a141e",
            "color_003": "#1f140a",
            "color_004": "#000102",
            "color_005": "#030405",
            "color_006": "#050607",
            "color_001": "#ff0080",
        }
        palette = load_swatches(path)
        self.assertEqual(list(palette.items()), list(expected.items()))
        self.assertEqual(swatches(palette), palette)
        self.assertEqual(path.read_bytes(), data)

    def test_gpl_without_metadata(self):
        path = self.folder / "plain.gpl"
        path.write_text("GIMP Palette\n# Paint\n255 255 255 White\n", encoding="utf-8")
        self.assertEqual(load_swatches(path), {"White": "#ffffff"})

    def test_hex_rejects_malformed_colors_with_the_line_number(self):
        path = self.folder / "invalid.hex"
        for color in ("#123", "#112233ff", "#1122gg", "1 2 3", "112233 445566"):
            with self.subTest(color=color):
                path.write_text(f"; comment\n\n{color}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "line 3"):
                    load_swatches(path)

    def test_gpl_rejects_malformed_header_metadata_and_rows(self):
        path = self.folder / "invalid.gpl"
        path.write_text("255 255 255 White\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "GIMP Palette header at line 1"):
            load_swatches(path)
        for row in ("256 0 0", "-1 0 0", "1 2", "1 2 3.0", "Columns: many"):
            with self.subTest(row=row):
                path.write_text(f"GIMP Palette\n# comment\n{row}\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "line 3"):
                    load_swatches(path)

    def test_json_retains_existing_swatches_and_validation(self):
        path = self.folder / "sample.json"
        path.write_text('{"A": "#ABCDEF", "B": [1, 2, 3, 128], "clear": null}', encoding="utf-8")
        self.assertEqual(load_swatches(path), {"A": "#abcdef", "B": "#01020380", "clear": "#00000000"})
        path.write_text('{"A": "#000000", "A": "#ffffff"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            load_swatches(path)
        path.write_text("null", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "maps names"):
            load_swatches(path)

    def test_rejects_unrecognized_extension(self):
        path = self.folder / "sample.txt"
        path.write_text("abcdef\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unsupported swatch palette format"):
            load_swatches(path)

    def test_text_source_must_be_regular_bounded_and_utf8(self):
        path = self.folder / "directory.hex"
        path.mkdir()
        with self.assertRaisesRegex(ValueError, "regular palette file"):
            load_swatches(path)

        path = self.folder / "sample.hex"
        path.write_bytes(b";" + b" " * MAX_TEXT_BYTES)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            load_swatches(path)
        path.write_bytes(b"\xef\xbb\xbfabcdef\r\n\xff")
        with self.assertRaisesRegex(ValueError, "Invalid UTF-8 at line 2"):
            load_swatches(path)

    def test_refuses_symlinks_even_when_dangling(self):
        target = self.folder / "source.hex"
        target.write_text("abcdef\n", encoding="utf-8")
        link = self.folder / "link.hex"
        try:
            link.symlink_to(target)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "regular palette file"):
            load_swatches(link)
        target.unlink()
        with self.assertRaisesRegex(ValueError, "regular palette file"):
            load_swatches(link)

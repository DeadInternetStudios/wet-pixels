"""Verify that OpenRaster input preserves layers and rejects unsupported data."""

import stat
import sys
import unittest
from io import BytesIO
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from layers import save_ora
from wet_pixels.ora_in import read_ora


def png(image, **options):
    buffer = BytesIO()
    image.save(buffer, format="PNG", **options)
    return buffer.getvalue()


def manifest(*layers, size=(2, 1)):
    root = ET.Element("image", w=str(size[0]), h=str(size[1]), version="0.0.3")
    stack = ET.SubElement(root, "stack")
    for spec in layers:
        ET.SubElement(stack, "layer", **({"src": "data/a.png", "name": "A"} | spec))
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


class OpenRasterInputTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "source.ora"
        self.rgba = Image.new("RGBA", (2, 1), (12, 34, 56, 0))

    def archive(self, xml, *members, mime=b"image/openraster"):
        with ZipFile(self.source, "w", compression=ZIP_DEFLATED) as archive:
            if mime is not None:
                archive.writestr("mimetype", mime, compress_type=ZIP_STORED)
            if xml is not None:
                archive.writestr("stack.xml", xml)
            for name, data in members:
                archive.writestr(name, data)

    def test_reads_older_export_with_exact_names_and_transparent_colour(self):
        name = '雪 & "dust" <marks>\n '
        base = Image.new("RGBA", (2, 1), (90, 60, 30, 255))
        save_ora(self.source, [(name, base), (name, self.rgba)])
        restored = read_ora(self.source)

        self.assertEqual([(name, visible) for name, visible, _ in restored], [(name, True)] * 2)
        for (_, _, actual), expected in zip(restored, (base, self.rgba), strict=True):
            self.assertEqual(
                (actual.size, actual.mode, actual.tobytes()), ((2, 1), "RGBA", expected.tobytes())
            )

    def test_preserves_hidden_pixels_and_clips_both_offsets(self):
        marks = Image.new("RGBA", (3, 2))
        marks.putdata([(1, 2, 3, 4), (6, 8, 10, 0), (12, 14, 16, 200)] * 2)
        self.archive(
            manifest(
                {"name": "", "x": "-1", "y": "+1", "visibility": "hidden"},
                {"name": "Outside", "x": "2147483647"},
                size=(3, 2),
            ),
            ("data/", b""),
            ("data/a.png", png(marks)),
            ("mergedimage.png", b"unread preview"),
        )
        outside, hidden = read_ora(self.source)
        self.assertEqual(outside[:2], ("Outside", True))
        self.assertEqual(outside[2].tobytes(), bytes(24))
        self.assertEqual(hidden[:2], ("", False))
        self.assertEqual(hidden[2].size, (3, 2))
        self.assertEqual(
            hidden[2].tobytes(),
            bytes(12) + bytes((6, 8, 10, 0, 12, 14, 16, 200)) + bytes(4),
        )

    def test_reads_rgb_and_indexed_alpha(self):
        rgb = Image.new("RGB", (2, 1))
        rgb.putdata([(1, 2, 3), (4, 5, 6)])
        indexed = Image.frombytes("P", (2, 1), bytes((0, 1)))
        indexed.putpalette(bytes((16, 32, 48, 64, 80, 96)))
        self.archive(
            manifest({"src": "data/rgb.png"}, {"src": "data/indexed.png"}),
            ("data/rgb.png", png(rgb, transparency=(1, 2, 3))),
            ("data/indexed.png", png(indexed, bits=2, transparency=bytes((0, 128)))),
        )
        first, second = read_ora(self.source)
        self.assertEqual(first[2].tobytes(), bytes((16, 32, 48, 0, 64, 80, 96, 128)))
        self.assertEqual(second[2].tobytes(), bytes((1, 2, 3, 0, 4, 5, 6, 255)))

    def test_rejects_unsupported_stack_structure(self):
        for xml in (
            '<image w="2" h="1"><stack><stack><layer src="data/a.png"/></stack></stack></image>',
            '<image w="2" h="1"><stack><layer src="data/a.png"><mask/></layer></stack></image>',
        ):
            with self.subTest(xml=xml):
                self.archive(xml, ("data/a.png", png(self.rgba)))
                with self.assertRaisesRegex(ValueError, "flat stack"):
                    read_ora(self.source)
        self.archive('<image w="2" h="1"><stack/><stack/></image>')
        with self.assertRaisesRegex(ValueError, "one layer stack"):
            read_ora(self.source)

    def test_rejects_unsupported_layer_attributes(self):
        for spec, message in (
            ({"composite-op": "svg:multiply"}, "blend mode"),
            ({"composite-op": "inherit"}, "blend mode"),
            ({"opacity": "0.9999999999999999999999"}, "opacity"),
            ({"mask": "data/mask.png"}, "attributes"),
            ({"visibility": "inherit"}, "visibility"),
            ({"y": "-2147483649"}, "layer y"),
            ({"x": "0.25"}, "layer x"),
        ):
            with self.subTest(spec=spec):
                self.archive(manifest(spec), ("data/a.png", png(self.rgba)))
                with self.assertRaisesRegex(ValueError, message):
                    read_ora(self.source)

    def test_rejects_xml_entities_invalid_encoding_and_large_documents(self):
        for xml, message in (
            (b'<!DOCTYPE image [<!ENTITY x "x">]><image name="&x;"/>', "doctype"),
            (b'<?xml version="1.0" encoding="latin1"?><image/>', "UTF-8"),
            (manifest({}).decode().encode("utf-16"), "UTF-8"),
            (manifest({}) + b" " * (256 * 1024), "too large"),
            (b"<image", "Invalid OpenRaster stack.xml"),
            (None, "requires stack.xml"),
        ):
            with self.subTest(case=message):
                self.archive(xml)
                with self.assertRaisesRegex(ValueError, message):
                    read_ora(self.source)

    def test_rejects_unsafe_layer_sources_and_missing_png(self):
        for name in (
            "../a.png",
            "/a.png",
            "C:/a.png",
            "dir\\a.png",
            "a//b.png",
            "a/./b.png",
            "https://example.test/a.png",
        ):
            with self.subTest(name=name):
                self.archive(manifest({"src": name}))
                with self.assertRaisesRegex(ValueError, "local PNG source"):
                    read_ora(self.source)
        self.archive(manifest({"src": "data/missing.png"}))
        with self.assertRaisesRegex(ValueError, "missing layer PNG"):
            read_ora(self.source)

    def test_rejects_unsafe_duplicate_and_symlink_archive_members(self):
        symlink = ZipInfo("Thumbnails/link.png")
        symlink.create_system = 3
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        data = png(self.rgba)
        for unsafe in ("../preview.png", symlink):
            with self.subTest(unsafe=unsafe):
                self.archive(manifest({}), ("data/a.png", data), (unsafe, b"outside.png"))
                with self.assertRaisesRegex(ValueError, "Unsafe OpenRaster archive member"):
                    read_ora(self.source)
        with self.assertWarns(UserWarning):
            self.archive(manifest({}), ("data/a.png", data), ("data/a.png", data))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            read_ora(self.source)

    def test_rejects_invalid_mimetype_and_local_symlinks(self):
        for mime in (None, b"image/png"):
            with self.subTest(mime=mime):
                self.archive(manifest({}), mime=mime)
                with self.assertRaisesRegex(ValueError, "mimetype"):
                    read_ora(self.source)
        self.archive(manifest({}), ("data/a.png", png(self.rgba)))
        source_link = self.root / "link.ora"
        source_link.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, "local OpenRaster"):
            read_ora(source_link)

    def test_rejects_oversized_zip_directory(self):
        with ZipFile(self.source, "w") as archive:
            archive.writestr("mimetype", b"image/openraster")
            for index in range(17):
                member = ZipInfo(f"metadata/note{index}")
                member.comment = b" " * 65535
                archive.writestr(member, b"")
        with self.assertRaisesRegex(ValueError, "ZIP directory is too large"):
            read_ora(self.source)

    def test_rejects_oversized_canvas_sources_and_members_before_decoding(self):
        header = png(self.rgba)
        for xml, data, message in (
            (manifest({}, size=(8193, 1)), header, "width"),
            (manifest({}, {}, size=(8192, 8192)), header, "smaller assets"),
            (manifest(*({} for _ in range(129))), header, "layer count"),
            (manifest({}), header[:16] + pack(">I", 8193) + header[20:], "width"),
            (manifest({}, {}), header[:16] + pack(">II", 8192, 8192) + header[24:], "smaller layer stacks"),
            (manifest({}), header + bytes(3 * 1024 * 1024), "too large"),
        ):
            with self.subTest(message=message):
                self.archive(xml, ("data/a.png", data))
                with patch("wet_pixels.ora_in.Image.open") as open_image:
                    with self.assertRaisesRegex(ValueError, message):
                        read_ora(self.source)
                    open_image.assert_not_called()

    def test_rejects_animated_high_bit_depth_and_corrupt_pngs(self):
        source = png(self.rgba)
        for data, message in (
            (png(self.rgba, save_all=True, append_images=[Image.new("RGBA", self.rgba.size)]), "Animated"),
            (source[:24] + b"\x10" + source[25:], "8-bit"),
            (png(Image.new("L", (2, 1))), "RGB"),
            (source[:-2], "readable static PNG"),
            (b"not a PNG", "must be a PNG"),
        ):
            with self.subTest(message=message):
                self.archive(manifest({}), ("data/a.png", data))
                with self.assertRaisesRegex(ValueError, message):
                    read_ora(self.source)


if __name__ == "__main__":
    unittest.main()

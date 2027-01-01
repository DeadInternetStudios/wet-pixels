"""Check copying encoded sheets between folios."""

import io
import json
import struct
import sys
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.folio import FolioReader, FolioWriter


class FolioCopyTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "source.wpbank"
        self.destination = self.source.with_name("destination.wpbank")
        self.image = Image.new("RGBA", (7, 5), (11, 99, 22, 200))
        self.key = "屋根"
        self.metadata = {"état": ["🌱", {"frame": 2}]}
        with FolioWriter(self.source) as writer:
            writer.add("first", Image.new("RGBA", (1, 1)), {})
            writer.add(self.key, self.image, self.metadata)
        with FolioReader(self.source) as reader:
            self.png = reader.read_png(1)

    def _write_payload(self, path, png, *, width=None):
        entry = {
            "key": self.key,
            "width": self.image.width if width is None else width,
            "height": self.image.height,
            "offset": 16,
            "length": len(png),
            "meta": self.metadata,
        }
        header = struct.pack("<8sQ", b"WPFOLIO1", 16 + len(png))
        path.write_bytes(header + png + json.dumps([entry]).encode("utf-8"))

    def test_exact_bytes_and_entry_overrides(self):
        with io.BytesIO() as data:
            self.image.save(data, format="PNG", compress_level=0)
            png = data.getvalue()
        self.assertNotEqual(png, self.png)
        self._write_payload(self.source, png)
        override = {"frame": [9]}

        with FolioReader(self.source) as reader, FolioWriter(self.destination) as writer:
            with patch.object(Image.Image, "save", side_effect=AssertionError("unexpected PNG encode")):
                writer.copy_from(reader, 0)
                writer.copy_from(reader, 0, key="empty", metadata={})
                writer.copy_from(reader, 0, key="alias", metadata=override)
            override["frame"].clear()
            self.assertFalse(self.destination.exists())

        with FolioReader(self.destination) as reader:
            entries = reader.entries
            self.assertEqual([entry["key"] for entry in entries], [self.key, "empty", "alias"])
            self.assertEqual([entry["meta"] for entry in entries], [self.metadata, {}, {"frame": [9]}])
            self.assertEqual({entry["offset"] for entry in entries}, {16})
            self.assertEqual([reader.read_png(index) for index in range(3)], [png] * 3)

    def test_deduplication_across_add_and_copy_in_both_orders(self):
        with FolioReader(self.source) as reader, FolioWriter(self.destination) as writer:
            writer.add("added first", self.image, {})
            writer.copy_from(reader, 1)
            writer.copy_from(reader, 0)
            writer.add("copied first", Image.new("RGBA", (1, 1)), {})

        with FolioReader(self.destination) as reader:
            first, second, third, fourth = reader.entries
            self.assertEqual(second["offset"], first["offset"])
            self.assertEqual(third["offset"], first["offset"] + first["length"])
            self.assertEqual(fourth["offset"], third["offset"])
            self.assertEqual(reader.read_png(1), self.png)

    def test_validation_errors_leave_writer_usable(self):
        with FolioReader(self.source) as reader, FolioWriter(self.destination) as writer:
            writer.copy_from(reader, 0)
            for index in (-1, 2, True, 1.0):
                with self.subTest(index=index), self.assertRaises(IndexError):
                    writer.copy_from(reader, index)
            for overrides in (
                {"key": "first"},
                {"key": ""},
                {"key": "bad\0key"},
                {"metadata": []},
                {"metadata": {"nested": {0: "numeric key"}}},
                {"metadata": {"value": float("inf")}},
                {"metadata": {"value": "\ud800"}},
            ):
                with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                    writer.copy_from(reader, 1, **overrides)
            with patch("wet_pixels.folio._MAX_PNG", 40), self.assertRaisesRegex(ValueError, "PNG size"):
                writer.copy_from(reader, 1)
            with patch("wet_pixels.folio._MAX_INDEX", 80), self.assertRaisesRegex(ValueError, "size limit"):
                writer.copy_from(reader, 1)
            writer.copy_from(reader, 1)

        with FolioReader(self.destination) as reader:
            self.assertEqual([entry["key"] for entry in reader.entries], ["first", self.key])

    def test_corrupt_pngs_never_reach_the_destination(self):
        damaged = self.source.with_name("damaged.wpbank")
        idat = self.png.index(b"IDAT")
        length = struct.unpack_from(">I", self.png, idat - 4)[0]
        crc = idat + 4 + length
        bad_crc = self.png[:crc] + bytes([self.png[crc] ^ 1]) + self.png[crc + 1 :]
        bad_chunk = b"IDAT" + bytes(length)
        bad_stream = (
            self.png[:idat] + bad_chunk + struct.pack(">I", zlib.crc32(bad_chunk)) + self.png[crc + 4 :]
        )
        with FolioReader(self.source) as good, FolioWriter(self.destination) as writer:
            for png, width in (
                (self.png, self.image.width + 1),
                (bad_crc, self.image.width),
                (bad_stream, self.image.width),
                (self.png[:-3], self.image.width),
                (self.png + self.png[-12:], self.image.width),
            ):
                with self.subTest(png=png, width=width):
                    self._write_payload(damaged, png, width=width)
                    with FolioReader(damaged) as reader, self.assertRaisesRegex(ValueError, "invalid PNG"):
                        writer.copy_from(reader, 0)
            writer.copy_from(good, 1)

        with FolioReader(self.destination) as reader:
            self.assertEqual(len(reader.entries), 1)
            self.assertEqual(reader.read_png(0), self.png)

    def test_partial_write_prevents_publication(self):
        def partial_write(source, target, _block_size):
            target.write(source.read(8))
            raise OSError("disk full")

        with FolioReader(self.source) as reader:
            with self.assertRaisesRegex(OSError, "failed write"), FolioWriter(self.destination) as writer:
                with patch("wet_pixels.folio.shutil.copyfileobj", side_effect=partial_write):
                    with self.assertRaisesRegex(OSError, "disk full"):
                        writer.copy_from(reader, 1)
                with self.assertRaisesRegex(ValueError, "unavailable"):
                    writer.copy_from(reader, 0)
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])


if __name__ == "__main__":
    unittest.main()

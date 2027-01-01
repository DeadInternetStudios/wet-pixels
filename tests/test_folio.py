"""Exercise the PNG bank with synthetic sheets and sparse files."""

import io
import json
import os
import struct
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.folio import FolioReader, FolioWriter


class FolioTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "sheets.wpbank"
        self.image = Image.new("RGBA", (7, 5), (11, 99, 22, 200))
        self.image.putpixel((0, 0), (12, 8, 166, 0))

    def test_round_trip_preserves_pixels_metadata_order_and_shared_bytes(self):
        metadata = {"état": ["🌱", {"index": 3, "rate": 0.125, "visible": True, "mask": None}]}
        with FolioWriter(self.path) as bank:
            bank.add("café", self.image, metadata)
            bank.add("屋根", Image.new("RGBA", (3, 5), (44, 13, 61, 255)), {})
            bank.add("duplicate", self.image.copy(), {"alias": "café"})
            self.assertFalse(self.path.exists())
            metadata["état"].clear()

        with FolioReader(self.path) as bank:
            entries = bank.entries
            self.assertEqual([entry["key"] for entry in entries], ["café", "屋根", "duplicate"])
            first, second, duplicate = entries
            self.assertEqual(first["meta"]["état"][0], "🌱")
            self.assertEqual(
                first["meta"]["état"][1], {"index": 3, "rate": 0.125, "visible": True, "mask": None}
            )
            self.assertEqual(duplicate["meta"], {"alias": "café"})
            self.assertEqual((first["offset"], first["length"]), (duplicate["offset"], duplicate["length"]))
            self.assertEqual(second["offset"], first["offset"] + first["length"])
            first["offset"] = -1
            self.assertEqual(bank.read_png(2), bank.read_png(0))
            with Image.open(io.BytesIO(bank.read_png(0))) as decoded:
                self.assertEqual(decoded.size, self.image.size)
                self.assertEqual(decoded.tobytes(), self.image.tobytes())
            self.assertIn("屋根".encode("utf-8"), self.path.read_bytes())

    def test_empty_bank_and_index_bounds(self):
        with FolioWriter(self.path):
            pass
        self.assertEqual(self.path.read_bytes(), struct.pack("<8sQ", b"WPFOLIO1", 16) + b"[]")
        with FolioReader(self.path) as bank:
            self.assertEqual(bank.entries, [])
            for index in (-1, 0, True):
                with self.subTest(index=index), self.assertRaises(IndexError):
                    bank.read_png(index)

    def test_abort_existing_destination_and_racing_destination(self):
        with self.assertRaisesRegex(RuntimeError, "aborted"):
            with FolioWriter(self.path) as bank:
                bank.add("aborted", self.image, {})
                raise RuntimeError("aborted")
        self.assertEqual(list(self.path.parent.iterdir()), [])

        with self.assertRaises(FileExistsError):
            with FolioWriter(self.path) as bank:
                bank.add("pending", self.image, {})
                self.path.write_bytes(b"other writer")
        with self.assertRaises(FileExistsError):
            with FolioWriter(self.path):
                self.fail("an existing destination was opened")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), b"other writer")

    def test_invalid_images_metadata_and_keys_leave_writer_usable(self):
        with FolioWriter(self.path) as bank:
            bank.add("first", self.image, {})
            invalid = (
                ("first", self.image, {}),
                ("bad\0key", self.image, {}),
                ("oversized", Image.new("L", (8193, 1)), {}),
                ("clipped", Image.new("I", (1, 1), 65536), {}),
                ("nonfinite", self.image, {"value": float("nan")}),
                ("numeric keys", self.image, {"value": {3: "sample"}}),
                ("invalid UTF-8", self.image, {"value": "\ud800"}),
            )
            for key, image, metadata in invalid:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    bank.add(key, image, metadata)
            with patch("wet_pixels.folio._MAX_PNG", 40), self.assertRaisesRegex(ValueError, "PNG size"):
                bank.add("oversized bytes", self.image, {})
            with patch("wet_pixels.folio._MAX_INDEX", 80), self.assertRaisesRegex(ValueError, "size limit"):
                bank.add("oversized index", self.image, {"value": "a" * 80})
            bank.add("last", Image.new("I", (1, 1), 65432), {})

        with FolioReader(self.path) as bank:
            self.assertEqual([entry["key"] for entry in bank.entries], ["first", "last"])
            with Image.open(io.BytesIO(bank.read_png(1))) as decoded:
                self.assertEqual(decoded.getpixel((0, 0)), 65432)

    def test_reader_rejects_bad_ranges_overlap_and_duplicate_names(self):
        with FolioWriter(self.path) as bank:
            bank.add("first", self.image, {})
            bank.add("duplicate", self.image, {})
        data = self.path.read_bytes()
        index_offset = struct.unpack_from("<Q", data, 8)[0]
        first, second = json.loads(data[index_offset:])

        for damaged in (
            {**second, "offset": first["offset"] + 1, "length": first["length"] - 1},
            {**second, "length": first["length"] + 1},
            {**second, "width": first["width"] + 1},
            {**second, "key": first["key"]},
            {**second, "height": True},
        ):
            with self.subTest(damaged=damaged), self.assertRaises(ValueError):
                self.path.write_bytes(data[:index_offset] + json.dumps([first, damaged]).encode("utf-8"))
                FolioReader(self.path)

        for damaged in (data[:10], b"bad!" + data[4:], data[:-1], data[:index_offset] + b"[\xff]"):
            with self.subTest(damaged=damaged[:20]), self.assertRaises(ValueError):
                self.path.write_bytes(damaged)
                FolioReader(self.path)

    @unittest.skipUnless(os.name == "posix", "requires sparse file allocation")
    def test_large_offsets_and_lazy_payload_validation(self):
        with io.BytesIO() as data:
            self.image.save(data, format="PNG")
            png = data.getvalue()

        entries = [{"key": "bad", "width": 1, "height": 1, "offset": 16, "length": 33, "meta": {}}]
        offset = 16 + 33
        spare_length = 100 * 1024 * 1024
        while offset < 2**32:
            entries.append(
                {
                    "key": str(offset),
                    "width": 1,
                    "height": 1,
                    "offset": offset,
                    "length": spare_length,
                    "meta": {},
                }
            )
            offset += spare_length
        entries.append(
            {"key": "image", "width": 7, "height": 5, "offset": offset, "length": len(png), "meta": {}}
        )

        with self.path.open("wb") as file:
            file.write(struct.pack("<8sQ", b"WPFOLIO1", offset + len(png)))
            file.seek(1024 * 1024)
            file.write(b"\0")
            file.flush()
            if self.path.stat().st_blocks * 512 >= 1024 * 1024:
                self.skipTest("filesystem allocates blocks for holes")
            file.seek(offset)
            file.write(png)
            file.write(json.dumps(entries).encode("utf-8"))

        with FolioReader(self.path) as bank:
            self.assertEqual(bank.entries[-1]["offset"], offset)
            self.assertEqual(bank.read_png(len(entries) - 1), png)
            # Opening the index did not touch the holes. Fetching one sees an invalid PNG.
            with self.assertRaisesRegex(ValueError, "invalid PNG header"):
                bank.read_png(0)


if __name__ == "__main__":
    unittest.main()

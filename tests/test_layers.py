import subprocess
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

from PIL import Image


SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"
sys.path.insert(0, str(SCRIPTS))
from layers import save_indexed, save_ora


def rgba_strip(samples):
    image = Image.new("RGBA", (len(samples), 1))
    image.putdata(samples)
    return image


class LayersTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_ora_round_trip(self):
        output = self.directory / "room.ora"
        backdrop = Image.new("RGBA", (3, 1), (24, 48, 72, 255))
        marks = rgba_strip([(232, 48, 16, 128), (20, 10, 5, 0), (200, 30, 40, 255)])
        name = 'Front "marks"\n雪 & <dust>'

        save_ora(output, [("Backdrop", backdrop), (name, marks)])

        with ZipFile(output) as archive:
            mime = archive.infolist()[0]
            self.assertEqual(mime.filename, "mimetype")
            self.assertEqual(mime.compress_type, ZIP_STORED)
            self.assertEqual(archive.read(mime), b"image/openraster")
            document = ET.fromstring(archive.read("stack.xml"))
            self.assertEqual(document.tag, "image")
            self.assertEqual((document.get("w"), document.get("h")), ("3", "1"))
            layers = document.findall("stack/layer")
            self.assertEqual([layer.get("name") for layer in layers], [name, "Backdrop"])
            for layer, original in zip(layers, (marks, backdrop), strict=True):
                self.assertEqual(layer.get("composite-op"), "svg:src-over")
                self.assertEqual((layer.get("x"), layer.get("y")), ("0", "0"))
                with Image.open(BytesIO(archive.read(layer.attrib["src"]))) as restored:
                    self.assertEqual(restored.mode, "RGBA")
                    self.assertEqual(restored.size, original.size)
                    self.assertEqual(restored.tobytes(), original.tobytes())
            expected = bytes((128, 48, 44, 255, 24, 48, 72, 255, 200, 30, 40, 255))
            for member in ("mergedimage.png", "Thumbnails/thumbnail.png"):
                with Image.open(BytesIO(archive.read(member))) as preview:
                    self.assertEqual(preview.size, (3, 1))
                    self.assertEqual(preview.tobytes(), expected)

    def test_ora_thumbnail_fits_within_256_pixels(self):
        output = self.directory / "wide.ora"
        save_ora(output, [("Wide", Image.new("RGBA", (512, 96), (12, 34, 56, 255)))])
        with ZipFile(output) as archive:
            data = archive.read("Thumbnails/thumbnail.png")
        with Image.open(BytesIO(data)) as thumbnail:
            self.assertEqual(thumbnail.size, (256, 48))
            self.assertEqual(thumbnail.getpixel((255, 47)), (12, 34, 56, 255))

    def test_ora_rejects_invalid_layers_without_replacing_output(self):
        output = self.directory / "room.ora"
        output.write_bytes(b"existing contents")
        base = Image.new("RGBA", (2, 2))
        for layers, reason in (
            ([], "at least one layer"),
            ([("RGB", Image.new("RGB", (2, 2)))], "RGBA mode"),
            ([("Base", base), ("Small", Image.new("RGBA", (1, 2)))], "canvas size"),
            ([("Null\x00", base)], "valid in XML"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                save_ora(output, layers)
        self.assertEqual(output.read_bytes(), b"existing contents")

    def test_indexed_round_trip_with_explicit_palette(self):
        image = rgba_strip([(80, 90, 100, 0), (20, 30, 40, 255), (80, 90, 100, 64)])
        output = self.directory / "marks.png"

        save_indexed(output, image, ["#141E28", "#505a64", "#000000", "#505A64"])

        with Image.open(output) as restored:
            self.assertEqual(restored.mode, "P")
            self.assertEqual(bytes(restored.getpalette()), bytes.fromhex("141e28 505a64 000000 505a64"))
            self.assertEqual(restored.tobytes(), bytes((1, 0, 3)))
            self.assertEqual(restored.convert("RGBA").tobytes(), image.tobytes())

    def test_indexed_preserves_all_256_alpha_values(self):
        output = self.directory / "alpha.png"
        samples = [(20, 30, 40, alpha) for alpha in reversed(range(256))]
        image = rgba_strip(samples)

        save_indexed(output, image)

        with Image.open(output) as restored:
            self.assertEqual(restored.mode, "P")
            self.assertEqual(restored.tobytes(), bytes(range(256)))
            self.assertEqual(restored.convert("RGBA").tobytes(), image.tobytes())

    def test_indexed_reads_palette_transparency(self):
        image = Image.frombytes("P", (2, 1), bytes((0, 1)))
        image.putpalette(bytes.fromhex("103050 113151"))
        image.info["transparency"] = bytes((0, 128))
        original_palette = image.getpalette("RGBA")
        output = self.directory / "transparent.png"

        save_indexed(output, image)

        with Image.open(output) as restored:
            self.assertEqual(restored.convert("RGBA").tobytes(), bytes.fromhex("10305000 11315180"))
        self.assertEqual(image.getpalette("RGBA"), original_palette)

    def test_indexed_rejects_impossible_conversions(self):
        output = self.directory / "invalid.png"
        image = rgba_strip([(80, 90, 100, 128), (80, 90, 100, 255)])
        too_many = rgba_strip([(80, 90, 100, alpha) for alpha in range(256)] + [(0, 0, 0, 255)])

        for source, palette, reason in (
            (image, ["#505A64"], "one palette entry per alpha value"),
            (image, ["#000000"], "#505A64 is missing"),
            (image, ["#abc"], "#RRGGBB format"),
            (image, [], "1 to 256 entries"),
            (too_many, None, "256 RGBA values"),
            (Image.new("I;16", (1, 1), 1024), None, "I;16"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                save_indexed(output, source, palette)
        self.assertFalse(output.exists())

    def test_cli_exports_png_inputs_and_rejects_16_bit_png(self):
        source = self.directory / "Shade.png"
        Image.new("RGB", (1, 1), (12, 34, 56)).save(source)
        command = [sys.executable, str(SCRIPTS / "layers.py")]
        ora = self.directory / "shade.ora"
        indexed = self.directory / "indexed-shade.png"

        subprocess.run([*command, "ora", "-o", ora, source], check=True, capture_output=True)
        with ZipFile(ora) as archive:
            layer = ET.fromstring(archive.read("stack.xml")).find("stack/layer")
            self.assertEqual(layer.get("name"), "Shade")

        subprocess.run(
            [*command, "indexed", "-o", indexed, source, "--palette", "#0C2238"],
            check=True,
            capture_output=True,
        )
        with Image.open(indexed) as image:
            self.assertEqual(image.mode, "P")
            self.assertEqual(image.convert("RGB").getpixel((0, 0)), (12, 34, 56))

        sixteen_bit = self.directory / "wide-samples.png"
        Image.new("I;16", (1, 1), 1024).save(sixteen_bit)
        result = subprocess.run(
            [*command, "indexed", "-o", indexed, sixteen_bit], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("16-bit samples", result.stderr)

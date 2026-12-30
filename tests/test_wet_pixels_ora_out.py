"""Verify editable OpenRaster output against the ZIP, XML and PNG data."""

import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZIP_STORED, ZipFile

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from wet_pixels.drawing import Drawing
from wet_pixels.ora_out import write_ora


class OpenRasterOutputTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / "drawing.ora"

    def test_selected_cel_round_trips_with_all_layers_and_visibility(self):
        drawing = Drawing(3, 2, count=2)
        guide = drawing.add_layer("guide-marks", "guide")
        front = drawing.add_layer("paint_front")
        hidden = [drawing.add_layer(role, role) for role in ("mask", "normal", "specular")]
        for layer in [guide, *hidden]:
            layer.images[1].paste((0, 255, 0, 255), (0, 0, 3, 2))
        drawing.layer("ink").images[0].putpixel((0, 0), (255, 255, 255, 255))
        drawing.layer("ink").images[1].putpixel((0, 0), (255, 0, 0, 255))
        front.images[1].putpixel((0, 0), (0, 0, 255, 128))
        front.images[1].putpixel((2, 1), (12, 34, 56, 0))
        before = drawing.fingerprint()

        self.assertIsNone(write_ora(drawing, self.output, frame=1))
        self.assertEqual(drawing.fingerprint(), before)

        with ZipFile(self.output) as archive:
            mime = archive.infolist()[0]
            self.assertEqual((mime.filename, mime.compress_type), ("mimetype", ZIP_STORED))
            self.assertEqual(archive.read(mime), b"image/openraster")
            document = ET.fromstring(archive.read("stack.xml"))
            self.assertEqual((document.tag, document.get("w"), document.get("h")), ("image", "3", "2"))
            self.assertEqual([child.tag for child in document], ["stack"])
            nodes = list(document[0])
            self.assertEqual([node.tag for node in nodes], ["layer"] * 6)
            self.assertEqual(
                [node.get("name") for node in nodes],
                ["specular", "normal", "mask", "paint_front", "guide-marks", "ink"],
            )
            self.assertEqual(
                [node.get("visibility") for node in nodes],
                ["hidden", "hidden", "hidden", "visible", "hidden", "visible"],
            )
            self.assertEqual(
                archive.namelist(),
                [
                    "mimetype",
                    "stack.xml",
                    *(node.attrib["src"] for node in nodes),
                    "mergedimage.png",
                    "Thumbnails/thumbnail.png",
                ],
            )
            recomposed = Image.new("RGBA", drawing.size)
            for node in reversed(nodes):
                with self.subTest(layer=node.get("name")):
                    self.assertEqual(
                        (node.get("x"), node.get("y"), float(node.attrib["opacity"])), ("0", "0", 1)
                    )
                    self.assertEqual(node.get("composite-op"), "svg:src-over")
                    with Image.open(BytesIO(archive.read(node.attrib["src"]))) as image:
                        self.assertEqual((image.format, image.mode, image.size), ("PNG", "RGBA", (3, 2)))
                        self.assertEqual(image.n_frames, 1)
                        original = drawing.layer(node.attrib["name"]).images[1]
                        self.assertEqual(image.tobytes(), original.tobytes())
                        if node.attrib["visibility"] == "visible":
                            recomposed.alpha_composite(image)
            self.assertEqual(recomposed.getpixel((0, 0)), (127, 0, 128, 255))
            self.assertEqual(recomposed.getpixel((2, 1)), (0, 0, 0, 0))
            self.assertEqual(recomposed.tobytes(), drawing.flatten(1).tobytes())
            for member in ("mergedimage.png", "Thumbnails/thumbnail.png"):
                with Image.open(BytesIO(archive.read(member))) as image:
                    self.assertEqual((image.format, image.mode, image.size), ("PNG", "RGBA", drawing.size))
                    self.assertEqual(image.tobytes(), recomposed.tobytes())

    def test_default_cel_output_is_deterministic(self):
        drawing = Drawing(2, 1, count=2)
        drawing.cel().image.putpixel((0, 0), (8, 24, 42, 64))
        drawing.cel(i=1).image.putpixel((0, 0), (1, 2, 3, 255))
        other = self.root / "nested" / "renamed.ORA"

        write_ora(drawing, self.output)
        drawing.cel().image.info["icc_profile"] = b"source metadata"
        write_ora(drawing, other, frame=0)
        self.assertEqual(self.output.read_bytes(), other.read_bytes())
        with ZipFile(self.output) as archive:
            with Image.open(BytesIO(archive.read("mergedimage.png"))) as image:
                self.assertEqual(image.getpixel((0, 0)), (8, 24, 42, 64))

    def test_thumbnail_preserves_aspect_ratio_using_nearest_neighbour(self):
        drawing = Drawing(512, 96)
        drawing.cel().image.putpixel((1, 1), (12, 34, 56, 255))
        write_ora(drawing, self.output)
        with ZipFile(self.output) as archive:
            with Image.open(BytesIO(archive.read("Thumbnails/thumbnail.png"))) as thumbnail:
                self.assertEqual(thumbnail.size, (256, 48))
                self.assertEqual(thumbnail.getpixel((0, 0)), (12, 34, 56, 255))
                self.assertEqual(thumbnail.getpixel((1, 0)), (0, 0, 0, 0))

    def test_invalid_frame_creates_no_output(self):
        drawing = Drawing(1, 1, count=2)
        output = self.root / "nested" / "drawing.ora"
        for frame in (-1, 2, 1.0, False, None, "1"):
            with self.subTest(frame=frame), self.assertRaisesRegex(ValueError, "frame index"):
                write_ora(drawing, output, frame=frame)
        self.assertFalse(output.parent.exists())

    def test_invalid_layers_create_no_output(self):
        drawing = Drawing(2, 2)
        guide = drawing.add_layer("guide", "guide")
        for image in (Image.new("RGB", (2, 2)), Image.new("RGBA", (1, 2))):
            guide.images[0] = image
            with self.subTest(mode=image.mode, size=image.size), self.assertRaisesRegex(ValueError, "RGBA"):
                write_ora(drawing, self.output)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_output_requires_an_ora_extension(self):
        drawing = Drawing(1, 1)
        with self.assertRaisesRegex(ValueError, r"\.ora"):
            write_ora(drawing, self.output.with_suffix(".zip"))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_existing_file_and_directory_are_preserved(self):
        drawing = Drawing(1, 1)
        self.output.write_bytes(b"existing file")
        directory = self.root / "directory.ora"
        directory.mkdir()
        for path in (self.output, directory):
            with self.subTest(path=path), self.assertRaises(FileExistsError):
                write_ora(drawing, path)
        self.assertEqual(self.output.read_bytes(), b"existing file")
        self.assertEqual(list(directory.iterdir()), [])

    def test_symbolic_links_are_preserved(self):
        drawing = Drawing(1, 1)
        target = self.root / "target.ora"
        target.write_bytes(b"existing target")
        missing = self.root / "missing.ora"
        for destination in (target, missing):
            link = self.root / f"link-{destination.name}"
            try:
                link.symlink_to(destination)
            except (OSError, NotImplementedError):
                self.skipTest("Symbolic links unavailable")
            with self.subTest(destination=destination), self.assertRaises(FileExistsError):
                write_ora(drawing, link)
            self.assertEqual(link.readlink(), destination)
        self.assertEqual(target.read_bytes(), b"existing target")
        self.assertFalse(missing.exists())

    def test_failed_encoding_cleans_up_the_unfinished_archive(self):
        with patch.object(Image.Image, "save", side_effect=OSError("PNG encoding failed")):
            with self.assertRaisesRegex(OSError, "PNG encoding failed"):
                write_ora(Drawing(1, 1), self.output)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_destination_created_during_encoding_is_preserved(self):
        save = Image.Image.save

        def encode_after_collision(image, *args, **kwargs):
            if not self.output.exists():
                self.output.write_bytes(b"concurrent output")
            return save(image, *args, **kwargs)

        with patch.object(Image.Image, "save", encode_after_collision), self.assertRaises(FileExistsError):
            write_ora(Drawing(1, 1), self.output)
        self.assertEqual(self.output.read_bytes(), b"concurrent output")
        self.assertEqual(list(self.root.iterdir()), [self.output])

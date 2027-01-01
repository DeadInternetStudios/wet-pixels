"""Check landscape atlas data with small synthetic sheets."""

import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.drawing import Drawing
from wet_pixels.folio import FolioReader
from wet_pixels.landscape import Landscape, Medium

try:
    import numpy
except ImportError:
    numpy = None


@unittest.skipIf(numpy is None, "Optional landscape relief requires NumPy")
class LandscapeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "landscape.wpbank"

    def unpack(self, landscape, scene):
        landscape.write(self.path, scene)
        images = {}
        with FolioReader(self.path) as reader:
            entries = reader.entries
            for position, entry in enumerate(entries):
                if entry["key"] != "layout":
                    with Image.open(io.BytesIO(reader.read_png(position))) as image:
                        self.assertEqual(image.size, (entry["width"], entry["height"]))
                        images[entry["key"]] = image.copy()
        return entries, images

    def test_index_preserves_frame_order_and_registration_after_trim(self):
        clear = (9, 8, 7, 0)
        first = Image.new("RGBA", (20, 21), clear)
        first.putpixel((5, 6), (24, 45, 98, 1))
        first.putpixel((7, 8), (84, 119, 53, 127))
        second = Image.new("RGBA", first.size, clear)
        second.paste((54, 118, 22, 255), (2, 4, 7, 9))
        second.putpixel((3, 7), clear)
        blank = Image.new("RGBA", first.size)
        plate = Image.new("L", (3, 2))
        plate.putdata([0, 24, 202, 7, 18, 30])
        scene = {"label": "räte", "instances": [{"clip": "rise", "point": [-2, 13]}]}

        landscape = Landscape(page_size=16)
        landscape.add("rise", [first, second, blank], pivot=(1, 12), holds=[37, 89, 15])
        landscape.add_plate("heights", plate)
        entries, images = self.unpack(landscape, scene)

        self.assertEqual(
            [entry["key"] for entry in entries], ["paint/0", "map/0", "plate/heights", "layout"]
        )
        index = entries[-1]["meta"]
        self.assertEqual(
            index,
            {
                "version": 1,
                "clips": {
                    "rise": [
                        [0, 8, 1, 3, 3, -4, 6, 37],
                        [0, 1, 1, 5, 5, -1, 8, 89],
                        [0, 13, 1, 1, 1, 1, 12, 15],
                    ]
                },
                "scene": scene,
            },
        )
        atlas, maps = images["paint/0"], images["map/0"]
        self.assertEqual(atlas.size, (16, 7))
        self.assertEqual(maps.size, atlas.size)
        self.assertEqual(atlas.getchannel("A").tobytes(), maps.getchannel("A").tobytes())
        source_boxes = ((5, 6, 8, 9), (2, 4, 7, 9), (0, 0, 1, 1))
        for rect, source, box in zip(index["clips"]["rise"], (first, second, blank), source_boxes):
            _, x, y, w, h, _, _, _ = rect
            self.assertEqual(atlas.crop((x, y, x + w, y + h)).tobytes(), source.crop(box).tobytes())
        stored_plate = images["plate/heights"]
        self.assertEqual((stored_plate.mode, stored_plate.tobytes()), ("L", plate.tobytes()))

    def test_exact_shelf_fit_wraps_to_a_second_page(self):
        frames = [Image.new("RGBA", (6, 6), (index, 20, 30, 200 + index)) for index in range(5)]
        landscape = Landscape(page_size=16)
        landscape.add("edges", frames, holds=22)
        entries, images = self.unpack(landscape, {})

        self.assertEqual(
            [entry["key"] for entry in entries], ["paint/0", "map/0", "paint/1", "map/1", "layout"]
        )
        rects = entries[-1]["meta"]["clips"]["edges"]
        self.assertEqual(
            [row[:3] for row in rects], [[0, 1, 1], [0, 9, 1], [0, 1, 9], [0, 9, 9], [1, 1, 1]]
        )
        for row, source in zip(rects, frames):
            page, x, y, w, h, px, py, hold = row
            self.assertEqual((w, h, px, py, hold), (6, 6, 3, 6, 22))
            atlas = images[f"paint/{page}"]
            maps = images[f"map/{page}"]
            self.assertEqual(atlas.size, (16, 16 if page == 0 else 8))
            self.assertEqual(maps.size, atlas.size)
            self.assertEqual(atlas.crop((x, y, x + w, y + h)).tobytes(), source.tobytes())
            self.assertEqual(maps.getpixel((x, y))[3], source.getpixel((0, 0))[3])
            for point in ((x - 1, y), (x, y - 1), (x + w, y), (x, y + h)):
                self.assertEqual(atlas.getpixel(point)[3], 0)
                self.assertEqual(maps.getpixel(point), (0, 0, 0, 0))

    def test_per_frame_material_masks_use_trimmed_coordinates(self):
        origins = ((2, 3), (4, 5))
        paints, masks = [], []
        for (x, y), codes in zip(origins, ([1, 0, 10, 12], [2, 15, 4, 11])):
            paint = Image.new("RGBA", (8, 9))
            mask = Image.new("L", paint.size, 14)
            for index, (alpha, code) in enumerate(zip((255, 128, 0, 1), codes)):
                point = (x + index % 2, y + index // 2)
                paint.putpixel(point, (27, 98, 216, alpha))
                mask.putpixel(point, code)
            paints.append(paint)
            masks.append(mask)

        landscape = Landscape(page_size=16)
        landscape.add("partial", paints, pivot=(3, 8), medium=Medium.STONE, override=masks)
        landscape.add("shared", [paints[0], paints[0]], medium=Medium.STONE, override=masks[0])
        entries, images = self.unpack(landscape, {})
        clips = entries[-1]["meta"]["clips"]
        expected = ((clips["partial"][0], [1, 7, 0, 12], 5), (clips["partial"][1], [2, 15, 0, 11], 3))
        expected += tuple((row, [1, 7, 0, 12], 6) for row in clips["shared"])
        for rect, materials, foot in expected:
            page, x, y, w, h, _, py, hold = rect
            self.assertEqual((w, h, py, hold), (2, 2, foot, 100))
            box = (x, y, x + w, y + h)
            paint = images[f"paint/{page}"].crop(box)
            relief = images[f"map/{page}"].crop(box)
            self.assertEqual(paint.getchannel("A").tobytes(), bytes((255, 128, 0, 1)))
            self.assertEqual(relief.getchannel("A").tobytes(), paint.getchannel("A").tobytes())
            self.assertEqual([value >> 4 for value in relief.getchannel("B").tobytes()], materials)
            self.assertEqual(relief.getchannel("R").tobytes(), bytes((foot, foot, 0, foot - 1)))
            self.assertEqual(relief.getpixel((0, 1)), (0, 0, 0, 0))

    def test_drawing_holds_and_pivot_can_be_inherited_or_replaced(self):
        drawing = Drawing(5, 6, count=2, pivot=(0, 5))
        drawing.frames[0].ms, drawing.frames[1].ms = 19, 53
        drawing.layer("ink").images[0].putpixel((2, 3), (5, 9, 52, 255))
        drawing.layer("ink").images[1].putpixel((4, 1), (69, 7, 9, 255))
        landscape = Landscape(page_size=16)
        landscape.add("inherited", drawing)
        landscape.add("retimed", drawing, pivot=(6, 7), holds=91)
        landscape.add("still", drawing.flatten(0))
        entries, _ = self.unpack(landscape, {})

        clips = entries[-1]["meta"]["clips"]
        self.assertEqual([row[5:] for row in clips["inherited"]], [[-2, 2, 19], [-4, 4, 53]])
        self.assertEqual([row[5:] for row in clips["retimed"]], [[4, 4, 91], [2, 6, 91]])
        self.assertEqual(clips["still"][0][5:], [0, 3, 100])

    def test_rejects_bad_geometry_layout_and_holds(self):
        for size in (False, 15, 4097):
            with self.subTest(page_size=size), self.assertRaisesRegex(ValueError, "page size"):
                Landscape(page_size=size)
        landscape = Landscape(page_size=16)
        image = Image.new("RGB", (5, 7), (47, 42, 17))
        with self.assertRaisesRegex(ValueError, "clips and layout"):
            landscape.write(self.path, {})
        with self.assertRaisesRegex(ValueError, "common canvas"):
            landscape.add("mixed", [image, Image.new("RGB", (4, 7))])
        with self.assertRaisesRegex(ValueError, "does not fit"):
            landscape.add("oversized", Image.new("RGB", (15, 1)))
        for holds in ([17], [0, 1], [1, 600001], [True, 1], [1, 1.0]):
            with self.subTest(holds=holds), self.assertRaisesRegex(ValueError, "hold"):
                landscape.add("pair", [image, image], holds=holds)
        landscape.add("pair", [image, image], holds=[1, 600000])
        with self.assertRaisesRegex(ValueError, "unique nonempty"):
            landscape.add("pair", image)
        with self.assertRaisesRegex(ValueError, "clips and layout"):
            landscape.write(self.path, [])
        self.assertFalse(self.path.exists())

    def test_rejects_bad_material_masks(self):
        landscape = Landscape(page_size=16)
        paint = Image.new("RGB", (6, 4), (37, 62, 18))
        for mask, error in (
            ([None], "Match masks"),
            (Image.new("L", (5, 4)), "matching material override"),
            (Image.new("RGB", paint.size), "matching L override"),
            (Image.new("L", paint.size, 16), "material codes"),
        ):
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, error):
                landscape.add("pair", [paint, paint], override=mask)
        landscape.add("pair", [paint, paint], override=[None, Image.new("L", paint.size, 15)])
        entries, _ = self.unpack(landscape, {})
        self.assertEqual(len(entries[-1]["meta"]["clips"]["pair"]), 2)


if __name__ == "__main__":
    unittest.main()

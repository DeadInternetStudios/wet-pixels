"""Check editable plaster guides and relief registration."""

import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.folio import FolioReader
from wet_pixels.landscape import Landscape, relief
from wet_pixels.pigment import Pigments
from wet_pixels.plaster import guide, press

try:
    import numpy
except ImportError:
    numpy = None


@unittest.skipIf(numpy is None, "Optional plaster relief requires NumPy")
class PlasterTests(unittest.TestCase):
    def test_guide_enables_every_height_by_default(self):
        plaster = guide([[0, 0.6], [254.8, 255]])

        self.assertEqual((plaster.mode, plaster.size), ("RGBA", (2, 2)))
        self.assertEqual(
            plaster.tobytes(), bytes((0, 0, 0, 255, 1, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255))
        )

    def test_guide_ignores_disabled_heights_and_slopes(self):
        nan, inf = float("nan"), float("inf")
        plaster = guide(
            [[26, nan], [-1, inf]],
            [[(0.5, 0, 0.25), (inf, nan, 0)], [(nan, 2, 0), (0, inf, 0)]],
            mask=[[True, False], [False, False]],
        )

        self.assertEqual(plaster.tobytes(), bytes((26, 192, 128, 255)) + bytes(12))

    def test_press_packs_signed_slopes_into_separate_nibbles(self):
        data = Image.new("RGBA", (5, 1), (12, 0x37, 119, 255))
        plaster = guide([[16, 17, 18, 19, 20]], [[(-2, 0.5), (0.25, -0.5), (2, 0), (0, 0), (0, 0)]])
        plaster.putpixel((4, 0), (20, 0, 255, 255))

        self.assertEqual(plaster.getchannel("G").tobytes(), bytes((1, 160, 255, 128, 0)))
        self.assertEqual(plaster.getchannel("B").tobytes(), bytes((192, 64, 128, 128, 255)))
        self.assertEqual(
            press(data, plaster).getchannel("G").tobytes(), bytes((0x1C, 0xA4, 0xF8, 0x88, 0x1F))
        )

    def test_press_height_only_keeps_local_pen_slopes(self):
        data = Image.new("RGBA", (3, 1))
        data.putdata([(12, 0x37, 119, 255), (13, 0xE2, 78, 255), (14, 0x94, 31, 255)])
        plaster = guide([[0, 96, 182]], mask=[[True, False, True]])

        stamped = press(data, plaster)

        self.assertEqual(stamped.getchannel("R").tobytes(), bytes((0, 13, 182)))
        for channel in "GBA":
            self.assertEqual(stamped.getchannel(channel).tobytes(), data.getchannel(channel).tobytes())

    def test_press_respects_both_alpha_channels_and_leaves_inputs_intact(self):
        alphas = ((255, 0), (255, 127), (255, 128), (128, 255), (1, 255), (0, 255))
        data = Image.new("RGBA", (len(alphas), 1))
        plaster = Image.new("RGBA", data.size)
        data.putdata([(20 + x, 0x37, 119 - x, a) for x, (a, _) in enumerate(alphas)])
        plaster.putdata([(101 + x, 255, 1, a) for x, (_, a) in enumerate(alphas)])
        before = (data.tobytes(), plaster.tobytes())

        stamped = press(data, plaster)

        self.assertEqual((stamped.mode, stamped.size), ("RGBA", data.size))
        self.assertEqual(stamped.getchannel("R").tobytes(), bytes((20, 21, 103, 104, 105, 25)))
        self.assertEqual(stamped.getchannel("G").tobytes(), bytes((0x37, 0x37, 0xF1, 0xF1, 0xF1, 0x37)))
        for channel in "BA":
            self.assertEqual(stamped.getchannel(channel).tobytes(), data.getchannel(channel).tobytes())
        self.assertEqual((data.tobytes(), plaster.tobytes()), before)

    def test_guide_rejects_bad_shapes(self):
        for heights in ([], [[]], [5, 9], [[[5]]]):
            with self.subTest(heights=heights), self.assertRaises(ValueError):
                guide(heights)
        for options in ({"mask": [True]}, {"normals": [[(0,)]]}, {"normals": [[(0, 0), (0, 0)]]}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                guide([[18]], **options)

    def test_guide_rejects_bad_enabled_samples(self):
        for height in (-0.1, 255.1, float("nan"), float("inf")):
            with self.subTest(height=height), self.assertRaises(ValueError):
                guide([[height]])
        for normal in ((float("nan"), 0), (0, float("inf"))):
            with self.subTest(normal=normal), self.assertRaises(ValueError):
                guide([[18]], [[normal]])

    def test_press_rejects_wrong_modes_dimensions_and_input_types(self):
        data = Image.new("RGBA", (2, 3))
        gray = Image.new("L", data.size)
        for base, plaster in ((data, Image.new("RGBA", (3, 2))), (data, gray), (gray, data), (data, None)):
            with self.subTest(base=base, plaster=plaster), self.assertRaises(ValueError):
                press(base, plaster)

    def test_add_and_add_toned_register_plaster_before_enamel_on_trimmed_frames(self):
        pigments = Pigments()
        ink = pigments.mix((10, 20, 30), (40, 50, 60), (70, 80, 90))
        size = (8, 9)
        shared = Image.new("RGBA", size)
        enamel = Image.new("RGBA", size)
        shared.putpixel((0, 0), (255, 1, 255, 255))
        origins = ((2, 3), (4, 5))
        heights = (41, 79)
        marks, plasters = [], []
        for (x, y), height in zip(origins, heights, strict=True):
            frame = Image.new("RGBA", size)
            frame.putpixel((x, y), ink.vary(45).bytes())
            frame.putpixel((x + 1, y), ink.vary(81, alpha=37).bytes())
            marks.append(frame)
            plaster = Image.new("RGBA", size)
            plaster.putpixel((x, y), (height, 255, 128, 255))
            plasters.append(plaster)
            shared.putpixel((x, y), (height, 255, 128, 255))
            enamel.putpixel((x, y), (128, 255, 0, 255))

        proofs = [pigments.decode(frame, 2) for frame in marks]
        landscape = Landscape(page_size=16)
        landscape.add("painted", proofs, pivot=(3, 8), plaster=shared, enamel=enamel)
        landscape.add_toned("toned", pigments, marks, pivot=(3, 8), plaster=plasters)

        with TemporaryDirectory() as directory:
            path = Path(directory) / "plaster.wpbank"
            landscape.write(path, {})
            with FolioReader(path) as reader:
                clips = reader.entries[-1]["meta"]["clips"]
                map_index = next(i for i, entry in enumerate(reader.entries) if entry["key"] == "map/0")
                with Image.open(io.BytesIO(reader.read_png(map_index))) as atlas:
                    for name in ("painted", "toned"):
                        for i, (x, y) in enumerate(origins):
                            with self.subTest(clip=name, frame=i):
                                page, u, v, w, h, px, py, hold = clips[name][i]
                                self.assertEqual((page, w, h, px, py, hold), (0, 2, 1, 3 - x, 8 - y, 100))
                                expected = relief(proofs[i].crop((x, y, x + 2, y + 1)), py)
                                _, _, material, alpha = expected.getpixel((0, 0))
                                packed = (0x8F, 161) if name == "painted" else (0xF8, material)
                                expected.putpixel((0, 0), (heights[i], *packed, alpha))
                                actual = atlas.crop((u, v, u + w, v + h))
                                self.assertEqual(actual.tobytes(), expected.tobytes())


if __name__ == "__main__":
    unittest.main()

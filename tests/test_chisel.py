"""Check fault geometry and address-plate carving contracts."""

import sys
import unittest
from dataclasses import replace
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.chisel import Tooth, cut, facets, split
from wet_pixels.pigment import Mark

try:
    import numpy
except ImportError:
    numpy = None


TEETH = (Tooth((7.5, 5), 0.35, 1, 4), Tooth((3.5, 2), -0.5, 0.7, 2))
STOPS = tuple(Mark(address, control=77, alpha=201) for address in (0xFFFF, 0x8001, 0xEA68, 0x0102, 0x8101))
ORIGIN = (-13, -9)
SEED = 110


class ChiselGeometryTests(unittest.TestCase):
    def test_split_is_seeded_and_retains_all_guides_in_order(self):
        guides = [(-12, 4), (-3, -7), (4, 8), (17, -2)]

        path = split(guides, 27, pitch=1.5)

        self.assertEqual(path, split(guides, 27, pitch=1.5))
        self.assertEqual((path[0], path[-1]), (guides[0], guides[-1]))
        self.assertEqual([point for point in path if point in guides], guides)
        self.assertGreater(len(path), len(guides))

    def test_split_rejects_invalid_guides_and_settings(self):
        for guides in ([], [(1, 2)], [(0, 0), (float("inf"), 1)], [(0, float("nan")), (1, 1)]):
            with self.subTest(guides=guides), self.assertRaises(ValueError):
                split(guides, 27)

        for settings in (
            {"roughness": -0.01},
            {"roughness": 0.36},
            {"roughness": float("nan")},
            {"pitch": 0},
            {"pitch": float("inf")},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                split([(0, 0), (5, 3)], 27, **settings)

    def test_tooth_rejects_invalid_parameters(self):
        defaults = {"size": (4, 2), "slope": 0.25, "rate": 0.5, "strength": 3, "edge": 0.2}
        for name, value in (
            ("size", (4, 0.49)),
            ("size", (float("inf"), 2)),
            ("slope", float("nan")),
            ("rate", -0.01),
            ("rate", 1.01),
            ("strength", -1),
            ("strength", 33),
            ("edge", -0.01),
            ("edge", 1.01),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                Tooth(**(defaults | {name: value}))


@unittest.skipIf(numpy is None, "Optional chiseling requires NumPy")
class ChiselRasterTests(unittest.TestCase):
    def test_facets_match_overlapping_crops_at_world_origins(self):
        field = facets((25, 18), TEETH, SEED, origin=ORIGIN)
        self.assertLess(field.min(), 0)
        self.assertGreater(field.max(), 0)

        for left, top, right, bottom in ((14, 10, 25, 18), (0, 0, 9, 6), (7, 4, 22, 17), (13, 9, 14, 10)):
            origin = (ORIGIN[0] + left, ORIGIN[1] + top)
            with self.subTest(origin=origin):
                crop = facets((right - left, bottom - top), TEETH, SEED, origin=origin)
                numpy.testing.assert_array_equal(crop, field[top:bottom, left:right])

    def test_cut_moves_covered_addresses_and_preserves_every_other_byte(self):
        source = Image.new("RGBA", (17, 11), STOPS[2].vary(146, alpha=1).bytes())
        protected = {
            (0, 0): Mark(0x7F68, control=92, alpha=255).bytes(),
            (1, 0): STOPS[2].vary(125, alpha=0).bytes(),
            (2, 0): (0, 0, 239, 0),
        }
        for point, pixel in protected.items():
            source.putpixel(point, pixel)
        for x, stop in enumerate(STOPS):
            source.putpixel((x, 1), stop.vary(x * 31, alpha=70 + x * 40).bytes())

        before = source.tobytes()
        result = cut(source, STOPS, TEETH, SEED, origin=ORIGIN)

        self.assertEqual((result.mode, result.size), (source.mode, source.size))
        addresses = [stop.bytes()[:2] for stop in STOPS]
        field = facets(source.size, TEETH, SEED, origin=ORIGIN)
        changed = set()
        for y, row in enumerate(field):
            for x, displacement in enumerate(row):
                point = (x, y)
                original = source.getpixel(point)
                expected = original
                if point not in protected:
                    i = addresses.index(original[:2])
                    j = max(0, min(len(addresses) - 1, round(i + displacement)))
                    expected = (*addresses[j], *original[2:])
                    if original != expected:
                        changed.add(addresses[j])
                self.assertEqual(result.getpixel(point), expected, f"pixel {point}")
        self.assertTrue({addresses[0], addresses[-1]} <= changed)

        result.putpixel((0, 0), (0, 0, 0, 0))
        self.assertEqual(source.tobytes(), before)

    def test_pressure_scales_local_displacement(self):
        source = Image.new("RGBA", (18, 12), STOPS[2].vary(146, alpha=127).bytes())
        pressure = Image.new("L", source.size)
        black, gray, white = (0, 0, 6, 12), (6, 0, 12, 12), (12, 0, 18, 12)
        pressure.paste(128, gray)
        pressure.paste(255, white)
        weaker_teeth = tuple(replace(tooth, strength=tooth.strength * 128 / 255) for tooth in TEETH)

        result = cut(source, STOPS, TEETH, SEED, origin=ORIGIN, pressure=pressure)
        half = cut(source, STOPS, weaker_teeth, SEED, origin=ORIGIN)
        full = cut(source, STOPS, TEETH, SEED, origin=ORIGIN)

        self.assertEqual(result.crop(black).tobytes(), source.crop(black).tobytes())
        self.assertEqual(result.crop(gray).tobytes(), half.crop(gray).tobytes())
        self.assertEqual(result.crop(white).tobytes(), full.crop(white).tobytes())
        self.assertNotEqual(result.crop(gray).tobytes(), source.crop(gray).tobytes())
        self.assertNotEqual(result.crop(gray).tobytes(), full.crop(gray).tobytes())

    def test_facets_rejects_invalid_canvas_size_origin_and_seed(self):
        for size, origin, seed in (
            ((0, 4), ORIGIN, SEED),
            ((4, -1), ORIGIN, SEED),
            ((4.0, 4), ORIGIN, SEED),
            ((4, 4), (-1, 0.0), SEED),
            ((4, 4), ORIGIN, True),
            ((2**22 + 1, 1), ORIGIN, SEED),
        ):
            with self.subTest(size=size, origin=origin, seed=seed), self.assertRaises(ValueError):
                facets(size, (), seed, origin=origin)

    def test_cut_rejects_invalid_ramps_and_image_modes_or_sizes(self):
        source = Image.new("RGBA", (4, 3))
        for stops in ((), (STOPS[0], STOPS[0]), (Mark(0),), (Mark(65536),), (Mark(1.0),), (Mark(True),)):
            with self.subTest(stops=stops), self.assertRaises(ValueError):
                cut(source, stops, TEETH, SEED)

        with self.assertRaises(ValueError):
            cut(source.convert("RGB"), STOPS, TEETH, SEED)

        for pressure in (Image.new("RGB", source.size), Image.new("L", (3, 4))):
            with self.subTest(mode=pressure.mode, size=pressure.size), self.assertRaises(ValueError):
                cut(source, STOPS, TEETH, SEED, pressure=pressure)


if __name__ == "__main__":
    unittest.main()

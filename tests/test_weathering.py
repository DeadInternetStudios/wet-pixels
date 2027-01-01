"""Check weathering control bytes and exposure masks using synthetic cels."""

import sys
import unittest
from itertools import combinations
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.weathering import dress, ledges, separate, shelter

try:
    import numpy
except ImportError:
    numpy = None


class SeparateTests(unittest.TestCase):
    def test_decodes_every_control_byte_into_registered_masks(self):
        page = Image.new("RGBA", (16, 16), (12, 73, 0, 0))
        page.putdata([(12, 73, control, 0) for control in range(256)])
        original = page.tobytes()

        material, exposure = separate(page)

        self.assertEqual((material.mode, material.size), ("L", page.size))
        self.assertEqual((exposure.mode, exposure.size), ("L", page.size))
        self.assertEqual(material.tobytes(), b"".join(bytes([row]) * 16 for row in range(16)))
        self.assertEqual(exposure.tobytes(), bytes(range(0, 256, 17)) * 16)
        self.assertEqual(page.tobytes(), original)

    def test_rejects_non_index_image(self):
        with self.assertRaisesRegex(ValueError, "four-channel"):
            separate(Image.new("RGB", (1, 1)))


@unittest.skipIf(numpy is None, "Optional weathering tools require NumPy")
class DressTests(unittest.TestCase):
    def test_packs_fields_and_rounds_exposure_at_bin_boundaries(self):
        page = Image.new("RGBA", (3, 2), (4, 1, 0, 255))
        materials = bytes((0, 1, 7, 9, 12, 15))
        material = Image.frombytes("L", page.size, materials)
        exposure = Image.frombytes("L", page.size, bytes((0, 8, 9, 246, 247, 255)))

        dressed = dress(page, material, exposure)

        self.assertEqual((dressed.mode, dressed.size), ("RGBA", page.size))
        self.assertEqual(dressed.getchannel("B").tobytes(), bytes((0, 16, 113, 158, 207, 255)))
        unpacked_material, unpacked_exposure = separate(dressed)
        self.assertEqual(unpacked_material.tobytes(), materials)
        self.assertEqual(unpacked_exposure.tobytes(), bytes((0, 0, 17, 238, 255, 255)))
        self.assertEqual(
            dress(page, material, 17).getchannel("B").tobytes(), bytes((1, 17, 113, 145, 193, 241))
        )
        self.assertEqual(dress(page, 0, exposure).getchannel("B").tobytes(), bytes((0, 0, 1, 14, 15, 15)))

    def test_preserves_address_and_alpha_while_optionally_replacing_control(self):
        page = Image.new("RGBA", (5, 1))
        page.putdata(
            [(255, 0, 0, 1), (0, 1, 17, 255), (255, 255, 240, 127), (55, 9, 0, 0), (17, 19, 199, 0)]
        )
        original = page.tobytes()

        for dressed, controls in (
            (dress(page, 15, 255), (255, 17, 240, 0, 199)),
            (dress(page, 15, 255, preserve=False), (255, 255, 255, 0, 199)),
            (dress(page, 0, preserve=False), (0, 0, 0, 0, 199)),
        ):
            with self.subTest(controls=controls):
                self.assertEqual(dressed.getchannel("B").tobytes(), bytes(controls))
                for channel in ("R", "G", "A"):
                    self.assertEqual(
                        dressed.getchannel(channel).tobytes(), page.getchannel(channel).tobytes()
                    )
        self.assertEqual(page.tobytes(), original)

    def test_rejects_invalid_modes_fields_and_constants(self):
        page = Image.new("RGBA", (2, 1))
        with self.assertRaisesRegex(ValueError, "four-channel"):
            dress(page.convert("RGB"), 0)
        for invalid in (-1, 16, True, 1.0, Image.new("L", page.size, 16)):
            with self.subTest(material=invalid), self.assertRaisesRegex(ValueError, "material"):
                dress(page, invalid)
        for invalid in (-1, 256, False, 1.0):
            with self.subTest(exposure=invalid), self.assertRaisesRegex(ValueError, "exposure"):
                dress(page, 0, invalid)
        for invalid in (Image.new("RGB", page.size), Image.new("L", (1, 2))):
            with self.subTest(mode=invalid.mode, size=invalid.size):
                with self.assertRaisesRegex(ValueError, "material.*registered L"):
                    dress(page, invalid)
                with self.assertRaisesRegex(ValueError, "exposure.*registered L"):
                    dress(page, 0, invalid)


@unittest.skipIf(numpy is None, "Optional weathering tools require NumPy")
class ShelterTests(unittest.TestCase):
    def test_constant_coverage_at_the_cutoff_and_under_open_sky(self):
        for coverage, rows in (
            (0, (0, 0, 0, 0)),
            (32, (0, 0, 0, 0)),
            (33, (255, 128, 0, 0)),
            (255, (255, 128, 0, 0)),
        ):
            with self.subTest(coverage=coverage):
                source = Image.new("L", (3, 4), coverage)
                mask = shelter(source, thickness=2)
                self.assertEqual((mask.mode, mask.size), ("L", source.size))
                self.assertEqual(mask.tobytes(), bytes(value for value in rows for _ in range(3)))

    def test_probe_reaches_overhang_only_within_the_specified_height(self):
        coverage = Image.new("L", (5, 4))
        coverage.putpixel((2, 0), 255)
        coverage.paste(255, (0, 2, 5, 4))
        original = coverage.tobytes()

        short = shelter(coverage, thickness=2, height=1, rake=0)
        straight = shelter(coverage, thickness=2, height=2, rake=0)
        angled = shelter(coverage, thickness=2, height=2, rake=1)

        self.assertEqual(short.crop((0, 2, 5, 4)).tobytes(), bytes([255] * 5 + [128] * 5))
        self.assertEqual(
            straight.crop((0, 2, 5, 4)).tobytes(), bytes((255, 255, 0, 255, 255, 128, 128, 0, 128, 128))
        )
        self.assertEqual(
            angled.crop((0, 2, 5, 4)).tobytes(), bytes((191, 255, 128, 255, 191, 96, 128, 64, 128, 96))
        )
        self.assertEqual(angled.crop((0, 0, 5, 2)).tobytes(), original[:10])
        self.assertEqual(coverage.tobytes(), original)

    def test_handles_one_pixel_strips_without_sampling_outside_coverage(self):
        vertical = Image.frombytes("L", (1, 3), bytes((102, 0, 255)))
        straight = shelter(vertical, thickness=1, height=2, rake=0)
        angled = shelter(vertical, thickness=1, height=2, rake=4)
        self.assertEqual(straight.tobytes(), bytes((255, 0, 153)))
        self.assertEqual(angled.tobytes(), bytes((255, 0, 204)))

        horizontal = Image.frombytes("L", (3, 1), bytes((255, 0, 33)))
        self.assertEqual(
            shelter(horizontal, thickness=128, height=4096, rake=4).tobytes(), bytes((255, 0, 255))
        )

    def test_rejects_invalid_coverage_and_probe_parameters(self):
        coverage = Image.new("L", (1, 1))
        with self.assertRaisesRegex(ValueError, "single channel"):
            shelter(coverage.convert("RGBA"))
        for option, invalid in (
            ("thickness", (0, 129, 2.0, True)),
            ("height", (0, 4097, 2.0, True)),
            ("rake", (-1, 4.1, float("nan"), float("inf"))),
        ):
            for value in invalid:
                with (
                    self.subTest(option=option, value=value),
                    self.assertRaisesRegex(ValueError, f"(?i){option}"),
                ):
                    shelter(coverage, **{option: value})


@unittest.skipIf(numpy is None, "Optional weathering tools require NumPy")
class LedgeTests(unittest.TestCase):
    def test_selects_points_at_the_exposure_and_opacity_cutoffs(self):
        page = Image.new("RGBA", (6, 1))
        page.putdata(
            [
                (7, 1, 0xF0, 255),
                (7, 1, 0xF7, 255),
                (7, 1, 0x08, 32),
                (7, 1, 0x0F, 31),
                (7, 1, 0xFF, 0),
                (7, 1, 0xAF, 255),
            ]
        )

        for minimum, expected in ((1, [1, 2, 5]), (8, [2, 5]), (15, [5])):
            with self.subTest(minimum=minimum):
                points = ledges(page, spacing=1, minimum=minimum)
                self.assertCountEqual([(x, y) for x, y, _ in points], [(x, 0) for x in expected])
        self.assertEqual(ledges(Image.new("RGBA", (1, 1))), [])

    def test_registers_points_and_reports_outward_horizontal_normals(self):
        page = Image.new("RGBA", (7, 5), (12, 73, 0, 255))
        for x in (0, 3, 6):
            page.putpixel((x, 2), (12, 73, 8, 255))
        original = page.tobytes()

        points = ledges(page, origin=(-11, 17), spacing=1)

        self.assertCountEqual(points, [[-11, 19, -1.0], [-8, 19, 0.0], [-5, 19, 1.0]])
        self.assertEqual(page.tobytes(), original)

    def test_seeded_sampling_respects_spacing_and_limit(self):
        page = Image.new("RGBA", (11, 11), (12, 73, 255, 255))
        points = ledges(page, spacing=3, seed=618)
        limited = ledges(page, spacing=3, seed=618, limit=4)

        self.assertEqual(points, ledges(page, spacing=3, seed=618))
        self.assertEqual(len(limited), 4)
        self.assertEqual(limited, points[:4])
        for (x, y, _), (other_x, other_y, _) in combinations(points, 2):
            self.assertGreaterEqual(max(abs(x - other_x), abs(y - other_y)), 3)

        diagonal = Image.new("RGBA", (4, 4))
        diagonal.putpixel((0, 0), (12, 73, 255, 255))
        diagonal.putpixel((3, 3), (12, 73, 255, 255))
        self.assertEqual(len(ledges(diagonal, spacing=3)), 2)
        self.assertEqual(len(ledges(diagonal, spacing=4)), 1)

    def test_rejects_invalid_page_origin_and_sampling_bounds(self):
        page = Image.new("RGBA", (1, 1))
        with self.assertRaisesRegex(ValueError, "four-channel"):
            ledges(page.convert("RGB"))
        for origin in ((0,), (0.0, 1), (0, 1, 2)):
            with self.subTest(origin=origin), self.assertRaisesRegex(ValueError, "integer pair"):
                ledges(page, origin=origin)
        for option, label, values in (
            ("spacing", "spacing", (0, 129)),
            ("minimum", "exposure", (0, 16)),
            ("limit", "limit", (0, 65536)),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaisesRegex(ValueError, label):
                    ledges(page, **{option: value})


if __name__ == "__main__":
    unittest.main()

"""Check alpha connectivity and deterministic component reports."""

import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))

from wet_pixels.components import components


def _image(*rows):
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([(20, 40, 80, 255 if pixel == "#" else 0) for row in rows for pixel in row])
    return image


class ComponentTests(unittest.TestCase):
    def test_enclosed_regions_preserve_the_actual_pixels_of_a_bent_gap(self):
        from wet_pixels.components import enclosed

        image = _image(".#####", ".##..#", "##..##", "####.#", "######")
        self.assertEqual(list(enclosed(image)), [[(3, 1), (4, 1), (2, 2), (3, 2)], [(4, 3)]])

    def test_paint_connects_diagonally_and_clear_pixels_connect_orthogonally(self):
        image = _image(".#.", "#.#", ".#.")

        self.assertEqual(
            components(image),
            {
                "islands": 1,
                "holes": 1,
                "small": [
                    {"kind": "island", "at": [1, 0], "size": 4, "bounds": [0, 0, 3, 3]},
                    {"kind": "hole", "at": [1, 1], "size": 1, "bounds": [1, 1, 1, 1]},
                ],
            },
        )

    def test_edge_corridor_and_size_cutoffs(self):
        image = _image(".#####", ".#.#.#", "...#.#", "####.#", "#..#.#", "######")
        tall_hole = {"kind": "hole", "at": [4, 1], "size": 4, "bounds": [4, 1, 1, 4]}
        wide_hole = {"kind": "hole", "at": [1, 4], "size": 2, "bounds": [1, 4, 2, 1]}

        for largest, small in ((4, [tall_hole, wide_hole]), (3, [wide_hole]), (0, [])):
            with self.subTest(largest=largest):
                self.assertEqual(
                    components(image, largest=largest), {"islands": 1, "holes": 2, "small": small}
                )

    def test_small_records_share_row_major_order_across_kinds(self):
        image = _image("....#..", "###....", "#.#....", "###..##", ".......")
        expected = {
            "islands": 3,
            "holes": 1,
            "small": [
                {"kind": "island", "at": [4, 0], "size": 1, "bounds": [4, 0, 1, 1]},
                {"kind": "hole", "at": [1, 2], "size": 1, "bounds": [1, 2, 1, 1]},
                {"kind": "island", "at": [5, 3], "size": 2, "bounds": [5, 3, 2, 1]},
            ],
        }

        self.assertEqual(components(image), expected)
        self.assertEqual(components(image), expected)

    def test_hole_bounds_can_extend_left_of_its_first_pixel(self):
        image = _image("#####", "##..#", "#...#", "#####")

        self.assertEqual(
            components(image, largest=5),
            {
                "islands": 1,
                "holes": 1,
                "small": [{"kind": "hole", "at": [2, 1], "size": 5, "bounds": [1, 1, 3, 2]}],
            },
        )

    def test_inclusive_alpha_threshold_preserves_input_pixels(self):
        image = Image.new("RGBA", (4, 1))
        image.putdata([(15, 245, 30, 0), (0, 0, 0, 1), (255, 255, 255, 128), (254, 0, 0, 255)])
        original = image.tobytes()

        for threshold, start, size in ((1, 1, 3), (128, 2, 2), (255, 3, 1)):
            with self.subTest(threshold=threshold):
                self.assertEqual(
                    components(image, threshold=threshold),
                    {
                        "islands": 1,
                        "holes": 0,
                        "small": [
                            {
                                "kind": "island",
                                "at": [start, 0],
                                "size": size,
                                "bounds": [start, 0, size, 1],
                            }
                        ],
                    },
                )
        self.assertEqual(image.tobytes(), original)

    def test_partially_covered_pixel_can_be_a_hole(self):
        image = _image("###", "###", "###")
        image.putpixel((1, 1), (255, 255, 255, 64))

        self.assertEqual(components(image, threshold=64), {"islands": 1, "holes": 0, "small": []})
        self.assertEqual(
            components(image, threshold=65),
            {
                "islands": 1,
                "holes": 1,
                "small": [{"kind": "hole", "at": [1, 1], "size": 1, "bounds": [1, 1, 1, 1]}],
            },
        )

    def test_large_groups_still_contribute_to_counts(self):
        paint = (20, 40, 80, 255)
        image = Image.new("RGBA", (384, 216), paint)
        image.paste((0, 0, 0, 0), (1, 1, 383, 215))
        image.putpixel((200, 100), paint)

        self.assertEqual(
            components(image),
            {
                "islands": 2,
                "holes": 1,
                "small": [{"kind": "island", "at": [200, 100], "size": 1, "bounds": [200, 100, 1, 1]}],
            },
        )

    def test_empty_and_uniform_images(self):
        for size in ((0, 0), (0, 2), (2, 0), (384, 216)):
            with self.subTest(size=size):
                self.assertEqual(
                    components(Image.new("RGBA", size)), {"islands": 0, "holes": 0, "small": []}
                )

        self.assertEqual(
            components(_image("##", "##")),
            {
                "islands": 1,
                "holes": 0,
                "small": [{"kind": "island", "at": [0, 0], "size": 4, "bounds": [0, 0, 2, 2]}],
            },
        )

    def test_invalid_image_mode_and_options(self):
        with self.assertRaisesRegex(ValueError, "RGBA"):
            components(Image.new("RGB", (1, 1)))
        image = _image("#")
        for options in (
            {"threshold": 0},
            {"threshold": 256},
            {"threshold": True},
            {"largest": -1},
            {"largest": 1.0},
        ):
            with self.subTest(**options), self.assertRaises(ValueError):
                components(image, **options)

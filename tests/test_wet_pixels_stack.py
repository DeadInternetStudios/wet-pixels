"""Check paint coverage, stack order, and native rectangle bounds."""

import sys
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))

from wet_pixels.stack import paint_stack


def _image(*rows):
    alpha = {".": 0, "+": 1, "#": 255}
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([(24, 60, 78, alpha[pixel]) for row in rows for pixel in row])
    return image


class PaintStackTests(unittest.TestCase):
    def test_native_crop_includes_occluded_and_partly_transparent_layers(self):
        layers = [
            ("rear", _image("#####", "##...", ".##..", "#####")),
            ("middle", _image("#####", "...+.", ".....", "#####")),
            ("front", _image("#####", ".#...", ".+.#.", "#####")),
        ]
        before = [image.tobytes() for _, image in layers]

        self.assertEqual(
            paint_stack(layers, (1, 1, 3, 2)),
            {
                "at": [1, 1],
                "size": [3, 2],
                "rows": ["A~B", "ACD"],
                "key": {"A": ["front", "rear"], "B": ["middle"], "C": ["rear"], "D": ["front"]},
            },
        )
        self.assertEqual([image.tobytes() for _, image in layers], before)

    def test_clear_cells_need_no_key_entry(self):
        layers = (("ink", _image("..", "..")),)
        self.assertEqual(
            paint_stack(layers, [0, 0, 2, 2]),
            {"at": [0, 0], "size": [2, 2], "rows": ["~~", "~~"], "key": {}},
        )

    def test_printable_unique_symbols_extend_past_ascii(self):
        layers = [
            (str(bit), _image("".join("#" if index & (1 << bit) else "." for index in range(128))))
            for bit in range(7)
        ]
        region = (0, 0, 128, 1)
        result = paint_stack(layers, region)
        self.assertEqual(paint_stack(layers, region), result)
        (row,) = result["rows"]
        self.assertEqual(len(row), 128)
        self.assertEqual(len(set(row)), 128)
        self.assertTrue(row.startswith("~ABC"))
        self.assertTrue(any(not symbol.isascii() for symbol in row))
        self.assertTrue(all(symbol.isprintable() and symbol not in ". " for symbol in row))
        self.assertEqual(set(row[1:]), set(result["key"]))
        for index, symbol in enumerate(row[1:], 1):
            expected = [str(bit) for bit in reversed(range(7)) if index & (1 << bit)]
            self.assertEqual(result["key"][symbol], expected)

    def test_rejects_bad_layers(self):
        image = _image("##", "##")
        for layers in (
            [],
            {"ink": image},
            [("ink",)],
            [("", image)],
            [(" ", image)],
            [(2, image)],
            [("ink", None)],
            [("ink", Image.new("RGB", image.size))],
            [("ink", image), ("ink", image)],
            [("ink", image), ("front", _image("#"))],
        ):
            with self.subTest(layers=layers), self.assertRaises(ValueError):
                paint_stack(layers, (0, 0, 1, 1))

    def test_rejects_bad_regions(self):
        layers = [("ink", _image("##", "##"))]
        for region in (
            None,
            (0, 0, 1),
            (-1, 0, 1, 1),
            (0, -1, 1, 1),
            (False, 0, 1, 1),
            (0, 0, 1.0, 1),
            (0, 0, 1, 0),
            (0, 0, 0, 1),
            (2, 0, 1, 1),
            (1, 0, 2, 1),
            (0, 1, 1, 2),
        ):
            with self.subTest(region=region), self.assertRaises(ValueError):
                paint_stack(layers, region)

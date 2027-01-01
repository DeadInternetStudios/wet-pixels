"""Check carving contracts using small, synthetic cels."""

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.carve import Cut, Surface, carve

try:
    import numpy
except ImportError:
    numpy = None


LINE = (30, 40, 50)
FILL = (120, 130, 140)
MARK = (210, 220, 230)
BRUSH = {
    LINE: Cut((4, 6, 8), (8, 10, 12), (24, 28, 32), (56, 61, 66), (72, 81, 92), contour=True),
    FILL: Cut((34, 50, 64), (62, 92, 113), (108, 151, 192), (139, 179, 218), (178, 213, 242), Surface.WOOD),
    MARK: Cut(
        (38, 63, 45),
        (83, 129, 100),
        (160, 201, 140),
        (207, 240, 182),
        (230, 251, 215),
        contour=True,
        fixed=True,
    ),
}
INKS = {"a": (*LINE, 255), "b": (*FILL, 255), "m": (*MARK, 255), ".": (9, 8, 7, 0)}


def cel(rows):
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([INKS[key] for row in rows for key in row])
    return image


@unittest.skipIf(numpy is None, "Optional carving requires NumPy")
class CarveTests(unittest.TestCase):
    def test_rgb_and_rgba_double_in_size_and_use_only_brush_stops(self):
        source = cel(("abbbb", "abmbb", "abbaa", "bbbaa"))
        stops = {
            tone
            for cut in BRUSH.values()
            for tone in (cut.deep, cut.shade, cut.paint, cut.light, cut.flare)
        }

        for mode in ("RGB", "RGBA"):
            with self.subTest(mode=mode):
                result = carve(source.convert(mode), BRUSH.__getitem__)

                self.assertEqual((result.mode, result.size), ("RGBA", (10, 8)))
                colors = {rgba[:3] for _, rgba in result.getcolors() if rgba[3]}
                self.assertTrue(colors)
                self.assertLessEqual(colors, stops)

    def test_fixed_marks_and_low_alpha_keep_their_blocks(self):
        source = cel(("aabbb.", "abbbbb", "abbbbb", "..bbb."))
        protected = ((0, 0, MARK, 255), (1, 1, FILL, 223), (2, 1, FILL, 127), (4, 2, LINE, 1))
        for x, y, rgb, alpha in protected:
            source.putpixel((x, y), (*rgb, alpha))

        result = carve(source, BRUSH.__getitem__)

        for x, y, rgb, alpha in protected:
            with self.subTest(pixel=(x, y)):
                actual = result.crop((2 * x, 2 * y, 2 * x + 2, 2 * y + 2))
                self.assertEqual(actual.tobytes(), bytes((*BRUSH[rgb].paint, alpha)) * 4)
        self.assertLessEqual(set(result.getchannel("A").tobytes()), {0, 1, 127, 223, 255})
        self.assertEqual(result.getpixel((11, 7)), (0, 0, 0, 0))

    def test_packed_cells_match_isolated_results_in_both_orders(self):
        cells = (
            cel(("aabbb", "abbbb", "ab.mb", "..bbb")),
            cel(("bbbb.", "baaaa", "bbaaa", "bbbaa")),
            cel(("aaaam", "bbbmm", "...mm", "bbbaa")),
            cel((".....", ".....", ".....", ".....")),
        )
        cell_width, cell_height = cells[0].size
        expected = [carve(cell, BRUSH.__getitem__).tobytes() for cell in cells]

        for order in ((0, 1, 0, 0, 2, 3), (2, 0, 3, 0, 1, 0)):
            sheet = Image.new("RGBA", (3 * cell_width, 2 * cell_height))
            origins = [(cell_width * (i % 3), cell_height * (i // 3)) for i in range(len(order))]
            for index, origin in zip(order, origins):
                sheet.paste(cells[index], origin)

            result = carve(sheet, BRUSH.__getitem__, cell=(cell_width, cell_height))

            self.assertEqual((result.mode, result.size), ("RGBA", (2 * sheet.width, 2 * sheet.height)))
            for index, (x, y) in zip(order, origins):
                with self.subTest(order=order, origin=(x, y)):
                    actual = result.crop((2 * x, 2 * y, 2 * (x + cell_width), 2 * (y + cell_height)))
                    self.assertEqual(actual.tobytes(), expected[index])

    def test_margin_protects_the_rendered_border(self):
        source = Image.new("RGB", (6, 5), FILL)
        margin = 2

        result = carve(source, BRUSH.__getitem__, margin=margin, diagonals=False)

        w, h = result.size
        paint = bytes((*BRUSH[FILL].paint, 255))
        for box in ((0, 0, w, margin), (0, h - margin, w, h), (0, 0, margin, h), (w - margin, 0, w, h)):
            with self.subTest(box=box):
                border = result.crop(box)
                self.assertEqual(border.tobytes(), paint * (border.width * border.height))

    def test_rejects_invalid_margins(self):
        source = Image.new("RGB", (8, 6), FILL)
        for margin in (-1, 1.5, "1", True, None):
            with self.subTest(margin=margin), self.assertRaises(ValueError):
                carve(source, BRUSH.__getitem__, margin=margin)

    def test_rejects_invalid_cell_grids(self):
        source = Image.new("RGBA", (8, 6))
        for cell in ((0, 3), (4, -1), (3, 3), (4, 4), (True, 3), (4, 3.0), (4,), (4, 3, 2)):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                carve(source, BRUSH.__getitem__, cell=cell)


if __name__ == "__main__":
    unittest.main()

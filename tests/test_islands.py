"""Check equal-colour pieces and registration using synthetic cels."""

import random
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.islands import pieces, register

try:
    import numpy
except ImportError:
    numpy = None


INKS = {
    "a": (30, 40, 50, 255),
    "b": (60, 70, 80, 255),
    "p": (30, 40, 50, 127),
    "q": (30, 40, 50, 1),
    "t": (30, 40, 50, 0),
    ".": (25, 15, 5, 0),
}


def cel(*rows):
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([INKS[key] for row in rows for key in row])
    return image


def flood_fill(image, cell, opaque, minimum):
    """Find pieces by walking source pixels within each starting pixel's cel."""
    cw, ch = cell or image.size
    visited = set()
    for y in range(image.height):
        for x in range(image.width):
            color = image.getpixel((x, y))
            if (x, y) in visited or color[3] < (255 if opaque else 1):
                continue
            cell_left, cell_top = (x // cw) * cw, (y // ch) * ch
            points = {(x, y)}
            pending = [(x, y)]
            visited.add((x, y))
            while pending:
                px, py = pending.pop()
                for nx, ny in ((px - 1, py), (px + 1, py), (px, py - 1), (px, py + 1)):
                    if not (cell_left <= nx < cell_left + cw and cell_top <= ny < cell_top + ch):
                        continue
                    if (nx, ny) not in visited and image.getpixel((nx, ny)) == color:
                        points.add((nx, ny))
                        pending.append((nx, ny))
                        visited.add((nx, ny))
            if len(points) < minimum:
                continue
            left = min(px for px, _ in points)
            top = min(py for _, py in points)
            right = max(px for px, _ in points)
            bottom = max(py for _, py in points)
            mask = bytes(
                255 if (px, py) in points else 0
                for py in range(top, bottom + 1)
                for px in range(left, right + 1)
            )
            yield (
                color,
                (left, top),
                (left - cell_left, top - cell_top),
                (right - left + 1, bottom - top + 1),
                len(points),
                mask,
            )


def piece_facts(piece):
    return (
        (*piece.rgb, piece.alpha),
        (piece.left, piece.top),
        (piece.x, piece.y),
        (piece.width, piece.height),
        piece.area,
        piece.cutout().tobytes(),
    )


@unittest.skipIf(numpy is None, "Optional registration requires NumPy")
class IslandTests(unittest.TestCase):
    def test_pieces_match_flood_fill(self):
        rng = random.Random(908)
        configurations = (
            ((1, 1), None),
            ((1, 6), None),
            ((6, 1), (2, 1)),
            ((6, 4), None),
            ((6, 4), (2, 2)),
            ((6, 4), (3, 1)),
            ((4, 6), (1, 3)),
        )
        for (width, height), cell in configurations:
            for _ in range(12):
                rows = ["".join(rng.choices("aaaaabbppqt.", k=width)) for _ in range(height)]
                image = cel(*rows)
                for opaque in (True, False):
                    for minimum in (1, 3):
                        with self.subTest(rows=rows, cell=cell, opaque=opaque, minimum=minimum):
                            actual = pieces(image, cell=cell, opaque=opaque, minimum=minimum)
                            expected = flood_fill(image, cell, opaque, minimum)
                            self.assertEqual(list(map(piece_facts, actual)), list(expected))

    def test_same_colour_stays_separate_at_diagonals_and_cel_edges(self):
        source = cel("aaab", "a.ba", "aaaa", "bbaa")
        actual = [(piece.rgb, piece.left, piece.top, piece.area) for piece in pieces(source, cell=(2, 2))]
        a = INKS["a"][:3]
        b = INKS["b"][:3]

        self.assertEqual(
            actual,
            [
                (a, 0, 0, 3),
                (a, 2, 0, 1),
                (b, 3, 0, 1),
                (b, 2, 1, 1),
                (a, 3, 1, 1),
                (a, 0, 2, 2),
                (a, 2, 2, 4),
                (b, 0, 3, 2),
            ],
        )

    def test_repacking_and_repeated_cels_keep_local_coordinates_and_seed(self):
        cells = (cel("..aa", ".aaa", "b..b"), cel("b.a.", "b.aa", "...b"))
        width, height = cells[0].size
        originals = [list(pieces(image)) for image in cells]

        for order in ((0, 1, 0, 1), (1, 0, 1, 0)):
            sheet = Image.new("RGBA", (2 * width, 2 * height))
            origins = [(width * (i % 2), height * (i // 2)) for i in range(len(order))]
            for index, origin in zip(order, origins):
                sheet.paste(cells[index], origin)

            packed = list(pieces(sheet, cell=(width, height)))
            for index, (left, top) in zip(order, origins):
                with self.subTest(order=order, origin=(left, top)):
                    matching = [
                        piece
                        for piece in packed
                        if piece.left - piece.x == left and piece.top - piece.y == top
                    ]
                    expected = []
                    for piece in originals[index]:
                        rgba, _, (x, y), size, area, mask = piece_facts(piece)
                        expected.append((rgba, (left + x, top + y), (x, y), size, area, mask, piece.seed))
                    self.assertEqual([(*piece_facts(piece), piece.seed) for piece in matching], expected)

    def test_seed_varies_with_cel_position_and_is_independent_of_colour(self):
        first, second = pieces(cel("a..a"))
        recolored = next(pieces(cel("b...")))

        self.assertEqual(first.seed, recolored.seed)
        self.assertNotEqual(first.seed, second.seed)

    def test_minimum_counts_source_pixels_and_partial_alpha_is_opt_in(self):
        source = cel("aatppb", "a..pqb")

        self.assertEqual([piece.area for piece in pieces(source, minimum=3)], [3])
        actual = [(piece.alpha, piece.area) for piece in pieces(source, minimum=2, opaque=False)]
        self.assertEqual(actual, [(255, 3), (127, 3), (255, 2)])
        self.assertEqual(list(pieces(source, minimum=4, opaque=False)), [])
        self.assertEqual(list(pieces(cel(".t"), opaque=False)), [])

    def test_registration_clips_to_the_scaled_piece_and_preserves_painted_alpha(self):
        source = cel(".aab", ".a.p", ".aa.")
        painted = Image.new("RGBA", (8, 6))
        coverage = (0, 1, 77, 160, 255)
        painted.putdata([(40, 60, 80, coverage[i % len(coverage)]) for i in range(8 * 6)])
        original = painted.tobytes()
        stamp = Image.new("RGBA", (4, 6), (240, 160, 20, 255))
        stamp.putpixel((0, 0), (240, 160, 20, 0))
        stamp.putpixel((1, 0), (240, 160, 20, 128))
        calls = []

        def make_print(piece, scale):
            calls.append((piece.rgb, scale))
            if piece.rgb == INKS["a"][:3]:
                return stamp
            return None

        result = register(source, painted, make_print)

        self.assertEqual(calls, [(INKS["a"][:3], 2), (INKS["b"][:3], 2)])
        self.assertEqual((result.mode, result.size), (painted.mode, painted.size))
        self.assertEqual(painted.tobytes(), original)
        for y in range(6):
            for x in range(8):
                rgb = (40, 60, 80)
                if (x, y) == (3, 0):
                    rgb = (140, 110, 50)
                elif source.getpixel((x // 2, y // 2)) == INKS["a"] and (x, y) != (2, 0):
                    rgb = (240, 160, 20)
                with self.subTest(pixel=(x, y)):
                    self.assertEqual(result.getpixel((x, y)), (*rgb, coverage[(y * 8 + x) % len(coverage)]))

    def test_registration_uses_minimum_within_each_cel(self):
        source = cel("aaaa", "a...")
        color = (100, 110, 120, 255)

        def make_print(piece, scale):
            return Image.new("RGBA", (piece.width * scale, piece.height * scale), color)

        result = register(source, source, make_print, cell=(2, 2), minimum=3)

        self.assertEqual(result.getpixel((1, 0)), color)
        self.assertEqual(result.getpixel((2, 0)), INKS["a"])

    def test_invalid_piece_options_and_scales(self):
        source = cel("aaaa", "aaaa")
        for cell in ((0, 2), (2, -1), (3, 1), (2, 3), (True, 1), (2.0, 1), (2,), (2, 1, 1), "21"):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                list(pieces(source, cell=cell))
        for minimum in (0, -1, 1.5, True, None):
            with self.subTest(minimum=minimum), self.assertRaises(ValueError):
                list(pieces(source, minimum=minimum))
        with self.assertRaises(ValueError):
            list(pieces(Image.new("RGBA", (0, 1))))
        piece = next(pieces(source))
        for scale in (0, -1, 1.5, True, None):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                piece.cutout(scale)

    def test_invalid_painting_and_stamp(self):
        source = cel("aa", "ab")
        for mode, size in (("RGB", (2, 2)), ("RGBA", (4, 2)), ("RGBA", (3, 3)), ("RGBA", (1, 1))):
            with self.subTest(painting=(mode, size)), self.assertRaises(ValueError):
                register(source, Image.new(mode, size), lambda piece, scale: None)
        for mode, size in (("RGB", (4, 4)), ("RGBA", (2, 2))):
            stamp = Image.new(mode, size)
            with self.subTest(stamp=(mode, size)), self.assertRaises(ValueError):
                register(source, Image.new("RGBA", (4, 4)), lambda piece, scale: stamp)


if __name__ == "__main__":
    unittest.main()

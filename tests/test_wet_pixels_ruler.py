import sys
import unittest
from copy import deepcopy
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels.brush import Brush
from wet_pixels.drawing import Drawing
from wet_pixels.files import read_grid
from wet_pixels.ruler import ruler


class RulerTests(unittest.TestCase):
    def test_read_grid_keeps_native_coordinates_and_shows_only_used_glyphs(self):
        drawing = Drawing(12, 12, palette={"s": "#795844", "q": "#478f9d"})
        drawing.cel().rows(8, 9, ["ss~q", "~ssq"])
        patch = read_grid(drawing, region=(8, 9, 4, 2))
        patch["key"]["z"] = "#000000"
        original = deepcopy(patch)

        self.assertEqual(
            ruler(patch),
            "   |   11\n"
            " x | 8901\n"
            " 9 | ss~q\n"
            "10 | ~ssq\n"
            '''key 's'="#795844" '~'=clear 'q'="#478f9d"''',
        )
        self.assertEqual(patch, original)

    def test_brush_grid_ruler_crosses_the_hundreds_place(self):
        brush = Brush(Image.new("RGBA", (102, 102)), {})

        self.assertEqual(
            ruler(brush.grid(98, 99, 4, 2)).splitlines(),
            [
                "    |   11",
                "    | 9900",
                "  x | 8901",
                " 99 | ~~~~",
                "100 | ~~~~",
                "key '~'=clear",
            ],
        )

    def test_printable_single_column_glyphs_stay_literal_and_compact(self):
        drawing = Drawing(4, 1, palette={"Γ": "#112233", "é": "#445566", "θ": "#778899"})
        drawing.cel().rows(0, 0, ["Γéθ~"])

        self.assertEqual(
            ruler(read_grid(drawing)).splitlines(),
            [
                "x | 0123",
                "0 | Γéθ~",
                """key 'Γ'="#112233" 'é'="#445566" 'θ'="#778899" '~'=clear""",
            ],
        )

    def test_unusual_glyphs_have_ascii_cells_that_align_with_the_ruler(self):
        brush = Brush(Image.new("RGBA", (16, 1)), {})
        patch = brush.grid(9, 0, 7, 1)
        patch["rows"] = ["A界\u0301\n\\ ."]
        patch["key"] = {
            "A": "#c0de52",
            "界": [0, 17, 34],
            "\u0301": "#334455",
            "\n": None,
            "\\": "#667788",
        }

        tens, ones, row, key = ruler(patch).splitlines()
        self.assertEqual(len(tens), len(ones))
        self.assertEqual(len(row), len(ones))
        self.assertEqual(ones.split(" | ")[1].split(), list("9012345"))
        self.assertEqual(
            row.split(" | ")[1].split(),
            ["A", r"\u754c", r"\u0301", r"\n", r"\\", r"\x20", "."],
        )
        self.assertEqual(
            key,
            r"""key 'A'="#c0de52" '\u754c'=[0,17,34] '\u0301'="#334455" '\n'=null '\\'="#667788" """
            r"""'\x20'=keep '.'=keep""",
        )
        brush.patch(patch)

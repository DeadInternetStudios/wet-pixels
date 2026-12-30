import sys
import unittest
from copy import deepcopy
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels.brush import Brush
from wet_pixels.drawing import Drawing
from wet_pixels.files import apply_grids, read_grid
from wet_pixels.grid_keys import shared_keys
from wet_pixels.stack import paint_stack


class SharedKeyTests(unittest.TestCase):
    def test_patches_keep_coordinates_metadata_and_preconditions(self):
        drawing = Drawing(5, 3, count=2)
        red, green, blue = "#ff0000", "#00ff00", "#0000ff3f"
        colors = {"r": red, "g": green, "b": blue}
        drawing.cel().rows(1, 1, ["r~g", "bgr"], key=colors)
        drawing.cel(i=1).rows(2, 0, ["br"], key=colors)
        grids = [
            read_grid(drawing, region=(1, 1, 3, 2)),
            read_grid(drawing, frame=1, region=(2, 0, 2, 1)),
        ]
        grids[0]["note"] = {"reviewed": True}
        original = deepcopy(grids)

        patches = shared_keys(grids)

        self.assertEqual(
            patches,
            [
                {**grids[0], "rows": ["A~B", "CBA"], "key": {"A": red, "B": green, "C": blue}},
                {**grids[1], "rows": ["CA"], "key": {"C": blue, "A": red}},
            ],
        )
        restored = apply_grids(drawing, patches)
        for frame in range(drawing.count):
            self.assertEqual(restored.cel(i=frame).image.tobytes(), drawing.cel(i=frame).image.tobytes())
        patches[1]["rows"] = [".C"]
        edited = apply_grids(drawing, patches)
        self.assertEqual(edited.cel(i=1).at(3, 0), (0, 0, 255, 63))
        self.assertEqual(drawing.cel(i=1).at(3, 0), (255, 0, 0, 255))
        patches[0]["at"][0] = 0
        patches[0]["note"]["reviewed"] = False
        self.assertEqual(grids, original)

    def test_palette_aliases_and_unused_reservations_match_brush(self):
        colors = {"r": "#112233", "x": "#01020300", "y": "#040506", "z": "#070809"}
        palette = {
            "a": (17, 34, 51),
            "A": "#112233ff",
            "B": "#abcdef",
            "D": "#254161",
            "C": None,
            "long": colors["z"],
        }
        brush = Brush(Image.new("RGBA", (8, 1)), {})
        brush.rows(0, 0, ["xr~yzryx"], key=colors)
        first = brush.grid(0, 0, 5, 1)
        second = brush.grid(5, 0, 3, 1)
        first.pop("before")
        second.pop("before")

        pages = shared_keys([first, second], palette)
        expected = Brush(brush.image, palette).grid(0, 0, 5, 1)
        expected.pop("before")

        self.assertEqual(pages[0], expected)
        self.assertEqual(pages[0]["rows"], ["Aa~CE"])
        self.assertEqual(
            pages[1],
            {**second, "rows": ["aCA"], "key": {"a": colors["r"], "C": colors["y"], "A": colors["x"]}},
        )

    def test_cjk_fallback_matches_one_grid_even_across_a_split(self):
        palette = {"A": "#100010", chr(0x344B): "#200020"}
        brush = Brush(Image.new("RGBA", (96, 1)), palette)
        for x in range(1, 96):
            brush.image.putpixel((x, 0), (x, 17, 255, 255))
        whole = brush.grid()
        grids = [brush.grid(0, 0, 40, 1), brush.grid(40, 0, 56, 1), brush.grid(80, 0, 2, 1)]
        pages = shared_keys(grids, palette)

        self.assertEqual(pages[0]["rows"][0] + pages[1]["rows"][0], whole["rows"][0])
        self.assertEqual(pages[1]["rows"][0][35], chr(0x344C))
        self.assertEqual(pages[2]["rows"], [whole["rows"][0][80:82]])
        for page in pages:
            row = page["rows"][0]
            self.assertEqual(page["key"], {glyph: whole["key"][glyph] for glyph in row if glyph != "~"})
            brush.patch(page)

    def test_paint_stack_layer_order_and_lists_survive_rekeying(self):
        rear = Brush(Image.new("RGBA", (5, 1)), {})
        front = Brush(Image.new("RGBA", (5, 1)), {})
        rear.dot("#ffffff", (0, 0), (2, 0))
        front.dot("#ffffff01", (1, 0), (2, 0), (3, 0))
        layers = [("rear", rear.image), ("front", front.image)]
        grids = [
            paint_stack(layers, (0, 0, 3, 1)),
            paint_stack(layers, (1, 0, 4, 1)),
            paint_stack(layers[::-1], (2, 0, 1, 1)),
        ]

        pages = shared_keys(grids)

        self.assertEqual(pages[0], grids[0])
        self.assertEqual(
            pages[1], {**grids[1], "rows": ["BCB~"], "key": {"B": ["front"], "C": ["front", "rear"]}}
        )
        self.assertEqual(pages[2], {**grids[2], "rows": ["D"], "key": {"D": ["rear", "front"]}})
        pages[0]["key"]["C"].append("other")
        self.assertEqual(grids[0]["key"]["C"], ["front", "rear"])
        self.assertEqual(pages[1]["key"]["C"], ["front", "rear"])

    def test_unused_keys_are_dropped_and_missing_keys_are_rejected(self):
        brush = Brush(Image.new("RGBA", (2, 1), "#112233"), {})
        grid = brush.grid()
        grid["key"]["Z"] = "#abcdef"
        self.assertEqual(shared_keys([grid]), [brush.grid()])

        grid["rows"] = ["AQ"]
        with self.assertRaisesRegex(ValueError, "Define 'Q' in the grid key"):
            shared_keys([grid])

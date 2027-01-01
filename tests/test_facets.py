"""Check native-grid faceting on synthetic cels."""

import sys
import unittest
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.carve import Cut, Surface
from wet_pixels.facets import facets


PLANE = (61, 93, 127)
DARK = (31, 43, 53)
FIXED = (80, 55, 34)
FLAT = (22, 107, 89)
HIDDEN = (217, 96, 123, 0)
PLANE_CUT = Cut(
    (44, 58, 72), (80, 102, 124), (125, 150, 175), (166, 189, 212), (209, 229, 249), Surface.STONE
)
BRUSH = {
    PLANE: PLANE_CUT,
    DARK: Cut((5, 6, 8), (12, 14, 17), (25, 28, 33), (38, 42, 49), (51, 56, 64), contour=True),
    FIXED: replace(PLANE_CUT, fixed=True),
    FLAT: replace(PLANE_CUT, material=Surface.FLAT),
}
SHAPE = (
    ".pppp..",
    "ppppp..",
    "pppdd..",
    "pppdddd",
    ".ppdddd",
    "..ppppp",
)


def cel(rows):
    pixels = {"p": (*PLANE, 255), "d": (*DARK, 255), ".": HIDDEN}
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([pixels[mark] for row in rows for mark in row])
    return image


@unittest.skipUnless(find_spec("numpy") is not None, "Optional faceting requires NumPy")
class FacetsTests(unittest.TestCase):
    def test_packed_cells_match_independent_processing_in_both_orders(self):
        shape = cel(SHAPE)
        w, h = shape.size
        cells = (shape, Image.new("RGBA", shape.size, (*PLANE, 255)), Image.new("RGBA", shape.size, HIDDEN))
        isolated = [facets(part, BRUSH.__getitem__).tobytes() for part in cells]
        origins = ((0, 0), (w, 0), (0, h), (w, h))

        for order in ((0, 1, 1, 2), (2, 1, 1, 0)):
            sheet = Image.new("RGBA", (2 * w, 2 * h))
            for index, origin in zip(order, origins):
                sheet.paste(cells[index], origin)

            result = facets(sheet, BRUSH.__getitem__, cell=[w, h])

            self.assertNotEqual(result.tobytes(), facets(sheet, BRUSH.__getitem__).tobytes())
            for index, (x, y) in zip(order, origins):
                with self.subTest(order=order, origin=(x, y)):
                    self.assertEqual(result.crop((x, y, x + w, y + h)).tobytes(), isolated[index])

    def test_light_signs_follow_the_mirrored_image_axes(self):
        source = cel(SHAPE)
        original = facets(source, BRUSH.__getitem__)

        for transform, light in (
            (Image.Transpose.FLIP_LEFT_RIGHT, (1, -1)),
            (Image.Transpose.FLIP_TOP_BOTTOM, (-1, 1)),
            (Image.Transpose.ROTATE_180, (1, 1)),
        ):
            with self.subTest(light=light):
                flipped = source.transpose(transform)
                result = facets(flipped, BRUSH.__getitem__, light=light)

                self.assertEqual(result.tobytes(), original.transpose(transform).tobytes())
                self.assertNotEqual(result.tobytes(), facets(flipped, BRUSH.__getitem__).tobytes())

    def test_margin_pins_each_cell_border_and_keeps_interior_exposure(self):
        rows = ("ppppppp", "ppppppp", "pppddpp", "pppddpp", "ppppppp", "ppppppp")
        w, h = len(rows[0]), len(rows)
        source = cel(tuple(row * 2 for row in rows) * 2)
        unprotected = facets(source, BRUSH.__getitem__, cell=(w, h))
        result = facets(source, BRUSH.__getitem__, cell=(w, h), margin=1)

        self.assertNotEqual(unprotected.tobytes(), result.tobytes())
        self.assertNotEqual(result.getpixel((3, 1))[:3], PLANE_CUT.paint)
        for y in range(source.height):
            for x in range(source.width):
                point = (x, y)
                edge = x % w in (0, w - 1) or y % h in (0, h - 1)
                expected = (*PLANE_CUT.paint, 255) if edge else unprotected.getpixel(point)
                self.assertEqual(result.getpixel(point), expected, f"pixel {point}")

    def test_fixed_and_flat_marks_use_paint_at_an_exposed_edge(self):
        source = Image.new("RGB", (9, 5), PLANE)
        ordinary = facets(source, BRUSH.__getitem__)
        protected = (((2, 0), FIXED), ((6, 0), FLAT))
        for point, rgb in protected:
            source.putpixel(point, rgb)

        result = facets(source, BRUSH.__getitem__)

        self.assertEqual((result.mode, result.size), ("RGBA", source.size))
        self.assertEqual(result.getpixel((4, 0)), ordinary.getpixel((4, 0)))
        for point, rgb in protected:
            with self.subTest(point=point):
                self.assertIn(ordinary.getpixel(point)[:3], (PLANE_CUT.light, PLANE_CUT.flare))
                self.assertEqual(result.getpixel(point), (*BRUSH[rgb].paint, 255))

    def test_partial_alpha_is_exact_and_pins_tones_below_224(self):
        source = Image.new("RGBA", (7, 5), (*PLANE, 255))
        point = (3, 0)
        exposed = facets(source, BRUSH.__getitem__).getpixel(point)[:3]
        self.assertIn(exposed, (PLANE_CUT.light, PLANE_CUT.flare))

        for alpha in (1, 128, 223, 224, 254):
            with self.subTest(alpha=alpha):
                source.putpixel(point, (*PLANE, alpha))
                result = facets(source, BRUSH.__getitem__)

                self.assertEqual(result.getchannel("A").tobytes(), source.getchannel("A").tobytes())
                tone = PLANE_CUT.paint if alpha < 224 else exposed
                self.assertEqual(result.getpixel(point), (*tone, alpha))

    def test_silhouette_and_pigment_membership_at_every_pixel(self):
        source = cel(SHAPE)
        before = source.tobytes()
        result = facets(source, BRUSH.__getitem__)

        self.assertEqual((result.mode, result.size), ("RGBA", source.size))
        self.assertEqual(source.tobytes(), before)
        self.assertEqual(result.getchannel("A").tobytes(), source.getchannel("A").tobytes())
        for y in range(source.height):
            for x in range(source.width):
                r, g, b, alpha = source.getpixel((x, y))
                pixel = result.getpixel((x, y))
                if alpha:
                    cut = BRUSH[r, g, b]
                    self.assertIn(pixel[:3], (cut.deep, cut.shade, cut.paint, cut.light, cut.flare))
                else:
                    self.assertEqual(pixel, (0, 0, 0, 0))

    def test_brush_is_called_once_per_visible_rgb_across_cells_and_alpha_levels(self):
        source = Image.new("RGBA", (4, 2))
        source.putdata(
            [
                (*PLANE, 255),
                (*DARK, 255),
                (*PLANE, 224),
                (*FIXED, 0),
                (*PLANE, 1),
                (*PLANE, 255),
                (*DARK, 128),
                (*PLANE, 0),
            ]
        )
        calls = []

        def brush(rgb):
            calls.append(rgb)
            return BRUSH[rgb]

        facets(source, brush, cell=(2, 2))

        self.assertCountEqual(calls, [PLANE, DARK])

    def test_brush_must_return_a_cut_for_each_visible_rgb(self):
        source = Image.new("RGBA", (1, 1), (*PLANE, 255))
        with self.assertRaisesRegex(TypeError, "return a Cut"):
            facets(source, lambda rgb: rgb)

    def test_rejects_an_invalid_image(self):
        for source in (None, Image.new("RGBA", (0, 3)), Image.new("RGBA", (2, 0))):
            with self.subTest(source=source), self.assertRaises(ValueError):
                facets(source, BRUSH.__getitem__)

    def test_rejects_invalid_grids_margins_and_light_directions(self):
        source = Image.new("RGBA", (8, 6))
        cases = {
            "cell": ((0, 3), (4, -1), (3, 3), (4, 4), (True, 3), (4, 3.0), (4,), (4, 3, 2)),
            "margin": (-1, 1.5, "1", True, None),
            "light": ((-1, 0), (2, 1), (1.0, 1), (True, -1), (-1,), (-1, -1, 1), None),
        }
        for name, invalid_values in cases.items():
            for value in invalid_values:
                with self.subTest(option=name, value=value), self.assertRaises(ValueError):
                    facets(source, BRUSH.__getitem__, **{name: value})


if __name__ == "__main__":
    unittest.main()

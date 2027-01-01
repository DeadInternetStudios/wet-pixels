"""Check re-inking contracts using small, synthetic cels."""

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.drawing import Drawing
from wet_pixels.refine import Ramp, drawing as refine_drawing, refine

try:
    import numpy
except ImportError:
    numpy = None


LINE = (30, 40, 50)
FILL = (120, 130, 140)
FIXED = (210, 220, 230)
RAMPS = {
    LINE: Ramp((8, 10, 12), (24, 28, 32), (56, 61, 66), contour=True),
    FILL: Ramp((62, 92, 113), (108, 151, 192), (139, 179, 218)),
    FIXED: Ramp((83, 129, 100), (160, 201, 140), (207, 240, 182), contour=True, fixed=True),
}
EXACT = {"detail": False, "thin": False, "diagonals": False}


def block(image, x, y):
    return image.crop((2 * x, 2 * y, 2 * x + 2, 2 * y + 2))


@unittest.skipIf(numpy is None, "Optional re-inking requires NumPy")
class RefineTests(unittest.TestCase):
    def test_packed_cells_match_refining_each_cell_separately(self):
        cells = (
            ("..ab", ".aab", "aaab"),
            ("bbbb", "baab", "b..b"),
            ("..aa", "bbbb", "a..b"),
            ("bbaa", "a...", "ab.."),
            (".aba", ".bbb", "..ab"),
            ("....", "....", "...."),
        )
        inks = {"a": (*LINE, 255), "b": (*FILL, 255), ".": (9, 8, 7, 0)}
        sheet = Image.new("RGBA", (12, 6))
        placed = []
        for i, rows in enumerate(cells):
            cell = Image.new("RGBA", (4, 3))
            cell.putdata([inks[key] for row in rows for key in row])
            x, y = 4 * (i % 3), 3 * (i // 3)
            sheet.paste(cell, (x, y))
            placed.append((cell, x, y))

        result = refine(sheet, RAMPS.__getitem__, cell=(4, 3))

        self.assertEqual((result.mode, result.size), ("RGBA", (24, 12)))
        for cell, x, y in placed:
            with self.subTest(origin=(x, y)):
                expected = refine(cell, RAMPS.__getitem__)
                actual = result.crop((2 * x, 2 * y, 2 * x + 8, 2 * y + 6))
                self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_protected_ink_and_low_alpha_keep_their_blocks(self):
        source = Image.new("RGBA", (6, 4), (9, 8, 7, 0))
        source.paste((*FILL, 255), (1, 0, 4, 3))
        protected = ((1, 1, FIXED, 255), (2, 1, FILL, 127), (3, 2, FILL, 1))
        for x, y, rgb, alpha in protected:
            source.putpixel((x, y), (*rgb, alpha))
        source.putpixel((3, 1), (*LINE, 244))
        source.putpixel((1, 2), (*LINE, 255))

        result = refine(source, RAMPS.__getitem__)

        for x, y, rgb, alpha in protected:
            with self.subTest(pixel=(x, y)):
                expected = bytes((*RAMPS[rgb].paint, alpha)) * 4
                self.assertEqual(block(result, x, y).tobytes(), expected)
        self.assertLessEqual(set(result.getchannel("A").tobytes()), {0, 1, 127, 244, 255})
        self.assertIsNone(block(result, 5, 3).getchannel("A").getbbox())

    def test_pixel_marks_and_line_tips_remain_visible(self):
        source = Image.new("RGBA", (7, 3))
        source.paste((*FILL, 255), (4, 0, 7, 3))
        marks = ((1, 1, FILL), (3, 1, LINE), (5, 1, LINE))
        for x, y, rgb in marks:
            source.putpixel((x, y), (*rgb, 255))

        result = refine(source, RAMPS.__getitem__)

        for x, y, rgb in marks:
            with self.subTest(pixel=(x, y)):
                ramp = RAMPS[rgb]
                tones = {(*tone, 255) for tone in (ramp.shade, ramp.paint, ramp.light)}
                actual = block(result, x, y)
                pixels = {actual.getpixel(pos) for pos in ((0, 0), (0, 1), (1, 0), (1, 1))}
                self.assertFalse(tones.isdisjoint(pixels))

    def test_exact_refinement_accepts_read_only_input_and_owns_output(self):
        pixels = bytes((*LINE, 244, *FILL, 255, 9, 8, 7, 0))
        source = Image.frombuffer("RGBA", (3, 1), pixels, "raw", "RGBA", 0, 1)

        result = refine(source, RAMPS.__getitem__, **EXACT)

        self.assertEqual(block(result, 0, 0).tobytes(), bytes((*RAMPS[LINE].paint, 244)) * 4)
        self.assertEqual(block(result, 1, 0).tobytes(), bytes((*RAMPS[FILL].paint, 255)) * 4)
        self.assertIsNone(block(result, 2, 0).getchannel("A").getbbox())
        result.putpixel((0, 0), (0, 0, 0, 0))
        self.assertEqual(source.tobytes(), pixels)

    def test_rejects_invalid_cell_grids(self):
        source = Image.new("RGBA", (8, 6))
        for cell in ((0, 3), (4, -1), (3, 3), (4, 4), (True, 3), (4, 3.0), (4,), (4, 3, 2)):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                refine(source, RAMPS.__getitem__, cell=cell)

    def test_rejects_empty_and_oversized_images(self):
        def unexpected_ink(rgb):
            self.fail(f"Invalid image reached the palette with {rgb}")

        for size in ((0, 1), (4097, 1), (1, 4097), (4096, 2049)):
            source = Image.new("RGBA", size, (*FILL, 255))
            with self.subTest(size=size), self.assertRaises(ValueError):
                refine(source, unexpected_ink)

    def test_drawing_doubles_landmarks_and_preserves_playback_metadata(self):
        source = Drawing(
            3,
            2,
            count=2,
            pivot=(1, -2),
            clip="step",
            loop=False,
            palette={"edge": LINE, "wash": (*FILL, 127), "accent": FIXED},
        )
        first, second = source.frames
        first.ms, second.ms = 37, 89
        first.sockets["hand"] = [-1, 2]
        first.contacts["toe"] = (2, 1)
        first.boxes["body"] = (-1, 1, 3, 2)
        first.events.extend(["step", "raise"])
        second.sockets["hand"] = [2, -1]
        second.events.append("step")
        fingerprint = source.fingerprint()

        result = refine_drawing(source, RAMPS.__getitem__)

        self.assertEqual((result.size, tuple(result.pivot)), ((6, 4), (2, -4)))
        self.assertEqual((result.clip, result.loop, result.count, result.duration), ("step", False, 2, 126))
        self.assertEqual([frame.ms for frame in result.frames], [37, 89])
        self.assertEqual([frame.events for frame in result.frames], [["step", "raise"], ["step"]])
        self.assertEqual(result.event_ms("step", occurrence=1), 37)
        self.assertEqual((result.at(36), result.at(37), result.at(126)), (0, 1, 1))
        first_scaled, second_scaled = result.frames
        self.assertEqual(tuple(first_scaled.sockets["hand"]), (-2, 4))
        self.assertEqual(tuple(first_scaled.contacts["toe"]), (4, 2))
        self.assertEqual(tuple(first_scaled.boxes["body"]), (-2, 2, 6, 4))
        self.assertEqual(tuple(second_scaled.sockets["hand"]), (4, -2))
        self.assertEqual(
            result.palette,
            {
                "edge": "#" + bytes(RAMPS[LINE].paint).hex(),
                "wash": "#" + bytes((*RAMPS[FILL].paint, 127)).hex(),
                "accent": "#" + bytes(RAMPS[FIXED].paint).hex(),
            },
        )

        first_scaled.events.clear()
        first_scaled.sockets.clear()
        result.palette.clear()
        self.assertEqual(source.fingerprint(), fingerprint)

    def test_drawing_reinks_paint_and_nearest_scales_other_roles(self):
        source = Drawing(3, 2, count=2)
        source.add_layer("reference", "guide", before="ink")
        source.add_layer("coverage", "mask")
        source.add_layer("normals", "normal")
        source.add_layer("reflectance", "specular")
        source.add_layer("top")
        for n, layer in enumerate(source.layers):
            for i, image in enumerate(layer.images):
                rgb = (FILL, LINE)[i] if layer.role == "paint" else (n, 64, 128)
                image.putpixel((i, 1), (*rgb, 255 if i == 0 else 149))
        fingerprint = source.fingerprint()

        result = refine_drawing(source, RAMPS.__getitem__, **EXACT)

        self.assertEqual(result.info()["layers"], source.info()["layers"])
        for original, doubled in zip(source.layers, result.layers):
            for i, (image, actual) in enumerate(zip(original.images, doubled.images)):
                with self.subTest(layer=original.name, cel=i):
                    if original.role == "paint":
                        expected = refine(image, RAMPS.__getitem__, **EXACT)
                    else:
                        expected = image.resize(result.size, Image.Resampling.NEAREST)
                    self.assertEqual(actual.tobytes(), expected.tobytes())
                    actual.putpixel((i, 1), (0, 1, 0, 255))
        self.assertEqual(source.fingerprint(), fingerprint)


if __name__ == "__main__":
    unittest.main()

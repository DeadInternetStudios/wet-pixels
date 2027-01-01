from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.chromolith import page, sprite

try:
    import numpy as np
except ImportError:
    np = None


def cutout(hidden=(0, 0, 0)):
    source = Image.new("RGBA", (48, 32), (*hidden, 0))
    draw = ImageDraw.Draw(source)
    draw.rectangle((8, 6, 21, 23), fill=(124, 180, 224, 255))
    draw.rectangle((28, 10, 39, 23), fill=(226, 132, 88, 208))
    return source


@unittest.skipIf(np is None, "Optional print processing requires NumPy")
class ChromolithTests(unittest.TestCase):
    def test_sprite_retains_live_regions_and_canvas_registration(self):
        source = cutout()
        original = source.tobytes()

        result = sprite(source, 24)

        self.assertEqual((result.mode, result.size), ("RGBA", (24, 16)))
        alpha = result.getchannel("A")
        self.assertEqual(set(alpha.tobytes()), {0, 255})
        for point in ((7, 7), (17, 8)):
            self.assertEqual(alpha.getpixel(point), 255)
        for point in ((0, 0), (12, 7), (23, 15)):
            self.assertEqual(alpha.getpixel(point), 0)
        self.assertEqual((source.mode, source.size, source.tobytes()), ("RGBA", (48, 32), original))

    def test_portrait_sprite_limits_visible_pigments(self):
        source = Image.new("RGB", (24, 36))
        source.putdata([(x * 10, y * 7, (x + y) * 4) for y in range(36) for x in range(24)])
        pigments = 3

        result = sprite(source, 18, pigments=pigments)

        self.assertEqual(result.size, (12, 18))
        self.assertEqual(result.getchannel("A").getextrema(), (255, 255))
        colors = result.getcolors(maxcolors=result.width * result.height)
        self.assertGreater(len(colors), 1)
        self.assertLessEqual(len(colors), pigments + 2)

    def test_hidden_rgb_does_not_bleed_into_visible_pigment(self):
        red = sprite(cutout((255, 0, 0)), 24)
        green = sprite(cutout((0, 255, 0)), 24)
        background = Image.new("RGBA", red.size, "white")

        self.assertEqual(red.getchannel("A").tobytes(), green.getchannel("A").tobytes())
        self.assertEqual(
            Image.alpha_composite(background, red).tobytes(),
            Image.alpha_composite(background, green).tobytes(),
        )

    def test_transparent_source_stays_empty_even_with_an_eye(self):
        result = sprite(Image.new("RGBA", (20, 10), (255, 0, 0, 0)), 8, eye=(0.5, 0.5, 0.1))

        self.assertEqual((result.mode, result.size), ("RGBA", (8, 4)))
        self.assertIsNone(result.getchannel("A").getbbox())

    def test_eye_uses_full_canvas_coordinates_and_preserves_alpha(self):
        source = Image.new("RGBA", (48, 64))
        ImageDraw.Draw(source).rectangle((12, 8, 41, 53), fill=(201, 108, 81, 255))
        without_eye = sprite(source, 32)
        with_eye = sprite(source, 32, eye=(0.625, 0.375, 0.05))

        self.assertEqual(with_eye.size, without_eye.size)
        self.assertEqual(with_eye.getchannel("A").tobytes(), without_eye.getchannel("A").tobytes())
        self.assertNotEqual(with_eye.getpixel((15, 12)), without_eye.getpixel((15, 12)))
        self.assertEqual(with_eye.getpixel((10, 22)), without_eye.getpixel((10, 22)))

    def test_page_keeps_painted_regions_and_bottom_caption(self):
        source = Image.new("RGB", (30, 24), (230, 213, 177))
        draw = ImageDraw.Draw(source)
        draw.rectangle((1, 1, 13, 16), fill=(45, 111, 170))
        draw.rectangle((16, 1, 28, 16), fill=(185, 47, 83))
        draw.rectangle((0, 18, 29, 23), fill=(36, 31, 45))
        original = source.tobytes()
        pigments = 6

        result = page(source, 20, pigments=pigments)

        self.assertEqual((result.mode, result.size), ("RGB", (20, 16)))
        regions = {result.getpixel(point) for point in ((5, 5), (15, 5), (10, 14))}
        self.assertEqual(len(regions), 3)
        self.assertLessEqual(len(result.getcolors(maxcolors=result.width * result.height)), pigments)
        self.assertEqual((source.mode, source.size, source.tobytes()), ("RGB", (30, 24), original))

    def test_rejects_bad_span_pigment_budget_and_empty_dimensions(self):
        source = Image.new("RGB", (8, 8))
        for print_image in (sprite, page):
            for name, values in (("span", (3, 1025, 8.0, True)), ("pigments", (1, 257, 2.0, True))):
                for value in values:
                    with self.subTest(method=print_image.__name__, field=name, value=value):
                        with self.assertRaises(ValueError):
                            print_image(source, **{name: value})
            for size in ((0, 0), (0, 8), (8, 0)):
                with self.subTest(method=print_image.__name__, size=size), self.assertRaises(ValueError):
                    print_image(Image.new("RGBA", size), 8)

    def test_rejects_bad_eye_even_on_a_transparent_source(self):
        invalid_eyes = (
            0.5,
            (0.5, 0.5),
            (0.5, 0.5, "0.1"),
            (1.01, 0.5, 0.1),
            (0.5, 0.5, -0.1),
            (0.5, float("nan"), 0.1),
        )
        for source in (cutout(), Image.new("RGBA", (8, 8))):
            for eye in invalid_eyes:
                with self.subTest(source_size=source.size, eye=eye), self.assertRaises(ValueError):
                    sprite(source, 8, eye=eye)

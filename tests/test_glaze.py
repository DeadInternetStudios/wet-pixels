"""Verify exact source-over reconstruction with minimum per-pixel alpha."""

import sys
import unittest
from importlib.util import find_spec
from itertools import product
from pathlib import Path

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
NUMPY_AVAILABLE = find_spec("numpy") is not None

if NUMPY_AVAILABLE:
    from wet_pixels.glaze import lift


@unittest.skipUnless(NUMPY_AVAILABLE, "Optional glaze lifting requires NumPy")
class GlazeTests(unittest.TestCase):
    def _assert_minimal_layer(self, before, after):
        background = before.convert("RGBA")
        target = after.convert("RGBA")
        layer = lift(before, after)
        self.assertEqual(layer.mode, "RGBA")
        self.assertEqual(layer.size, before.size)
        reconstructed = Image.alpha_composite(background, layer)

        # At a fixed alpha, black and white give the inclusive bounds for each
        # channel. These bounds only narrow as alpha decreases.
        lower_alpha = ImageChops.subtract(layer.getchannel("A"), Image.new("L", layer.size, 1))
        black = Image.new("RGBA", layer.size, (0, 0, 0))
        white = Image.new("RGBA", layer.size, (255, 255, 255))
        black.putalpha(lower_alpha)
        white.putalpha(lower_alpha)
        darkest = Image.alpha_composite(background, black)
        lightest = Image.alpha_composite(background, white)

        width, height = layer.size
        images = (background, target, layer, reconstructed, darkest, lightest)
        pixels = [image.load() for image in images]
        for y, x in product(range(height), range(width)):
            original, expected, source, actual, low, high = (data[x, y] for data in pixels)
            transition = f"{original[:3]} to {expected[:3]} using {source}"
            self.assertEqual(actual, expected, transition)
            if original == expected:
                self.assertEqual(source, (0, 0, 0, 0), transition)
            else:
                self.assertTrue(
                    any(
                        not lower <= value <= upper
                        for lower, value, upper in zip(low[:3], expected[:3], high[:3])
                    ),
                    f"A lower alpha can produce {transition}",
                )

    def test_all_single_channel_transitions(self):
        before = Image.new("RGB", (256, 256))
        after = Image.new("RGB", (256, 256))
        before.putdata([(original, 91, 173) for original, _ in product(range(256), repeat=2)])
        after.putdata([(target, 91, 173) for _, target in product(range(256), repeat=2)])
        self._assert_minimal_layer(before, after)

    def test_mixed_channel_transitions_in_all_opaque_mode_combinations(self):
        before = Image.new("RGB", (3, 2))
        after = Image.new("RGB", (3, 2))
        before.putdata(
            [(0, 50, 203), (200, 10, 250), (255, 0, 127), (0, 128, 255), (3, 254, 5), (100, 150, 200)]
        )
        after.putdata(
            [(1, 49, 203), (199, 15, 243), (0, 255, 128), (0, 128, 255), (2, 255, 6), (90, 147, 205)]
        )
        for before_mode, after_mode in product(("RGB", "RGBA"), repeat=2):
            with self.subTest(before_mode=before_mode, after_mode=after_mode):
                self._assert_minimal_layer(before.convert(before_mode), after.convert(after_mode))

    def test_does_not_mutate_inputs(self):
        before = Image.new("RGBA", (2, 1), (42, 142, 242, 255))
        after = Image.new("RGB", (2, 1), (43, 141, 242))
        inputs = (before, after)
        originals = [(image.mode, image.size, image.tobytes()) for image in inputs]

        lift(before, after)

        self.assertEqual([(image.mode, image.size, image.tobytes()) for image in inputs], originals)

    def test_rejects_mismatched_sizes(self):
        with self.assertRaises(ValueError):
            lift(Image.new("RGB", (2, 1)), Image.new("RGBA", (1, 2), (0, 0, 0, 255)))

    def test_rejects_unsupported_modes_in_either_input(self):
        rgb = Image.new("RGB", (1, 1))
        for mode in ("1", "L", "P", "CMYK"):
            unsupported = Image.new(mode, rgb.size)
            for before, after in ((unsupported, rgb), (rgb, unsupported)):
                with self.subTest(before=before.mode, after=after.mode), self.assertRaises(ValueError):
                    lift(before, after)

    def test_rejects_transparency_in_either_input(self):
        opaque = Image.new("RGBA", (2, 1), (71, 72, 73, 255))
        for alpha in (0, 254):
            transparent = opaque.copy()
            transparent.putpixel((1, 0), (71, 72, 73, alpha))
            for before, after in ((transparent, opaque), (opaque, transparent)):
                with self.subTest(alpha=alpha, transparent_before=before is transparent):
                    with self.assertRaises(ValueError):
                        lift(before, after)

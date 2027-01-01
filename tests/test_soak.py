"""Exercise soaked swatches through the indexed pigment API."""

import sys
import unittest
from math import atanh, inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.pigment import Pigments
from wet_pixels.soak import soak


class SoakTests(unittest.TestCase):
    def setUp(self):
        self.palette = Pigments()
        self.dry = self.palette.mix(
            (0, 10, 64), (12, 96, 144), (208, 245, 255), light=47, gloss=85, motion=191
        ).vary(173, alpha=91)

    def test_zero_depth_returns_the_original_mark(self):
        self.assertIs(soak(self.palette, self.dry, 0, scatter=0, sheen=1), self.dry)
        self.assertEqual(len(self.palette), 1)

    def test_full_scatter_preserves_the_keys_and_allows_gloss(self):
        depth = atanh(0.5)
        dry_row = self.palette.row(self.dry)

        self.assertEqual(soak(self.palette, self.dry, depth, scatter=1), self.dry)
        self.assertEqual(len(self.palette), 1)

        glossy = soak(self.palette, self.dry, depth, scatter=1, sheen=1)

        self.assertEqual(self.palette.row(glossy), (*dry_row[:3], (47, 170, 191)))
        self.assertEqual((glossy.control, glossy.alpha), (173, 91))

    def test_zero_scatter_matches_absorption_on_a_round_trip(self):
        # With zero scattering the linear dry reflectance is attenuated twice.
        # For absorption A, the factor at depth 0.75 is exp(-1.5 * A).
        wet = soak(self.palette, self.dry, 0.75, scatter=0)

        self.assertEqual(self.palette.row(wet), ((0, 0, 0), (0, 3, 74), (193, 244, 255), (47, 85, 191)))
        self.assertEqual((wet.control, wet.alpha), (173, 91))

    def test_matching_wet_keys_reuse_one_palette_entry(self):
        first = soak(self.palette, self.dry, 1, sheen=0.25)
        other_stroke = self.dry.vary(4, alpha=211)
        second = soak(self.palette, other_stroke, 1, sheen=0.25)

        self.assertNotEqual(first.address, self.dry.address)
        self.assertEqual(second, first.vary(4, alpha=211))
        self.assertEqual(len(self.palette), 2)

    def test_keys_darken_monotonically_with_depth(self):
        dry_keys = self.palette.row(self.dry)[:3]
        previous = dry_keys
        for depth in (0.25, 1, 4):
            with self.subTest(depth=depth):
                keys = self.palette.row(soak(self.palette, self.dry, depth))[:3]
                self.assertEqual(keys[0][0], 0)
                self.assertEqual(keys[2][2], 255)
                for old_rgb, rgb in zip(previous, keys):
                    for old_channel, channel in zip(old_rgb, rgb):
                        self.assertGreaterEqual(channel, 0)
                        self.assertLessEqual(channel, old_channel)
                previous = keys

        for dry_rgb, wet_rgb in zip(dry_keys, previous):
            self.assertNotEqual(dry_rgb, wet_rgb)

    def test_largest_finite_depth_reaches_the_thick_layer_limit(self):
        # The infinite-depth reflectance for absorption A and scattering S
        # is S / (A + S + sqrt(A * (A + 2 * S))).
        wet = soak(self.palette, self.dry, sys.float_info.max, sheen=1)

        self.assertEqual(self.palette.row(wet), ((0, 4, 41), (5, 66, 110), (186, 240, 255), (47, 255, 191)))

    def test_invalid_depths_are_rejected(self):
        for depth in (-0.01, -inf, inf, nan):
            with self.subTest(depth=depth), self.assertRaises(ValueError):
                soak(self.palette, self.dry, depth)
        self.assertEqual(len(self.palette), 1)

    def test_scatter_and_sheen_must_be_finite_fractions(self):
        for option in ("scatter", "sheen"):
            for value in (-0.01, 1.01, -inf, inf, nan):
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    soak(self.palette, self.dry, 1, **{option: value})
        self.assertEqual(len(self.palette), 1)


if __name__ == "__main__":
    unittest.main()

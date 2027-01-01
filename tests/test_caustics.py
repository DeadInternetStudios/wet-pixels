"""Check refracted light and packed lens samples on small periodic grids."""

import sys
import unittest
from dataclasses import replace
from math import inf, nan, pi, sqrt, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.caustics import Swell, lens, tile

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional caustics calculations require NumPy")
class LensTests(unittest.TestCase):
    size = (8, 6)
    waves = (Swell(2, 1, 1, 0.7, 0.4), Swell(-1, 2, -2, 0.3, -0.7))
    depths = (1.75, 4.25)

    def test_each_depth_conserves_light_before_packing(self):
        light, slopes = lens(self.size, iter(self.waves), 0.875, iter(self.depths), rays=4, aspect=1.5)

        self.assertEqual(len(light), 2)
        for field in light:
            self.assertEqual(field.shape, (6, 8))
            self.assertTrue(np.isfinite(field).all())
            self.assertGreaterEqual(field.min(), 0.0)
            self.assertAlmostEqual(field.sum(), 48.0, places=12)
            self.assertGreater(np.ptp(field), 0.25)
        self.assertGreater(np.max(np.abs(light[0] - light[1])), 0.25)
        for slope in slopes:
            self.assertEqual(slope.shape, (6, 8))
            self.assertTrue(np.isfinite(slope).all())

    def test_deep_receivers_wrap_hits_beyond_integer_range(self):
        waves = (Swell(1, 0, 1, 0.7),)
        with np.errstate(invalid="raise"):
            light, _ = lens((7, 5), waves, 0.125, (1e20, 2e20))

        self.assertEqual(len(light), 2)
        for field in light:
            self.assertEqual(field.shape, (5, 7))
            self.assertTrue(np.isfinite(field).all())
            self.assertAlmostEqual(field.sum(), 35.0, places=12)

    def test_flat_interface_and_index_one_keep_rays_vertical(self):
        for waves, index in (((), 1.333), (self.waves, 1.0)):
            with self.subTest(waves=waves, index=index):
                light, slopes = lens(self.size, waves, 0.375, self.depths, index=index, aspect=1.5)

                np.testing.assert_allclose(light, np.ones((2, 6, 8)), rtol=0, atol=1e-12)
                np.testing.assert_allclose(slopes, np.zeros((2, 6, 8)), rtol=0, atol=1e-12)

    def test_time_wraps_for_positive_and_negative_lap_counts(self):
        light, slopes = lens(self.size, self.waves, 0.875, self.depths, aspect=1.5)
        for progress in (-0.125, 1.875, 3.875):
            with self.subTest(progress=progress):
                repeat_light, repeat_slopes = lens(self.size, self.waves, progress, self.depths, aspect=1.5)
                np.testing.assert_allclose(repeat_light, light, rtol=0, atol=1e-12)
                np.testing.assert_allclose(repeat_slopes, slopes, rtol=0, atol=1e-12)

        changed_light, changed_slopes = lens(self.size, self.waves, 0.125, self.depths, aspect=1.5)
        self.assertGreater(np.max(np.abs(changed_light[0] - light[0])), 0.1)
        self.assertGreater(np.max(np.abs(changed_slopes[0] - slopes[0])), 0.01)

    def test_spatial_phase_translation_wraps_on_both_axes(self):
        w, h = self.size
        dx, dy = 2, -1
        shifted_waves = tuple(
            replace(wave, phase=wave.phase - tau * (wave.x * dx / w + wave.y * dy / h))
            for wave in self.waves
        )
        light, slopes = lens(self.size, self.waves, 0.125, self.depths, aspect=1.5)
        shifted_light, shifted_slopes = lens(self.size, shifted_waves, 0.125, self.depths, aspect=1.5)

        for original, shifted in zip([*light, *slopes], [*shifted_light, *shifted_slopes], strict=True):
            np.testing.assert_allclose(
                shifted, np.roll(original, (dy, dx), axis=(0, 1)), rtol=0, atol=1e-12
            )

    def test_wave_requires_integer_counts_and_finite_directional_parameters(self):
        for counts in ((1.0, 0, 1), (1, 0.0, 1), (1, 0, 1.0), (1, 0, True)):
            with self.subTest(counts=counts), self.assertRaisesRegex(ValueError, "Counts must be integers"):
                Swell(*counts, height=0.25)

        for wave in ((0, 0, 1, 0.25, 0.0), (1, 0, 1, inf, 0.0), (1, 0, 1, 0.25, nan)):
            with self.subTest(wave=wave), self.assertRaisesRegex(ValueError, "finite waves"):
                Swell(*wave)

    def test_rejects_bad_grid_or_ray_count(self):
        for size, rays in (
            ((0, 6), 3),
            ((8, -1), 3),
            ((True, 6), 3),
            ((8, 6.0), 3),
            (self.size, 0),
            (self.size, 3.0),
        ):
            with self.subTest(size=size, rays=rays):
                with self.assertRaisesRegex(ValueError, "positive integer dimensions and rays"):
                    lens(size, self.waves, 0.0, self.depths, rays=rays)

        with self.assertRaisesRegex(ValueError, r"at most 2\^22 rays"):
            lens((1024, 1024), (), 0.0, self.depths, rays=3)

    def test_rejects_invalid_optical_settings(self):
        for progress, settings in (
            (inf, {}),
            (nan, {}),
            (0.0, {"index": 0.99}),
            (0.0, {"index": inf}),
            (0.0, {"aspect": 0.0}),
            (0.0, {"aspect": nan}),
        ):
            with self.subTest(progress=progress, settings=settings):
                with self.assertRaisesRegex(ValueError, "clock, refractive index and pixel aspect"):
                    lens(self.size, self.waves, progress, self.depths, **settings)

    def test_requires_finite_receiving_depths_below_possible_troughs(self):
        waves = (Swell(1, 0, 1, 0.75), Swell(0, 1, 0, -0.25))
        for depths in ((), (-1.0, 2.0), (0.0, 2.0), (1.0, 2.0)):
            with self.subTest(depths=depths), self.assertRaisesRegex(ValueError, "below the troughs"):
                lens(self.size, waves, 0.0, depths)

        with self.assertRaisesRegex(ValueError, "clock, refractive index and pixel aspect"):
            lens(self.size, waves, 0.0, (inf, 2.0))


@unittest.skipIf(np is None, "Optional caustics calculations require NumPy")
class CausticTileTests(unittest.TestCase):
    def test_packs_flux_and_signed_slopes_as_raw_rgba(self):
        # A unit gradient and index sqrt(17) / 3 give a transmitted slope of 1/4.
        # Two rays each deliver depth / 4 of their energy to the crest. The depths exercise byte rounding.
        horizontal = [(97, 127, 128, 128), (48, 32, 64, 128), (64, 64, 128, 128), (48, 32, 192, 128)]
        vertical = [(97, 127, 128, 128), (48, 32, 128, 64), (64, 64, 128, 128), (48, 32, 128, 192)]
        for size, direction, aspect, expected in (
            ((4, 1), (1, 0), 1.0, horizontal),
            ((1, 4), (0, 1), 1.5, vertical),
        ):
            with self.subTest(size=size):
                waves = (Swell(*direction, 1, 2 * aspect / pi, -tau / 8),)
                depths = (aspect * (1 + 3 / 128), aspect * (2 - 3 / 128))
                sample = tile(size, waves, 0.0, depths, rays=1, index=sqrt(17) / 3, aspect=aspect)

                self.assertEqual((sample.mode, sample.size), ("RGBA", size))
                np.testing.assert_array_equal(np.asarray(sample).reshape(-1, 4), expected)

    def test_packed_light_saturates_after_flux_accumulates(self):
        size = (8, 8)
        waves = (Swell(1, 0, 1, 1.0, -tau / 16), Swell(0, 1, -1, 1.0, -tau / 16))
        depths = (3.0, 4.5)
        light, _ = lens(size, waves, 0.0, depths, rays=4)

        for field in light:
            self.assertGreater(field[0, 0], 255 / 64)
            self.assertAlmostEqual(field.sum(), 64.0, places=12)

        sample = tile(size, waves, 0.0, depths, rays=4)
        self.assertEqual(sample.getpixel((0, 0)), (255, 255, 128, 128))

    def test_packing_requires_exactly_two_depths(self):
        for depths in ((), (1.0,), (1.0, 2.0, 3.0)):
            with self.subTest(depths=depths), self.assertRaisesRegex(ValueError, "two water depths"):
                tile((2, 2), (), 0.0, depths)

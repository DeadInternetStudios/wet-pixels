"""Check submerged volume transfer on small periodic grids."""

import sys
import unittest
from math import cosh, hypot, inf, nan, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.waveprint import Basin

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional wave calculations require NumPy")
class PressureTests(unittest.TestCase):
    def test_signed_volume_is_conserved_at_every_exposure(self):
        basin = Basin((6, 7), depth=2.0)
        parcels = np.array(
            ((2.25, 3.75, 0.0, 0), (-1.5, 2.0, 0.125, 0), (1.0, 7.5, 0.9, 0), (4.0, 3.0, 2.0, 0))
        )

        def sections():
            for volumes in ((8, -12, 7, -2), (-10, 7, 0, -1), (12, 1, 1, -14)):
                parcels[:, 3] = volumes
                yield parcels
            yield parcels[:0]

        frames = list(basin.pressure(sections()))

        np.testing.assert_allclose([frame.sum() for frame in frames], (1, -4, 0, 0), rtol=0, atol=1e-12)
        self.assertGreater(np.abs(frames[2]).max(), 1.0)
        np.testing.assert_array_equal(frames[3], np.zeros((7, 6)))

    def test_surface_sample_splits_across_both_periodic_edges(self):
        for width, height in ((4, 4), (4, 7), (7, 4), (11, 9), (31, 5)):
            with self.subTest(width=width, height=height):
                basin = Basin((width, height))
                parcels = np.array(((-0.75, height - 0.25, 0, -8), (0, 0, 0, 11)))
                expected = np.zeros((height, width))
                expected[-1, -1], expected[-1, 0] = -1.5, -0.5
                expected[0, -1], expected[0, 0] = -4.5, 9.5

                moved = parcels + (2 * width, -3 * height, 0, 0)
                original, translated = basin.pressure((parcels, moved), levels=())
                np.testing.assert_allclose(original, expected, rtol=0, atol=1e-12)
                np.testing.assert_allclose(translated, expected, rtol=0, atol=1e-12)

    def test_off_axis_wave_matches_finite_depth_and_linear_plane_weights(self):
        width, height = 11, 7
        bed = 2.0
        basin = Basin((width, height), depth=bed)
        y, x = np.indices((height, width))
        kx, ky = 2 * tau / width, -tau / height
        wave = np.cos(kx * x + ky * y + 0.37)
        k = hypot(kx, ky)
        upper = cosh(k * 1.5) / cosh(k * bed)
        lower = cosh(k * 0.5) / cosh(k * bed)
        bottom = 1 / cosh(k * bed)
        cases = (
            (0.0, 1.0),
            (0.125, 0.75 + 0.25 * upper),
            (0.5, upper),
            (0.75, 0.75 * upper + 0.25 * lower),
            (1.5, lower),
            (1.875, 0.25 * lower + 0.75 * bottom),
            (bed, bottom),
        )

        sections = (
            np.column_stack((x.ravel(), y.ravel(), np.full(x.size, depth), wave.ravel()))
            for depth, _ in cases
        )
        for (depth, gain), frame in zip(cases, basin.pressure(sections, levels=(0.5, 1.5)), strict=True):
            with self.subTest(depth=depth):
                np.testing.assert_allclose(frame, gain * wave, rtol=0, atol=1e-12)

    def test_bed_parcel_attenuates_short_waves_more_than_long_waves(self):
        basin = Basin((20, 5), depth=2.5)
        frame = next(basin.pressure([[(0, 0, 2.5, 1)]]))
        long_wave, short_wave = np.abs(np.fft.rfft2(frame)[0, [1, 7]])

        self.assertGreater(long_wave, 0.7)
        self.assertLess(long_wave, 1.0)
        self.assertGreater(short_wave, 0.0)
        self.assertLess(short_wave, 0.02)

    def test_rejects_depth_outside_the_water_column(self):
        basin = Basin((5, 6), depth=2.0)
        for depth in (-1e-12, 2.0 + 1e-12):
            with self.subTest(depth=depth), self.assertRaises(ValueError):
                next(basin.pressure([[(1, 2, depth, 1)]]))

    def test_rejects_malformed_parcels(self):
        basin = Basin((5, 6))
        invalid = (
            None,
            (1, 2, 0, 1),
            ((1, 2, 0),),
            ((1, 2, 0, 1, 3),),
            ((inf, 2, 0, 1),),
            ((1, nan, 0, 1),),
            ((1, 2, nan, 1),),
            ((1, 2, 0, -inf),),
            ((1, 2, 0, 1j),),
            (("1", "2", "0", "1"),),
            ((True, True, False, True),),
        )
        for parcels in invalid:
            with self.subTest(parcels=parcels), self.assertRaises(ValueError):
                next(basin.pressure([parcels]))

    def test_rejects_invalid_depth_planes(self):
        basin = Basin((5, 6), depth=2.0)
        for levels in (1, ((0.5, 1.0),), (-0.25,), (0,), (2.0,), (2.5,), (1.0, 1.0), (1.5, 0.5), (nan,)):
            with self.subTest(levels=levels), self.assertRaises(ValueError):
                next(basin.pressure([[(1, 2, 0, 1)]], levels=levels))

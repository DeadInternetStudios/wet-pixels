"""Check displacement, transport, and packed relief on small synthetic beds."""

import sys
import unittest
from math import inf, log, nan, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.scree import Bed

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional bed calculations require NumPy")
class BedTests(unittest.TestCase):
    def test_press_and_settle_conserve_volume_on_rectangular_cells(self):
        dx, dy = 0.5, 1.5
        for column, row in ((5, 3), (0, 0)):
            with self.subTest(column=column, row=row):
                bed = Bed((11, 7), pitch=(dx, dy))
                volume = bed.press((column * dx, row * dy), (1.3, 1.9), 0.8)

                self.assertEqual(bed.height.shape, (7, 11))
                self.assertAlmostEqual(bed.height[row, column], -0.8)
                self.assertGreater(volume, 0.0)
                self.assertAlmostEqual(-np.minimum(bed.height, 0).sum() * dx * dy, volume, places=12)
                self.assertAlmostEqual(np.maximum(bed.height, 0).sum() * dx * dy, volume, places=12)

                bed.settle(0.6)
                self.assertAlmostEqual(bed.height.sum() * dx * dy, 0.0, places=12)

    def test_shear_releases_material_toward_either_world_axis(self):
        for axis, shear in ((1, (1.0, 0.0)), (0, (0.0, 1.0))):
            with self.subTest(shear=shear):
                forward = Bed((13, 7), pitch=(0.5, 1.5))
                backward = Bed((13, 7), pitch=(0.5, 1.5))
                stamp = ((3.0, 4.5), (1.1, 1.9), 0.75)
                forward.press(*stamp, shear=shear)
                backward.press(*stamp, shear=(-shear[0], -shear[1]))

                banks = np.maximum(forward.height, 0).sum(axis=1 - axis)
                middle = len(banks) // 2
                self.assertGreater(banks[middle + 1 :].sum(), banks[:middle].sum())
                np.testing.assert_allclose(
                    backward.height, np.flip(forward.height, axis), rtol=0, atol=1e-12
                )
                np.testing.assert_array_equal(np.minimum(forward.height, 0), np.minimum(backward.height, 0))

    def test_edge_mound_flows_downhill_without_wrapping(self):
        bed = Bed((6, 5), pitch=(0.5, 2.0), repose=0.5, avalanche=1.0, diffusion=0.25)
        bed.height[0, 0] = 2.0

        bed.settle(0.05)

        self.assertLess(bed.height[0, 0], 2.0)
        self.assertGreater(bed.height[0, 1], bed.height[1, 0])
        self.assertGreater(bed.height[1, 0], 0.0)
        self.assertAlmostEqual(bed.height.sum(), 2.0, places=12)
        np.testing.assert_array_equal(bed.height[-1, :], 0.0)
        np.testing.assert_array_equal(bed.height[:, -1], 0.0)

    def test_avalanche_relaxes_slopes_monotonically_to_world_unit_repose(self):
        bed = Bed((2, 2), pitch=(0.5, 1.5), repose=0.5, avalanche=1.0, diffusion=0.0)
        bed.height[:, 1] = 2.0
        previous_slope = 4.0

        for _ in range(8):
            bed.settle(0.25)
            slope = (bed.height[0, 1] - bed.height[0, 0]) / bed.dx
            self.assertLessEqual(slope, previous_slope + 1e-12)
            self.assertGreaterEqual(slope, 0.5 - 1e-12)
            previous_slope = slope
        self.assertAlmostEqual(previous_slope, 0.5, places=5)

        stable = [[0.0, 0.25], [0.5, 0.75]]
        bed.height[:] = stable
        bed.settle(1.0)
        np.testing.assert_array_equal(bed.height, stable)

    def test_refill_damps_troughs_and_banks_at_the_same_rate(self):
        bed = Bed((3, 2), avalanche=0.0, diffusion=0.0)
        initial = np.array([[-2.0, 0.0, 1.0], [0.5, -0.25, 4.0]])
        bed.height[:] = initial

        bed.settle(0.0, refill=log(2.0))
        np.testing.assert_array_equal(bed.height, initial)

        bed.settle(2.0, refill=log(2.0))
        np.testing.assert_allclose(bed.height, initial / 4.0, rtol=0, atol=1e-12)

    def test_relief_encodes_signed_height_and_world_unit_normal(self):
        bed = Bed((5, 3), pitch=(0.25, 2.0))
        bed.height[:] = [
            [-0.5, 0.0, 0.5, 1.0, 1.5],
            [-1.5, -1.0, -0.5, 0.0, 0.5],
            [-2.5, -2.0, -1.5, -1.0, -0.5],
        ]

        image = bed.relief(scale=1.0)
        pixels = np.asarray(image)

        self.assertEqual((image.mode, image.size), ("RGBA", (5, 3)))
        np.testing.assert_array_equal(
            pixels[..., 0], [[64, 128, 192, 255, 255], [1, 1, 64, 128, 192], [1, 1, 1, 1, 64]]
        )
        np.testing.assert_array_equal(pixels[..., 3], 255)
        normals = (pixels[..., 1:3].astype(float) - 128) / 127
        expected = np.array([-2.0, 0.5]) / sqrt(5.25)
        np.testing.assert_allclose(
            normals, np.broadcast_to(expected, normals.shape), rtol=0, atol=0.5 / 127
        )

        wider = np.asarray(bed.relief(scale=2.0))
        self.assertEqual(wider[0, 3, 0], 192)
        np.testing.assert_array_equal(wider[..., 1:], pixels[..., 1:])

    def test_off_grid_and_subcell_impressions_leave_bed_unchanged(self):
        bed = Bed((4, 3))
        for center in ((-10.0, -10.0), (1.5, 1.5)):
            with self.subTest(center=center):
                self.assertEqual(bed.press(center, (0.1, 0.1), 0.75), 0.0)
                np.testing.assert_array_equal(bed.height, 0.0)

    def test_narrow_stamp_uses_nearest_bank_and_respects_absolute_depth(self):
        bed = Bed((3, 3))
        stamp = ((1.0, 1.0), (0.1, 0.1), 0.75)
        expected = [[0.0, 0.1875, 0.0], [0.1875, -0.75, 0.1875], [0.0, 0.1875, 0.0]]

        self.assertEqual(bed.press(*stamp, lip=0.1), 0.75)
        np.testing.assert_array_equal(bed.height, expected)
        self.assertEqual(bed.press(*stamp, lip=0.1), 0.0)
        np.testing.assert_array_equal(bed.height, expected)

    def test_full_width_stamp_requires_room_for_a_bank(self):
        bed = Bed((2, 2))
        with self.assertRaisesRegex(ValueError, "space for a bank"):
            bed.press((0.5, 0.5), (2.0, 2.0), 0.75)
        np.testing.assert_array_equal(bed.height, 0.0)

    def test_rejects_invalid_grid_size_pitch_and_transport_settings(self):
        for size in ((1, 2), (2, 1), (2.0, 3), (2, 3, 4), (True, 3)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                Bed(size)

        for settings in (
            {"pitch": (0.0, 1.0)},
            {"pitch": (1.0, inf)},
            {"pitch": (1.0,)},
            {"repose": -0.1},
            {"avalanche": inf},
            {"diffusion": nan},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                Bed((3, 4), **settings)

    def test_rejects_invalid_press_inputs(self):
        bed = Bed((4, 3))
        valid = {"center": (1.0, 1.0), "radii": (0.5, 0.5), "depth": 0.75}
        for settings in (
            {"center": (nan, 1.0)},
            {"radii": (1.0, 0.0)},
            {"depth": 0.0},
            {"heading": inf},
            {"shear": (0.8, 0.8)},
            {"lip": -0.1},
        ):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                bed.press(**(valid | settings))
        np.testing.assert_array_equal(bed.height, 0.0)

    def test_rejects_invalid_settle_interval_refill_and_relief_scale(self):
        bed = Bed((2, 2))
        for seconds, refill in ((-0.1, 0.0), (nan, 0.0), (1.0, -0.1), (1.0, inf)):
            with self.subTest(seconds=seconds, refill=refill), self.assertRaises(ValueError):
                bed.settle(seconds, refill=refill)
        with self.assertRaisesRegex(ValueError, "too many substeps"):
            bed.settle(1e9)

        for scale in (0.0, -1.0, inf, True):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                bed.relief(scale=scale)

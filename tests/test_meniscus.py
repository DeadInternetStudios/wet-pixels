"""Check free-surface geometry and volume on synthetic parcel clouds."""

import unittest
from math import sqrt

from wet_pixels.meniscus import surface

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional meniscus measurements require NumPy")
class MeniscusTests(unittest.TestCase):
    def test_integer_parcel_has_tent_profile_and_outward_normals(self):
        result = surface((9, 7), [(4, 3, -2)], 16.0, level=0.75)

        thickness = np.zeros((7, 9))
        thickness[2:5, 3:6] = [[1, 2, 1], [2, 4, 2], [1, 2, 1]]
        np.testing.assert_array_equal(result.thickness, thickness)
        np.testing.assert_array_equal(result.peak, thickness / 2)

        depth = np.full((7, 9), -np.inf)
        depth[2:5, 4] = depth[3, 3:6] = -1.5
        depth[3, 4] = -0.75
        np.testing.assert_array_equal(result.depth, depth)
        np.testing.assert_array_equal(result.covered, np.isfinite(depth))

        normal = np.zeros((7, 9, 3))
        lateral, forward = 3 / sqrt(13), 2 / sqrt(13)
        normal[3, 4] = (0, 0, 1)
        normal[3, 3] = (-lateral, 0, forward)
        normal[3, 5] = (lateral, 0, forward)
        normal[2, 4] = (0, -lateral, forward)
        normal[4, 4] = (0, lateral, forward)
        np.testing.assert_allclose(result.normal, normal, rtol=0, atol=1e-14)

    def test_fractional_parcel_splits_volume_and_interpolates_depth(self):
        result = surface((8, 6), [(3.25, 2.5, 0.25)], 16.0, level=63 / 128)

        thickness = np.zeros((6, 8))
        thickness[1:5, 2:6] = np.outer([1, 3, 3, 1], [3, 7, 5, 1]) / 8
        np.testing.assert_array_equal(result.thickness, thickness)
        np.testing.assert_array_equal(result.peak, thickness * (7 / 16))
        self.assertAlmostEqual(result.depth[2, 3], 1.5)

    def test_thickness_conserves_volume_including_subthreshold_mist(self):
        points = [(10.25, 12.5, -0.75), (10.25, 12.5, -0.75), (36.5, 12.25, 6.25)]
        volumes = [18, 12, 0.0625]
        for passes in (1, 3, 8):
            with self.subTest(passes=passes):
                result = surface((48, 25), points, volumes, level=0.1, passes=passes)
                hidden = surface((48, 25), points, volumes, level=32, passes=passes)

                self.assertTrue(result.covered[:, :24].any())
                self.assertFalse(result.covered[:, 24:].any())
                self.assertFalse(hidden.covered.any())
                self.assertAlmostEqual(result.thickness.sum(), sum(volumes))
                self.assertAlmostEqual(result.thickness[:, 24:].sum(), volumes[-1])
                np.testing.assert_array_equal(result.thickness, hidden.thickness)
                np.testing.assert_array_equal(result.peak, hidden.peak)

    def test_integer_translation_moves_the_surface_with_the_cloud(self):
        points = np.array([(6.25, 8.75, -3.25), (7.5, 9.25, -2.75), (13.75, 7.25, 1.5)])
        volumes = [9.5, 2, 7.75]
        original = surface((23, 17), points, volumes, level=0.13, passes=2)
        translated = surface((23, 17), points + (3, -2, 5), volumes, level=0.13, passes=2)

        self.assertTrue(original.covered.any())
        np.testing.assert_array_equal(translated.covered[:-2, 3:], original.covered[2:, :-3])
        np.testing.assert_allclose(translated.depth[:-2, 3:], original.depth[2:, :-3] + 5, equal_nan=False)
        for field in ("normal", "thickness", "peak"):
            with self.subTest(field=field):
                np.testing.assert_allclose(
                    getattr(translated, field)[:-2, 3:], getattr(original, field)[2:, :-3], equal_nan=False
                )

    def test_crop_keeps_the_influence_of_off_canvas_parcels(self):
        points = np.array(
            [(7.25, 10.5, 0), (19.25, 12.5, -2), (13.25, 5.5, 4), (16.5, 15.25, 0.5), (2, 2, 8)]
        )
        volumes = [24, 24, 24, 24, 8]
        full = surface((33, 27), points, volumes, level=0.15, passes=2)
        cropped = surface((11, 9), points - (8, 6, 0), volumes, level=0.15, passes=2)

        for edge in (
            cropped.covered[0],
            cropped.covered[-1],
            cropped.covered[:, 0],
            cropped.covered[:, -1],
        ):
            self.assertTrue(edge.any())
        np.testing.assert_array_equal(cropped.covered, full.covered[6:15, 8:19])
        for field in ("normal", "depth", "thickness", "peak"):
            with self.subTest(field=field):
                np.testing.assert_allclose(
                    getattr(cropped, field), getattr(full, field)[6:15, 8:19], equal_nan=False
                )

    def test_visible_front_wins_while_hidden_sheet_retains_thickness(self):
        front = surface((11, 9), [(5, 4, 0)], 8, level=0.75)
        back = surface((11, 9), [(5, 4, -6)], 16, level=0.75)
        combined = surface((11, 9), [(5, 4, 0), (5, 4, -6)], [8, 16], level=0.75)

        self.assertGreater(back.peak[4, 5], front.peak[4, 5])
        self.assertGreater(front.depth[4, 5], back.depth[4, 5])
        self.assertTrue((back.covered & ~front.covered).any())
        np.testing.assert_array_equal(combined.depth, np.where(front.covered, front.depth, back.depth))
        np.testing.assert_array_equal(
            combined.normal, np.where(front.covered[..., None], front.normal, back.normal)
        )
        np.testing.assert_array_equal(combined.thickness, front.thickness + back.thickness)
        np.testing.assert_array_equal(combined.peak, np.maximum(front.peak, back.peak))

    def test_empty_and_outside_clouds_return_empty_canvas_arrays(self):
        for points in (np.empty((0, 3)), [(-20, 1, 0), (6, 20, 5)]):
            with self.subTest(points=points):
                result = surface((7, 5), points, 1.0)
                np.testing.assert_array_equal(result.depth, np.full((5, 7), -np.inf))
                np.testing.assert_array_equal(result.normal, np.zeros((5, 7, 3)))
                np.testing.assert_array_equal(result.thickness, np.zeros((5, 7)))
                np.testing.assert_array_equal(result.peak, np.zeros((5, 7)))
                self.assertFalse(result.covered.any())

    def test_large_finite_volumes_produce_finite_measurements_or_raise(self):
        cases = (((-1, 1), 1.5e307, 1.5), ((0, 0), 3e307, 1.25))
        for depths, peak, front in cases:
            with self.subTest(depths=depths), np.errstate(over="ignore", invalid="ignore"):
                try:
                    result = surface((7, 7), [(3, 3, z) for z in depths], 1.2e308, level=1.125e307)
                except ValueError:
                    continue

                self.assertTrue(result.covered[3, 3])
                self.assertTrue(np.isfinite(result.normal).all())
                self.assertTrue(np.isfinite(result.thickness).all())
                self.assertTrue(np.isfinite(result.peak).all())
                np.testing.assert_allclose(result.thickness[3, 3], 6e307)
                np.testing.assert_allclose(result.peak[3, 3], peak)
                self.assertAlmostEqual(result.depth[3, 3], front)
                np.testing.assert_array_equal(result.normal[3, 3], [0, 0, 1])

    def test_unrepresentable_column_thickness_is_rejected(self):
        points = [(3, 3, z) for z in range(0, 21, 3)]
        with self.assertRaises(ValueError):
            surface((7, 7), points, 1.2e308)

    def test_invalid_inputs_are_rejected(self):
        valid = {"size": (7, 5), "points": [(3, 2, 0)], "volume": 1.0}
        overrides = (
            {"size": (0, 5)},
            {"size": (7, 5.5)},
            {"size": (2**22 + 1, 1)},
            {"points": [(3, 2)]},
            {"points": [(3, 2, np.nan)]},
            {"points": [(np.inf, 2, 0)]},
            {"points": [(3, 2, 2e9)]},
            {"points": [(3, 2, -1e7), (3, 2, 1e7)]},
            {"volume": 0},
            {"volume": -1},
            {"volume": np.inf},
            {"volume": np.nan},
            {"volume": [1, 2]},
            {"level": 0},
            {"level": np.nan},
            {"level": np.inf},
            {"passes": 0},
            {"passes": 9},
            {"passes": 1.0},
        )
        for override in overrides:
            with self.subTest(override=override), self.assertRaises(ValueError):
                surface(**(valid | override))

"""Check sky exposure and directional visibility on small reliefs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.skylight import cast, sky

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional skylight calculations require NumPy")
class SkylightTests(unittest.TestCase):
    def test_flat_and_tilted_planes_receive_full_sky(self):
        y, x = np.indices((6, 7))
        for slope_x, slope_y in ((0, 0), (0.25, -0.75), (-4, 2)):
            depth = slope_x * x + slope_y * y
            normals = np.broadcast_to((-slope_x, -slope_y, 1), (*depth.shape, 3))
            for bias in (0.0, 0.4):
                with self.subTest(slope_x=slope_x, slope_y=slope_y, bias=bias):
                    exposure = sky(depth, normals, radius=8, directions=13, bias=bias)
                    np.testing.assert_allclose(exposure, np.ones(depth.shape), rtol=0, atol=1e-12)

    def test_well_exposure_matches_cosine_integral_above_horizon(self):
        normals = np.broadcast_to((0, 0, 1), (3, 3, 3))
        for rise, bias in ((0.5, 0.0), (1.0, 0.0), (3.0, 0.25), (0.25, 0.5)):
            with self.subTest(rise=rise, bias=bias):
                depth = np.full((3, 3), rise)
                depth[1, 1] = 0
                # The visible sky projects to a disk with radius cos(horizon).
                horizon_slope = max(0, rise - bias)
                expected = np.ones(depth.shape)
                expected[1, 1] = 1 / (1 + horizon_slope**2)
                exposure = sky(depth, normals, radius=1, directions=4, bias=bias)
                np.testing.assert_allclose(exposure, expected, rtol=0, atol=1e-12)

    def test_rays_cross_transparent_gaps_and_stop_at_radius(self):
        depth = np.array([[-np.inf, 0.0, -np.inf, 2.0, -np.inf]])
        occupied = np.isfinite(depth)
        normals = np.full((*depth.shape, 3), np.nan)
        normals[occupied] = (0, 0, 1)

        nearby_sky = sky(depth, normals, radius=1, directions=4, bias=0)
        np.testing.assert_allclose(nearby_sky, occupied, rtol=0, atol=1e-12)
        distant_sky = sky(depth, normals, radius=2, directions=4, bias=0)
        # A 45-degree horizon halves the contribution of one of the four rays.
        expected = [[0, 7 / 8, 0, 1, 0]]
        np.testing.assert_allclose(distant_sky, expected, rtol=0, atol=1e-12)

        direction = (1, 0, 0.5)
        np.testing.assert_array_equal(cast(depth, direction, radius=1, bias=0), occupied)
        expected = [[False, False, False, True, False]]
        np.testing.assert_array_equal(cast(depth, direction, radius=2, bias=0), expected)

    def test_normal_magnitude_does_not_change_occluded_sky(self):
        depth = np.array([[0, 0, 2], [0, 0, 2]], dtype=float)
        normals = np.broadcast_to((1, -2, 3), (*depth.shape, 3))
        expected = sky(depth, normals, radius=3, bias=0)
        self.assertLess(expected[0, 1], 0.9)
        scales = np.array([[1e-200, 1e200, 1], [1e200, 1, 1e-200]])
        exposure = sky(depth, normals * scales[..., None], radius=3, bias=0)
        np.testing.assert_allclose(exposure, expected, rtol=0, atol=1e-12)

    def test_vertical_cast_uses_the_sign_of_z(self):
        depth = np.array([[0.0, -np.inf, 2.0]])
        above = cast(depth, (0, 0, 2))
        below = cast(depth, (0, 0, -2))
        self.assertEqual(above.dtype, np.dtype(bool))
        np.testing.assert_array_equal(above, [[True, False, True]])
        np.testing.assert_array_equal(below, [[False, False, False]])

    def test_cast_across_step_uses_direction_slope_and_ignores_magnitude(self):
        depth = [[0, 0, 2, 2]]
        for slope, expected in (
            (0.75, [[False, False, True, True]]),
            (1, [[True, False, True, True]]),
            (2, [[True, True, True, True]]),
        ):
            for scale in (1e-200, 1, 1e200):
                with self.subTest(slope=slope, scale=scale):
                    direction = (scale, 0, slope * scale)
                    np.testing.assert_array_equal(cast(depth, direction, radius=3, bias=0), expected)
        np.testing.assert_array_equal(cast(depth, (-1, 0, 0.75), radius=3, bias=0), [[True] * 4])

    def test_rejects_invalid_depth(self):
        for depth in (
            np.empty((1, 0)),
            np.array([0]),
            np.array([[[0]]]),
            np.array([[np.inf]]),
            np.array([[np.nan]]),
        ):
            normals = np.broadcast_to((0, 0, 1), (*depth.shape, 3))
            for calculate, vector in ((sky, normals), (cast, (0, 0, 1))):
                with self.subTest(calculate=calculate.__name__, depth=depth), self.assertRaises(ValueError):
                    calculate(depth, vector)

    def test_rejects_invalid_sampling_options(self):
        cases = (
            ("radius", 0),
            ("radius", -1),
            ("radius", np.inf),
            ("radius", np.nan),
            ("bias", -1),
            ("bias", np.inf),
            ("bias", np.nan),
        )
        for name, value in cases:
            for calculate, vector in ((sky, [[(0, 0, 1)]]), (cast, (0, 0, 1))):
                with self.subTest(calculate=calculate.__name__, option=name, value=value):
                    with self.assertRaises(ValueError):
                        calculate([[0]], vector, **{name: value})
        for directions in (3, 2049, 4.0, True):
            with self.subTest(directions=directions), self.assertRaises(ValueError):
                sky([[0]], [[(0, 0, 1)]], directions=directions)

    def test_rejects_invalid_normals_and_directions(self):
        with self.assertRaises(ValueError):
            sky([[0]], [(0, 0, 1)])
        for normal in ((0, 0, 0), (0, 0, -1), (0, np.nan, 1), (np.inf, 0, 1)):
            with self.subTest(normal=normal), self.assertRaises(ValueError):
                sky([[0]], [[normal]])
        for direction in ((1, 0), (0, 0, 0), (0, np.nan, 1), (0, 0, np.inf)):
            with self.subTest(direction=direction), self.assertRaises(ValueError):
                cast([[0]], direction)

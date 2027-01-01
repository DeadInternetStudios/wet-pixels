"""Check ellipsoid projection and ray intersections on synthetic coordinates."""

import sys
import unittest
from math import atan, inf, nan, pi, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.eggshell import Shell

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional eggshell geometry requires NumPy")
class EggshellTests(unittest.TestCase):
    def test_frame_is_orthonormal_and_turns_in_screen_directions(self):
        radii = (2, 3, 5)
        shell = Shell(radii, yaw=0.37, pitch=-0.42, roll=0.68)

        np.testing.assert_allclose(shell.axes.T @ shell.axes, np.eye(3), rtol=0, atol=1e-12)
        self.assertAlmostEqual(np.linalg.det(shell.axes), 1.0, delta=1e-12)

        for angle, latitude, point in (
            ("yaw", 0, (5, 0, 0)),
            ("pitch", 0, (0, 5, 0)),
            ("roll", -pi / 2, (3, 0, 0)),
        ):
            with self.subTest(angle=angle):
                turned = Shell(radii, **{angle: pi / 2})
                np.testing.assert_allclose(turned.at(0, latitude).point, point, rtol=0, atol=1e-12)

    def test_trace_recovers_visible_material_coordinates_on_a_turned_shell(self):
        shell = Shell((5, 3, 2), center=(4, -7, 11), yaw=0.28, pitch=-0.31, roll=0.41)
        longitude, latitude = np.meshgrid([-0.8, -0.2, 0.4], [-0.35, 0, 0.4])
        projected = shell.at(longitude, latitude)
        traced = shell.trace(projected.point[..., 0], projected.point[..., 1])

        self.assertTrue(projected.hit.all())
        self.assertTrue(traced.hit.all())
        np.testing.assert_allclose(traced.point, projected.point, rtol=0, atol=1e-12)
        np.testing.assert_allclose(traced.normal, projected.normal, rtol=0, atol=1e-12)
        np.testing.assert_allclose(traced.unit, projected.unit, rtol=0, atol=1e-12)
        np.testing.assert_allclose(traced.longitude, longitude, rtol=0, atol=1e-12)
        np.testing.assert_allclose(traced.latitude, latitude, rtol=0, atol=1e-12)

    def test_triaxial_normal_and_broadcast_rise_follow_the_surface_gradient(self):
        radii = np.array([2, 3, 5])
        center = np.array([5, -3, 7])
        shell = Shell(radii, center=center)
        longitude = pi / 4
        latitude = atan(1 / sqrt(2))
        surface = shell.at(longitude, latitude)
        normal = 1 / radii
        normal /= np.linalg.norm(normal)

        np.testing.assert_allclose(surface.point, center + radii / sqrt(3), rtol=0, atol=1e-12)
        np.testing.assert_allclose(surface.normal, normal, rtol=0, atol=1e-12)

        longitudes = np.array([0, longitude])[:, None, None]
        latitudes = np.array([0, latitude, -latitude])[None, :, None]
        rises = np.array([-0.5, 0, 1.75, 2])
        base = shell.at(longitudes, latitudes)
        lifted = shell.at(longitudes, latitudes, rises)

        self.assertEqual(lifted.hit.shape, (2, 3, 4))
        self.assertTrue(lifted.hit.all())
        np.testing.assert_allclose(lifted.point, base.point + rises[:, None] * base.normal, atol=1e-12)
        np.testing.assert_allclose(lifted.normal, np.broadcast_to(base.normal, lifted.point.shape))
        np.testing.assert_allclose(lifted.unit, np.broadcast_to(base.unit, lifted.point.shape))
        np.testing.assert_allclose(lifted.longitude, np.broadcast_to(longitudes, lifted.hit.shape))
        np.testing.assert_allclose(lifted.latitude, np.broadcast_to(latitudes, lifted.hit.shape))

    def test_turned_normals_are_perpendicular_to_surface_tangents(self):
        shell = Shell((2, 3, 5), center=(1, 2, 3), yaw=0.31, pitch=-0.45, roll=0.52)
        longitude = np.array([-0.7, 0.3, 0.8])
        latitude = np.array([-0.25, 0.1, 0.6])
        sample = shell.at(longitude, latitude)
        step = 1e-5

        for lon_step, lat_step in ((step, 0), (0, step)):
            ahead = shell.at(longitude + lon_step, latitude + lat_step).point
            behind = shell.at(longitude - lon_step, latitude - lat_step).point
            tangent = (ahead - behind) / (2 * step)
            np.testing.assert_allclose(np.sum(sample.normal * tangent, axis=-1), 0, rtol=0, atol=1e-9)

        np.testing.assert_allclose(np.linalg.norm(sample.normal, axis=-1), 1, rtol=0, atol=1e-12)
        self.assertTrue(np.all(np.sum(sample.normal * (sample.point - shell.center), axis=-1) > 0))

    def test_trace_broadcasts_screen_rays_and_returns_the_nearest_surface(self):
        shell = Shell((4, 3, 2))
        traced = shell.trace([[-4], [0], [2]], [0, 1.5])

        np.testing.assert_array_equal(traced.hit, [[True, False], [True, True], [True, True]])
        np.testing.assert_allclose(
            traced.point[traced.hit],
            [(-4, 0, 0), (0, 0, 2), (0, 1.5, sqrt(3)), (2, 0, sqrt(3)), (2, 1.5, sqrt(2))],
            rtol=0,
            atol=1e-12,
        )
        np.testing.assert_allclose(traced.normal[0, 0], [-1, 0, 0], rtol=0, atol=1e-12)
        self.assertFalse(shell.at(pi, 0).hit)
        self.assertTrue(shell.at(-pi / 2, 0).hit)

    def test_trace_accepts_tangency_at_the_turned_silhouette(self):
        shell = Shell((5, 3, 2), yaw=pi / 4)
        screen_edge = sqrt((5**2 + 2**2) / 2)
        traced = shell.trace([screen_edge - 1e-6, screen_edge, screen_edge + 1e-6], 0)

        np.testing.assert_array_equal(traced.hit, [True, True, False])
        tangent_depth = (2**2 - 5**2) / (2 * screen_edge)
        np.testing.assert_allclose(traced.point[1], [screen_edge, 0, tangent_depth], rtol=0, atol=1e-7)
        np.testing.assert_allclose(traced.normal[1], [1, 0, 0], rtol=0, atol=1e-7)

    def test_shell_rejects_malformed_radii_center_and_angles(self):
        for overrides in (
            {"radii": (1, 2)},
            {"radii": (1, 2, 0)},
            {"radii": (1, -2, 3)},
            {"radii": (1, nan, 3)},
            {"center": [[1, 2, 3]]},
            {"center": (1, 2, inf)},
            {"yaw": inf},
            {"pitch": nan},
            {"roll": -inf},
        ):
            with self.subTest(**overrides), self.assertRaises(ValueError):
                Shell(**({"radii": (1, 2, 3)} | overrides))

    def test_sampling_rejects_nonfinite_or_incompatible_coordinates(self):
        shell = Shell((2, 3, 5))
        for sample, coordinates in (
            (shell.at, ([0, nan], 0)),
            (shell.at, (0, inf)),
            (shell.at, (0, 0, [0, -inf])),
            (shell.at, ([0, 1], [0, 1, 2])),
            (shell.trace, ([0, nan], 0)),
            (shell.trace, (0, inf)),
            (shell.trace, ([0, 1], [0, 1, 2])),
        ):
            with (
                self.subTest(sample=sample.__name__, coordinates=coordinates),
                self.assertRaises(ValueError),
            ):
                sample(*coordinates)


if __name__ == "__main__":
    unittest.main()

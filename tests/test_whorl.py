from math import atan2, cos, dist, pi, sin, sqrt, tau
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.whorl import Mount, Whorl


class MountTests(unittest.TestCase):
    def test_tilt_preserves_the_rotation_axis_and_spatial_lengths(self):
        mount = Mount((3.0, 4.0, 12.0))
        axis = (-4 / 5, 3 / 5, 0.0)
        self.assertAlmostEqual(dist(mount.at(*axis), axis), 0.0, places=12)
        self.assertAlmostEqual(dist(mount.at(3 / 5, 4 / 5), (36 / 65, 48 / 65, -5 / 13)), 0.0, places=12)
        self.assertAlmostEqual(dist(mount.at(0.0, 0.0, 1.0), (3 / 13, 4 / 13, 12 / 13)), 0.0, places=12)
        first, second = (2.0, -0.5, 4.0), (-1.5, 3.0, 0.25)
        self.assertAlmostEqual(dist(mount.at(*first), mount.at(*second)), dist(first, second), places=12)

    def test_normal_scale_leaves_the_basis_unchanged(self):
        reference = Mount((4.0, -2.0, 1.0))
        for scale in (2.0**-1074, 2.0**1021):
            with self.subTest(scale=scale):
                mount = Mount((4 * scale, -2 * scale, scale))
                for actual, expected in zip(
                    (mount.u, mount.v, mount.n), (reference.u, reference.v, reference.n)
                ):
                    self.assertAlmostEqual(dist(actual, expected), 0.0, places=12)

    def test_both_poles_have_deterministic_bases(self):
        self.assertEqual(Mount((0.0, 0.0, 1.0)).at(2.0, -3.0, 4.0), (2.0, -3.0, 4.0))
        self.assertEqual(Mount((0.0, 0.0, -1.0)).at(2.0, -3.0, 4.0), (2.0, 3.0, -4.0))

    def test_near_the_back_pole_the_axis_still_follows_azimuth(self):
        mount = Mount((3e-10, 4e-10, -1.0))
        axis = (-4 / 5, 3 / 5, 0.0)
        self.assertAlmostEqual(dist(mount.at(*axis), axis), 0.0, places=12)
        self.assertAlmostEqual(dist(mount.at(3 / 5, 4 / 5), (-3 / 5, -4 / 5, -5e-10)), 0.0, places=12)

    def test_subnormal_components_preserve_azimuth_near_the_back_pole(self):
        tiny = 2.0**-1074
        for z in (-1.0, -(2.0**1023)):
            with self.subTest(z=z):
                mount = Mount((tiny, tiny, z))
                self.assertAlmostEqual(dist(mount.u, (0.0, -1.0, 0.0)), 0.0, places=12)
                self.assertAlmostEqual(dist(mount.v, (-1.0, 0.0, 0.0)), 0.0, places=12)

    def test_invalid_normals(self):
        for normal in (
            (0.0, 0.0, 0.0),
            (1.0, 2.0),
            (1.0, 2.0, 3.0, 4.0),
            (1.0, float("nan"), 2.0),
            (float("inf"), 1.0, 2.0),
        ):
            with self.subTest(normal=normal), self.assertRaises(ValueError):
                Mount(normal)


class WhorlTests(unittest.TestCase):
    def test_inextensible_side_profile_with_curvature(self):
        for curl in (-1.6, 0.0, 0.75):
            for angle in (0.12, 0.8, 1.3, 1.57):
                blade = Whorl(1, 8.5, 4.0, sight=0.0, curl=curl).open((0.25, 0.25), angle, steps=17)[0]
                self.assertEqual(len(blade.vein), 18)
                self.assertEqual(len(blade.border), 34)
                self.assertEqual(blade.vein[0], blade.left[0])
                self.assertEqual(blade.vein[-1], blade.right[-1])
                for a, b in zip(blade.vein, blade.vein[1:]):
                    self.assertAlmostEqual(dist(a, b), 0.5)

    def test_centre_camera_and_rear_to_front(self):
        blades = Whorl(8, 19.0, 6.0, radius=2.0, sight=1.0).open((12.0, -7.0), pi * 0.5)
        self.assertEqual([b.depth for b in blades], sorted(b.depth for b in blades))
        self.assertEqual({b.index for b in blades}, set(range(8)))
        for b in blades:
            self.assertAlmostEqual(dist(b.vein[0], (12.0, -7.0)), 2.0)
            self.assertAlmostEqual(dist(b.vein[-1], (12.0, -7.0)), 21.0)
            self.assertEqual(b.pixels(), [(round(x), round(y)) for x, y in b.border])
            self.assertAlmostEqual(0.5 * (b.left[3][0] + b.right[3][0]), b.vein[3][0])

    def test_breeze_moves_tip_and_leaves_origin(self):
        flower = Whorl(12, 21.0, 9.0, sight=0.45, curl=0.94, radius=0.4)
        for a, b in zip(flower.open((1.0, 1.0), 0.21), flower.open((1.0, 1.0), 0.21, sway=4.0)):
            self.assertEqual(a.vein[0], b.vein[0])
            self.assertAlmostEqual(b.vein[-1][0] - a.vein[-1][0], 4.0)
            self.assertAlmostEqual(b.vein[3][0] - a.vein[3][0], 1.0)

    def test_bad_dimensions(self):
        with self.assertRaises(ValueError):
            Whorl(4, 32.0, 1.0, sight=1.1)
        with self.assertRaises(ValueError):
            Whorl(3, 0.0, 1.0)
        with self.assertRaises(ValueError):
            Whorl(3, 3.0, 1.0).open((0.0, 0.0), 0.1, steps=1)

    def test_mounted_curved_profile_preserves_link_length(self):
        # The radial direction is the rotation axis, so the profile lies in the screen plane.
        flower = Whorl(1, 19.5, 4.0, phase=atan2(3.0, -4.0), curl=-1.2, radius=2.0)
        steps = 13
        blade = flower.open((0.25, -0.5), 0.84, steps=steps, mount=Mount((3.0, 4.0, 0.0)))[0]
        self.assertEqual(len(blade.vein), steps + 1)
        for a, b in zip(blade.vein, blade.vein[1:]):
            self.assertAlmostEqual(dist(a, b), flower.length / steps, places=12)

    def test_mounted_depth_is_the_tip_depth_and_facing_is_material(self):
        flower = Whorl(7, 9.0, 4.0, phase=0.2, radius=2.0)
        angle = 0.6
        blades = flower.open((6.0, -2.0), angle, sway=1.8, mount=Mount((3.0, 4.0, 12.0)))
        tip_radius = flower.radius + flower.length * sin(angle)
        tip_height = flower.length * cos(angle)
        azimuths = [flower.phase + i * tau / flower.count for i in range(flower.count)]
        expected_depths = [
            (12 * tip_height - tip_radius * (3 * cos(phi) + 4 * sin(phi))) / 13 for phi in azimuths
        ]
        self.assertEqual(
            [blade.index for blade in blades], sorted(range(flower.count), key=expected_depths.__getitem__)
        )
        for blade in blades:
            with self.subTest(index=blade.index):
                phi = azimuths[blade.index]
                self.assertAlmostEqual(blade.depth, expected_depths[blade.index], places=12)
                self.assertAlmostEqual(dist(blade.facing, (cos(phi), sin(phi))), 0.0, places=12)

    def test_mounted_equal_depths_are_ordered_by_index(self):
        blades = Whorl(8, 19.0, 6.0, phase=0.4).open((0.0, 0.0), 0.61, mount=Mount((0.0, 0.0, 1.0)))
        self.assertEqual(len({blade.depth for blade in blades}), 1)
        self.assertEqual([blade.index for blade in blades], list(range(8)))

    def test_mounted_projection_matches_equivalent_legacy_sight(self):
        dimensions = (6, 12.0, 3.0)
        shape = dict(phase=0.47, curl=-0.52, cup=0.31, radius=1.75)
        root, angle = (6.25, -4.5), 0.73
        motion = dict(sway=-1.25, steps=9)
        flower = Whorl(*dimensions, **shape)
        for sight in (0.0, 0.37, 1.0):
            with self.subTest(sight=sight):
                legacy = Whorl(*dimensions, sight=sight, **shape).open(root, angle, **motion)
                mount = Mount((0.0, -sqrt(1.0 - sight**2), sight))
                mounted = flower.open(root, angle, mount=mount, **motion)
                expected_blades = {blade.index: blade for blade in legacy}
                self.assertEqual({blade.index for blade in mounted}, set(expected_blades))
                for blade in mounted:
                    expected = expected_blades[blade.index]
                    for part in ("left", "vein", "right"):
                        for point, target in zip(
                            getattr(blade, part), getattr(expected, part), strict=True
                        ):
                            self.assertAlmostEqual(
                                dist(point, target), 0.0, places=12, msg=f"{blade.index} {part}"
                            )

    def test_mounted_open_rejects_nonfinite_inputs(self):
        flower = Whorl(1, 4.0, 2.0)
        mount = Mount((3.0, 4.0, 0.0))
        for root, angle, sway in (
            ((float("inf"), 0.0), 0.5, 0.0),
            ((0.0, 0.0), float("nan"), 0.0),
            ((0.0, 0.0), 0.5, float("-inf")),
        ):
            with self.subTest(root=root, angle=angle, sway=sway), self.assertRaises(ValueError):
                flower.open(root, angle, sway=sway, mount=mount)

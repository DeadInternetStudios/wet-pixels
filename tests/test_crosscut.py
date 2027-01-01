"""Check pressure cross sections against geometric fixtures."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.crosscut import resolve, slices
from wet_pixels.marrow import Bark

try:
    import numpy as np
except ImportError:
    np = None


PITCH = 3 / 5


def _view_points(x, altitude, ground):
    # At this pitch, a unit along ground projects to (3/5, 4/5) in y and z.
    return np.stack((x, ground - altitude, (4 / 3) * ground + (3 / 4) * altitude), axis=-1)


@unittest.skipIf(np is None, "Optional crosscut calculations require NumPy")
class CrosscutTests(unittest.TestCase):
    def test_resolve_projects_ground_and_signed_altitude(self):
        y = (-12, -4, 9, 7)
        depth = (-16, 3, 12, 1)
        ground, altitude = resolve(y, depth, pitch=PITCH)
        np.testing.assert_allclose(ground, (-12, 0, 9, 3), rtol=0, atol=1e-12)
        np.testing.assert_allclose(altitude, (0, 4, 0, -4), rtol=0, atol=1e-12)

    def test_ball_matches_direct_distances_on_signed_nonuniform_axes(self):
        center = (-4.2, 2.0, -6.5)
        radius = 1.6
        ball = (*center, radius)
        bark = Bark((1, 1))
        bark.trace((ball, ball))
        self.assertFalse(bark.mask.any())

        x = (-7.3, -5.7, -4.35, -3.6, -2.3, 1.3, 4.9)
        altitude = (-7.0, -5.3, -4.6, -3.8, -2.1, 2.2)
        ground = (-5.0, -3.17, -2.98, -2.6, -1.9, -1.23, 1.35, 5.0)
        g, h, u = np.meshgrid(ground, altitude, x, indexing="ij")
        for thickness in (0.0, 0.55):
            with self.subTest(thickness=thickness):
                # The ball centre projects to ground -2.4. The closest
                # point in each slab is at that coordinate or a slab face.
                closest = np.clip(-2.4, g - thickness / 2, g + thickness / 2)
                offsets = _view_points(u, h, closest) - center
                expected = np.sum(offsets**2, axis=-1) <= radius**2
                actual = slices(bark, x, altitude, ground, pitch=PITCH, thickness=thickness)
                self.assertEqual(actual.dtype, np.dtype(bool))
                np.testing.assert_array_equal(actual, expected)

    def test_tapered_polyline_matches_variable_radius_ball_sweep(self):
        marks = np.array(((-4.4, 1.1, -3.2, 0.75), (2.55, -2.8, 1.35, 1.4), (6.2, 1.45, -1.65, 0.55)))
        x = np.linspace(-6, 8, 22)
        altitude = np.linspace(-4.4, 4.7, 17)
        ground = np.linspace(-3.5, 2.9, 19)
        g, h, u = np.meshgrid(ground, altitude, x, indexing="ij")
        samples = _view_points(u, h, g)
        expected = np.zeros(g.shape, dtype=bool)
        for first, last in zip(marks, marks[1:]):
            travel = last[:3] - first[:3]
            initial_radius = first[3]
            growth = last[3] - initial_radius
            offset = samples - first[:3]
            # Squared distance to the moving centre minus squared radius
            # is convex in path fraction for these spans.
            fraction = np.clip(
                (offset @ travel + initial_radius * growth) / (travel @ travel - growth**2), 0, 1
            )
            remaining = offset - fraction[..., None] * travel
            expected |= np.sum(remaining**2, axis=-1) <= (initial_radius + fraction * growth) ** 2

        cap_offsets = samples[..., None, :] - marks[:, :3]
        cap_hits = np.sum(cap_offsets**2, axis=-1) <= marks[:, 3] ** 2
        self.assertTrue(np.any(expected & ~cap_hits.any(axis=-1)))
        for path in (marks, marks[::-1]):
            with self.subTest(path=path.tolist()):
                bark = Bark((11, 9), origin=(-5, -4))
                bark.trace(path)
                np.testing.assert_array_equal(slices(bark, x, altitude, ground, pitch=PITCH), expected)

    def test_disconnected_spans_leave_gaps_and_slabs_catch_a_thin_branch(self):
        bark = Bark((1, 1))
        bark.trace(((0, -6, -8, 0.5), (4, -6, -8, 0.5), (4, 6, 8, 0.5), (0, 6, 8, 0.5)))
        branch = (0, 0, 0, 0.125)
        bark.trace((branch, branch))
        x = (0, 0.25, 4)
        ground = (-6, -3, -0.25, 0.5, 3, 6)
        planes = slices(bark, x, [0], ground, pitch=PITCH)
        slabs = slices(bark, x, [0], ground, pitch=PITCH, thickness=0.5)

        # The bent path crosses x=0 twice and connects the ends at x=4.
        np.testing.assert_array_equal(planes[:, 0, 0], (True, False, False, False, False, True))
        np.testing.assert_array_equal(planes[:, 0, 2], np.ones(len(ground), dtype=bool))
        np.testing.assert_array_equal(slabs[:, 0, 0], (True, False, True, False, False, True))
        np.testing.assert_array_equal(slabs[:, :, 1:], planes[:, :, 1:])

    def test_ground_intervals_include_contact_at_either_end(self):
        bark = Bark((1, 1))
        ball = (0, 0, 0, 5)
        bark.trace((ball, ball))
        for thickness in (0.0, 1.0):
            with self.subTest(thickness=thickness):
                edge = 3 + thickness / 2
                ground = (np.nextafter(-edge, -np.inf), -edge, 0, edge, np.nextafter(edge, np.inf))
                actual = slices(bark, [0], [0], ground, pitch=PITCH, thickness=thickness)
                np.testing.assert_array_equal(actual[:, 0, 0], (False, True, True, True, False))

    def test_empty_drawing_returns_a_boolean_volume(self):
        empty = slices(Bark((1, 1)), [-3, 2], [1], [-4, 0, 3])
        self.assertEqual(empty.dtype, np.dtype(bool))
        np.testing.assert_array_equal(empty, np.zeros((3, 1, 2), dtype=bool))

    def test_rejects_invalid_coordinates_on_every_axis(self):
        bark = Bark((1, 1))
        axes = {"x": [0], "altitude": [0], "ground": [0]}
        for name in axes:
            for samples in ([], 0, [[0], [1]], [0, 0], [1, 0], [np.nan], [np.inf]):
                with self.subTest(axis=name, samples=samples), self.assertRaises(ValueError):
                    slices(bark, **(axes | {name: samples}))

    def test_rejects_invalid_pitch_thickness_and_drawing(self):
        bark = Bark((1, 1))
        for pitch in (-0.1, 0, 1, 1.1, np.inf, np.nan):
            with self.subTest(pitch=pitch):
                with self.assertRaises(ValueError):
                    resolve([0], [0], pitch=pitch)
                with self.assertRaises(ValueError):
                    slices(bark, [0], [0], [0], pitch=pitch)
        for thickness in (-0.1, -np.inf, np.inf, np.nan):
            with self.subTest(thickness=thickness), self.assertRaises(ValueError):
                slices(bark, [0], [0], [0], thickness=thickness)
        with self.assertRaises(ValueError):
            slices(bark.depth, [0], [0], [0])

"""Check coil measurements and surface normals on small synthetic grids."""

import sys
import unittest
from math import inf, nan, pi, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.spira import Coil, normals

try:
    import numpy as np
except ImportError:
    np = None


class CoilDimensionsTests(unittest.TestCase):
    def test_width_is_the_half_width_for_touching_turns(self):
        self.assertAlmostEqual(Coil(5.0, expansion=4.0).width, 3.0)

    def test_requires_finite_numeric_dimensions(self):
        for field in ("radius", "expansion", "breadth", "pitch"):
            for value in (True, "2", nan, inf, -inf):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    Coil(**({"radius": 5.0} | {field: value}))

    def test_requires_positive_radius_and_breadth_and_expansion_above_one(self):
        for settings in ({"radius": 0.0}, {"radius": -1.0}, {"breadth": 0.0}, {"expansion": 1.0}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                Coil(**({"radius": 5.0} | settings))


@unittest.skipIf(np is None, "Optional coil sampling requires NumPy")
class CoilSamplingTests(unittest.TestCase):
    def test_adjacent_turns_touch_at_each_azimuth_without_pitch(self):
        coil = Coil(5.0, expansion=4.0)
        ages = np.array([0.0, 0.37, 1.15, 4.2, 2.0 * tau])

        inner_ridge = coil.at(ages, pi)
        earlier_outer_ridge = coil.at(ages + tau, 0.0)

        np.testing.assert_allclose(inner_ridge, earlier_outer_ridge, rtol=0.0, atol=1e-12)

    def test_each_earlier_turn_scales_about_the_same_axis_point(self):
        coil = Coil(5.0, expansion=4.0, breadth=0.8, pitch=-0.4)
        ages = np.array([[0.27], [1.4]])
        angles = [0.3, 1.9, 5.1]
        origin = np.array([0.0, 0.0, 2.0])

        turn = coil.at(ages, angles, scale=1.2, camber=0.18)
        earlier_turn = coil.at(ages + tau, angles, scale=1.2, camber=0.18)

        np.testing.assert_allclose(earlier_turn - origin, (turn - origin) / 4.0, rtol=0.0, atol=1e-12)

    def test_breadth_stretches_the_section_and_pitch_offsets_its_centre(self):
        coil = Coil(5.0, expansion=4.0, breadth=1.5, pitch=0.8)

        points = coil.at([[0.0], [tau]], [pi / 2.0, -pi / 2.0])

        expected = [[[5.0, 0.0, 4.5], [5.0, 0.0, -4.5]], [[1.25, 0.0, -1.875], [1.25, 0.0, -4.125]]]
        np.testing.assert_allclose(points, expected, rtol=0.0, atol=1e-12)

    def test_broadcasts_ages_angles_and_per_cell_scale_and_camber(self):
        coil = Coil(17.0, expansion=16.0)

        points = coil.at(
            [[0.0], [pi / 2.0]],
            [0.0, pi / 2.0],
            scale=[[1.0, 0.5], [0.25, 2.0]],
            camber=[[-0.2, 0.4], [0.6, -0.8]],
        )

        expected = [[[32.0, -3.0, 0.0], [17.0, 6.0, 7.5]], [[4.5, -10.375, 0.0], [-6.0, -8.5, 15.0]]]
        np.testing.assert_allclose(points, expected, rtol=0.0, atol=1e-12)

    def test_scalar_sampling_returns_one_xyz_vector(self):
        point = Coil(5.0, expansion=4.0).at(0.0, -pi / 2.0, scale=0.5, camber=-0.25)

        self.assertIsInstance(point, np.ndarray)
        self.assertEqual(point.shape, (3,))
        np.testing.assert_allclose(point, [5.0, -0.75, -1.5], rtol=0.0, atol=1e-12)

    def test_rejects_nonfinite_values_negative_ages_and_negative_scales(self):
        coil = Coil(5.0)
        sample = {"age": 0.0, "around": 0.0}
        for field, value in (("age", -0.5), ("around", nan), ("scale", -0.5), ("camber", inf)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                coil.at(**(sample | {field: [0.0, value]}))

        for field in ("age", "scale"):
            with self.subTest(nonfinite=field), self.assertRaises(ValueError):
                coil.at(**(sample | {field: [0.0, inf]}))

    def test_rejects_incompatible_sample_shapes(self):
        with self.assertRaises(ValueError):
            Coil(5.0).at([0.0, 1.0], [0.0, 1.0, 2.0])


@unittest.skipIf(np is None, "Optional surface normals require NumPy")
class SurfaceNormalsTests(unittest.TestCase):
    def test_coil_normals_are_unit_length_outward_and_join_at_the_seam(self):
        coil = Coil(5.0, expansion=4.0, breadth=1.5, pitch=0.8)
        ages = np.linspace(0.0, tau, 17)[:, None]
        angles = np.linspace(0.0, tau, 25)
        surface = coil.at(ages, angles)
        outward = surface - coil.at(ages, 0.0, scale=0.0)

        normal = normals(surface)

        np.testing.assert_allclose(np.linalg.norm(normal, axis=-1), 1.0, rtol=0.0, atol=1e-12)
        self.assertTrue(np.all(np.sum(normal * outward, axis=-1) > 0.0))
        np.testing.assert_allclose(surface[:, 0], surface[:, -1], rtol=0.0, atol=1e-12)
        np.testing.assert_allclose(normal[:, 0], normal[:, -1], rtol=0.0, atol=1e-12)

    def test_accepts_an_open_grid_without_a_repeated_column(self):
        plane = [[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]], [[0.0, 1.0, 0.0], [1.0, 1.0, 0.0]]]

        np.testing.assert_array_equal(normals(plane, closed=False), np.broadcast_to([0, 0, 1], (2, 2, 3)))

    def test_normal_direction_is_invariant_at_extreme_grid_scales(self):
        plane = np.array([[[0.0, 0.0, 0.0], [1.0, 0.0, 1.0]], [[0.0, 2.0, 1.0], [1.0, 2.0, 2.0]]])
        expected = np.broadcast_to(np.array([-2.0, -1.0, 2.0]) / 3.0, plane.shape)

        for scale in (1e-100, 1e100):
            with self.subTest(scale=scale):
                result = normals(plane * scale, closed=False)
                np.testing.assert_allclose(result, expected, rtol=0.0, atol=1e-12)

    def test_pinched_section_has_zero_normals(self):
        ages = np.array([[0.0], [0.2], [0.4], [0.6]])
        surface = Coil(5.0).at(ages, np.linspace(0.0, tau, 9), scale=[[1.0], [0.0], [1.0], [1.0]])

        normal = normals(surface)

        np.testing.assert_array_equal(normal[1], np.zeros((9, 3)))
        np.testing.assert_allclose(np.linalg.norm(normal[[0, 2, 3]], axis=-1), 1.0, rtol=0.0, atol=1e-12)

    def test_closed_grid_requires_the_opening_column_on_every_row(self):
        surface = Coil(5.0).at([[0.0], [0.2]], np.linspace(0.0, tau, 5))
        surface[-1, -1, 2] += 0.1

        with self.assertRaisesRegex(ValueError, "closing column"):
            normals(surface)

    def test_requires_a_finite_xyz_grid_with_enough_rows_and_columns(self):
        for shape in ((2, 3), (2, 4, 2), (1, 4, 3), (2, 3, 3)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                normals(np.zeros(shape))

        nonfinite = np.zeros((2, 4, 3))
        nonfinite[0, 1, 2] = nan
        with self.assertRaises(ValueError):
            normals(nonfinite)

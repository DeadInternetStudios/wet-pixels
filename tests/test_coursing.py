"""Check positions, seams, and raster measurements on synthetic courses."""

import sys
import unittest
from math import inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.coursing import Course

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional coursing tools require NumPy")
class CourseTests(unittest.TestCase):
    def test_straight_course_broadcasts_positions_and_maps_a_rectangle(self):
        course = Course(((-2, 3), (8, 3)))
        self.assertEqual(course.length, 10)
        np.testing.assert_array_equal(course.at(0), (-2, 3))
        np.testing.assert_array_equal(
            course.at([[0], [2.5], [10]], [-1, 2]),
            [[(-2, 4), (-2, 1)], [(0.5, 4), (0.5, 1)], [(8, 4), (8, 1)]],
        )

        field = course.map((13, 7), -1, 2, origin=(-3, 0))
        y, x = np.indices((7, 13))
        expected = (1 <= x) & (x <= 11) & (1 <= y) & (y <= 4)
        np.testing.assert_array_equal(field.covered, expected)
        np.testing.assert_allclose(field.along[expected], x[expected] - 1, rtol=0, atol=1e-12)
        np.testing.assert_array_equal(field.across[expected], 3 - y[expected])
        np.testing.assert_array_equal(field.tangent[expected, 0], 1)
        np.testing.assert_array_equal(field.tangent[expected, 1], 0)
        self.assertEqual(field.length, 10)

    def test_shaped_course_has_continuous_miters_at_both_joins(self):
        course = Course(((1, 6), (7, 6), (7, 1), (12, 1)))
        self.assertEqual(course.length, 16)
        np.testing.assert_allclose(
            course.at([0, 3, 6, 8.5, 11, 13.5, 16], 1),
            [(1, 5), (3.5, 5), (6, 5), (6, 2.5), (6, 0), (9, 0), (12, 0)],
            rtol=0,
            atol=1e-12,
        )
        joins = np.array([[6], [11]])
        offsets = [-2, 0, 1.5]
        miter = course.at(joins, offsets)
        for delta in (-1e-7, 1e-7):
            np.testing.assert_allclose(course.at(joins + delta, offsets), miter, rtol=0, atol=2e-7)

    def test_corner_has_no_cracks_and_incoming_edge_owns_the_miter(self):
        course = Course(((2, 8), (8, 8), (8, 2)))
        field = course.map((12, 12), -2, 2)
        y, x = np.indices((12, 12))
        horizontal = (2 <= x) & (x <= 10) & (6 <= y) & (y <= 10)
        vertical = (6 <= x) & (x <= 10) & (2 <= y) & (y <= 10)
        np.testing.assert_array_equal(field.covered, horizontal | vertical)

        seam = np.arange(6, 11)
        np.testing.assert_array_equal(field.along[seam, seam], 6)
        np.testing.assert_array_equal(field.across[seam, seam], 8 - seam)
        np.testing.assert_array_equal(field.tangent[seam, seam], [(1, 0)] * 5)
        np.testing.assert_array_equal(field.tangent[7, 8], (0, -1))
        indices, fractions = field.bays(6)
        np.testing.assert_array_equal(indices[seam, seam], 3)
        np.testing.assert_array_equal(fractions[seam, seam], 0)

    def test_mirror_reverses_offsets_and_reflects_tangents(self):
        points = ((-7, -3), (-1, -3), (3, 0), (6, 4), (10, 4))
        course = Course(points)
        mirror = Course((x, -y) for x, y in points)
        along = [0, 4.5, 6, 9.5, 11, 14, 20]
        np.testing.assert_allclose(mirror.at(along, -1.25), course.at(along, 1.25) * (1, -1))

        width, height = 23, 21
        origin = (-8.75, -9.625)
        mirrored_origin = (origin[0], -origin[1] - (height - 1))
        field = course.map((width, height), -1.25, 2.5, origin=origin)
        reflected = mirror.map((width, height), -2.5, 1.25, origin=mirrored_origin)
        covered = reflected.covered
        np.testing.assert_array_equal(covered, field.covered[::-1])
        np.testing.assert_allclose(reflected.along[covered], field.along[::-1][covered], rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            reflected.across[covered], -field.across[::-1][covered], rtol=0, atol=1e-12
        )
        np.testing.assert_allclose(
            reflected.tangent[covered], field.tangent[::-1][covered] * (1, -1), rtol=0, atol=1e-12
        )

    def test_inverse_recovers_covered_pixel_centers_for_shifted_grids(self):
        course = Course(((-7, -3), (-1, -3), (3, 0), (6, 4), (10, 4)))
        for origin in ((-9, -7), (-8.75, -6.125), (0.375, 0.125)):
            with self.subTest(origin=origin):
                field = course.map((23, 17), -1.5, 2.5, origin=origin)
                y, x = np.nonzero(field.covered)
                self.assertGreater(len(x), 25)
                expected = np.column_stack((x, y)) + origin
                actual = course.at(field.along[field.covered], field.across[field.covered])
                np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-11)

    def test_remote_overlap_prefers_nearer_span_and_keeps_first_at_tie(self):
        course = Course(((1, 5), (21, 5), (21, 15), (10, 15), (10, 1)))
        field = course.map((23, 12), -3, 3)
        overlap = ([6, 6, 6, 7], [8, 9, 10, 11])
        np.testing.assert_array_equal(field.covered[overlap], True)
        np.testing.assert_array_equal(field.across[overlap], [-1, -1, 0, -1])
        np.testing.assert_array_equal(field.tangent[overlap], [(1, 0), (1, 0), (0, -1), (0, -1)])
        np.testing.assert_allclose(
            field.along[overlap], [140 / 19, 160 / 19, 50, 41 + 98 / 13], rtol=0, atol=1e-12
        )

    def test_equal_bays_snap_joint_addresses_and_keep_the_final_end(self):
        course = Course(((0, 2), (12, 2)))
        expected_index = [0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 2]
        expected_fraction = [0, 0.25, 0.5, 0.75] * 3 + [1]
        for x in (-1e-12, 0, 1e-12):
            with self.subTest(origin_x=x):
                field = course.map((13, 3), -1, 1, origin=(x, 1))
                np.testing.assert_array_equal(field.covered, True)
                index, fraction = field.bays(3)
                np.testing.assert_array_equal(index, [expected_index] * 3)
                np.testing.assert_allclose(fraction, [expected_fraction] * 3, rtol=0, atol=1e-12)
                np.testing.assert_array_equal(fraction[:, ::4], [[0, 0, 0, 1]] * 3)

    def test_rejects_invalid_guides_and_point_coordinates(self):
        for points in (
            (),
            ((1, 1),),
            ((1, 1, 1), (2, 2, 2)),
            ((1, 1), (1, 1)),
            ((1, 1), (2, inf)),
            ((0, 0), (2, 0), (1, 0)),
            ((0, 0), (2, 0), (1, 1e-7)),
        ):
            with self.subTest(points=points), self.assertRaises(ValueError):
                Course(points)

        course = Course(((0, 0), (6, 0)))
        for along, across in ((-1, 0), (7, 0), (nan, 0), (0, inf), ([0, 1], [1, 2, 3])):
            with self.subTest(along=along, across=across), self.assertRaises(ValueError):
                course.at(along, across)

    def test_rejects_invalid_grid_band_and_bay_counts(self):
        course = Course(((0, 0), (6, 0)))
        for size in ((0, 4), (3, -1), (3.0, 4), (4, True), (5,)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                course.map(size, -1, 1)
        for lower, upper in ((1, 1), (2, 1), (-inf, 1), (0, nan)):
            with self.subTest(lower=lower, upper=upper), self.assertRaises(ValueError):
                course.map((6, 4), lower, upper)
        for origin in ((5,), (nan, 0), (0, inf)):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                course.map((6, 4), -1, 1, origin=origin)
        field = course.map((6, 4), -1, 1)
        for count in (0, -1, 1.5, True):
            with self.subTest(count=count), self.assertRaises(ValueError):
                field.bays(count)

    def test_rejects_bands_that_collapse_or_invert_at_a_miter(self):
        course = Course(((0, 6), (6, 6), (6, 0)))
        self.assertTrue(course.map((8, 8), 0, 5.75).covered.any())
        for upper in (6, 6.25):
            with self.subTest(upper=upper), self.assertRaises(ValueError):
                course.map((8, 8), 0, upper)

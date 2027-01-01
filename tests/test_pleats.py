"""Check pleat coverage, relief, and lighting on synthetic guides."""

import sys
import unittest
from math import sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.pleats import pleat

try:
    import numpy
except ImportError:
    numpy = None


FIRST = ((1, 1, 0), (3, 1, 0))
SECOND = ((1, 3, 0), (3, 3, 0))


@unittest.skipIf(numpy is None, "Optional pleats require NumPy")
class PleatTests(unittest.TestCase):
    def test_rectangle_covers_integer_centers_and_leaves_uncovered_samples_zero(self):
        first = ((1.25, 1, -2), (4, 1, -2))
        second = ((1.25, 3.75, -2), (4, 3.75, -2))

        result = pleat((6, 5), first, second)

        expected_mask = numpy.zeros((5, 6), dtype=bool)
        expected_mask[1:4, 2:5] = True
        expected_height = numpy.zeros((5, 6))
        expected_height[expected_mask] = -2
        expected_normals = numpy.zeros((5, 6, 3))
        expected_normals[expected_mask] = (0, 0, 1)
        numpy.testing.assert_array_equal(result.covered, expected_mask)
        numpy.testing.assert_array_equal(result.height, expected_height)
        numpy.testing.assert_array_equal(result.normals, expected_normals)
        numpy.testing.assert_array_equal(result.exposure((0, 0, 1)), expected_mask)

    def test_rasterization_is_repeatable_and_keeps_inputs_intact(self):
        first = numpy.array(((0.5, 0, 0), (3, 0.5, 1), (4, 1, -1)))
        second = numpy.array(((0, 3, 2), (3, 3.5, 0), (4, 3, 3)))
        light = numpy.array((1.0, -2.0, 3.0))
        reverse = [1]
        original_first = first.copy()
        original_second = second.copy()
        original_light = light.copy()
        first.flags.writeable = False
        second.flags.writeable = False
        light.flags.writeable = False

        initial = pleat((5, 5), first, second, reverse=reverse)
        repeated = pleat((5, 5), first, second, reverse=reverse)

        numpy.testing.assert_array_equal(repeated.covered, initial.covered)
        numpy.testing.assert_array_equal(repeated.height, initial.height)
        numpy.testing.assert_array_equal(repeated.normals, initial.normals)
        numpy.testing.assert_array_equal(repeated.exposure(light), initial.exposure(light))
        numpy.testing.assert_array_equal(first, original_first)
        numpy.testing.assert_array_equal(second, original_second)
        numpy.testing.assert_array_equal(light, original_light)
        self.assertEqual(reverse, [1])

    def test_rejects_invalid_canvas_sizes(self):
        for size in ((0, 5), (5, -1), (True, 5), (5, 4.0), (5,), (5, 5, 5)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                pleat(size, FIRST, SECOND)

    def test_rejects_unmatched_or_nonfinite_guides(self):
        invalid_guides = (
            ((), ()),
            (FIRST[:1], SECOND[:1]),
            (FIRST, (*SECOND, (4, 3, 0))),
            (((1, 1), (3, 1)), ((1, 3), (3, 3))),
            (((1, 1, 0), (3, 1)), SECOND),
            (((1, 1, float("nan")), FIRST[1]), SECOND),
            (FIRST, (SECOND[0], (3, float("inf"), 0))),
        )
        for first, second in invalid_guides:
            with self.subTest(first=first, second=second), self.assertRaises(ValueError):
                pleat((5, 5), first, second)

    def test_rejects_invalid_seam_indices(self):
        for index in (-1, 1, 0.0, False, "0"):
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, "seam index"):
                pleat((5, 5), FIRST, SECOND, reverse=(index,))

    def test_reverse_flips_the_diagonal_without_changing_coverage(self):
        first = ((0, 0, 0), (2, 0, 0))
        second = ((0, 2, 0), (2, 2, 2))

        default = pleat((3, 3), first, second)
        reversed_seam = pleat((3, 3), first, second, reverse=(0,))

        numpy.testing.assert_array_equal(default.covered, numpy.ones((3, 3), dtype=bool))
        numpy.testing.assert_array_equal(reversed_seam.covered, default.covered)
        self.assertEqual(default.height[1, 1], 1)
        self.assertEqual(reversed_seam.height[1, 1], 0)
        numpy.testing.assert_allclose(default.normals[1, 1], (0, -1 / sqrt(2), 1 / sqrt(2)))
        numpy.testing.assert_array_equal(reversed_seam.normals[1, 1], (0, 0, 1))

    def test_overlap_keeps_highest_relief_and_first_face_on_ties(self):
        first = ((0, 0, 0), (4, 0, 4), (0, 0, 8))
        second = ((0, 4, 0), (4, 4, 4), (0, 4, 8))
        expected_height = numpy.tile((8, 7, 6, 5, 4), (5, 1))
        higher_normal = (1 / sqrt(2), 0, 1 / sqrt(2))
        lower_normal = (-1 / sqrt(2), 0, 1 / sqrt(2))
        cases = (
            ("lower face first", first, second, lower_normal),
            ("higher face first", first[::-1], second[::-1], higher_normal),
        )

        for order, first_guide, second_guide, tie_normal in cases:
            with self.subTest(order=order):
                result = pleat((5, 5), first_guide, second_guide)

                numpy.testing.assert_array_equal(result.height, expected_height)
                numpy.testing.assert_allclose(result.normals[2, 3], higher_normal)
                numpy.testing.assert_allclose(result.normals[2, 4], tie_normal)

    def test_clips_geometry_to_the_canvas_edges(self):
        first = ((-1, -1, 0), (4, -1, 5))
        second = ((-1, 3, 0), (4, 3, 5))

        result = pleat((4, 3), first, second)

        numpy.testing.assert_array_equal(result.covered, numpy.ones((3, 4), dtype=bool))
        numpy.testing.assert_allclose(result.height, numpy.tile((1, 2, 3, 4), (3, 1)))

    def test_off_canvas_and_zero_area_faces_deposit_no_samples(self):
        diagonal = ((0, 0, 1), (2, 2, 5))
        off_canvas_first = ((3, 0, 1), (5, 0, 1))
        off_canvas_second = ((3, 2, 1), (5, 2, 1))
        for first, second in ((diagonal, diagonal), (off_canvas_first, off_canvas_second)):
            with self.subTest(first=first, second=second):
                result = pleat((3, 3), first, second)

                self.assertFalse(result.covered.any())
                numpy.testing.assert_array_equal(result.height, 0)
                numpy.testing.assert_array_equal(result.normals, 0)

    def test_exposure_uses_the_normalized_clamped_cosine(self):
        first = ((1, 1, 1), (3, 1, 3))
        second = ((1, 3, 1), (3, 3, 3))
        result = pleat((5, 5), first, second)

        cosine = 1 / sqrt(2)
        responses = (
            ((0, 0, 1), cosine),
            ((0, 0, 1e-300), cosine),
            ((0, 0, 1e300), cosine),
            ((-5, 0, 5), 1),
            ((5, 0, -5), 0),
            ((0, 5, 0), 0),
        )
        for direction, expected in responses:
            with self.subTest(direction=direction):
                response = result.exposure(direction)

                numpy.testing.assert_allclose(response[result.covered], expected)
                self.assertTrue(((0 <= response) & (response <= 1)).all())

    def test_rejects_invalid_light_directions(self):
        result = pleat((5, 5), FIRST, SECOND)
        for direction in ((0, 0, 0), (1, 0), ((1, 0, 0),), (0, float("nan"), 1), (0, 0, float("inf"))):
            with self.subTest(direction=direction), self.assertRaises(ValueError):
                result.exposure(direction)


if __name__ == "__main__":
    unittest.main()

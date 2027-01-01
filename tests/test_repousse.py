"""Check relief heights, normals and light on small numeric planes."""

import sys
import unittest
from math import inf, nan, sqrt, ulp
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.repousse import emboss

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional relief calculations require NumPy")
class RepousseTests(unittest.TestCase):
    def test_uniform_square_builds_height_simultaneously(self):
        plates = np.ones((3, 3), dtype=int)
        # Corners have two neighbours, edges three, and the centre four.
        for presses, corner, edge, centre in ((1, 2, 2, 2), (2, 3, 3.5, 4), (3, 3.75, 4.5, 5.5)):
            with self.subTest(presses=presses):
                relief = emboss(plates, presses=presses, lift=2)
                expected = [[corner, edge, corner], [edge, centre, edge], [corner, edge, corner]]
                np.testing.assert_array_equal(relief.height, expected)

    def test_normals_use_centered_slopes_in_drawing_coordinates(self):
        plates = np.ones((2, 3), dtype=int)
        lift = [[1, 3, 5], [2, 6, 10]]
        relief = emboss(plates, presses=1, lift=lift, steepness=2)

        np.testing.assert_allclose(relief.normal[0, 1], np.array([-4, -6, 1]) / sqrt(53), atol=1e-14)
        np.testing.assert_allclose(relief.normal[1, 1], np.array([-8, 3, 1]) / sqrt(74), atol=1e-14)
        np.testing.assert_allclose(np.linalg.norm(relief.normal, axis=-1), 1, atol=1e-14)

        flat = emboss(plates, presses=1, lift=lift, steepness=0)
        np.testing.assert_array_equal(flat.height, lift)
        np.testing.assert_array_equal(flat.normal, np.broadcast_to([0, 0, 1], flat.normal.shape))

    def test_pins_hold_exact_heights_and_feed_free_neighbours_from_the_first_press(self):
        plates = [[1, 1, 1, 0], [1, 1, 1, 0]]
        fixed = [4, nan, 0, 9]
        lift = [-1, -2, 3, 7]
        for presses, free in ((1, -1), (2, -1.25), (3, -1.3125)):
            with self.subTest(presses=presses):
                relief = emboss(plates, presses=presses, lift=lift, fixed=fixed)
                np.testing.assert_array_equal(relief.height, [[4, free, 0, 0], [4, free, 0, 0]])
                np.testing.assert_array_equal(relief.normal[:, -1], [[0, 0, 0], [0, 0, 0]])

    def test_touching_materials_treat_the_seam_as_board(self):
        for axis in (0, 1):
            with self.subTest(axis=axis):
                shape = (4, 1) if axis == 0 else (1, 4)
                plates = np.array([1, 1, 2, 2]).reshape(shape)
                lift = np.array([4, 8, 12, 16]).reshape(shape)
                relief = emboss(plates, presses=2, lift=lift)
                np.testing.assert_array_equal(relief.height.ravel(), [6, 9, 16, 19])
                normals = relief.normal.reshape(4, 3)
                component = 1 - axis
                np.testing.assert_allclose(normals[1:3, component], [3 / sqrt(10), -19 / sqrt(365)])
                np.testing.assert_array_equal(normals[1:3, axis], [0, 0])

    def test_diagonally_touching_parts_of_one_label_stay_disconnected(self):
        plates = [[7, 0, 7], [0, 7, 0], [7, 0, 7]]
        lift = [[0, 5, 0], [5, -2, 5], [0, 5, 0]]
        relief = emboss(plates, presses=12, lift=lift)
        np.testing.assert_array_equal(relief.height, [[0, 0, 0], [0, -2, 0], [0, 0, 0]])
        np.testing.assert_array_equal(relief.normal[..., :2], np.zeros((3, 3, 2)))
        np.testing.assert_array_equal(relief.normal[..., 2], np.asarray(plates) != 0)

    def test_batched_frames_and_board_edges_do_not_wrap(self):
        plates = np.ones((2, 2, 4, 5), dtype=np.uint8)
        lift = np.zeros(plates.shape)
        lift[1, 0, 0, 0] = 4
        relief = emboss(plates, presses=2, lift=lift)

        expected = np.zeros(plates.shape)
        expected[1, 0, :2, :2] = [[4, 1], [1, 0]]
        np.testing.assert_array_equal(relief.height, expected)
        np.testing.assert_array_equal(relief.labels, plates)
        np.testing.assert_array_equal(relief.normal[1, 0, 0, -1], [0, 0, 1])
        np.testing.assert_array_equal(relief.normal[1, 0, -1, 0], [0, 0, 1])

    def test_light_normalizes_direction_and_floors_only_painted_cells(self):
        relief = emboss([[1, 1, 1, 0]], presses=1, lift=2)
        direction = (5, 0, 0)
        slope = 1 / sqrt(2)
        np.testing.assert_allclose(relief.light(direction, floor=-1), [[-slope, 0, slope, 0]])
        np.testing.assert_allclose(relief.light(direction), [[0, 0, slope, 0]])
        np.testing.assert_allclose(relief.light(direction, floor=0.25), [[0.25, 0.25, slope, 0]])
        np.testing.assert_array_equal(relief.light(direction, floor=1), [[1, 1, 1, 0]])

    def test_light_keeps_the_same_angle_at_both_float_extremes(self):
        relief = emboss([[1]], presses=1)
        for scale in (ulp(0.0), sys.float_info.max):
            with self.subTest(scale=scale):
                self.assertAlmostEqual(relief.light((scale, 0, scale))[0, 0], 1 / sqrt(2), delta=1e-14)

    def test_emboss_rejects_invalid_labels_and_options(self):
        for plates in (1, [1], [[-1]], [[1.0]], [["1"]], [[]], np.zeros((0, 2, 2), dtype=int)):
            with self.subTest(plates=plates), self.assertRaises(ValueError):
                emboss(plates)

        for option, values in (
            ("presses", (False, 0, 1.5, 1025)),
            ("steepness", (-1, 1_000_001, inf, nan)),
            ("lift", (inf, nan, 1_000_000_001, -1_000_000_001, [1, 2, 3])),
            ("fixed", (inf, -inf, 1_000_000_001, -1_000_000_001, [1, 2, 3])),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    emboss([[1, 0]], **{option: value})

    def test_light_rejects_invalid_directions_and_floors(self):
        relief = emboss([[1]])
        for direction in ((0, 0, 0), (1, 2), ((1, 2, 3),), (1, 2, inf), (nan, 2, 3)):
            with self.subTest(direction=direction), self.assertRaises(ValueError):
                relief.light(direction)
        for floor in (-1.01, 1.01, inf, nan):
            with self.subTest(floor=floor), self.assertRaises(ValueError):
                relief.light(floor=floor)

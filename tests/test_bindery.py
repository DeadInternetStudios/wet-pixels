"""Check the minimum-cost contour on small Boolean grids."""

import sys
import unittest
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.bindery import bind

try:
    import numpy as np
except ImportError:
    np = None


def required_faces(shape):
    """List the available endpoints of every face bordering air."""
    height, width = shape.shape
    faces = []
    for row, col in np.ndindex(shape.shape):
        if not shape[row, col]:
            continue
        for y, x in ((row - 1, col), (row + 1, col), (row, col - 1), (row, col + 1)):
            if not (0 <= y < height and 0 <= x < width):
                faces.append({(row, col)})
            elif not shape[y, x]:
                faces.append({(row, col), (y, x)})
    return faces


@unittest.skipIf(np is None, "Optional contour selection requires NumPy")
class BinderyTests(unittest.TestCase):
    def test_minimum_cost_matches_every_possible_cover(self):
        grids = (
            (".",),
            ("#",),
            ("#.#.",),
            ("#", ".", "#", "."),
            ("##.", ".##"),
            ("...", ".#.", "..."),
            ("....", "..#.", ".#..", "...."),
            ("#####", "##.##", "##.##", "#####"),
            ("####", "####", "####", "####"),
        )
        for rows in grids:
            shape = np.array([[pixel == "#" for pixel in row] for row in rows])
            height, width = shape.shape
            pixels = np.arange(shape.size).reshape(shape.shape)
            faces = required_faces(shape)
            endpoints = set().union(*faces)
            covers = []
            for size in range(len(endpoints) + 1):
                for points in combinations(endpoints, size):
                    ink = set(points)
                    if all(ink & face for face in faces):
                        covers.append(points)

            for inside, outside in (
                (4, 5),
                (7, 1),
                (0, 0),
                (np.arange(height)[:, None], np.arange(width)),
                ((pixels * 3) % 7, (pixels * 5 + 2) % 9),
            ):
                with self.subTest(rows=rows, inside=inside, outside=outside):
                    inside_grid = np.broadcast_to(inside, shape.shape)
                    outside_grid = np.broadcast_to(outside, shape.shape)
                    costs = {
                        point: int(inside_grid[point] if shape[point] else outside_grid[point])
                        for point in endpoints
                    }
                    expected = min(sum(costs[point] for point in cover) for cover in covers)
                    border = bind(shape, inside=inside, outside=outside)

                    for mask in (border.inner, border.outer, border.ink):
                        self.assertEqual(mask.shape, shape.shape)
                        self.assertEqual(mask.dtype, np.dtype(bool))
                    self.assertFalse((border.inner & border.outer).any())
                    self.assertFalse((border.inner & ~shape).any())
                    self.assertFalse((border.outer & shape).any())
                    np.testing.assert_array_equal(border.ink, border.inner | border.outer)
                    selected = set(zip(*np.nonzero(border.ink)))
                    self.assertLessEqual(selected, endpoints)
                    self.assertTrue(all(selected & face for face in faces))
                    self.assertEqual(border.cost, sum(costs[point] for point in selected))
                    self.assertEqual(border.cost, expected)

    def test_prefers_inner_ink_at_equal_cost(self):
        shape = np.zeros((3, 3), dtype=bool)
        shape[1, 1] = True
        for inside, outside in ((4, 1), (0, 0)):
            with self.subTest(inside=inside, outside=outside):
                border = bind(shape, inside=inside, outside=outside)
                np.testing.assert_array_equal(border.inner, shape)
                self.assertFalse(border.outer.any())
                self.assertEqual(border.cost, inside)

        default = bind(shape)
        np.testing.assert_array_equal(default.inner, shape)
        self.assertFalse(default.outer.any())
        self.assertEqual(default.cost, 4)

    def test_shared_outside_point_can_make_both_inner_points_cheaper(self):
        shape = np.zeros((4, 4), dtype=bool)
        shape[1, 2] = shape[2, 1] = True
        inside = np.ones(shape.shape, dtype=int)
        inside[1, 2] = 2
        outside = np.zeros(shape.shape, dtype=int)
        outside[0, 2] = outside[1, 1] = 2

        border = bind(shape, inside=inside, outside=outside)

        np.testing.assert_array_equal(border.inner, shape)
        self.assertFalse(border.outer.any())
        self.assertEqual(border.cost, 3)

    def test_protects_costly_points_on_either_side(self):
        shape = np.zeros((3, 3), dtype=bool)
        shape[1, 1] = True
        inside = np.zeros(shape.shape, dtype=np.int64)
        inside[1, 1] = 100

        border = bind(shape, inside=inside, outside=[1, 0, 2])
        self.assertFalse(border.inner.any())
        np.testing.assert_array_equal(border.outer, [[0, 1, 0], [1, 0, 1], [0, 1, 0]])
        self.assertEqual(border.cost, 3)

        border = bind(shape, inside=4, outside=[[100], [1], [1]])
        np.testing.assert_array_equal(border.inner, shape)
        self.assertFalse(border.outer.any())
        self.assertEqual(border.cost, 4)

    def test_boundary_forces_ink_and_total_can_exceed_maximum_pixel_cost(self):
        limit = 2**31 - 1
        border = bind([[True, False, True]], inside=np.uint32(limit), outside=0)
        np.testing.assert_array_equal(border.inner, [[True, False, True]])
        self.assertFalse(border.outer.any())
        self.assertIs(type(border.cost), int)
        self.assertEqual(border.cost, 2 * limit)

    def test_read_only_strided_inputs_match_nested_sequences(self):
        shape = np.zeros((4, 8), dtype=bool)[:, ::-2]
        shape[1, 2] = shape[2, 1] = True
        inside = np.arange(4).reshape(4, 1)[::-1]
        outside = np.array([3, 0, 1, 7])[::-1]
        for array in (shape, inside, outside):
            array.setflags(write=False)
        expected = bind(shape.tolist(), inside=inside.tolist(), outside=outside.tolist())
        actual = bind(shape, inside=inside, outside=outside)
        np.testing.assert_array_equal(actual.inner, expected.inner)
        np.testing.assert_array_equal(actual.outer, expected.outer)
        self.assertEqual(actual.cost, expected.cost)

    def test_rejects_empty_non_boolean_or_non_2d_silhouettes(self):
        for shape in (True, [True], [[[True]]], [[1]], [[0.0]], np.empty((0, 3), dtype=bool)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                bind(shape)

    def test_rejects_invalid_costs_on_either_side(self):
        shape = np.eye(3, dtype=bool)
        invalid_costs = (-1, 1.0, True, "1", np.uint32(2**31), [0, -1, 2], np.zeros((2, 3), dtype=int))
        for side in ("inside", "outside"):
            for cost in invalid_costs:
                with self.subTest(side=side, cost=cost), self.assertRaises(ValueError):
                    bind(shape, **{side: cost})

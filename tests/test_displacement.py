"""Check signed submerged volume against analytic cell integrals."""

import sys
import unittest
from math import inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.displacement import columns

try:
    import numpy as np
except ImportError:
    np = None


TETRAHEDRON_POINTS = [(0, 0, -1), (2, 0, -1), (0, 2, -1), (0, 0, 1)]
TETRAHEDRON_TRIANGLES = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
TETRAHEDRON_SUBMERGED = [[5 / 6, 1 / 6], [1 / 6, 0.0]]


@unittest.skipIf(np is None, "Optional displacement calculations require NumPy")
class ColumnTests(unittest.TestCase):
    def test_partial_cells_and_grid_edges(self):
        points = [
            (0.25, 0.5, -2.0),
            (2.25, 0.5, -2.0),
            (2.25, 1.25, -2.0),
            (0.25, 1.25, -2.0),
            (0.25, 0.5, 1.0),
            (2.25, 0.5, 1.0),
            (2.25, 1.25, 1.0),
            (0.25, 1.25, 1.0),
        ]
        triangles = [
            (0, 2, 1),
            (0, 3, 2),
            (4, 5, 6),
            (4, 6, 7),
            (0, 1, 5),
            (0, 5, 4),
            (1, 2, 6),
            (1, 6, 5),
            (2, 3, 7),
            (2, 7, 6),
            (3, 0, 4),
            (3, 4, 7),
        ]
        field = columns(points, triangles, (3, 2))

        self.assertEqual(field.shape, (2, 3))
        self.assertEqual(field.dtype, np.dtype("float64"))
        np.testing.assert_allclose(field, [[0.75, 1.0, 0.25], [0.375, 0.5, 0.125]], rtol=1e-12, atol=1e-12)

        cropped = columns(points, triangles, (2, 1), origin=(0.5, 0.75))
        np.testing.assert_allclose(cropped, [[1.0, 0.75]], rtol=1e-12, atol=1e-12)

    def test_sloped_face_at_different_water_heights(self):
        # The top face has z = 1 - x - y. At z = 0, a tetrahedron of volume 1/6
        # lies above water in the first cell.
        for water, expected in (
            (-1.0, [[0.0, 0.0], [0.0, 0.0]]),
            (0.0, TETRAHEDRON_SUBMERGED),
            (1.0, [[1.0, 1 / 6], [1 / 6, 0.0]]),
        ):
            with self.subTest(water=water):
                result = columns(TETRAHEDRON_POINTS, TETRAHEDRON_TRIANGLES, (2, 2), water=water)
                np.testing.assert_allclose(result, expected, rtol=1e-12, atol=1e-12)

    def test_reversed_orientation_negates_volume_without_changing_inputs(self):
        points = np.array(TETRAHEDRON_POINTS, dtype=np.float32)
        triangles = np.array(TETRAHEDRON_TRIANGLES, dtype=np.int32)
        reversed_triangles = triangles[:, ::-1]

        result = columns(points, reversed_triangles, (2, 2))

        np.testing.assert_allclose(result, -np.array(TETRAHEDRON_SUBMERGED), rtol=1e-12, atol=1e-12)
        np.testing.assert_array_equal(points, TETRAHEDRON_POINTS)
        np.testing.assert_array_equal(triangles, TETRAHEDRON_TRIANGLES)

    def test_disconnected_solids_in_the_same_columns_add(self):
        points = np.array(TETRAHEDRON_POINTS)
        triangles = np.array(TETRAHEDRON_TRIANGLES)
        stacked_points = np.concatenate((points, points - [0, 0, 3]))
        stacked_triangles = np.concatenate((triangles, triangles + len(points)))

        result = columns(stacked_points, stacked_triangles, (2, 2))

        np.testing.assert_allclose(result, [[11 / 6, 1 / 3], [1 / 3, 0.0]], rtol=1e-12, atol=1e-12)

    def test_translated_grid_with_half_unit_spacing(self):
        offset = (4.5, -3.25, 10.0)
        points = 0.5 * np.array(TETRAHEDRON_POINTS) + offset

        result = columns(points, TETRAHEDRON_TRIANGLES, (2, 2), origin=offset[:2], spacing=0.5, water=10.0)

        np.testing.assert_allclose(result, np.array(TETRAHEDRON_SUBMERGED) / 8, rtol=1e-12, atol=1e-12)

    def test_rejects_invalid_inputs(self):
        valid = {"points": TETRAHEDRON_POINTS, "triangles": TETRAHEDRON_TRIANGLES, "size": (2, 2)}
        invalid = {
            "points": (None, [0, 1, 2], [[0, 1]], [[0, 1, nan]], [[0, 1, -inf]]),
            "triangles": (None, [0, 1, 2], [[0, 1]], [[0.0, 1.0, 2.0]], [[0, 1, -1]], [[0, 1, 4]]),
            "size": (None, (2,), (2, 2, 2), (0, 2), (2, 4097), (2.0, 2)),
            "origin": (None, (0,), (0, 0, 0), (0, nan)),
            "spacing": (None, 0.0, -1.0, inf, nan),
            "water": (None, inf, nan),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    columns(**(valid | {field: value}))

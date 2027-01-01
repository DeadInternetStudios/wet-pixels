"""Verify steady flow and volume balance on synthetic channels."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.headrace import current


@unittest.skipIf(np is None, "Steady channel flow requires NumPy")
class HeadraceTests(unittest.TestCase):
    def test_westward_flow_through_an_uneven_channel(self):
        depth = np.array([[1.0, 3.0, 2.0]])
        source = np.array([[-3.0, 0.0, 3.0]])
        result = current(depth, source, pitch=0.5)

        # The two faces have harmonic depths 1.5 and 2.4.
        np.testing.assert_allclose(np.diff(result.head, axis=1), [[1.0, 0.625]])
        np.testing.assert_allclose(result.east, [[0.0, -3.0, -3.0, 0.0]])
        np.testing.assert_array_equal(result.south, 0.0)
        np.testing.assert_allclose(result.velocity[..., 0], [[-0.75, -0.5, -0.375]])
        np.testing.assert_array_equal(result.velocity[..., 1], 0.0)
        np.testing.assert_allclose(result.divergence(), source, atol=1e-12)

    def test_nonunit_pitch_splits_flow_between_parallel_routes(self):
        source = np.array([[-10.0, 10.0], [0.0, 0.0]])
        result = current(np.ones_like(source), source, pitch=0.5)

        # The top face has resistance 0.5. The three-face detour has resistance 4.5.
        np.testing.assert_allclose(result.head - result.head[0, 0], [[0.0, 4.5], [2.0, 2.5]])
        np.testing.assert_allclose(result.east, [[0.0, -9.0, 0.0], [0.0, -1.0, 0.0]])
        np.testing.assert_allclose(result.south, [[0.0, 0.0], [-1.0, 1.0], [0.0, 0.0]])
        np.testing.assert_allclose(
            result.velocity, [[[-2.25, -0.5], [-2.25, 0.5]], [[-0.25, -0.5], [-0.25, 0.5]]]
        )
        np.testing.assert_allclose(result.divergence(), source, atol=1e-12)

    def test_each_pool_balances_with_diagonal_contact_and_an_isolated_cell(self):
        # Two long channels touch diagonally within the same 2-by-2 coarse cell.
        split = 29
        depth = np.zeros((3, 2 * split))
        depth[0, :split] = 2.0
        depth[1, split:] = 3.0
        depth[2, 0] = 4.0
        source = np.zeros_like(depth)
        source[0, [0, split - 1]] = [-2.0, 2.0]
        source[1, [split, -1]] = [3.0, -3.0]
        result = current(depth, source, tolerance=1e-10)

        east = np.zeros((3, 2 * split + 1))
        east[0, 1:split] = -2.0
        east[1, split + 1 : -1] = 3.0
        np.testing.assert_allclose(result.east, east, atol=1e-8, rtol=0.0)
        np.testing.assert_array_equal(result.south, 0.0)
        np.testing.assert_array_equal(result.velocity[depth == 0.0], 0.0)
        np.testing.assert_array_equal(result.velocity[2, 0], 0.0)
        np.testing.assert_allclose(result.divergence(), source, atol=1e-9, rtol=0.0)

    def test_large_irregular_channel_matches_dense_pressure_solve(self):
        rows, cols = 9, 11
        y, x = np.indices((rows, cols))
        depth = 1.0 + 0.25 * ((2 * y + x) % 7)
        depth[3:6, 4] = 0.0
        depth[6, 7:10] = 0.0
        source = np.zeros_like(depth)
        source[0, 1] = 2.0
        source[7, 10] = -1.5
        source[4, 6] = 0.25
        source[2, 7] = -0.75
        pitch, tolerance = 0.625, 1e-10

        # Assemble the dense graph Laplacian with one pressure reference and fixed dry cells.
        matrix = np.diag((depth.ravel() == 0.0).astype(float))
        matrix[0, 0] = 1.0
        for row, col in np.ndindex(depth.shape):
            for other_row, other_col, scale in ((row, col + 1, 1 / pitch), (row + 1, col, pitch)):
                if other_row >= rows or other_col >= cols:
                    continue
                here, there = depth[row, col], depth[other_row, other_col]
                if here == 0.0 or there == 0.0:
                    continue
                conductance = scale * 2 * here * there / (here + there)
                a, b = row * cols + col, other_row * cols + other_col
                matrix[a, a] += conductance
                matrix[b, b] += conductance
                matrix[a, b] -= conductance
                matrix[b, a] -= conductance
        expected = np.linalg.solve(matrix, source.ravel()).reshape(depth.shape)

        result = current(depth, source, pitch=pitch, tolerance=tolerance)
        wet = depth > 0.0
        np.testing.assert_allclose(result.head[wet] - result.head[0, 0], expected[wet], atol=5e-9, rtol=0)
        np.testing.assert_array_equal(result.east[:, [0, -1]], 0.0)
        np.testing.assert_array_equal(result.south[[0, -1], :], 0.0)
        np.testing.assert_array_equal(result.east[:, 1:-1][~(wet[:, :-1] & wet[:, 1:])], 0.0)
        np.testing.assert_array_equal(result.south[1:-1, :][~(wet[:-1, :] & wet[1:, :])], 0.0)
        relative_error = np.linalg.norm(result.divergence() - source) / np.linalg.norm(source)
        self.assertLessEqual(relative_error, tolerance)
        self.assertAlmostEqual(result.residual, relative_error, delta=1e-14)
        with self.assertRaises(RuntimeError):
            current(depth, source, pitch=pitch, tolerance=tolerance, limit=1)

    def test_no_sources_returns_still_water_and_correct_face_shapes(self):
        for depth in (np.zeros((2, 3)), np.array([[2.0]]), np.array([[1.0, 0.0, 3.0]])):
            with self.subTest(depth=depth):
                result = current(depth, np.zeros_like(depth))
                rows, cols = depth.shape
                np.testing.assert_array_equal(result.head, np.zeros_like(depth))
                np.testing.assert_array_equal(result.east, np.zeros((rows, cols + 1)))
                np.testing.assert_array_equal(result.south, np.zeros((rows + 1, cols)))
                np.testing.assert_array_equal(result.velocity, np.zeros((rows, cols, 2)))
                self.assertEqual(result.iterations, 0)
                self.assertEqual(result.residual, 0.0)

    def test_extreme_rate_and_depth_units_preserve_representable_flow(self):
        for depth, rate in ((1.0, 1e-200), (1.0, 1e200), (1e-200, 1e-200), (1e308, 1e308)):
            with self.subTest(depth=depth, rate=rate):
                result = current(np.full((1, 3), depth), np.array([[rate, 0.0, -rate]]))

                np.testing.assert_allclose(np.diff(result.head, axis=1) / (rate / depth), [[-1.0, -1.0]])
                np.testing.assert_allclose(result.velocity[..., 0] / (rate / depth), [[0.5, 1.0, 0.5]])
                np.testing.assert_allclose(result.east / rate, [[0.0, 1.0, 1.0, 0.0]])
                np.testing.assert_allclose(result.divergence() / rate, [[1.0, 0.0, -1.0]], atol=1e-12)
                self.assertLessEqual(result.residual, 1e-7)

    def test_rejects_sources_on_dry_cells_and_unbalanced_pools(self):
        for depth, source in (
            (np.array([[1.0, 0.0]]), np.array([[1.0, -1.0]])),
            (np.ones((1, 2)), np.array([[1.0, -0.75]])),
            (np.eye(2), np.array([[1.0, 0.0], [0.0, -1.0]])),
        ):
            with self.subTest(depth=depth, source=source), self.assertRaises(ValueError):
                current(depth, source)

    def test_rejects_malformed_arrays_and_solver_options(self):
        depth = np.ones((1, 2))
        source = np.zeros_like(depth)
        for invalid_depth, invalid_source in (
            (depth.ravel(), source.ravel()),
            (np.empty((0, 2)), np.empty((0, 2))),
            (depth, source.T),
            (np.array([[1.0, -1.0]]), source),
            (np.array([[1.0, np.inf]]), source),
            (depth, np.array([[np.nan, 0.0]])),
        ):
            with (
                self.subTest(depth=invalid_depth, source=invalid_source),
                self.assertRaises(ValueError),
            ):
                current(invalid_depth, invalid_source)
        for options in (
            {"pitch": 0.0},
            {"pitch": 1.1},
            {"tolerance": 0.0},
            {"tolerance": 1.0},
            {"limit": 0},
            {"limit": True},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                current(depth, source, **options)

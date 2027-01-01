"""Surface sampling contracts for the Wet Pixels painter."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.paintmesh import grid, sample


@unittest.skipIf(np is None, "Surface tools require numpy")
class SurfaceTests(unittest.TestCase):
    def test_patch(self):
        y, x = np.mgrid[:5, :6]
        v = np.column_stack([x.ravel(), y.ravel(), (1 + x + y * 2).ravel()])
        faces = grid(5, 6)
        self.assertEqual(faces.shape, (40, 3))
        self.assertTrue((grid(5, 6, start=17) - 17 == faces).all())
        out = sample((6, 5), v, faces)
        self.assertTrue((out.weight[1:-1, 1:-1] == 6).all())
        np.testing.assert_allclose(out.depth, 1 + x + y * 2)
        np.testing.assert_allclose(out.attribute(v, faces)[:, :, 0], x)
        np.testing.assert_allclose(out.attribute(v[:, 1], faces), y)
        assert np.all(out.weight[0, 0] == 4)

    def test_nearest(self):
        v = np.array([[0, 1, 3], [2, 1, 3], [1, 3, 3], [0, 1, 1], [2, 1, 1], [1, 3, 4]])
        faces = np.array([[0, 1, 2], [5, 4, 3], [0, 1, 2]])
        out = sample((4, 5), v, faces, probes=False)
        self.assertEqual(list(out.face[:, 1]), [-1, 2, 2, 1, -1])
        np.testing.assert_equal(out.depth[:, 1], [-np.inf, 3.0, 3.0, 4.0, -np.inf])
        self.assertTrue((out.weight[:, 1] == [0, 2, 2, 2, 0]).all())
        self.assertEqual(out.attribute(v[:, 2], faces, empty=-5)[0, 1], -5.0)

    def test_witness(self):
        v = [(0.15, -0.6, 1.0), (0.6, 0.0, 1.0), (0.15, 0.6, 1.0)]
        t = [[0, 1, 2]]
        on = sample((2, 2), v, t)
        self.assertEqual(on.weight[0, 0], 1)
        self.assertAlmostEqual(on.attribute(v, t)[0, 0, 0], 0.34)
        self.assertFalse(sample((2, 2), v, t, probes=False).weight.any())

    def test_occluded_across_batches(self):
        v = [[0, 0, 3], [4, 0, 3], [0, 4, 3], [0, 0, 4], [4, 0, 4], [0, 4, 4]]
        faces = np.array([[3, 4, 5]] + [[0, 1, 2]] * 11500)
        out = sample((6, 6), v, faces)
        self.assertEqual(out.face[1, 2], 0)
        self.assertEqual(out.attribute(v, faces)[1, 1, 2], 4)
        faces[-1] = [5, 4, 3]
        self.assertEqual(sample((6, 6), v, faces).face[1, 2], 11500)

    def test_no_faces(self):
        p = np.zeros((3, 3))
        for t in (np.empty((0, 3), int), [[0, 1, 2]]):
            out = sample((8, 9), p, t)
            self.assertTrue((out.face == -1).all())
            self.assertEqual(out.attribute(p, t).shape, (9, 8, 3))
            self.assertFalse(out.barycentric.any())

    def test_checks(self):
        p = np.zeros((3, 3))
        for t in ([[0, 1, -1]], [[0, 1, 3]], [[0, 1, 2.1]], [[0, 1]]):
            with self.assertRaises(ValueError):
                sample((4, 4), p, t)
        with self.assertRaises(ValueError):
            sample((0, 4), p, [[0, 1, 2]])
        with self.assertRaises(ValueError):
            sample((4, 4), np.full((3, 3), np.nan), [[0, 1, 2]])
        with self.assertRaises(ValueError):
            grid(2, 1)

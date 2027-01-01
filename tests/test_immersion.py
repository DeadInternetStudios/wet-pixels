"""Exact material coordinates where a painted shape pierces the interface."""

import math
import unittest

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.immersion import Glass, split


class Directions(unittest.TestCase):
    def test_limit(self):
        for tilt in (1.0, 0.4, 1.0e-6, 1.0e-30):
            self.assertEqual(Glass(tilt, 1.0).ratio, 1.0)
        self.assertAlmostEqual(Glass(1.0, 1.4).ratio, 1.0 / 1.4)
        self.assertEqual(Glass(1.0).lift(10.0), 0.0)
        lens = Glass(0.4)
        angle = math.acos(0.4)
        underwater = math.asin(math.sin(angle) / 1.333)
        self.assertAlmostEqual(lens.ratio, math.tan(underwater) / math.tan(angle))

    def test_inputs(self):
        for a, b in [(0.0, 1.33), (-0.1, 2.0), (0.1, 0.999), (True, 1.3), (1.2, 2.0), (0.4, float("nan"))]:
            with self.assertRaises(ValueError):
                Glass(a, b)


@unittest.skipIf(np is None, "Surface tools require numpy")
class Interface(unittest.TestCase):
    def test_projection(self):
        lens = Glass(0.411)
        v = np.array([[0, 0, 0], [4, 4, 50], [18, -6, -30.0]])
        for h in (-20.0, 0.0, 12.0):
            p = lens.project(v, height=h, origin=(20.0, 13.0))
            np.testing.assert_equal(p[0], [20.0, 13.0, 0.0])
            for row, pt in zip(v, p):
                self.assertAlmostEqual(pt[1] - 13.0 - lens.lift(h), 0.411 * row[1] - lens.lift(h + row[2]))
        np.testing.assert_equal(lens.project(v, height=1.0e34), lens.project(v, height=100.0))
        np.testing.assert_equal(lens.project(v, height=-1.0e34), lens.project(v, height=-100.0))
        for pts in ([0.0, 3.0], [[1.0, 2.0, float("inf")]], 3):
            with self.assertRaises(ValueError):
                lens.project(pts)

    def test_shared_edge(self):
        v = np.array([[0, 0, -1.0, 0.0], [8, 0, 3.0, 1.0], [8, 8, 3.0, 2.0], [0, 8, -1.0, 1.0]])
        faces = np.array([[0, 1, 2], [0, 2, 3]])
        a, b = split(v, faces)
        self.assertEqual(len(a), 7)
        self.assertEqual(len(b), 6)
        np.testing.assert_equal(a[:4], v)
        np.testing.assert_allclose(a[:, 3], (a[:, 0] + a[:, 1]) / 8.0)
        np.testing.assert_equal(a[4:, 2], 0.0)
        self.assertEqual(np.count_nonzero(a[4:, 1] == 2.0), 1)
        self.verify(a, b, 0.0, 64.0)
        for k in (-3.0, 1.0, -5.0, 3.0):
            x, t = split(v, faces, height=k)
            np.testing.assert_equal(x, v)
            np.testing.assert_equal(t, faces)

    def verify(self, a, b, h, area):
        pts = a[b]
        heights = pts[:, :, 2] + h
        self.assertFalse(np.any((heights.max(axis=1) > 0.0) & (heights.min(axis=1) < 0.0)))
        dx = pts[:, 1, :2] - pts[:, 0, :2]
        dy = pts[:, 2, :2] - pts[:, 0, :2]
        wedge = dx[:, 0] * dy[:, 1] - dx[:, 1] * dy[:, 0]
        self.assertTrue((wedge > 0.0).all())
        self.assertAlmostEqual(0.5 * wedge.sum(), area)

    def test_exact_intersection(self):
        v = [[0, 0, -2], [2, 0, 4], [4, 4, 6]]
        a, b = split(v, [[0, 1, 2]], height=-4.0)
        self.assertEqual(len(a), 4)
        self.assertEqual(len(b), 2)
        self.verify(a, b, -4.0, 4.0)

    def test_empty_and_invalid(self):
        v = np.empty((0, 3))
        t = np.empty((0, 3), dtype=int)
        a, b = split(v, t)
        self.assertEqual(a.shape, b.shape)
        for tri in ([[0, 0, 0]], [1, 1, 2], [[0.0, 2.0, 4.0]]):
            with self.assertRaises(ValueError):
                split(v, tri)
        with self.assertRaises(ValueError):
            split([[0.0, 2.0, 4.0, np.nan]], t)

    def test_piercings(self):
        from wet_pixels.immersion import crossings

        t = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
        tracks = np.zeros((5, 5, 3))
        tracks[:, :, 0] = (9.0 + 2.0 * t)[:, None]
        tracks[:, :, 1] = (3.0 - 9.0 * t)[:, None]
        tracks[:, :, 2] = np.column_stack(
            (2.0 * t - 0.35, 0.25 - t, np.array([-1, 0, 0, 0, 1]), (t - 0.25) ** 2, t)
        )
        rows = crossings(t, tracks)
        self.assertEqual([(a.index, a.rising) for a in rows], [(0, True), (1, False), (2, True)])
        np.testing.assert_allclose([a.time for a in rows], [0.175, 0.25, 0.25])
        np.testing.assert_allclose(rows[0].point, [9.35, 1.425])
        np.testing.assert_allclose(rows[0].velocity, [2.0, -9.0, 2.0])
        for bad in ([1.0, 1.0], [2.0, 4.0, 3.0], [0.0, np.nan]):
            with self.assertRaises(ValueError):
                crossings(bad, tracks[: len(bad)])
        with self.assertRaises(ValueError):
            crossings(t, tracks[:, :, :2])

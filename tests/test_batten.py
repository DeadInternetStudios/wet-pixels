"""Pins, arc lengths and directional stability of stitched panels."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.batten import stretch


@unittest.skipIf(np is None, "Fabric tools require numpy")
class ClothTests(unittest.TestCase):
    def test_batch(self):
        r = np.random.default_rng(42)
        a = r.normal(size=(6, 1, 3))
        b = a + np.array((0.0, 4.0, 11.0))
        wind = np.stack((r.uniform(-1.0, 1.0, size=(1, 18)), np.ones((1, 18)), np.zeros((1, 18))), axis=-1)
        rest = np.linalg.norm(b - a, axis=-1) * r.uniform(1.02, 1.19, size=(1, 18))
        coeff = np.column_stack([np.ones(18), r.uniform(-0.24, 0.24, 18), r.uniform(-0.15, 0.15, 18)])
        panel = stretch(a, b, rest, wind, profile=coeff, segments=12)
        self.assertEqual(panel.points.shape, (6, 18, 13, 3))
        expected = np.broadcast_to(rest[..., None] / 12, (6, 18, 12))
        edge = np.diff(panel.points, axis=-2)
        np.testing.assert_allclose(np.linalg.norm(edge, axis=-1), expected, atol=2.0e-10)
        np.testing.assert_allclose(edge / expected[..., None], panel.tangents, atol=2.0e-10)
        np.testing.assert_equal(panel.points[:, :, 0], np.broadcast_to(a, (6, 18, 3)))
        np.testing.assert_equal(panel.points[:, :, -1], np.broadcast_to(b, (6, 18, 3)))

    def test_flip(self):
        a, b = [0.0, 0.0, 0.0], [8.0, 0.0, 0.0]
        p = stretch(a, b, 10.0, [0.0, 3.0, 0.0])
        q = stretch(a, b, 10.0, [0.0, -3.0, 0.0])
        np.testing.assert_allclose(q.points, p.points * [1.0, -1.0, 1.0])
        np.testing.assert_equal(q.amplitude, p.amplitude)
        self.assertGreater(p.points[7, 1], 2.0)

    def test_taut(self):
        p = stretch([1.0, 2.0, 3.0], [1.0, 2.0, 8.0], 5.0, [1.0, 0.0, 0.0], segments=5)
        np.testing.assert_allclose(p.points[:, 2], np.arange(3.0, 9.0))
        self.assertEqual(float(p.amplitude), 0.0)

    def test_invalid_thread(self):
        base = dict(a=(0, 0, 0), b=(1, 0, 0), length=1.1, normal=(1, 1, 0))
        for kw in [
            dict(a=(0, 0)),
            dict(a=(1, 0, 0)),
            dict(length=0.999),
            dict(length=20),
            dict(normal=(8, 0, 0)),
            dict(profile=(0.0, 0.0)),
            dict(segments=True),
            dict(segments=1),
            dict(profile=(1.0, 0.1), segments=2),
            dict(normal=(0.0, float("nan"), 0.0)),
        ]:
            with self.assertRaises(ValueError):
                stretch(**(base | kw))

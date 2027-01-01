"""Check weighted cell ownership and rim measurements on synthetic sites."""

from math import hypot, sqrt
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ImportError:
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.laguerre import cut


def brute_force(x, y, sites, weights, radius):
    powers = [
        (x - sx) ** 2 + (y - sy) ** 2 - weight for (sx, sy), weight in zip(sites, weights, strict=True)
    ]
    owner = min(range(len(sites)), key=powers.__getitem__)
    ox, oy = sites[owner]
    margin, neighbour, normal = radius, -1, (0, 0)
    for candidate, (sx, sy) in enumerate(sites):
        if candidate == owner:
            continue
        length = hypot(sx - ox, sy - oy)
        nx, ny = (sx - ox) / length, (sy - oy) / length
        shift = (weights[owner] - weights[candidate]) / (2 * length)
        gap = ((sx + ox) / 2 - x) * nx + ((sy + oy) / 2 - y) * ny + shift
        if gap < margin:
            margin, neighbour, normal = gap, candidate, (nx, ny)
    return owner, neighbour, margin, normal


@unittest.skipIf(np is None, "Laguerre cells require NumPy")
class LaguerreTests(unittest.TestCase):
    def test_signed_weights_shift_the_bisector(self):
        result = cut([2.75, 3.0, 3.25], -1, [(0, 0), (4, 0)], weights=[3, -5])

        np.testing.assert_array_equal(result.owner, [0, 0, 1])
        np.testing.assert_array_equal(result.neighbour, [1, 1, 0])
        np.testing.assert_array_equal(result.margin, [0.25, 0, 0.25])
        np.testing.assert_array_equal(result.normal, [[1, 0], [1, 0], [-1, 0]])

    def test_scalar_uses_the_closest_edge_over_the_second_lowest_power(self):
        # The rivals have powers 1 and 4, with edges 0.5 and 0.2 units away.
        result = cut(0, 0, [(0, 0), (1, 0), (0, 10)], weights=[0, 0, 96])

        for field in (result.owner, result.neighbour, result.margin):
            self.assertEqual(field.shape, ())
        self.assertEqual(result.owner.item(), 0)
        self.assertEqual(result.neighbour.item(), 2)
        self.assertAlmostEqual(result.margin.item(), 0.2)
        np.testing.assert_array_equal(result.normal, [0, 1])

    def test_tied_sites_and_edges_follow_site_order(self):
        result = cut(0, 0, [(2, 0), (0, -2), (-2, 0), (0, 2)])

        self.assertEqual(result.owner.item(), 0)
        self.assertEqual(result.neighbour.item(), 1)
        self.assertEqual(result.margin.item(), 0)
        np.testing.assert_allclose(result.normal, [-1 / sqrt(2), -1 / sqrt(2)], rtol=0, atol=1e-12)

    def test_radius_excludes_edges_at_or_beyond_the_cap(self):
        result = cut([0.5, 1, 1.5, 2, 2.5, 3, 4], 0, [(0, 0), (4, 0)], radius=1)

        np.testing.assert_array_equal(result.owner, [0, 0, 0, 0, 1, 1, 1])
        np.testing.assert_array_equal(result.neighbour, [-1, -1, 1, 1, 0, -1, -1])
        np.testing.assert_array_equal(result.margin, [1, 1, 0.5, 0, 0.5, 1, 1])
        np.testing.assert_array_equal(
            result.normal, [[0, 0], [0, 0], [1, 0], [1, 0], [-1, 0], [0, 0], [0, 0]]
        )

    def test_broadcast_grid_matches_all_sites_and_bisectors(self):
        sites = [(-31, -22), (-11, 13), (-4, -7), (3, -5), (9, 14), (25, -14), (26, 16), (40, 22), (-5, 31)]
        weights = [-13.5, 28.5, -56, 37.25, 2.5, 100.25, -8.25, 60.5, 17]
        xs = np.linspace(-36.25, 45.25, 26)
        ys = np.linspace(-41.75, 38.25, 22)
        shape = (len(ys), len(xs))
        for radius in (0.75, 4.75, 23):
            with self.subTest(radius=radius):
                result = cut(xs[None, :], ys[:, None], sites, weights=weights, radius=radius)
                samples = [brute_force(x, y, sites, weights, radius) for y in ys for x in xs]
                owners, neighbours, margins, normals = zip(*samples, strict=True)

                np.testing.assert_array_equal(result.owner, np.asarray(owners).reshape(shape))
                np.testing.assert_array_equal(result.neighbour, np.asarray(neighbours).reshape(shape))
                np.testing.assert_allclose(
                    result.margin, np.asarray(margins).reshape(shape), rtol=0, atol=1e-12
                )
                np.testing.assert_allclose(
                    result.normal, np.asarray(normals).reshape(shape + (2,)), rtol=0, atol=1e-12
                )

    def test_one_site_and_empty_sample_arrays(self):
        result = cut([0, 100], 1, [(3, -2)], radius=2)
        np.testing.assert_array_equal(result.owner, [0, 0])
        np.testing.assert_array_equal(result.neighbour, [-1, -1])
        np.testing.assert_array_equal(result.margin, [2, 2])
        np.testing.assert_array_equal(result.normal, [[0, 0], [0, 0]])

        empty = cut(np.empty((0, 1)), [0, 1, 2], [(3, -2)])
        for field in (empty.owner, empty.neighbour, empty.margin):
            self.assertEqual(field.shape, (0, 3))
        self.assertEqual(empty.normal.shape, (0, 3, 2))

    def test_rejects_bad_sites_weights_samples_and_radii(self):
        valid = dict(x=0, y=0, sites=[(0, 0), (1, 0)])
        for field, values in (
            ("sites", ([], [0, 1], [(0, 1, 2)], [(0, 0), (0, 0)], [(0, np.nan)], [(np.inf, 0)])),
            ("weights", (3, [0], [[0, 1]], [0, np.inf], [np.nan, 0])),
            ("x", (np.inf, np.nan)),
            ("y", ([0, np.nan],)),
            ("radius", (0, -1, np.inf, np.nan)),
        ):
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    cut(**(valid | {field: value}))
        with self.assertRaises(ValueError):
            cut([0, 1], [0, 1, 2], valid["sites"])

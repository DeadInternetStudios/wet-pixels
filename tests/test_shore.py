"""Verify subpixel shore contours and their nearest projections."""

import unittest

try:
    import numpy as np
except ImportError:
    np = None

if np is not None:
    from wet_pixels.shore import pull


@unittest.skipIf(np is None, "Shore geometry requires NumPy")
class ShoreTests(unittest.TestCase):
    def test_sloped_open_path_and_projection_in_physical_units(self):
        y, x = np.indices((6, 5))
        values = 2 * x + y - 5.5
        start = np.array([2.75, 0])
        end = np.array([0.25, 5])
        for pitch in (0.6, 1, 2.5):
            with self.subTest(pitch=pitch):
                result = pull(values, pitch=pitch)
                self.assertEqual(len(result.paths), 1)
                path = result.paths[0]
                self.assertFalse(path.closed)
                np.testing.assert_allclose(path.xy[[0, -1]], [start, end])
                np.testing.assert_allclose(2 * path.xy[:, 0] + path.xy[:, 1], 5.5)

                physical_scale = np.array([1, 1 / pitch])
                np.testing.assert_allclose(
                    path.s, np.linalg.norm((path.xy - start) * physical_scale, axis=1)
                )
                gradient = np.array([2, pitch])
                inward = gradient / np.linalg.norm(gradient)
                for px, py in ((1, 2), (3, 3), (2, 1)):
                    distance = values[py, px] / np.linalg.norm(gradient)
                    foot = np.array([px, py]) - distance * inward / physical_scale
                    self.assertEqual(result.owner[py, px], 0)
                    self.assertAlmostEqual(result.distance[py, px], distance)
                    self.assertAlmostEqual(
                        result.station[py, px], np.linalg.norm((foot - start) * physical_scale)
                    )
                    np.testing.assert_allclose(result.normal[py, px], inward)
                    np.testing.assert_allclose(result.foot[py, px], foot)

                np.testing.assert_allclose(result.foot[[0, 5], [4, 0]], [start, end])
                np.testing.assert_allclose(result.distance[[0, 5], [4, 0]], [1.25, -0.25])
                np.testing.assert_allclose(result.station[[0, 5], [4, 0]], [0, path.s[-1]])

    def test_closed_paths_orient_outer_boundary_and_hole_inward(self):
        values = np.full((18, 22), -1)
        values[2:16, 3:20] = 1
        values[6:12, 8:15] = -1
        result = pull(values)
        self.assertIsInstance(result.paths, tuple)
        self.assertEqual(len(result.paths), 2)

        areas = []
        for path in result.paths:
            self.assertTrue(path.closed)
            np.testing.assert_array_equal(path.xy[0], path.xy[-1])
            self.assertEqual(path.s[0], 0)
            steps = np.linalg.norm(np.diff(path.xy, axis=0), axis=1)
            self.assertTrue((steps > 0).all())
            np.testing.assert_allclose(np.diff(path.s), steps)
            x, y = path.xy.T
            areas.append(np.sum(x[:-1] * y[1:] - y[:-1] * x[1:]) / 2)

        outer, hole = np.argsort(areas)
        self.assertLess(areas[outer], 0)
        self.assertGreater(areas[hole], 0)
        np.testing.assert_array_equal(result.owner[[2, 5, 6], 11], [outer, hole, hole])
        np.testing.assert_allclose(result.distance[[2, 5, 6], 11], [0.5, 0.5, -0.5])
        np.testing.assert_allclose(result.foot[[2, 5, 6], 11], [[11, 1.5], [11, 5.5], [11, 5.5]])
        np.testing.assert_allclose(result.normal[[2, 5, 6], 11], [[0, 1], [0, -1], [0, -1]])

    def test_asymptotic_saddle_decider_and_exact_tie(self):
        separated = (("top", "left"), ("bottom", "right"))
        connected = (("top", "right"), ("bottom", "left"))
        cases = (
            ([[8, -3], [-3, 1]], separated),
            ([[3, -8], [-1, 3]], connected),
            ([[8, -4], [-2, 1]], separated),
        )
        reflected_side = {"left": "right", "right": "left", "top": "top", "bottom": "bottom"}

        def edge(point):
            x, y = point
            boundaries = (("top", y), ("right", 1 - x), ("bottom", 1 - y), ("left", x))
            return next(name for name, distance in boundaries if distance == 0)

        for values, expected_pairs in cases:
            for reflected in (False, True):
                with self.subTest(values=values, reflected=reflected):
                    image = np.array(values)
                    if reflected:
                        image = image[:, ::-1]
                    result = pull(image)
                    self.assertEqual(len(result.paths), 2)
                    self.assertTrue(all(not path.closed for path in result.paths))
                    pairs = {frozenset(edge(point) for point in path.xy[[0, -1]]) for path in result.paths}
                    expected = {
                        frozenset(reflected_side[side] if reflected else side for side in pair)
                        for pair in expected_pairs
                    }
                    self.assertEqual(pairs, expected)

    def test_radius_excludes_points_exactly_on_its_boundary(self):
        y, x = np.indices((6, 4))
        result = pull(y - 2.5, radius=0.75, pitch=2)
        np.testing.assert_array_equal(
            result.distance, np.broadcast_to([[-0.75], [-0.75], [-0.25], [0.25], [0.75], [0.75]], y.shape)
        )
        active = (y == 2) | (y == 3)
        np.testing.assert_array_equal(result.owner, np.where(active, 0, -1))
        np.testing.assert_array_equal(result.station, np.where(active, 3 - x, 0))
        np.testing.assert_array_equal(result.foot[..., 0], np.where(active, x, 0))
        np.testing.assert_array_equal(result.foot[..., 1], np.where(active, 2.5, 0))
        np.testing.assert_array_equal(result.normal[..., 0], np.zeros_like(y))
        np.testing.assert_array_equal(result.normal[..., 1], active)

    def test_uniform_inside_and_outside_fields(self):
        shape = (4, 3)
        for sign in (-1, 1):
            with self.subTest(sign=sign):
                result = pull(np.full(shape, sign))
                self.assertEqual(result.paths, ())
                np.testing.assert_array_equal(result.distance, np.full(shape, sign * 12))
                np.testing.assert_array_equal(result.owner, np.full(shape, -1))
                np.testing.assert_array_equal(result.station, np.zeros(shape))
                np.testing.assert_array_equal(result.normal, np.zeros((*shape, 2)))
                np.testing.assert_array_equal(result.foot, np.zeros((*shape, 2)))

    def test_nearest_projection_matches_exhaustive_segment_search(self):
        values = np.random.default_rng(42).uniform(-1, 1, (7, 8))
        pitch, radius = 1.7, 0.7
        result = pull(values, pitch=pitch, radius=radius)
        scale = np.array([1, 1 / pitch])
        starts = np.concatenate([path.xy[:-1] for path in result.paths]) * scale
        ends = np.concatenate([path.xy[1:] for path in result.paths]) * scale
        segments = ends - starts
        lengths = np.linalg.norm(segments, axis=1)
        y, x = np.indices(values.shape)
        pixels = np.column_stack((x.ravel(), y.ravel())) * scale
        offsets = pixels[:, None] - starts
        fractions = np.clip(np.sum(offsets * segments, axis=2) / lengths**2, 0, 1)
        feet = starts + fractions[..., None] * segments
        distances = np.linalg.norm(pixels[:, None] - feet, axis=2)

        minimum = distances.min(axis=1)
        active = minimum < radius
        self.assertTrue(active.any() and (~active).any())
        expected_distance = np.where(values.ravel() >= 0, 1, -1) * np.minimum(minimum, radius)
        np.testing.assert_allclose(result.distance.ravel(), expected_distance)
        np.testing.assert_array_equal(result.owner.ravel()[~active], -1)

        nearest = np.isclose(distances, minimum[:, None], rtol=0, atol=1e-12)
        owners = np.repeat(np.arange(len(result.paths)), [len(path.xy) - 1 for path in result.paths])
        chosen_owner = result.owner.ravel()[:, None] == owners
        self.assertTrue((nearest & chosen_owner).any(axis=1)[active].all())

        pixels_with_unique_segment = np.flatnonzero(active & (nearest.sum(axis=1) == 1))
        self.assertGreater(len(pixels_with_unique_segment), 10)
        selected = nearest[pixels_with_unique_segment].argmax(axis=1)
        stations = np.concatenate([path.s[:-1] for path in result.paths])
        normals = np.column_stack((segments[:, 1], -segments[:, 0])) / lengths[:, None]
        np.testing.assert_allclose(
            result.foot.reshape(-1, 2)[pixels_with_unique_segment],
            feet[pixels_with_unique_segment, selected] / scale,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            result.station.ravel()[pixels_with_unique_segment],
            stations[selected] + fractions[pixels_with_unique_segment, selected] * lengths[selected],
            atol=1e-12,
        )
        np.testing.assert_allclose(
            result.normal.reshape(-1, 2)[pixels_with_unique_segment], normals[selected], atol=1e-12
        )

    def test_invalid_images_and_parameters_raise_value_error(self):
        images = {
            "scalar": 1,
            "vector": np.ones(3),
            "single row": np.ones((1, 3)),
            "single column": np.ones((3, 1)),
            "three dimensional": np.ones((3, 3, 1)),
            "nan": [[-1, 1], [np.nan, 1]],
            "infinite": [[-1, 1], [-np.inf, 1]],
            "complex": [[-1, 1], [1j, 1]],
            "nonnumeric": [["negative", "positive"], ["positive", "negative"]],
        }
        for name, values in images.items():
            with self.subTest(image=name), self.assertRaises(ValueError):
                pull(values)
        for parameter in ("pitch", "radius"):
            for value in (0, -1, np.inf, np.nan, 1j, [1, 2], "invalid"):
                with self.subTest(parameter=parameter, value=value), self.assertRaises(ValueError):
                    pull(np.ones((2, 2)), **{parameter: value})

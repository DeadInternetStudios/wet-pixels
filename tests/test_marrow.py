"""Check pressure stroke geometry and material coordinates with synthetic paths."""

import sys
import unittest
from math import pi, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.marrow import Bark

try:
    import numpy as np
except ImportError:
    np = None


MAPS = ("depth", "stroke", "segment", "fraction", "station", "radius", "normal")
STRAIGHT = ((3, 3, 2, 2), (7, 3, 2, 2))
TOLERANCE = 1e-12


@unittest.skipIf(np is None, "Optional marrow calculations require NumPy")
class BarkTests(unittest.TestCase):
    def test_cylinder_and_caps_match_closest_centers(self):
        bark = Bark((11, 7))
        self.assertEqual(bark.trace(STRAIGHT), 0)
        y, x = np.indices((7, 11))
        center = np.clip(x, 3, 7)
        room = 4 - (x - center) ** 2 - (y - 3) ** 2
        hit = room >= 0
        front = np.sqrt(room[hit])

        np.testing.assert_array_equal(bark.mask, hit)
        np.testing.assert_array_equal(bark.stroke, np.where(hit, 0, -1))
        np.testing.assert_array_equal(bark.depth[~hit], -np.inf)
        np.testing.assert_allclose(bark.depth[hit], 2 + front, rtol=0, atol=TOLERANCE)
        np.testing.assert_array_equal(bark.station[hit], center[hit] - 3)
        np.testing.assert_array_equal(bark.fraction[hit], (center[hit] - 3) / 4)
        np.testing.assert_array_equal(bark.segment[hit], 0)
        np.testing.assert_array_equal(bark.radius[hit], 2)
        expected = np.column_stack(((x - center)[hit], y[hit] - 3, front)) / 2
        np.testing.assert_allclose(bark.normal[hit], expected, rtol=0, atol=TOLERANCE)

    def test_origin_crop_preserves_world_coordinates_and_off_canvas_station(self):
        outside = ((-100, -20, 0, 1), (-90, -20, 0, 1))
        points = ((-11, -7, 0, 1), (-6, -7, 0, 1), (2, -7, 6, 1))
        full = Bark((18, 8), origin=(-13, -10))
        crop = Bark((3, 4), origin=(-3, -8))
        for bark in (full, crop):
            self.assertEqual(bark.trace(outside), 0)
            self.assertFalse(bark.mask.any())
            self.assertEqual(bark.trace(points), 1)

        for name in MAPS:
            np.testing.assert_array_equal(getattr(crop, name), getattr(full, name)[2:6, 10:13])
        pixel = (1, 1)
        self.assertEqual(crop.stroke[pixel], 1)
        self.assertEqual(crop.segment[pixel], 1)
        self.assertAlmostEqual(crop.depth[pixel], 17 / 4)
        self.assertAlmostEqual(crop.fraction[pixel], 23 / 40)
        self.assertAlmostEqual(crop.station[pixel], 5 + 10 * 23 / 40)
        np.testing.assert_allclose(crop.normal[pixel], (-0.6, 0, 0.8), rtol=0, atol=TOLERANCE)

    def test_tied_and_occluded_strokes_leave_first_material_visible(self):
        bark = Bark((7, 5))
        first = ((0, 2, 1, 2), (6, 2, 1, 2))
        self.assertEqual(bark.trace(first), 0)
        original = {name: getattr(bark, name).copy() for name in MAPS}
        self.assertEqual(bark.trace(first[::-1]), 1)
        self.assertEqual(bark.trace(((2, 0, -1, 1), (2, 4, -1, 1))), 2)
        for name, old in original.items():
            np.testing.assert_array_equal(getattr(bark, name), old)

        self.assertEqual(bark.trace(((2, 0, 4, 1), (2, 4, 4, 1))), 3)
        pixel = (2, 2)
        self.assertEqual(bark.stroke[pixel], 3)
        self.assertEqual(bark.depth[pixel], 5)
        self.assertEqual(bark.fraction[pixel], 0.5)
        self.assertEqual(bark.station[pixel], 2)
        self.assertEqual(bark.radius[pixel], 1)
        np.testing.assert_array_equal(bark.normal[pixel], (0, 0, 1))
        outside = bark.stroke != 3
        for name, old in original.items():
            np.testing.assert_array_equal(getattr(bark, name)[outside], old[outside])

    def test_nested_and_coincident_balls_keep_outer_sphere_metadata(self):
        inner = (2, 2, 1, 1)
        outer = (3, 2, 2, 3)
        y, x = np.indices((7, 8))
        room = 9 - (x - 3) ** 2 - (y - 2) ** 2
        hit = room >= 0
        cases = ((inner, outer, 1), (outer, inner, 0), ((3, 2, 2, 1), outer, 1), (outer, outer, 0))
        for first, last, fraction in cases:
            with self.subTest(first=first, last=last):
                bark = Bark((8, 7))
                bark.trace((first, last))
                np.testing.assert_array_equal(bark.mask, hit)
                np.testing.assert_allclose(bark.depth[hit], 2 + np.sqrt(room[hit]), rtol=0, atol=TOLERANCE)
                np.testing.assert_array_equal(bark.fraction[hit], fraction)
                np.testing.assert_array_equal(bark.radius[hit], 3)
                distance = np.linalg.norm(np.subtract(last[:3], first[:3]))
                np.testing.assert_allclose(bark.station[hit], fraction * distance, rtol=0, atol=TOLERANCE)

    def test_taper_keeps_exact_projected_tangency_in_both_directions(self):
        points = ((0, 0, 2, 2), (15, 0, 3, 11))
        # At one third of the path the projected centre is (5, 0) and the
        # radius is 5. The common outer tangent touches it at (2, 4).
        for marks, fraction in ((points, 1 / 3), (points[::-1], 2 / 3)):
            with self.subTest(marks=marks):
                bark = Bark((1, 3), origin=(2, 3))
                bark.trace(marks)
                np.testing.assert_array_equal(bark.mask[:, 0], (True, True, False))
                self.assertAlmostEqual(bark.depth[1, 0], 7 / 3)
                self.assertAlmostEqual(bark.fraction[1, 0], fraction)
                self.assertAlmostEqual(bark.station[1, 0], fraction * sqrt(226))
                self.assertAlmostEqual(bark.radius[1, 0], 5)
                np.testing.assert_allclose(bark.normal[1, 0], (-0.6, 0.8, 0), rtol=0, atol=TOLERANCE)

    def test_internally_tangent_projections_keep_a_sloping_front(self):
        points = ((0, 0, 2, 4), (4, 0, -1, 8))
        for marks, edge_fraction, middle_fraction in ((points, 0, 7 / 18), (points[::-1], 1, 11 / 18)):
            with self.subTest(marks=marks):
                bark = Bark((6, 1), origin=(-5, 0))
                bark.trace(marks)
                np.testing.assert_array_equal(bark.mask[0], (False, True, True, True, True, True))
                self.assertEqual(bark.depth[0, 1], 2)
                self.assertEqual(bark.fraction[0, 1], edge_fraction)
                self.assertAlmostEqual(bark.depth[0, 5], 37 / 6)
                self.assertAlmostEqual(bark.fraction[0, 5], middle_fraction)
                np.testing.assert_allclose(bark.normal[0, 5], (-0.28, 0, 0.96), rtol=0, atol=TOLERANCE)

    def test_near_silhouette_the_front_fold_keeps_its_own_station(self):
        edge = 2 - 2**-24
        paths = ((-4, -4), (4, -4), (4, 6), (-4, 0))
        bark = Bark((1, 1))
        bark.trace([(x, -edge, z, 2) for x, z in paths])
        # Intersect the sampled y-plane first. It leaves a capsule of this
        # radius in x-z, and the final link has run 8 and rise 6.
        section = sqrt(4 - edge**2)
        fraction = (4 - 0.6 * section) / 8
        self.assertEqual(bark.segment[0, 0], 2)
        self.assertAlmostEqual(bark.depth[0, 0], 3 + 1.25 * section, places=11)
        self.assertAlmostEqual(bark.fraction[0, 0], fraction, places=11)
        self.assertAlmostEqual(bark.station[0, 0], 18 + 10 * fraction, places=11)
        np.testing.assert_allclose(
            bark.normal[0, 0], (-0.3 * section, edge / 2, 0.4 * section), rtol=0, atol=TOLERANCE
        )

        outside = Bark((1, 1))
        outside.trace([(x, -2 - 2**-24, z, 2) for x, z in paths])
        self.assertFalse(outside.mask[0, 0])
        self.assertEqual(outside.depth[0, 0], -np.inf)

    def test_depth_lies_between_sampled_and_expanded_ball_sweeps(self):
        paths = (
            ((-4.45, -1.7, -0.8, 1.3), (0.5, -0.2, 2.4, 2.1), (5.1, 2.3, -1.7, 0.95)),
            ((-2.35, 3.8, 2.2, 0.85), (1.2, 1.15, 0, 2.8), (2.65, -2.6, 0.97, 1.6)),
        )
        bark = Bark((13, 11), origin=(-5, -4))
        y, x = np.indices(bark.depth.shape)
        x += bark.origin[0]
        y += bark.origin[1]
        lower = np.full_like(bark.depth, -np.inf)
        upper = np.full_like(bark.depth, -np.inf)
        intervals = 1024
        fractions = np.linspace(0, 1, intervals + 1)[:, None]
        for path in paths:
            bark.trace(path)
            for a, b in zip(path[:-1], path[1:], strict=True):
                delta = np.subtract(b, a)
                cx, cy, cz, r = (a + fractions * delta).T[:, :, None, None]
                distance_squared = (x - cx) ** 2 + (y - cy) ** 2
                # Expand each sampled ball enough to contain all balls
                # up to half a sample interval away in either direction.
                padding = (np.linalg.norm(delta[:3]) + abs(delta[3])) / (2 * intervals)
                for bound, extra in ((lower, 0), (upper, padding)):
                    room = (r + extra) ** 2 - distance_squared
                    front = np.where(room >= 0, cz + np.sqrt(np.maximum(room, 0)), -np.inf)
                    np.maximum(bound, front.max(axis=0), out=bound)

        hit = bark.mask
        np.testing.assert_array_equal(hit, np.isfinite(lower))
        np.testing.assert_array_equal(hit, np.isfinite(upper))
        self.assertEqual(set(bark.stroke[hit]), {0, 1})
        self.assertTrue(np.all(bark.depth[hit] >= lower[hit] - TOLERANCE))
        self.assertTrue(np.all(bark.depth[hit] <= upper[hit] + TOLERANCE))
        np.testing.assert_allclose(np.linalg.norm(bark.normal[hit], axis=1), 1, rtol=0, atol=TOLERANCE)

        for number, path in enumerate(map(np.array, paths)):
            visible = bark.stroke == number
            segment = bark.segment[visible]
            fraction = bark.fraction[visible]
            surface = np.column_stack((x[visible], y[visible], bark.depth[visible]))
            normal = bark.normal[visible]
            start, end = path[segment], path[segment + 1]
            ball = start + fraction[:, None] * (end - start)
            lengths = np.linalg.norm(np.diff(path[:, :3], axis=0), axis=1)
            stations = np.r_[0.0, np.cumsum(lengths)]
            self.assertTrue(np.all((fraction >= 0) & (fraction <= 1)))
            np.testing.assert_allclose(
                bark.station[visible],
                stations[segment] + fraction * lengths[segment],
                rtol=0,
                atol=TOLERANCE,
            )
            np.testing.assert_allclose(bark.radius[visible], ball[:, 3], rtol=0, atol=TOLERANCE)
            np.testing.assert_allclose(
                surface, ball[:, :3] + ball[:, 3, None] * normal, rtol=0, atol=TOLERANCE
            )
            self.assertTrue(np.all(normal[:, 2] >= -TOLERANCE))
            # The plane at the reported hit supports the entire winning
            # span if both endpoint balls lie behind it.
            for endpoint in (start, end):
                support = np.sum((endpoint[:, :3] - surface) * normal, axis=1) + endpoint[:, 3]
                self.assertTrue(np.all(support <= TOLERANCE))

    def test_wrap_keeps_front_angle_and_extends_station_to_cap_tips(self):
        bark = Bark((11, 7))
        number = bark.trace(STRAIGHT)
        station, angle, tangent = bark.wrap(number)
        y, x = np.nonzero(bark.stroke == number)
        np.testing.assert_allclose(station, x - 3, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(tangent, np.broadcast_to((1, 0, 0), (len(x), 3)), rtol=0, atol=TOLERANCE)
        self.assertEqual((station.min(), station.max()), (-2, 6))
        for row, expected in ((2, pi / 6), (3, 0), (4, -pi / 6)):
            np.testing.assert_allclose(angle[(x == 5) & (y == row)], [expected], rtol=0, atol=TOLERANCE)

    def test_wrap_rejects_missing_paths_and_degenerate_frames(self):
        bark = Bark((11, 7))
        with self.assertRaises(ValueError):
            bark.wrap(0)
        number = bark.trace(STRAIGHT)
        with self.assertRaises(ValueError):
            bark.wrap(number, side=(1, 0, 0))
        coincident = bark.trace((STRAIGHT[0], STRAIGHT[0]))
        with self.assertRaises(ValueError):
            bark.wrap(coincident)

    def test_rejects_invalid_canvas_size_and_origin(self):
        for size in ((2,), (2, 3, 4), (0, 3), (-2, 3), (2.0, 3), (True, 3)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                Bark(size)
        for origin in ((0,), (0, 0, 0), (0, 1.5), (False, 0)):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                Bark((2, 3), origin=origin)

    def test_rejects_invalid_marks_without_reserving_a_stroke(self):
        bark = Bark((11, 7))
        valid = STRAIGHT[0]
        cases = (
            (),
            (valid,),
            ((0, 0, 0), (1, 1, 1)),
            (valid, (1, 1, 1, 0)),
            (valid, (1, 1, 1, -1)),
            (valid, (1, 1, np.inf, 1)),
            (valid, (1, 1, 1, np.nan)),
        )
        for marks in cases:
            with self.subTest(marks=marks), self.assertRaises(ValueError):
                bark.trace(marks)
        self.assertFalse(bark.mask.any())
        self.assertEqual(bark.trace(STRAIGHT), 0)

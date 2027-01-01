"""Check overhead pressure projection and coating visibility with synthetic geometry."""

import sys
import unittest
from math import sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.crosscut import coating, overhead
from wet_pixels.marrow import Bark

try:
    import numpy as np
except ImportError:
    np = None


PITCH = 3 / 5
TOLERANCE = 1e-12


def _height_bark(heights, *, origin=(0, 0)):
    heights = np.asarray(heights, dtype=float)
    bark = Bark(heights.shape[::-1], origin=origin)
    bark.depth[...] = heights
    bark.stroke[np.isfinite(heights)] = 0
    return bark


def _coating_reference(view, plan, thickness, pitch):
    front = np.full_like(view.depth, -np.inf)
    source = np.full(view.depth.shape, -1, dtype=int)
    vertical = sqrt(1 - pitch * pitch)
    for row, col in zip(*np.nonzero(plan.mask & (thickness > 0)), strict=True):
        x = col + plan.origin[0] - view.origin[0]
        if not 0 <= x < view.size[0]:
            continue
        ground = row + plan.origin[1]
        base = plan.depth[row, col]
        top = base + thickness[row, col]
        corners = [
            (pitch * q - vertical * h, vertical * q + pitch * h)
            for q, h in (
                (ground - 0.5, base),
                (ground - 0.5, top),
                (ground + 0.5, top),
                (ground + 0.5, base),
            )
        ]
        # Intersect the projected rectangle's four edges with each viewing ray.
        for (y0, z0), (y1, z1) in zip(corners, corners[1:] + corners[:1], strict=True):
            for y in range(view.size[1]):
                world_y = y + view.origin[1]
                if min(y0, y1) <= world_y <= max(y0, y1):
                    depth = z0 + (z1 - z0) * (world_y - y0) / (y1 - y0)
                    if depth > max(front[y, x], view.depth[y, x]):
                        front[y, x] = depth
                        source[y, x] = row * plan.size[0] + col
    return front, source


@unittest.skipIf(np is None, "Optional coating calculations require NumPy")
class CoatingTests(unittest.TestCase):
    def test_overhead_retraces_world_paths_outside_view_crop(self):
        view = Bark((2, 2), origin=(25, -20))
        view.trace(((-4, -7, -1, 1.25), (2, -7, -1, 1.25)))
        ball = (-1, 5, 0, 1.25)
        view.trace((ball, ball))
        self.assertFalse(view.mask.any())

        plan = overhead(view, (7, 11), origin=(-3, -6), pitch=PITCH)
        self.assertEqual((plan.size, plan.origin), ((7, 11), (-3, -6)))
        y, x = np.indices(plan.depth.shape)
        y -= 6
        x -= 3
        capsule_room = 1.25**2 - (x - np.clip(x, -4, 2)) ** 2 - (y + 5) ** 2
        ball_room = 1.25**2 - (x + 1) ** 2 - (y - 3) ** 2
        capsule, cap = capsule_room >= 0, ball_room >= 0
        expected = np.full_like(plan.depth, -np.inf)
        expected[capsule] = 5 + np.sqrt(capsule_room[capsule])
        expected[cap] = -4 + np.sqrt(ball_room[cap])
        np.testing.assert_array_equal(plan.stroke, np.where(capsule, 0, np.where(cap, 1, -1)))
        np.testing.assert_allclose(plan.depth, expected, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(
            plan.lines[0], ((-4, -5, 5, 1.25), (2, -5, 5, 1.25)), rtol=0, atol=TOLERANCE
        )
        np.testing.assert_allclose(plan.lines[1], ((-1, 3, -4, 1.25),) * 2, rtol=0, atol=TOLERANCE)

    def test_coating_matches_ray_edge_intersections_on_offset_crops(self):
        gap = -np.inf
        plan = _height_bark(
            ((-1.25, 0.3, 0.75, -2.1, -1.1), (-2.7, -1.45, gap, 1.15, gap), (5, 0.25, -1.8, 1.55, -0.5)),
            origin=(-3, -2),
        )
        thickness = np.array(((2.9, 3.35, 1.1, 0.45, 4), (0.25, 6, 3, 0, 1), (2, 0.2, 3.4, 3.7, 1.17)))
        view = Bark((3, 7), origin=(-2, -3))
        for ball in ((-2, -2, 0.75, 0.25), (-1, 0, 2.75, 0.25), (0, 1, -1.25, 0.25)):
            view.trace((ball, ball))

        for pitch in (0.21, 0.411, PITCH, 0.89):
            with self.subTest(pitch=pitch):
                expected_depth, expected_source = _coating_reference(view, plan, thickness, pitch)
                depth, source = coating(view, plan, thickness, pitch=pitch)
                self.assertTrue(np.issubdtype(source.dtype, np.signedinteger))
                self.assertTrue(np.isfinite(expected_depth).any())
                self.assertTrue(np.isneginf(expected_depth).any())
                np.testing.assert_allclose(depth, expected_depth, rtol=0, atol=TOLERANCE)
                np.testing.assert_array_equal(source, expected_source)

    def test_coating_includes_closed_contacts_of_a_unit_column(self):
        plan = _height_bark(((-0.875, -0.875, -np.inf),), origin=(-2, 0))
        view = Bark((5, 5), origin=(-3, -2))
        depth, source = coating(view, plan, [[1.75, 0, 3]], pitch=PITCH)

        # The far top and near base corners are on y=-1 and y=1 respectively.
        expected_depth = np.full_like(view.depth, -np.inf)
        expected_depth[1:4, 1] = (0.125, 0.625, -0.125)
        expected_source = np.full(view.depth.shape, -1)
        expected_source[1:4, 1] = 0
        np.testing.assert_allclose(depth, expected_depth, rtol=0, atol=TOLERANCE)
        np.testing.assert_array_equal(source, expected_source)

    def test_coating_resolves_overlap_then_checks_original_depth(self):
        plan = _height_bark(((-1, -1), (-1, -1)))
        thickness = ((1.375, 3), (1.375, 3))
        view = Bark((2, 1))
        behind = (0, 0, 0.25, 0.125)
        view.trace((behind, behind))

        # The equal top corners at x=0 select the first supplier. At x=1
        # the near face from the second plan row is closer to the viewer.
        depth, source = coating(view, plan, thickness, pitch=PITCH)
        np.testing.assert_allclose(depth, ((0.625, 1.875),), rtol=0, atol=TOLERANCE)
        np.testing.assert_array_equal(source, ((0, 3),))

        equal = (0, 0, 0.5, 0.125)
        closer = (1, 0, 1.875, 0.125)
        view.trace((equal, equal))
        view.trace((closer, closer))
        depth, source = coating(view, plan, thickness, pitch=PITCH)
        np.testing.assert_array_equal(depth, np.full_like(view.depth, -np.inf))
        np.testing.assert_array_equal(source, np.full(view.depth.shape, -1))

    def test_empty_plan_and_fully_clipped_columns_miss(self):
        view = Bark((3, 2))
        empty = overhead(view, (1, 2), origin=(-1, 0))
        self.assertEqual(empty.lines, [])
        self.assertFalse(empty.mask.any())
        for plan in (empty, _height_bark(((0,), (0,)), origin=(-1, 0))):
            depth, source = coating(view, plan, [[2], [2]])
            np.testing.assert_array_equal(depth, np.full_like(view.depth, -np.inf))
            np.testing.assert_array_equal(source, np.full(view.depth.shape, -1))

    def test_overhead_and_coating_reject_invalid_inputs(self):
        view = Bark((2, 2))
        plan = Bark((2, 1))
        thickness = [[0, 0]]
        for pitch in (-0.1, 0, 1, 1.1, np.inf, np.nan):
            with self.subTest(pitch=pitch):
                with self.assertRaises(ValueError):
                    overhead(view, (1, 1), pitch=pitch)
                with self.assertRaises(ValueError):
                    coating(view, plan, thickness, pitch=pitch)
        for values in (0, [0, 0], [[0], [0]], [[0, -0.1]], [[0, np.inf]], [[0, -np.inf]], [[0, np.nan]]):
            with self.subTest(thickness=values), self.assertRaises(ValueError):
                coating(view, plan, values)
        with self.assertRaises(ValueError):
            overhead(view.depth, (1, 1))
        with self.assertRaises(ValueError):
            overhead(view, (0, 2))
        with self.assertRaises(ValueError):
            overhead(view, (1, 1), origin=(0.5, 0))
        with self.assertRaises(ValueError):
            coating(view.depth, plan, thickness)
        with self.assertRaises(ValueError):
            coating(view, plan.depth, thickness)

"""Check spatial invariants of continuous blades."""

import sys
import unittest
from dataclasses import replace
from math import dist, inf, nan, pi, sin, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.lamina import Blade


class LaminaTests(unittest.TestCase):
    def test_sides_mirror_about_the_root_depth(self):
        root = (3.0, -2.0, 7.0)
        right = Blade(root, 1, 12.0, -0.27, sweep=0.43, curl=0.92, twist=-0.61, incidence=0.24)
        left = replace(right, side=-1)

        self.assertEqual(left(0, 0), root)
        self.assertEqual(right(0, 0), root)
        self.assertLess(left(0, left.span)[2], root[2])
        self.assertGreater(right(0, right.span)[2], root[2])
        for forward in (-2.0, 0.0, 3.25):
            for station in (0.0, 4.5, 12.0):
                with self.subTest(forward=forward, station=station):
                    a = left(forward, station)
                    b = right(forward, station)
                    self.assertEqual(a[:2], b[:2])
                    self.assertAlmostEqual(a[2] + b[2], 2 * root[2])

    def test_curved_spine_has_constant_speed_and_preserves_arc_length(self):
        span = 10.0
        steps = 512
        for curl in (-1.25, 1.25):
            with self.subTest(curl=curl):
                blade = Blade((2.0, -3.0, 4.0), 1, span, 0.0, sweep=0.3, curl=curl)
                points = [blade(0, span * index / steps) for index in range(steps + 1)]
                lengths = [dist(a, b) for a, b in zip(points, points[1:])]

                self.assertAlmostEqual(sum(lengths), span, delta=3e-6)
                self.assertAlmostEqual(max(lengths), min(lengths), delta=1e-12)
                self.assertAlmostEqual(dist(points[0], points[-1]), 2 * span * sin(curl / 2) / curl)
                self.assertGreater(curl * (points[-1][1] - points[0][1]), 0)

    def test_straight_blade_keeps_forward_and_span_axes(self):
        root = (4.0, -3.0, 8.0)
        for side in (-1, 1):
            blade = Blade(root, side, 12.0, -pi / 6, sweep=pi / 6)
            for forward, station in ((-1.0, -0.5), (0.0, 0.0), (2.0, 5.0), (3.0, 12.5)):
                with self.subTest(side=side, forward=forward, station=station):
                    expected = (
                        root[0] + sqrt(3) * (forward / 2 - station / 4),
                        root[1] - station / 2,
                        root[2] + side * (forward / 2 + 3 * station / 4),
                    )
                    self.assertAlmostEqual(dist(blade(forward, station), expected), 0.0)

    def test_twisted_chords_stay_rigid_and_perpendicular_to_the_spine(self):
        blade = Blade((-4.0, 3.0, 7.0), -1, 9.0, -0.34, sweep=0.26, curl=1.1, twist=0.67, incidence=0.2)
        untwisted = replace(blade, twist=0.0)
        step = 1e-4
        for station in (0.0, blade.span / 2, blade.span):
            with self.subTest(station=station):
                spine = blade(0, station)
                tail = blade(-2, station)
                lead = blade(5, station)
                before = blade(0, station - step)
                after = blade(0, station + step)
                dot = sum((b - a) * (d - c) for a, b, c, d in zip(tail, lead, before, after)) / (2 * step)
                rotation = blade.twist * station / blade.span

                self.assertAlmostEqual(dist(tail, spine), 2.0)
                self.assertAlmostEqual(dist(spine, lead), 5.0)
                self.assertAlmostEqual(dist(tail, lead), 7.0)
                self.assertAlmostEqual(dot, 0.0)
                self.assertAlmostEqual(dist(lead, untwisted(5, station)), 10 * sin(rotation / 2))

    def test_rejects_invalid_geometry_and_nonfinite_coordinates(self):
        blade = Blade((1.0, 2.0, 3.0), 1, 8.0, 0.0)
        cases = (
            {"side": 0},
            {"side": True},
            {"side": -1.0},
            {"root": (1.0, 2.0)},
            {"root": (1.0, 2.0, inf)},
            {"span": 0},
            {"span": -1},
            {"span": inf},
            {"lift": nan},
            {"sweep": inf},
            {"curl": nan},
            {"twist": -inf},
            {"incidence": nan},
        )
        for changes in cases:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(blade, **changes)
        for forward, station in ((inf, 1.0), (1.0, nan)):
            with self.subTest(forward=forward, station=station), self.assertRaises(ValueError):
                blade(forward, station)

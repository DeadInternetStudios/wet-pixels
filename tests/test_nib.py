"""Verify round pressure-stroke footprints on small pixel grids."""

import sys
import unittest
from itertools import product
from math import hypot, inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.nib import Nib


TAPER = ((-0.25, 0.125, 0.375), (5.125, 2.375, 2.125))


class NibTests(unittest.TestCase):
    def test_constant_radius_capsule_includes_boundary(self):
        nib = Nib((0, 0, 1), (4, 0, 1))
        expected = {(x, 0) for x in range(-1, 6)} | set(product(range(5), (-1, 1)))
        self.assertCountEqual(nib.points(), expected)
        self.assertEqual(nib.length, 4)

        marks = {mark.pixel: mark for mark in nib.marks}
        for pixel, depth, distance, side in (
            ((-1, 0), 0, 0, 0),
            ((5, 0), 0, 4, 0),
            ((2, 0), 1, 2, 0),
            ((2, 1), 0, 2, 1),
            ((2, -1), 0, 2, -1),
        ):
            with self.subTest(pixel=pixel):
                mark = marks[pixel]
                self.assertEqual((mark.depth, mark.distance, mark.side), (depth, distance, side))

    def test_taper_matches_densely_sampled_discs(self):
        (x, y, radius), (u, v, end_radius) = TAPER
        steps = 8192
        discs = []
        for step in range(steps + 1):
            fraction = step / steps
            discs.append(
                (x + fraction * (u - x), y + fraction * (v - y), radius + fraction * (end_radius - radius))
            )

        expected = {}
        length = hypot(u - x, v - y)
        for i, j in product(range(-2, 9), range(-2, 7)):
            depth, step = max((r - hypot(i - cx, j - cy), step) for step, (cx, cy, r) in enumerate(discs))
            # Keep the samples clear of the inclusion threshold.
            self.assertGreater(abs(depth), 0.02)
            if depth > 0:
                expected[i, j] = depth, length * step / steps

        nib = Nib(*TAPER)
        self.assertCountEqual(nib.points(), expected)
        for mark in nib.marks:
            with self.subTest(pixel=mark.pixel):
                depth, distance = expected[mark.pixel]
                self.assertAlmostEqual(mark.depth, depth, delta=0.001)
                self.assertAlmostEqual(mark.distance, distance, delta=length / steps)

    def test_reversal_preserves_depth_and_flips_side(self):
        nib = Nib(*TAPER)
        reversed_nib = Nib(*reversed(TAPER))
        self.assertEqual(nib.length, reversed_nib.length)
        self.assertCountEqual(nib.points(), reversed_nib.points())
        reversed_marks = {mark.pixel: mark for mark in reversed_nib.marks}
        for mark in nib.marks:
            with self.subTest(pixel=mark.pixel):
                other = reversed_marks[mark.pixel]
                self.assertAlmostEqual(mark.depth, other.depth)
                self.assertAlmostEqual(mark.distance + other.distance, nib.length)
                self.assertAlmostEqual(mark.side, -other.side)

    def test_translation_keeps_marks_at_absolute_coordinates(self):
        knots = (*TAPER, (5.75, -1.5, 1))
        nib = Nib(*knots)
        dx, dy = -17, 11
        translated = Nib(*((x + dx, y + dy, r) for x, y, r in knots))
        self.assertEqual(nib.length, translated.length)
        self.assertCountEqual(translated.points(), [(x + dx, y + dy) for x, y in nib.points()])
        translated_marks = {mark.pixel: mark for mark in translated.marks}
        for mark in nib.marks:
            x, y = mark.pixel
            with self.subTest(pixel=mark.pixel):
                other = translated_marks[x + dx, y + dy]
                self.assertEqual(
                    (mark.depth, mark.distance, mark.side),
                    (other.depth, other.distance, other.side),
                )

    def test_join_keeps_deepest_mark_and_prefers_earlier_segment_for_ties(self):
        nib = Nib((0, 0, 2), (4, 0, 2), (4, 4, 2))
        marks = {mark.pixel: mark for mark in nib.marks}
        self.assertEqual(nib.length, 8)
        self.assertEqual(len(nib.marks), len(marks))

        for pixel, distance in (((2, 1), 2), ((3, 1), 3), ((3, 2), 6)):
            with self.subTest(pixel=pixel):
                mark = marks[pixel]
                self.assertEqual(mark.depth, 1)
                self.assertEqual(mark.distance, distance)

    def test_contained_endpoint_covers_the_sweep(self):
        larger = (2, 0, 3)
        disc = Nib(larger)
        depths = {mark.pixel: mark.depth for mark in disc.marks}
        for separation in (0, 1, 2):
            smaller = (2 - separation, 0, 1)
            for knots, distance in (((smaller, larger), separation), ((larger, smaller), 0)):
                with self.subTest(knots=knots):
                    nib = Nib(*knots)
                    self.assertEqual(nib.length, separation)
                    self.assertCountEqual(nib.points(), disc.points())
                    for mark in nib.marks:
                        self.assertEqual(mark.depth, depths[mark.pixel])
                        self.assertEqual(mark.distance, distance)

    def test_single_knot_is_a_disc(self):
        nib = Nib((2, -3, 1))
        self.assertEqual(nib.length, 0)
        self.assertCountEqual(nib.points(), ((1, -3), (2, -4), (2, -3), (2, -2), (3, -3)))
        for mark in nib.marks:
            with self.subTest(pixel=mark.pixel):
                self.assertEqual((mark.depth, mark.distance, mark.side), (int(mark.pixel == (2, -3)), 0, 0))
        self.assertEqual(Nib((2, -3, 0)).points(), ((2, -3),))
        self.assertEqual(Nib((2.5, -3, 0)).points(), ())

    def test_insets_are_nested_and_keep_exact_boundaries(self):
        nib = Nib((0, 0, 2), (4, 0, 2))
        outer = set(nib.points())
        inner = set(nib.points(1))
        center = set(nib.points(2))
        self.assertEqual(inner, set(Nib((0, 0, 1), (4, 0, 1)).points()))
        self.assertEqual(center, {(x, 0) for x in range(5)})
        self.assertLess(center, inner)
        self.assertLess(inner, outer)
        self.assertEqual(nib.points(2.01), ())

        tapered = Nib((0, 0, 1.25), (4, 0, 2.25))
        thinner = Nib((0, 0, 0.5), (4, 0, 1.5))
        self.assertCountEqual(tapered.points(0.75), thinner.points())
        self.assertIn((4, 0), tapered.points(2))

    def test_rejects_bad_knots_and_insets(self):
        for knots in (
            (),
            ((0, 0),),
            ((0, 0, -1),),
            ((inf, 0, 1),),
            ((0, 0, nan),),
            ((0, True, 1),),
            ("012",),
        ):
            with self.subTest(knots=knots), self.assertRaises(ValueError):
                Nib(*knots)

        nib = Nib((0, 0, 1))
        for inset in (-1, inf, nan, True, "1"):
            with self.subTest(inset=inset), self.assertRaises(ValueError):
                nib.points(inset)

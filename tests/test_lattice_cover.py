from itertools import product
from math import cos, pi, radians, sin
from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.lattice import turn


def required_sites(size, pivot, angle, inset):
    w, h = size
    coords = range(-w - h, w + h + 1)
    inverse_rotation = complex(cos(angle), -sin(angle))
    epsilon = 1e-10
    required = set()
    for x, y in product(coords, repeat=2):
        source = complex(x, y) * inverse_rotation + complex(*pivot)
        if (
            inset - epsilon <= source.real <= w - 1 - inset + epsilon
            and inset - epsilon <= source.imag <= h - 1 - inset + epsilon
        ):
            required.add((x, y))
    return required


class LatticeCoverTests(unittest.TestCase):
    def test_inset_covers_inverse_rotated_centres_and_preserves_every_sample(self):
        size = (9, 7)
        pivot = (3, 5)
        pins = ((2, 1, 4, 4), (5, 4, 8, 6))
        paint = Image.new("RGBA", size)
        samples = {
            (x, y): (17 * x, 19 * y, 70 + x + y, (0, 127, 255)[(x + y) % 3])
            for x, y in product(range(size[0]), range(size[1]))
        }
        for point, rgba in samples.items():
            paint.putpixel(point, rgba)

        for degrees, inset in ((30, 2), (-42, 1)):
            with self.subTest(degrees=degrees, inset=inset):
                angle = radians(degrees)
                required = required_sites(size, pivot, angle, inset)
                default = turn(size, pivot, angle, pins=pins)
                # At 30 degrees this site inverse-rotates to the left inset boundary.
                self.assertIn((0, -2), required)
                self.assertNotIn((0, -2), default.sites)

                plan = turn(size, pivot, angle, pins=pins, cover_inset=inset)
                self.assertEqual(plan, turn(size, pivot, angle, pins=pins, cover_inset=inset))
                self.assertEqual(len(plan.sites), len(samples))
                self.assertEqual(len(set(plan.sites)), len(samples))
                self.assertFalse(required.difference(plan.sites))
                for x0, y0, x1, y1 in pins:
                    a, b = default.at((x0, y0))
                    for x, y in product(range(x0, x1), range(y0, y1)):
                        self.assertEqual(plan.at((x, y)), (a + x - x0, b + y - y0))

                rendered, (left, top) = plan.render(paint)
                for point, rgba in samples.items():
                    x, y = plan.at(point)
                    self.assertEqual(rendered.getpixel((x - left, y - top)), rgba)

    def test_omitting_inset_keeps_the_ordinary_assignment(self):
        size = (3, 3)
        pivot = (1, 0)
        angle = radians(-42)
        pins = ((1, 1, 3, 2),)
        plan = turn(size, pivot, angle, pins=pins)
        self.assertEqual(
            plan.sites, ((-1, 1), (0, 0), (1, -1), (0, 1), (1, 0), (2, 0), (1, 2), (1, 1), (2, 1))
        )
        self.assertEqual(plan, turn(size, pivot, angle, pins=pins, cover_inset=None))

    def test_invalid_insets_are_rejected(self):
        for inset in (0, -1, 1.0, True, "1", 4, 5):
            with self.subTest(inset=inset), self.assertRaises(ValueError):
                turn((10, 8), (3, 5), radians(30), cover_inset=inset)

    def test_inset_coverage_fails_when_the_entire_patch_is_pinned(self):
        size = (7, 3)
        pivot = (1, 1)
        angle = pi / 2
        pins = ((0, 0, *size),)
        required = required_sites(size, pivot, angle, 1)
        default = turn(size, pivot, angle, pins=pins)
        self.assertEqual(required.difference(default.sites), {(0, 0), (0, 4)})
        with self.assertRaises(ValueError):
            turn(size, pivot, angle, pins=pins, cover_inset=1)

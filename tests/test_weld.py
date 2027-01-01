from collections import Counter
from itertools import product
from math import radians
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import lattice, weld


DARK = (0, 0, 0, 1)
ACCENT = (57, 97, 163, 173)


def points(size):
    return product(range(size[0]), range(size[1]))


def paint_rows(*rows):
    paint = Image.new("RGBA", (len(rows[0]) + 4, len(rows) + 4))
    for x, y in points(paint.size):
        paint.putpixel((x, y), (x, y, 37, 0))
    for y, row in enumerate(rows, start=2):
        for x, symbol in enumerate(row, start=2):
            if symbol == "#":
                paint.putpixel((x, y), DARK)
            elif symbol == "+":
                paint.putpixel((x, y), ACCENT)
    return paint


def is_connected(alpha, *, edge=False):
    ink = {p for p in points(alpha.size) if alpha.getpixel(p)}
    if not ink:
        return False
    reached = {min(ink)}
    while True:
        nearby = {
            (x, y)
            for x, y in ink - reached
            if any(max(abs(x - a), abs(y - b)) == 1 and (not edge or x == a or y == b) for a, b in reached)
        }
        if not nearby:
            return reached == ink
        reached.update(nearby)


def enclosed_clear_count(alpha):
    mask = Image.new("L", (alpha.width + 2, alpha.height + 2))
    mask.paste(alpha.point(lambda value: 255 if value else 0), (1, 1))
    ImageDraw.floodfill(mask, (0, 0), 255)
    return mask.histogram()[0]


class WeldTests(unittest.TestCase):
    def assert_render(self, plan, paint, colors, *, edge=False):
        self.assertEqual(plan.size, paint.size)
        self.assertEqual(len(plan.sites), paint.width * paint.height)
        self.assertEqual(len(set(plan.sites)), len(plan.sites))
        rendered, (left, top) = plan.render(paint)
        pixels = (rendered.getpixel(p) for p in points(rendered.size))
        self.assertEqual(Counter(pixel for pixel in pixels if pixel[3]), colors)
        for point in points(paint.size):
            x, y = plan.at(point)
            self.assertEqual(rendered.getpixel((x - left, y - top)), paint.getpixel(point))
        alpha = rendered.getchannel("A")
        self.assertTrue(is_connected(alpha, edge=edge))
        self.assertEqual(enclosed_clear_count(alpha), 0)

    def test_plugs_lattice_hole_without_moving_pinned_marks(self):
        paint = paint_rows("######", "##+###", "######", "######")
        pivot = (4, 4)
        pin = (3, 3, 5, 5)
        for degrees, edge in product((-50, 0, 30, 50), (False, True)):
            with self.subTest(degrees=degrees, edge=edge):
                angle = radians(degrees)
                base = lattice.turn(paint.size, pivot, angle, pins=[pin])
                untreated, _ = base.render(paint)
                if degrees == 30:
                    self.assertEqual(enclosed_clear_count(untreated.getchannel("A")), 1)
                plan = weld.solid(paint, pivot, angle, pins=[pin], edge=edge)
                for x, y in product(range(3, 5), repeat=2):
                    self.assertEqual(plan.at((x, y)), base.at((x, y)))
                self.assert_render(plan, paint, {DARK: 23, ACCENT: 1}, edge=edge)

    def test_edge_mode_joins_diagonal_contacts_in_thin_cutouts(self):
        pivot = (4, 4)
        pin = (4, 4, 6, 6)
        for shape, rows, dark_count, degrees in (
            ("branches", ("..#...", "..#...", "##+###", "..#...", "..#..."), 9, 80),
            ("corners", ("###...", "..#...", "..+...", "..###."), 7, 30),
        ):
            with self.subTest(shape=shape, degrees=degrees):
                paint = paint_rows(*rows)
                angle = radians(degrees)
                base = lattice.turn(paint.size, pivot, angle, pins=[pin])
                default = weld.solid(paint, pivot, angle, pins=[pin])
                default_rendered, _ = default.render(paint)
                self.assertTrue(is_connected(default_rendered.getchannel("A")))
                self.assertFalse(is_connected(default_rendered.getchannel("A"), edge=True))
                plan = weld.solid(paint.getchannel("A"), pivot, angle, pins=[pin], edge=True)
                for point in product(range(4, 6), repeat=2):
                    self.assertEqual(plan.at(point), base.at(point))
                self.assert_render(plan, paint, {DARK: dark_count, ACCENT: 1}, edge=True)

    def test_edge_mode_joins_a_thin_run_around_a_protected_clear_site(self):
        paint = paint_rows("##+###")
        pivot = (4, 2)
        pin = (4, 2, 6, 4)
        for degrees in (-150, -120, 45):
            with self.subTest(degrees=degrees):
                angle = radians(degrees)
                base = lattice.turn(paint.size, pivot, angle, pins=[pin])
                plan = weld.solid(paint, pivot, angle, pins=[pin], edge=True)
                for point in product(range(4, 6), range(2, 4)):
                    self.assertEqual(plan.at(point), base.at(point))
                self.assert_render(plan, paint, {DARK: 5, ACCENT: 1}, edge=True)

    def test_rejoins_split_islands_across_a_sequence(self):
        paint = paint_rows("+#....", "##....", "..#...", "...#..", "....##", "....##")
        pivot = (4, 4)
        untreated, _ = lattice.turn(paint.size, pivot, radians(30)).render(paint)
        self.assertFalse(is_connected(untreated.getchannel("A")))
        previous = None
        for degrees in (-60, -30, 0, 30, 60, 90):
            with self.subTest(degrees=degrees):
                previous = weld.solid(paint.getchannel("A"), pivot, radians(degrees), previous=previous)
                self.assert_render(previous, paint, {DARK: 9, ACCENT: 1})

    def test_rejoins_a_cutout_one_pixel_wide(self):
        paint = paint_rows("#.....", ".#....", "..#...", "...#..", "....#.", ".....+")
        pivot = (4, 4)
        angle = radians(30)
        untreated, _ = lattice.turn(paint.size, pivot, angle).render(paint)
        self.assertFalse(is_connected(untreated.getchannel("A")))
        self.assert_render(weld.solid(paint, pivot, angle), paint, {DARK: 5, ACCENT: 1})

    def test_rejects_a_protected_clear_site_in_a_lattice_hole(self):
        paint = paint_rows("..####", "..####", "######", "######", "####..")
        with self.assertRaisesRegex(ValueError, "protected clear"):
            weld.solid(paint, (4, 4), radians(45), pins=[(3, 3, 5, 5)])

    def test_rejects_invalid_solid_cutouts(self):
        for name, paint in (
            ("clear with hidden RGB", paint_rows("...")),
            ("black coverage", Image.new("L", (4, 4))),
            ("enclosed clear pixel", paint_rows("###", "#.#", "###")),
            ("separated marks", paint_rows("#.#")),
            ("unsupported mode", Image.new("RGB", (4, 4))),
        ):
            with self.subTest(name=name), self.assertRaises(ValueError):
                weld.solid(paint, (2, 2), 0)

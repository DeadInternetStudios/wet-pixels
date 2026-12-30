"""Spatial ink thresholds. Check paths, shader encoding and optimality independently."""

from itertools import product
from pathlib import Path
import random
import sys
import unittest

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.wick import Wick


def row(*values):
    return Image.frombytes("L", (len(values), 1), bytes(values))


def mask(*lines):
    return Image.frombytes(
        "L", (len(lines[0]), len(lines)), bytes(255 * int(i == "#") for line in lines for i in line)
    )


def read_shader(texture, light, guard=False):
    """Traverse the link texture as a shader might. No access to the planner."""
    result = Image.new("L", texture.size)
    for x, y in product(range(texture.width), range(texture.height)):
        p = x, y
        for _ in range(texture.width * texture.height):
            t, possible, parent = texture.getpixel(p)
            if not possible or light.getpixel(p) < t:
                break
            if parent == 4 or not guard:
                result.putpixel((x, y), 255)
                break
            p = p[0] + parent % 3 - 1, p[1] + parent // 3 - 1
        else:
            raise AssertionError("cycle")
    return result


class WickTest(unittest.TestCase):
    def test_identical_and_empty_planes(self):
        for binary in (mask("....", "...."), mask("#.#.", "####").convert("1")):
            plan = Wick(binary, binary, slope=255)
            self.assertEqual((plan.depth, plan.changes, plan.error), (0, 0, 0))
            self.assertFalse(plan.automatic)
            self.assertEqual(plan.path((2, 1)), ())
            self.assertEqual(plan.mask(0), binary.convert("L"))
            self.assertEqual(plan.mask(255), binary.convert("L"))

    def test_full_ramp_monotone_no_surprises(self):
        a = mask("........", "#.......", "........")
        b = mask(".#..#...", "###.#..#", ".#..##..")
        plan = Wick(a, b)
        self.assertEqual(plan.automatic, ((4, 1), (7, 1)))
        self.assertEqual(plan.changes, 9)
        self.assertEqual(plan.path((2, 1)), ((2, 1), (1, 1)))
        previous = plan.mask(0)
        self.assertEqual(previous, a)
        for t in range(1, 256):
            result = plan.mask(t)
            self.assertEqual(result, plan.mask(t, guard=True))
            self.assertIsNone(ImageChops.subtract(previous, result).getbbox())
            self.assertEqual(plan.check(t).breaks, 0)
            previous = result
        self.assertEqual(previous, b)

    def test_explicit_and_implicit_seeds(self):
        a = mask("...", "...")
        b = mask("##.", "..#")
        self.assertEqual(Wick(a, b).automatic, ((1, 0),))
        self.assertEqual(Wick(a, b, diagonal=False).automatic, ((0, 0), (2, 1)))
        plan = Wick(a, b, seeds=[(2, 1)])
        self.assertEqual(plan.automatic, ())
        self.assertEqual(plan.path((0, 0)), ((0, 0), (1, 0), (2, 1)))
        a = mask("....")
        guide = row(160, 150, 128, 40)
        self.assertEqual(Wick(a, mask("####"), guide=guide).automatic, ((3, 0),))

    def test_available_slope_and_threshold_endpoints(self):
        a, b = mask("#...."), mask("#####")
        with self.assertRaisesRegex(ValueError, "84"):
            Wick(a, b, slope=85)
        tight = Wick(a, b, slope=84, guide=row(0, 200, 202, 180, 0))
        self.assertEqual(tight.max_slope, 84)
        self.assertEqual(tight.error, 253)
        self.assertEqual(tight.texture().getchannel("R"), row(0, 1, 85, 169, 253))
        plan = Wick(a, b, slope=240, seeds=[(4, 0)])
        self.assertEqual(plan.max_slope, 254)
        long = Wick(mask("#" + "." * 256), mask("#" * 257))
        self.assertEqual(long.max_slope, 0)
        self.assertEqual(long.mask(255), mask("#" * 257))

    def test_too_steep_and_guard(self):
        plan = Wick(mask("#..."), mask("####"))
        field = row(255, 0, 255, 255)
        report = plan.check(field)
        self.assertEqual((report.rise, report.breaks, report.first), (255, 1, (2, 0)))
        self.assertEqual(plan.mask(field), mask("#.##"))
        self.assertEqual(plan.mask(field, guard=True), mask("#..."))

    def test_rerouting_across_a_seam(self):
        # The shortest path from the existing ink to (2,0) crosses a late dot.
        # A longer detour around it can reproduce the guide without any change.
        a = mask("#...", "....")
        b = mask("####", "####")
        guide = Image.frombytes("L", b.size, bytes([0, 240, 40, 50, 10, 20, 30, 40]))
        plan = Wick(a, b, guide=guide, slope=10, diagonal=False)
        self.assertEqual(plan.error, 0)
        self.assertEqual(plan.texture().getchannel("R"), guide)
        self.assertEqual(plan.path((2, 0)), ((2, 0), (2, 1), (1, 1), (0, 1)))

    def test_minimax_matches_exhaustive_search_over_thresholds(self):
        # All choices for three interior pixels, including using either neighbour
        # of the central dot as its parent. The dark end marks are permanent.
        a = mask("#...#")
        b = mask("#####")
        for slope in (0, 1, 2, 4):
            for x, y, z in product((0, 4, 9), repeat=3):
                guide = row(0, x, y, z, 0)
                plan = Wick(a, b, guide=guide, slope=slope)
                # Larger candidate thresholds can always be lowered to 9 at
                # outer dots and max(9,min(outer)+slope) at the middle dot.
                optimum = min(
                    max(abs(x - i), abs(y - j), abs(z - k))
                    for i, k in product(range(1, 10), repeat=2)
                    for j in range(min(i, k) + slope, 10 + slope)
                )
                self.assertEqual(plan.error, optimum, (slope, x, y, z))
                t = plan.texture().getchannel("R").tobytes()
                self.assertGreaterEqual(t[2], min(t[1], t[3]) + slope)
                self.assertEqual(max(abs(v - w) for v, w in zip(t, guide.tobytes())), optimum)

    def test_bounded_spatial_fields_and_independent_shader(self):
        rng = random.Random(949)
        bright = Image.new("L", (26, 19))
        ImageDraw.Draw(bright).ellipse((2, 3, 23, 17), 255)
        dark = Image.new("L", bright.size)
        ImageDraw.Draw(dark).line((9, 8, 15, 14), 255)
        guide = Image.frombytes("L", bright.size, rng.randbytes(26 * 19))
        plan = Wick(dark, bright, guide=guide, slope=18)
        texture = plan.texture()
        for i in range(-10, 36, 2):
            field = Image.frombytes(
                "L",
                bright.size,
                bytes(
                    max(0, 255 - 18 * max(abs(x - i), abs(y - i // 2)))
                    for y in range(19)
                    for x in range(26)
                ),
            )
            report = plan.check(field)
            self.assertLessEqual(report.rise, 18)
            self.assertEqual(report.breaks, 0)
            self.assertIsNone(report.first)
            self.assertEqual(plan.mask(field), read_shader(texture, field))
            self.assertEqual(plan.mask(field), plan.mask(field, guard=True))
        noisy = Image.frombytes("L", bright.size, rng.randbytes(26 * 19))
        self.assertEqual(plan.mask(noisy, guard=True), read_shader(texture, noisy, guard=True))

    def test_invalid_inputs_and_immutable_source(self):
        a, b = mask("..#"), mask("###")
        plan = Wick(a, b)
        for args in [(b, a), (None, b), (row(3, 0, 0), b), (a, mask("##")), (a, b.convert("RGB"))]:
            with self.assertRaises(ValueError):
                Wick(*args)
        for opts in (
            dict(seeds=[(2, 0)]),
            dict(seeds=[(-1, 0)]),
            dict(guide=row(0)),
            dict(slope=True),
            dict(diagonal=1),
        ):
            with self.assertRaises(ValueError):
                Wick(a, b, **opts)
        for field in (-1, 256, False, 0.5, row(0), a.convert("RGB")):
            with self.assertRaises(ValueError):
                plan.mask(field)
        with self.assertRaises(ValueError):
            plan.path((3, 0))
        a.putpixel((0, 0), 255)
        b.putpixel((2, 0), 0)
        self.assertEqual(plan.mask(0), mask("..#"))
        self.assertEqual(plan.mask(255), mask("###"))

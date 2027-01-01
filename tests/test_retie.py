import sys
import unittest
from math import pi
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.lattice import Plan, turn
from wet_pixels.retie import Stitch, stitch


def row_plan(*columns):
    return Plan((len(columns), 1), tuple((x, 0) for x in columns))


def alpha_row(*pixels):
    return Image.frombytes("L", (len(pixels), 1), bytes(pixels))


class RetieTests(unittest.TestCase):
    def test_radius_limits_how_far_a_severed_point_can_move(self):
        mask = alpha_row(255, 255, 1, 0, 0, 0)
        one_step = row_plan(0, 1, 3, 2, 4, 5)
        two_steps = row_plan(0, 1, 4, 2, 3, 5)

        self.assertEqual(stitch(one_step, mask, limit=1).apply(one_step), row_plan(0, 1, 2, 3, 4, 5))
        self.assertEqual(stitch(two_steps, mask, limit=1).edits, ())
        self.assertEqual(
            stitch(two_steps, mask, limit=1, radius=2).apply(two_steps),
            row_plan(0, 1, 2, 4, 3, 5),
        )

    def test_two_pixel_fragment_moves_together_with_its_registered_passes(self):
        plan = row_plan(-3, -2, -1, 1, 2, 0, 4, 3)
        alpha = (255, 63, 255, 1, 128, 0, 0, 0)
        paint_samples = [(10 + x, 20 + x, 30 + x, opacity) for x, opacity in enumerate(alpha)]
        paint = Image.new("RGBA", plan.size)
        paint.putdata(paint_samples)

        repair = stitch(plan, paint, limit=2)
        self.assertEqual(stitch(plan, paint, limit=1).edits, ())
        self.assertEqual(repair, stitch(plan, alpha_row(*alpha), limit=2))
        repaired = repair.apply(plan)
        self.assertEqual(repaired, row_plan(-3, -2, -1, 0, 1, 2, 4, 3))

        material = [(255 - x, 10 * x, 11 * x, 0) for x in range(8)]
        light = [(x, 12 * x, 13 * x, 255) for x in range(8)]
        for samples in (paint_samples, material, light):
            image = Image.new("RGBA", plan.size)
            image.putdata(samples)
            original = image.tobytes()
            rendered, offset = repaired.render(image)
            expected_order = (0, 1, 2, 3, 4, 5, 7, 6)
            expected = bytes(channel for x in expected_order for channel in samples[x])
            self.assertEqual(offset, (-3, 0))
            self.assertEqual(rendered.size, plan.size)
            self.assertEqual(rendered.tobytes(), expected)
            self.assertEqual(image.tobytes(), original)
        self.assertEqual(paint.tobytes(), bytes(channel for rgba in paint_samples for channel in rgba))

    def test_empty_and_diagonally_connected_masks_need_no_edits(self):
        plan = turn((4, 4), (1, 1), pi / 2)
        mask = Image.new("L", plan.size)
        self.assertEqual(stitch(plan, mask).apply(plan), plan)

        for point in ((0, 1), (1, 2), (2, 3)):
            mask.putpixel(point, 1)
        self.assertEqual(stitch(plan, mask).apply(plan), plan)

    def test_repair_does_not_merge_an_intentionally_detached_island(self):
        plan = Plan((6, 1), ((-1, 0), (0, 0), (2, 2), (1, 1), (2, 0), (0, 2)))
        # A move to (1, 1) reattaches the tip and would also touch the island at (0, 2).
        self.assertEqual(stitch(plan, alpha_row(255, 255, 255, 0, 0, 255), limit=1).edits, ())
        repaired = stitch(plan, alpha_row(255, 255, 255, 0, 0, 0), limit=1).apply(plan)
        self.assertEqual(repaired.at((2, 0)), (1, 1))

    def test_protected_source_and_destination_owners_cannot_move(self):
        plan = row_plan(0, 1, 3, 2, 4, 5)
        mask = alpha_row(255, 255, 255, 0, 0, 0)
        for source_x in (2, 3):
            with self.subTest(source_x=source_x):
                box = (source_x, 0, source_x + 1, 1)
                self.assertEqual(stitch(plan, mask, protected=[box], limit=1).edits, ())

        fixed_base = stitch(plan, mask, protected=[(0, 0, 2, 1)], limit=1)
        self.assertEqual(fixed_base.apply(plan), row_plan(0, 1, 2, 3, 4, 5))

    def test_unoccupied_destination_is_unavailable(self):
        plan = row_plan(0, 1, 3, 5, 6, 7)
        mask = alpha_row(255, 255, 255, 0, 0, 0)
        self.assertEqual(stitch(plan, mask, limit=1).edits, ())

    def test_invalid_stitch_arguments(self):
        plan = row_plan(0, 2, 1)
        mask = alpha_row(255, 255, 0)
        for bad_plan in (None, row_plan(0, 0, 1), Plan(plan.size, plan.sites[:2])):
            with self.subTest(plan=bad_plan), self.assertRaises(ValueError):
                stitch(bad_plan, mask)
        for bad_mask in (Image.new("RGB", plan.size), alpha_row(255, 0)):
            with self.subTest(mode=bad_mask.mode, size=bad_mask.size), self.assertRaises(ValueError):
                stitch(plan, bad_mask)
        for name, maximum in (("limit", 128), ("radius", 4)):
            for value in (0, maximum + 1, 1.0, True):
                with self.subTest(option=name, value=value), self.assertRaises(ValueError):
                    stitch(plan, mask, **{name: value})
        for box in ((-1, 0, 1, 1), (2, 0, 2, 1), (0, 0, 4, 1), (0, 0, 1, 2), (0, 0, 1.0, 1)):
            with self.subTest(box=box), self.assertRaises(ValueError):
                stitch(plan, mask, protected=[box])

    def test_stitch_requires_an_in_bounds_permutation_and_matching_plan(self):
        for size in ((0, 1), (2, -1), (True, 1), (2.0, 1)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                Stitch(size, ())
        for edits in (
            ((0, 1),),
            ((0, 1), (0, 1), (1, 0)),
            ((-1, 0), (0, -1)),
            ((0, 2), (2, 0)),
            ((0, True), (True, 0)),
        ):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                Stitch((2, 1), edits)
        with self.assertRaises(ValueError):
            Stitch((2, 1), ((0, 1), (1, 0))).apply(row_plan(0, 1, 2))

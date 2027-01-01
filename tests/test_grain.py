from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.grain import Grain, Knot


class GrainTests(unittest.TestCase):
    def test_ring_closes_and_keeps_its_scaled_lean(self):
        knot = Knot(8, -3, 6, 4, lean=0.25)
        points = knot.ring(scale=0.5, steps=8)

        self.assertEqual(len(points), 9)
        self.assertEqual(points[0], points[-1])
        self.assertEqual(len(set(points[:-1])), 8)
        for (x, y), (expected_x, expected_y) in zip(
            points[:-1:2], ((11, -2.25), (8, -1), (5, -3.75), (8, -5)), strict=True
        ):
            self.assertAlmostEqual(x, expected_x)
            self.assertAlmostEqual(y, expected_y)

    def test_field_is_deterministic_and_translates_with_knots_and_phase(self):
        grain = Grain(
            (Knot(1, 5, 6, 4, lean=0.25), Knot(10, -5, 3, 2, lean=-0.125)),
            swell=0.75,
            wave=16,
            offset=2.5,
        )
        dx, dy = 17.5, -9
        shifted_knots = tuple(replace(knot, x=knot.x + dx, y=knot.y + dy) for knot in grain.knots)
        shifted = replace(grain, knots=shifted_knots, offset=grain.offset - dx)

        for x, y in ((-10, 4), (0, 3), (4.5, 8), (10, -4), (15, -7)):
            with self.subTest(x=x, y=y):
                result = grain(x, y)
                self.assertEqual(grain(x, y), result)
                self.assertEqual(result[0], x)
                self.assertAlmostEqual(shifted(x + dx, y + dy)[0], result[0] + dx)
                self.assertAlmostEqual(shifted(x + dx, y + dy)[1], result[1] + dy)

    def test_multiple_knots_keep_fibers_in_order_at_each_station(self):
        grain = Grain(
            (Knot(0, 0, 6, 3, lean=0.25), Knot(0, 3, 4, 4, lean=-0.5)),
            swell=0.75,
            wave=16,
        )
        self.assertGreater(grain(0, 0.5)[1], 7)
        for x in (-20, -6, -2, 0, 2, 6, 20):
            with self.subTest(x=x):
                heights = [grain(x, row / 2)[1] for row in range(-24, 25)]
                for lower, upper in zip(heights, heights[1:]):
                    self.assertLess(lower, upper)

    def test_runs_split_at_a_knot_even_when_the_jump_is_small(self):
        for depth in (0.5, 4):
            with self.subTest(depth=depth):
                grain = Grain((Knot(0, 0, 3, depth, lean=0.25),))
                runs = list(grain.runs(-2, 2, 0, step=1))
                self.assertEqual(runs, [[grain(x, 0) for x in (-2, -1, 0)], [grain(x, 0) for x in (1, 2)]])

    def test_steep_continuous_swell_stays_in_one_run(self):
        grain = Grain(swell=3, wave=8)
        self.assertEqual(list(grain.runs(0, 2, 0)), [[grain(x, 0) for x in range(3)]])

    def test_runs_sample_both_bounds_and_respect_the_maximum_step(self):
        grain = Grain()
        (run,) = list(grain.runs(0, 5, 3, step=2))
        self.assertEqual(run[0], (0, 3))
        self.assertEqual(run[-1], (5, 3))
        for (x, y), (next_x, next_y) in zip(run, run[1:]):
            self.assertGreater(next_x, x)
            self.assertLessEqual(next_x - x, 2)
            self.assertEqual(y, next_y)
        self.assertEqual(list(grain.runs(2, 2, 3)), [[(2, 3)]])

    def test_margin_clips_runs_and_preserves_boundary_samples(self):
        grain = Grain(swell=1, wave=12)
        runs = list(grain.runs(0, 6, 0, margin=(-0.25, 0.75)))
        self.assertEqual(runs, [[grain(x, 0) for x in (0, 1)], [grain(x, 0) for x in (5, 6)]])
        self.assertEqual(list(Grain().runs(0, 2, 3, margin=(3, 3))), [[(0, 3), (1, 3), (2, 3)]])
        self.assertEqual(list(Grain().runs(0, 2, 3, margin=(4, 5))), [])

    def test_invalid_knot_and_ring_parameters(self):
        dimensions = dict(x=0, y=0, radius=6, depth=3)
        for name, value in (
            ("x", float("nan")),
            ("y", float("inf")),
            ("radius", 0),
            ("depth", -1),
            ("falloff", 0),
            ("lean", float("-inf")),
        ):
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                Knot(**(dimensions | {name: value}))

        knot = Knot(**dimensions)
        for options in ({"scale": -1}, {"scale": float("inf")}, {"steps": 2}, {"steps": 8.0}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                knot.ring(**options)

    def test_invalid_field_and_sampling_parameters(self):
        for options in ({"wave": 0}, {"swell": float("nan")}, {"offset": float("inf")}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                Grain(**options)
        with self.assertRaises(TypeError):
            Grain((object(),))

        grain = Grain()
        for first, last, y, step in (
            (2, 1, 0, 1),
            (0, 1, 0, 0),
            (0, 1, 0, -1),
            (float("-inf"), 1, 0, 1),
            (0, float("inf"), 0, 1),
            (0, 1, float("nan"), 1),
            (0, 1, 0, float("nan")),
        ):
            with self.subTest(first=first, last=last, y=y, step=step), self.assertRaises(ValueError):
                list(grain.runs(first, last, y, step=step))

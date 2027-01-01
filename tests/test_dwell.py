"""Verify optimal cyclic holds on small synthetic sequences."""

import sys
import unittest
from fractions import Fraction
from itertools import product
from math import ceil, floor, inf, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.dwell import hold


def _optimal_cycles(targets, exposures, dwell, switch, pins):
    exact_targets = tuple(map(Fraction, targets))
    exact_switch = Fraction(switch)
    doubled_exposures = exposures * 2
    costs = {}
    for cycle in product(*(range(floor(target), ceil(target) + 1) for target in targets)):
        if any(cycle[index] != value for index, value in pins.items()):
            continue
        starts = [index for index, value in enumerate(cycle) if value != cycle[index - 1]]
        if starts:
            ends = starts[1:] + [starts[0] + len(cycle)]
            if any(sum(doubled_exposures[start:end]) < dwell for start, end in zip(starts, ends)):
                continue
        costs[cycle] = exact_switch * len(starts) + sum(
            duration * (value - target) ** 2
            for value, target, duration in zip(cycle, exact_targets, exposures)
        )
    best_cost = min(costs.values(), default=None)
    return {cycle for cycle, cost in costs.items() if cost == best_cost}


class DwellTests(unittest.TestCase):
    def test_matches_exhaustive_search_on_short_loops(self):
        for length in range(1, 5):
            unit_exposures = (1,) * length
            varied_exposures = tuple(1 + index % 3 for index in range(length))
            for targets in product((-0.75, -0.25, 0.0, 0.75, 2.0), repeat=length):
                cases = (
                    (unit_exposures, 1, 0.0, {}),
                    (unit_exposures, 2, 0.375, {}),
                    (varied_exposures, 3, 0.0, {}),
                    (varied_exposures, 2, 0.125, {length - 1: ceil(targets[-1])}),
                )
                for exposures, dwell, switch, pins in cases:
                    with self.subTest(
                        targets=targets, exposures=exposures, dwell=dwell, switch=switch, pins=pins
                    ):
                        expected = _optimal_cycles(targets, exposures, dwell, switch, pins)
                        if expected:
                            cycle = hold(targets, exposures, dwell=dwell, switch=switch, pins=pins)
                            self.assertIsInstance(cycle, tuple)
                            self.assertTrue(all(type(value) is int for value in cycle))
                            self.assertIn(cycle, expected)
                        else:
                            with self.assertRaises(ValueError):
                                hold(targets, exposures, dwell=dwell, switch=switch, pins=pins)

    def test_dwell_accumulates_exposure_across_the_seam(self):
        targets = (0.125, 0.875, 0.875, 0.125)
        exposures = (1, 3, 1, 2)
        self.assertEqual(hold(targets, exposures, dwell=3), (0, 1, 1, 0))
        self.assertEqual(hold(targets, exposures, dwell=4), (1, 1, 1, 1))

    def test_constant_cycle_can_outlast_its_period(self):
        self.assertEqual(hold((-1.0,), dwell=20), (-1,))
        self.assertEqual(hold((-0.375, -0.25), dwell=20), (0, 0))

    def test_exposures_weight_the_rounding_error(self):
        targets = (0.125, 0.75)
        self.assertEqual(hold(targets), (0, 0))
        self.assertEqual(hold(targets, (1, 2)), (1, 1))

    def test_large_exposure_preserves_small_cost_differences(self):
        self.assertEqual(hold((0.5, 0.25), (2**56, 1)), (0, 0))
        self.assertEqual(hold((0.5, 0.75), (2**56, 1)), (1, 1))

    def test_switch_penalty_counts_each_change_including_the_seam(self):
        self.assertEqual(hold((0.125, 0.75), dwell=1), (0, 1))
        self.assertEqual(hold((0.125, 0.75), dwell=1, switch=0.375), (0, 0))
        self.assertEqual(hold((0.0, 0.75, 2.0), dwell=1, switch=0.75), (0, 0, 2))

    def test_pins_force_compatible_rounding(self):
        self.assertEqual(hold((0.125, 0.125, 0.375, 0.125), pins={1: 1, 3: 0}), (0, 1, 1, 0))

    def test_rejects_an_impossible_cycle(self):
        with self.assertRaises(ValueError):
            hold((0.0, 1.0, 0.0))
        with self.assertRaises(ValueError):
            hold((0.25, 0.25), pins={0: 0, 1: 1})

    def test_rejects_invalid_inputs(self):
        for targets in ((), (inf,), (-inf,), (nan,)):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                hold(targets)

        for options in (
            {"exposures": (1,)},
            {"exposures": (0, 1)},
            {"exposures": (1, -2)},
            {"exposures": (1.5, 1)},
            {"exposures": (1, inf)},
            {"dwell": 0},
            {"dwell": -1},
            {"dwell": 1.25},
            {"switch": -0.5},
            {"switch": inf},
            {"switch": nan},
            {"pins": {-1: 0}},
            {"pins": {2: 0}},
            {"pins": {0: 2}},
            {"pins": {0: 0.5}},
            {"pins": {1: 1}},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                hold((0.25, 0.0), **options)

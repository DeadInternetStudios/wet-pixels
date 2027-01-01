"""Verify optimal nested slat selections with exact numerical costs."""

import sys
import unittest
from fractions import Fraction
from itertools import permutations, product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.slats import contract


def _cost(sequence, importance, exposure):
    total = Fraction(0)
    for width, (columns, duration) in enumerate(zip(sequence[1:], exposure), 1):
        for destination, source in enumerate(columns):
            source_centre = Fraction(2 * source + 1, 2)
            destination_centre = Fraction(2 * destination + 1, 2)
            displacement = source_centre * width / len(importance) - destination_centre
            total += duration * (displacement**2 - Fraction(importance[source], 64))
    return total


def _optimal_sequences(importance, exposure):
    size = len(importance)
    costs = {}
    for order in permutations(range(size)):
        sequence = ((), *(tuple(sorted(order[:width])) for width in range(1, size + 1)))
        costs[sequence] = _cost(sequence, importance, exposure)
    best_cost = min(costs.values())
    return {sequence for sequence, cost in costs.items() if cost == best_cost}


class SlatTests(unittest.TestCase):
    def test_matches_exhaustive_search_on_small_surfaces(self):
        for size in range(1, 5):
            unit_exposure = (1,) * size
            varied_exposure = tuple(1 + index % 3 for index in range(size))
            for importance in product((0, 8, 48), repeat=size):
                for exposure in (unit_exposure, varied_exposure):
                    with self.subTest(importance=importance, exposure=exposure):
                        expected = _optimal_sequences(importance, exposure)
                        self.assertIn(contract(importance, exposure=exposure), expected)

    def test_returned_columns_are_strictly_nested_at_every_width(self):
        size = 16
        sequence = contract((0, 65535) * 8, exposure=(65535, 1) * 8)
        self.assertIsInstance(sequence, tuple)
        self.assertEqual(len(sequence), size + 1)
        self.assertEqual(sequence[0], ())
        self.assertEqual(sequence[-1], tuple(range(size)))
        for width, (previous, columns) in enumerate(zip(sequence, sequence[1:]), 1):
            with self.subTest(width=width):
                self.assertEqual(len(columns), width)
                self.assertEqual(columns, tuple(sorted(columns)))
                self.assertLess(set(previous), set(columns))

    def test_longer_exposure_changes_the_retained_columns(self):
        importance = (0, 8, 4)
        unit = ((), (1,), (1, 2), (0, 1, 2))
        held = ((), (2,), (0, 2), (0, 1, 2))
        self.assertEqual(contract(importance), unit)
        self.assertEqual(contract(importance, exposure=(1, 1, 1)), unit)
        self.assertEqual(contract(importance, exposure=(1, 5, 1)), held)

    def test_equal_cost_prefers_the_smaller_preceding_mask(self):
        importance = (0, 0, 0, 8)
        exposure = (1, 1, 1, 1)
        smaller_mask = ((), (3,), (0, 3), (0, 1, 3), (0, 1, 2, 3))
        larger_mask = ((), (1,), (1, 3), (0, 1, 3), (0, 1, 2, 3))
        self.assertEqual(
            _cost(smaller_mask, importance, exposure), _cost(larger_mask, importance, exposure)
        )
        self.assertEqual(contract(importance), smaller_mask)

    def test_rejects_invalid_importance(self):
        for importance in (None, 1, (), (0,) * 17, (-1,), (65536,), (True,), (1.0,), ("1",)):
            with self.subTest(importance=importance), self.assertRaises(ValueError):
                contract(importance)

    def test_rejects_invalid_exposure(self):
        for exposure in (
            1,
            (),
            (1,),
            (1,) * 3,
            (1,) * 17,
            (0, 1),
            (-1, 1),
            (65536, 1),
            (True, 1),
            (1.0, 1),
        ):
            with self.subTest(exposure=exposure), self.assertRaises(ValueError):
                contract((0, 0), exposure=exposure)

"""Check the blocking solver's integer objective by enumerating every path."""

from itertools import pairwise, product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.blocking import _solve


def path_score(costs, path, change, loop):
    switches = sum(left != right for left, right in pairwise(path))
    if loop:
        switches += path[-1] != path[0]
    total = sum(row[key] for row, key in zip(costs, path, strict=True))
    return total + change * switches, switches


class BlockCostTest(unittest.TestCase):
    def test_solver_matches_exhaustive_search(self):
        cases = {
            "wrap changes the optimum": [{5: 0}, {9: 5, 5: 0}, {9: 0, 5: 3}],
            "forced choice after the first row": [
                {11: 2, 4: 0, 7: 6},
                {4: 5, 11: 1},
                {7: 4},
                {7: 3, 11: 0},
            ],
            "fewer switches break a cost tie": [{5: 0}, {2: 0, 5: 2}, {5: 0}],
            "sparse overlapping choices": [
                {9: 2, 4: 0},
                {4: 2, 2: 0, 9: 11},
                {2: 4, 9: 1},
                {4: 0, 9: 1},
            ],
            "one row with tied minima": [{9: 8, 5: 1, 2: 1}],
        }
        for case, costs in cases.items():
            for change, loop in product((0, 1, 2, 6), (False, True)):
                with self.subTest(case=case, change=change, loop=loop):
                    expected = min(path_score(costs, path, change, loop) for path in product(*costs))
                    path = _solve(costs, change, loop)
                    self.assertEqual(len(path), len(costs))
                    for row, key in zip(costs, path):
                        self.assertIn(key, row)
                    self.assertEqual(path_score(costs, path, change, loop), expected)

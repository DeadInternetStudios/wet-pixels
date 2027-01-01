from itertools import permutations
from math import pi
from random import Random

from PIL import Image

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.lattice import turn, _assign


class LatticeTests(unittest.TestCase):
    def test_quarter_turn_and_data_in_transparent_pixels(self):
        image = Image.new("RGBA", (11, 6))
        for y in range(6):
            for x in range(11):
                image.putpixel((x, y), (x, y, x * y, 255 if x % 3 else 0))
        baseline = image
        for n in range(5):
            plan = turn(baseline.size, (3, 1), n * pi / 2)
            result, (u, v) = plan.render(baseline)
            self.assertEqual(len(set(plan.sites)), 66)
            self.assertEqual(plan.at((3, 1)), (0, 0))
            for y in range(6):
                for x in range(11):
                    a, b = plan.at((x, y))
                    self.assertEqual(result.getpixel((a - u, b - v)), baseline.getpixel((x, y)))
            self.assertEqual(result.tobytes(), image.tobytes())
            image = image.transpose(Image.Transpose.ROTATE_270)

    def test_pins_hold_their_internal_steps_without_swallowing_nearby_sites(self):
        size = 17, 12
        plan = None
        for n in range(-9, 10):
            plan = turn(size, (9, 8), n * 0.067, pins=[(9, 3, 13, 9)], previous=plan)
            self.assertEqual(len(set(plan.sites)), size[0] * size[1])
            a, b = plan.at((9, 3))
            for y in range(6):
                for x in range(4):
                    self.assertEqual(plan.at((9 + x, 3 + y)), (a + x, b + y))

    def test_shortest_paths_against_brute_force_for_dense_and_sparse_neighbourhoods(self):
        rng = Random(513)
        for n in range(1, 6):
            for _ in range(23):
                sites = tuple(range(n + 1))
                graph = [
                    {s: rng.randrange(100) for s in sites if rng.random() < 0.54 or s == i}
                    for i in range(n)
                ]
                best = min(
                    sum(graph[i].get(j, 10000) for i, j in enumerate(path))
                    for path in permutations(sites, n)
                )
                path = _assign(graph)
                self.assertEqual(len(set(path)), n)
                self.assertEqual(sum(graph[i][j] for i, j in enumerate(path)), best)

    def test_bad_coordinates_and_conflicts(self):
        for pins in [[(3, 3, 4, 4), (1, 2, 4, 5)], [(1, 0, 1, 1)], [(0, 1, 11, 4)], [(0, 0, 2.1, 3)]]:
            with self.assertRaises(ValueError):
                turn((10, 6), (4, 2), 0.2, pins=pins)
        with self.assertRaises(ValueError):
            turn((30, 30), (30, 2), 0.0)
        with self.assertRaises(ValueError):
            turn((65, 65), (0, 0), 0.0)
        with self.assertRaises(ValueError):
            _assign([{0: 1}, {0: 2}])

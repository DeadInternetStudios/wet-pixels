import sys
import unittest
from math import atan2, dist, nan, pi
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.cane import bend, droop


class CaneTests(unittest.TestCase):
    def test_articulated_length_and_guide(self):
        for turn in [-1.4, -0.1, 0.0, 0.3, 1.2]:
            pole = bend((14, 21), 138, -0.83, turn)
            self.assertEqual(pole.at(0), (14.0, 21.0))
            self.assertEqual(pole.at(138), pole.tip)
            n = len(pole.points) - 1
            for i, (a, b) in enumerate(zip(pole.points, pole.points[1:])):
                self.assertAlmostEqual(dist(a, b), 138 / n)
                self.assertAlmostEqual(dist(a, pole.at((i + 0.4) * 138 / n)), 0.4 * 138 / n)
            for i, angle in ((0, -0.83), (-2, -0.83 + turn)):
                a, b = pole.points[i], pole.points[i + 1]
                self.assertAlmostEqual(atan2(b[1] - a[1], b[0] - a[0]), angle)

    def test_mirror_reverses_the_turn(self):
        a = bend((8.0, 4.0), 126.0, -0.44, 0.6)
        b = bend((-8.0, 4.0), 126.0, pi + 0.44, -0.6)
        for (x, y), (u, v) in zip(a.points, b.points):
            self.assertAlmostEqual(x, -u)
            self.assertAlmostEqual(y, v)

    def test_line_length_vertical_horizontal_and_slack(self):
        for end in [(0, 0), (0, 56), (0, -56), (115, 76), (-8.0, -18.0)]:
            for n in (2, 3, 25, 32):
                for paid in (0.0, 1.0, 62.0, 147.0, 335.0):
                    row = droop((0, 0), end, paid, spans=n)
                    self.assertEqual(row[0], (0.0, 0.0))
                    self.assertEqual(row[-1], end)
                    self.assertEqual(len(row), n + 1)
                    self.assertAlmostEqual(sum(map(dist, row, row[1:])), max(paid, dist((0, 0), end)))
                    self.assertGreaterEqual(row[1][1], end[1] / n - 1e-10)

    def test_bad_station_or_dimensions(self):
        for n in (1, 2049, 2.5):
            with self.assertRaises(ValueError):
                droop((0, 0), (0, 1), 2.0, spans=n)
        for value in (0.0, -3, nan):
            with self.assertRaises(ValueError):
                bend((0, 1), value, 0.0, -0.6)
        with self.assertRaises(ValueError):
            bend((0, 0), 2.0, 1.0, 0.0).at(2.5)


if __name__ == "__main__":
    unittest.main()

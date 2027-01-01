from math import asinh, cosh, dist, fsum, hypot, inf, nan, sinh
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.suspension import hang


START = (0.0, 0.0, 1.0)
END = (6.0, 0.0, 2.0)
LENGTH = 9.0
LOADS = ((0.75, 2.5), (0.25, 1.5), (0.625, 0.0), (0.25, 3.0), (0.5, 1.25))
KNOTS = (0.0, 0.25, 0.5, 0.75, 1.0)


class SuspensionTests(unittest.TestCase):
    def assert_point_near(self, actual, expected, tolerance=1e-10):
        self.assertAlmostEqual(dist(actual, expected), 0.0, delta=tolerance, msg=f"{actual} vs {expected}")

    def test_unloaded_cord_matches_an_analytic_catenary(self):
        scale, left, right = 2.0, -1.0, 0.75
        length = scale * (sinh(right) - sinh(left))
        start = (scale * left, 0.0, scale * cosh(left))
        end = (scale * right, 0.0, scale * cosh(right))
        cord = hang(start, end, length)

        for fraction in (0.0, 0.13, 0.25, 0.5, 0.92, 1.0):
            with self.subTest(fraction=fraction):
                parameter = asinh(sinh(left) + fraction * length / scale)
                self.assert_point_near(cord.at(fraction), (scale * parameter, 0, scale * cosh(parameter)))
                self.assert_point_near(cord.force(fraction), (scale, 0, scale * sinh(parameter)))

    def test_distributed_mass_and_coincident_loads_balance(self):
        cord = hang(START, END, LENGTH, loads=LOADS)
        merged_loads = ((0.25, 4.5), (0.5, 1.25), (0.75, 2.5))
        merged = hang(START, END, LENGTH, loads=merged_loads)

        for fraction, weight in merged_loads:
            with self.subTest(fraction=fraction):
                before, after = cord.force(fraction, after=False), cord.force(fraction)
                self.assert_point_near(tuple(b - a for a, b in zip(before, after)), (0, 0, weight))
                self.assert_point_near(cord.at(fraction), merged.at(fraction))
                self.assert_point_near(after, merged.force(fraction))

        for left, right in zip(KNOTS, KNOTS[1:]):
            left_force, right_force = cord.force(left), cord.force(right, after=False)
            self.assert_point_near(
                tuple(b - a for a, b in zip(left_force, right_force)), (0, 0, (right - left) * LENGTH)
            )
        start_force, end_force = cord.force(0), cord.force(1)
        total_weight = LENGTH + sum(weight for _, weight in LOADS)
        self.assert_point_near(tuple(b - a for a, b in zip(start_force, end_force)), (0, 0, total_weight))

    def test_positions_follow_one_sided_tension_and_preserve_length(self):
        cord = hang(START, END, LENGTH, loads=LOADS)
        self.assertEqual(cord.at(0), START)
        self.assertEqual(cord.at(1), END)
        step = 1e-7
        for left, right in zip(KNOTS, KNOTS[1:]):
            for fraction, direction in ((left, step), (right, -step)):
                with self.subTest(fraction=fraction, direction=direction):
                    anchor, near = cord.at(fraction), cord.at(fraction + direction)
                    tangent = tuple((b - a) / (direction * LENGTH) for a, b in zip(anchor, near))
                    force = cord.force(fraction, after=direction > 0)
                    unit_force = tuple(component / hypot(*force) for component in force)
                    self.assert_point_near(tangent, unit_force, tolerance=5e-7)

        points = [cord.at(i / 2048) for i in range(2049)]
        measured_length = fsum(dist(a, b) for a, b in zip(points, points[1:]))
        self.assertAlmostEqual(measured_length, LENGTH, delta=1e-6)

    def test_reversing_ends_reverses_force_and_material_load_positions(self):
        cord = hang(START, END, LENGTH, loads=LOADS)
        reversed_loads = ((1 - fraction, weight) for fraction, weight in LOADS)
        flipped = hang(END, START, LENGTH, loads=reversed_loads)

        for fraction in (*KNOTS, 0.125, 0.625, 0.875):
            with self.subTest(fraction=fraction):
                self.assert_point_near(cord.at(fraction), flipped.at(1 - fraction))
                for after in (True, False):
                    opposing = tuple(-value for value in flipped.force(1 - fraction, after=not after))
                    self.assert_point_near(cord.force(fraction, after=after), opposing)

    def test_nearly_taut_inclined_cords_reverse_consistently(self):
        start, end = (0, 0, 0), (1, 0, 1)
        for slack, relative_loads in ((2e-12, ()), (1e-6, ((0.25, 5e5), (0.625, 2.5e5)))):
            length = dist(start, end) * (1 + slack)
            loads = tuple((fraction, weight * length) for fraction, weight in relative_loads)
            with self.subTest(slack=slack, loads=loads):
                cord = hang(start, end, length, loads=loads)
                flipped = hang(
                    end, start, length, loads=((1 - fraction, weight) for fraction, weight in loads)
                )
                for fraction in (0.125, 0.25, 0.5, 0.625, 0.875):
                    self.assert_point_near(
                        cord.at(fraction), flipped.at(1 - fraction), tolerance=2e-8 * length
                    )

    def test_rotation_translation_and_proportional_scaling(self):
        def rotate(point):
            x, y, z = point
            return (-y, 0.6 * x + 0.8 * z, -0.8 * x + 0.6 * z)

        def move(point):
            return tuple(scale * value + shift for value, shift in zip(rotate(point), offset))

        scale, offset = 2.5, (1.0, -3.0, 4.0)
        cord = hang(START, END, LENGTH, loads=LOADS)
        moved = hang(
            move(START),
            move(END),
            LENGTH * scale,
            loads=((fraction, weight * scale) for fraction, weight in LOADS),
            gravity=tuple(7 * value for value in rotate((0, 0, -1))),
        )

        for fraction in (*KNOTS, 0.125, 0.625, 0.875):
            with self.subTest(fraction=fraction):
                self.assert_point_near(moved.at(fraction), move(cord.at(fraction)))
                self.assert_point_near(
                    moved.force(fraction), tuple(scale * value for value in rotate(cord.force(fraction)))
                )

    def test_rejects_invalid_supports_lengths_gravity_and_loads(self):
        options = {"a": START, "b": END, "length": LENGTH}
        invalid = {
            "a": ((0, 0), (0, nan, 0)),
            "b": (START, (0, 0, 2), (inf, 0, 0)),
            "length": (-1, 0, dist(START, END), nan, inf),
            "gravity": ((0, 0, 0), (0, inf, 0)),
            "loads": (((0, 1),), ((1, 1),), ((nan, 1),), ((0.5, -1),), ((0.5, inf),), ((0.5, nan),)),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    hang(**(options | {field: value}))

    def test_rejects_nonfinite_and_out_of_range_material_coordinates(self):
        cord = hang(START, END, LENGTH)
        for check in (cord.at, cord.force):
            for fraction in (-0.01, 1.01, nan, inf, -inf):
                with self.subTest(method=check.__name__, fraction=fraction), self.assertRaises(ValueError):
                    check(fraction)

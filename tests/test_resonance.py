"""Check suspended-chain calculations and exposure tables with synthetic inputs."""

import sys
import unittest
from itertools import product
from math import cos, inf, nan, pi, sin, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.resonance import Response, reduce, suspended

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional resonance calculations require NumPy")
class ResonanceTests(unittest.TestCase):
    def test_static_equilibrium_includes_weight_and_relative_spring_torques(self):
        chain = suspended((2, 3), (5, 7), (4, -2), gravity=10, stiffness=(20, 30), wind=(0.65, 0, 0))

        # Gravity contributes 240 and 210. The second spring contributes
        # equal and opposite torques across the two spans.
        restoring = np.array(((290, -30), (-30, 240)))
        np.testing.assert_allclose(restoring @ chain.basis[:, 0], np.array((12, -42)) * 0.65)
        np.testing.assert_array_equal(chain.basis[:, 1:], np.zeros((2, 4)))

    def test_single_pole_has_the_expected_complex_transfer(self):
        # Inertia is 3 * 2**2 = 12, restoring stiffness is 108, and torque is 30.
        # The second driving frequency is exactly at the natural frequency.
        for damping in (0.125, 0.375):
            with self.subTest(damping=damping):
                chain = suspended(
                    (2,),
                    (3,),
                    5,
                    gravity=12,
                    stiffness=36,
                    damping=damping,
                    frequencies=(4, 3),
                    wind=(0.2, 0.5, 0.75),
                )

                off_resonance = 15 / (-84 + 288j * damping)
                at_resonance = -22.5j / (216 * damping)
                expected = (6 / 108, off_resonance.real, off_resonance.imag, 0, at_resonance.imag)
                np.testing.assert_allclose(chain.basis[0], expected, rtol=1e-12, atol=1e-12)

    def test_two_spans_follow_their_analytic_modes(self):
        damping = (0.16, 0.31)
        frequencies = (0.81, 1.73)
        wind = (0, 0.7, 0.4)
        chain = suspended((1, 1), (1, 1), 2, gravity=1, damping=damping, frequencies=frequencies, wind=wind)

        # For two equal unit spans and masses, the squared frequencies are
        # 2 ± sqrt(2). Uniform load gives one unit of each mode's drive.
        root = sqrt(2)
        low = np.array((1, root))
        high = np.array((1, -root))
        for i, omega in enumerate(frequencies):
            with self.subTest(frequency=omega):
                low_transfer = 1 / (2 - root - omega**2 + 2j * damping[0] * sqrt(2 - root) * omega)
                high_transfer = 1 / (2 + root - omega**2 + 2j * damping[1] * sqrt(2 + root) * omega)
                expected = wind[i + 1] * (low * low_transfer + high * high_transfer)
                actual = chain.basis[:, 2 * i + 1] + 1j * chain.basis[:, 2 * i + 2]
                np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-12)

    def test_trace_keeps_span_lengths_and_uses_absolute_angles(self):
        lengths = np.array((2, 3, 5, 7))
        chain = Response(lengths, np.zeros((4, 5)))
        eyes = chain.trace((0, pi / 2, -pi / 2, pi), origin=(-2.5, 6.25))

        expected = ((-2.5, 6.25), (-2.5, 8.25), (0.5, 8.25), (-4.5, 8.25), (-4.5, 1.25))
        np.testing.assert_allclose(eyes, expected, rtol=0, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(np.diff(eyes, axis=0), axis=1), lengths)

    def test_two_axes_reconstruct_exact_rank_two_responses(self):
        directions = np.array(((0.35, -0.75, 0.25, 0.12, -0.31), (-0.1, 0.4, 0.15, 0.6, -0.3)))
        chains = (
            Response(
                np.array((2, 3, 5)), np.array(((0.1, 0.2), (-0.15, 0.25), (0.04, -0.05))) @ directions
            ),
            Response(np.array((4, 6)), np.array(((0.1, -0.26), (-0.3, 0.12))) @ directions),
        )
        table = reduce(*chains, columns=7, rows=5)

        for a, b in product((0, pi / 2, pi, -1.2), repeat=2):
            with self.subTest(a=a, b=b):
                wind = np.array((1, sin(a), cos(a), sin(b), cos(b)))
                uv = table.weights @ wind
                self.assertLessEqual(np.max(abs(uv)), 1 + 1e-12)
                for chain, angles in zip(chains, table.angles(*uv)):
                    np.testing.assert_allclose(angles, chain.basis @ wind, rtol=0, atol=1e-12)

    def test_single_axis_prioritizes_cumulative_eye_displacement(self):
        first = Response(np.array((4, 4)), np.array(((0, 0, 0.08, 0, 0), (0, 0, 0.08, 0, 0))))
        second = Response(np.array((2,)), np.array(((0.2, 0, 0, 0, 0),)))
        third = Response(np.array((6,)), np.array(((0, 0, 0, 0.1, 0),)))
        table = reduce(first, second, third, columns=5, rows=1)

        # The respective eye displacement norms for these directions are
        # sqrt(0.32**2 + 0.64**2), 0.4, and 0.6.
        wind = np.array((1, 0, 1, 1, 0))
        first_angles, second_angles, third_angles = table.angles(*(table.weights @ wind))
        np.testing.assert_allclose(first_angles, first.basis @ wind, rtol=0, atol=1e-12)
        np.testing.assert_allclose(second_angles, (0,), rtol=0, atol=1e-12)
        np.testing.assert_allclose(third_angles, (0,), rtol=0, atol=1e-12)
        np.testing.assert_array_equal(table.weights[1], np.zeros(5))

    def test_odd_grid_has_row_major_coordinates_and_a_true_center_pose(self):
        chain = suspended((2,), (1,), 1)
        table = reduce(chain, columns=5, rows=3)
        coordinates = list(table.coordinates())
        expected = [(u, v) for v in (-1, 0, 1) for u in (-1, -0.5, 0, 0.5, 1)]

        self.assertEqual(coordinates, expected)
        np.testing.assert_array_equal(table.angles(*coordinates[len(coordinates) // 2])[0], (0,))
        self.assertEqual(list(reduce(chain, columns=1, rows=1).coordinates()), [(0, 0)])

    def test_zero_load_produces_a_zero_table(self):
        chain = suspended((2, 5), (1, 3), 0)
        table = reduce(chain, columns=5, rows=3)

        np.testing.assert_array_equal(chain.basis, np.zeros((2, 5)))
        self.assertEqual(table.record(), [5, 3, [0.0] * 5, [0.0] * 5])
        for u, v in table.coordinates():
            np.testing.assert_array_equal(table.angles(u, v)[0], (0, 0))

    def test_suspended_rejects_malformed_and_nonphysical_inputs(self):
        valid = dict(lengths=(2, 3), masses=(1, 3), air=(5, 1))
        invalid = {
            "lengths": ((), ((2, 3),), (2, 0), (2, nan)),
            "masses": ((1,), (1, -3), (1, inf)),
            "air": ((5,), (5, nan)),
            "gravity": (0, inf),
            "damping": (0, (0.2,), (0.2, inf)),
            "stiffness": (-1, (0,), (0, nan)),
            "frequencies": ((1,), (1, -3), (1, inf)),
            "wind": ((1, 0.5), (1, 0.5, nan)),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    suspended(**(valid | {field: value}))

    def test_single_column_still_follows_the_main_response(self):
        chain = suspended([2.0], [1.0], 1.0)
        table = reduce(chain, columns=1, rows=9, limit=1.27)
        expected = reduce(chain, columns=9, rows=1)
        np.testing.assert_allclose(table.weights[1] * 1.27, expected.weights[0])
        np.testing.assert_allclose(table.spans[0][:, 1], 1.27 * expected.spans[0][:, 0])
        with self.assertRaises(ValueError):
            reduce(chain, limit=0.0)

    def test_table_and_trace_reject_invalid_geometry_inputs(self):
        chain = suspended((2, 3), (1, 3), 1)
        table = reduce(chain)
        with self.assertRaises(ValueError):
            reduce()
        with self.assertRaises(ValueError):
            reduce(chain, object())
        for field, count in product(("columns", "rows"), (0, -3, 2, 3.0, True)):
            with self.subTest(field=field, count=count), self.assertRaises(ValueError):
                reduce(chain, **{field: count})
        for u, v in ((nan, 0), (0, inf)):
            with self.subTest(u=u, v=v), self.assertRaises(ValueError):
                table.angles(u, v)
        for angles, origin in (((0,), (0, 0)), ((0, nan), (0, 0)), ((0, 0), (0,)), ((0, 0), (inf, 0))):
            with self.subTest(angles=angles, origin=origin), self.assertRaises(ValueError):
                chain.trace(angles, origin)

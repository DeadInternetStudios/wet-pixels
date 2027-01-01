"""Check tractrix positions, rigid lengths, and closure on synthetic paths."""

import sys
import unittest
from math import cos, cosh, exp, inf, nan, pi, sin, tan, tanh
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.tractrix import trail

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional tractrix tools require NumPy")
class TractrixTests(unittest.TestCase):
    def test_straight_tow_matches_the_analytic_tractrix(self):
        distances = (0.0, 0.3, 0.3, 1.4, 4.0, 2048.0)
        points = np.column_stack((distances, np.zeros(len(distances))))
        length, angle = 1.25, 2 * pi / 3

        joints = trail(points, (length,), (cos(angle), sin(angle)))

        half_tangents = np.array([tan(angle / 2) * exp(-distance / length) for distance in distances])
        angles = 2 * np.arctan(half_tangents)
        expected = points - length * np.column_stack((np.cos(angles), np.sin(angles)))
        np.testing.assert_array_equal(joints[:, 0], points)
        np.testing.assert_allclose(joints[:, 1], expected, rtol=0, atol=1e-12)

    def test_exact_axial_headings_survive_reversals_and_stops(self):
        points = np.array(((0.0, 0.0), (3.0, 0.0), (1.0, 0.0), (1.0, 0.0)))
        offsets = np.array(((0.0, 0.0), (0.5, 0.0), (1.75, 0.0)))

        for direction in (1, -1):
            with self.subTest(direction=direction):
                joints = trail(points, (0.5, 1.25), (2 * direction, 0))
                np.testing.assert_array_equal(joints, points[:, None] - direction * offsets)

    def test_three_dimensional_tow_stays_in_the_plane_of_the_initial_link(self):
        along = np.array((2, -2, 1)) / 3
        side = np.array((2, 1, -2)) / 3
        stations = np.array((0.0, 0.75, 2.25, 3.0))
        points = np.array((3.0, 4.0, -2.0)) + stations[:, None] * along
        length = 1.5

        joints = trail(points, (length,), 5 * side)

        # A perpendicular start gives tanh and sech components of the heading.
        headings = np.array([tanh(s / length) * along + side / cosh(s / length) for s in stations])
        np.testing.assert_allclose(joints[:, 1], points - length * headings, rtol=0, atol=1e-12)

    def test_batches_broadcast_lengths_headings_and_current(self):
        route = np.array(((0, 0), (1, 0), (2, 1), (2, 3)))
        speeds = np.array(((1.0, 1.5, 2.0), (0.75, 1.25, 1.75)))
        points = route[:, None, None, :] * speeds[None, :, :, None]
        lengths = np.array((((0.5, 1.0),), ((1.25, 0.75),)))
        headings = ((1, 0), (0, 2), (-1, 1))
        drift = np.array(((0.25, 0), (0, -0.5), (0.25, 0.5)))

        joints = trail(points, lengths, headings, drift=drift[:, None, None, :])

        self.assertEqual(joints.shape, (4, 2, 3, 3, 2))
        for i, j in np.ndindex(2, 3):
            with self.subTest(row=i, column=j):
                expected = trail(points[:, i, j], lengths[i, 0], headings[j], drift=drift)
                np.testing.assert_allclose(joints[:, i, j], expected, rtol=0, atol=1e-12)
        actual_lengths = np.linalg.norm(np.diff(joints, axis=-2), axis=-1)
        np.testing.assert_allclose(
            actual_lengths, np.broadcast_to(lengths, (4, 2, 3, 2)), rtol=0, atol=1e-12
        )

    def test_current_is_removed_per_interval_and_preserves_world_positions(self):
        points = np.array(((0, 0), (1, 2), (3, 2), (4, 0)))
        drift = np.array(((1.0, 0.5), (-0.25, 1.5), (0.0, -1.0)))
        offsets = np.vstack(((0.0, 0.0), np.cumsum(drift, axis=0)))
        lengths, heading = (1.25, 0.75), (0, 1)

        still = trail(points, lengths, heading)
        carried = trail(points + offsets, lengths, heading, drift=drift)

        np.testing.assert_allclose(carried, still + offsets[:, None], rtol=0, atol=1e-12)

    def test_closed_chain_uses_the_final_drift_and_is_invariant_to_starting_sample(self):
        points = np.array(((0, 0), (4, 0), (5, 3), (2, 5), (-1, 2)))
        drift = np.array(((0.25, 0), (0, -0.5), (0.5, 0), (0, 0.25), (-0.75, 0.25)))
        lengths = (0.8, 1.2)

        joints = trail(points, lengths, (1, 0), drift=drift, closed=True)
        shifted = trail(
            np.roll(points, 2, axis=0), lengths, (1, 0), drift=np.roll(drift, 2, axis=0), closed=True
        )

        self.assertEqual(joints.shape, (5, 3, 2))
        np.testing.assert_allclose(shifted, np.roll(joints, 2, axis=0), rtol=0, atol=1e-9)
        for link, length in enumerate(lengths):
            with self.subTest(link=link):
                hitches = joints[:, link]
                trailers = joints[:, link + 1]
                heading = hitches[0] - trailers[0]
                reopened = trail(np.vstack((hitches, hitches[0])), (length,), heading, drift=drift)

                np.testing.assert_allclose(
                    reopened[:, 1], np.vstack((trailers, trailers[0])), rtol=0, atol=1e-9
                )

    def test_rejects_an_unsettled_closing_heading(self):
        points = ((0, 0), (4, 0), (5, 3), (0, 3))

        with self.assertRaisesRegex(ValueError, "closing heading"):
            trail(points, (1,), (1, 0), closed=True, passes=1)

    def test_rejects_invalid_coordinates_and_broadcast_shapes(self):
        valid = dict(points=((0, 0), (1, 0)), lengths=(1,), heading=(1, 0))
        invalid = (
            {"points": (0, 1)},
            {"points": ((0, 0),)},
            {"points": ((0, 0, 0, 0), (1, 0, 0, 0))},
            {"points": ((0, 0), (nan, 0))},
            {"lengths": 1},
            {"lengths": ()},
            {"lengths": (1, 0)},
            {"lengths": (-1,)},
            {"lengths": (inf,)},
            {"lengths": ((1,), (2,))},
            {"heading": (0, 0)},
            {"heading": (1, inf)},
            {"heading": (1, 0, 0)},
            {"drift": (nan, 0)},
            {"drift": ((0, 0), (1, 0))},
        )
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                trail(**(valid | options))

    def test_rejects_invalid_closure_options(self):
        invalid = (
            {"closed": 1},
            {"tolerance": 0},
            {"tolerance": 1},
            {"tolerance": nan},
            {"passes": 0},
            {"passes": 10001},
            {"passes": True},
            {"passes": 2.5},
        )
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                trail(((0, 0), (1, 0)), (1,), (1, 0), **options)

    def test_output_is_detached_from_inputs(self):
        points = np.array(((0.0, 0.0), (1.0, 0.0)))
        lengths = np.array((0.5,))
        heading = np.array((0.0, 2.0))
        drift = np.array(((0.25, 0.5),))
        inputs = (points, lengths, heading, drift)
        originals = [array.copy() for array in inputs]

        joints = trail(points, lengths, heading, drift=drift)

        for array, original in zip(inputs, originals, strict=True):
            np.testing.assert_array_equal(array, original)
            self.assertFalse(np.shares_memory(joints, array))

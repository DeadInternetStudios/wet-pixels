"""Check the response of jointed rods with synthetic loads and geometry."""

import sys
import unittest
from itertools import product
from math import cos, inf, nan, pi, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.twig import respond

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional twig calculations require NumPy")
class TwigTests(unittest.TestCase):
    def test_single_edge_satisfies_static_and_harmonic_balance(self):
        force = np.full((2, 3, 5), 11.0)
        force[1] = ((9, -2, 1, 0, 0), (4, 3, -2, 5, 0), (-7, 2, 6, 0, -1))
        sway = respond(
            ((8, -3, 0), (10, -3, 0)),
            (-1, 0),
            (21, 3),
            (108,),
            force,
            loss=(0.25, 0.125),
            frequencies=(4, 3),
        )

        # A two-unit arm gives I = 12 and a restoring moment of 108 times the angle.
        # The second frequency is exactly at resonance. Compare sine and cosine
        # equations separately so either phase sign is detectable.
        torque = np.stack((np.zeros(5), -2 * force[1, 2], 2 * force[1, 1]))
        angles = sway.basis[0]
        np.testing.assert_allclose(108 * angles[:, 0], torque[:, 0], atol=1e-12)
        for sine_column, omega in ((1, 4), (3, 3)):
            cosine_column = sine_column + 1
            stiffness = 108 - 12 * omega**2
            damping = 16.5 * omega
            np.testing.assert_allclose(
                stiffness * angles[:, sine_column] - damping * angles[:, cosine_column],
                torque[:, sine_column],
                atol=1e-12,
            )
            np.testing.assert_allclose(
                stiffness * angles[:, cosine_column] + damping * angles[:, sine_column],
                torque[:, cosine_column],
                atol=1e-12,
            )
        np.testing.assert_array_equal(sway.travel[0], np.zeros((3, 5)))
        np.testing.assert_allclose(
            sway.travel[1], 2 * np.stack((np.zeros(5), angles[2], -angles[1])), atol=1e-12
        )

    def test_force_on_one_branch_twists_the_trunk_and_couples_the_sibling(self):
        force = np.zeros((4, 3, 5))
        force[2, 0, :3] = 4, 7, 2
        force[2, 2, 0] = 6
        sway = respond(
            ((0, 0, 0), (2, 0, 0), (2, 1, 0), (2, -2, 0)),
            (-1, 0, 1, 1),
            (13, 2, 3, 5),
            (40, 25, 30),
            force,
            twist=0.4,
            loss=(0.2, 0.1),
            frequencies=(1.2, 2.4),
        )

        # The vertical force supplies six units of twist and twelve of bend at the trunk.
        np.testing.assert_allclose(
            sway.basis[:, :, 0], ((6 / 16, -12 / 40, -4 / 40), (6 / 25, 0, -4 / 25), (0, 0, 0)), atol=1e-12
        )

        # For planar rotations a, b, and c, the node velocities are (0, 2a),
        # (-a-b, 2a), and (2a+2c, 2a). Their kinetic energy gives this inertia.
        inertia = np.array(((63, 3, 20), (3, 3, 0), (20, 0, 20)))
        restoring = np.diag((40, 25, 30))
        dynamic = restoring - 1.2**2 * inertia
        loss = 1.2 * (0.2 * inertia + 0.1 * restoring)
        sine, cosine = sway.basis[:, 2, 1:3].T
        np.testing.assert_allclose(dynamic @ sine - loss @ cosine, (-7, -7, 0), atol=1e-12)
        np.testing.assert_allclose(dynamic @ cosine + loss @ sine, (-2, -2, 0), atol=1e-12)
        self.assertGreater(abs(complex(sine[2], cosine[2])), 0.01)
        a, b, c = sine
        np.testing.assert_allclose(
            sway.travel[1:, :, 1],
            ((0, 2 * a, 0), (-a - b, 2 * a, 0), (2 * a + 2 * c, 2 * a, 0)),
            atol=1e-12,
        )

    def test_pose_composes_parent_rotations_and_preserves_every_length(self):
        points = np.array(((2, -3, 4), (4, -3, 4), (4, -2, 4), (4, -3, 7)))
        parents = (-1, 0, 1, 1)
        sway = respond(points, parents, (0, 1, 1, 1), (12, 4, 8), np.zeros((4, 3, 5)))
        pose, frames = sway.pose(((0, 0, pi / 2), (pi / 2, 0, 0), (0, pi / 2, 0)))

        np.testing.assert_allclose(pose, ((2, -3, 4), (2, -1, 4), (2, -1, 5), (2, 2, 4)), atol=1e-12)
        np.testing.assert_array_equal(pose[0], points[0])
        np.testing.assert_array_equal(frames[0], np.eye(3))
        for child, parent in enumerate(parents[1:], 1):
            self.assertAlmostEqual(
                np.linalg.norm(pose[child] - pose[parent]), np.linalg.norm(points[child] - points[parent])
            )
        for rotations in (np.zeros((4, 3)), ((0, 0, nan), (0, 0, 0), (0, 0, 0))):
            with self.subTest(rotations=rotations), self.assertRaises(ValueError):
                sway.pose(rotations)

    def test_rank_two_reconstruction_stays_within_the_gust_limit(self):
        force = np.zeros((2, 3, 5))
        force[1, :2] = ((2, 0.7, -0.5, 1.4, -0.25), (-0.11, 0.8, 0.75, -0.9, 0.55))
        sway = respond(((1, 1, -3), (1, 1, -1)), (-1, 0), (0, 2), (24,), force)
        limit = 1.7
        table = sway.reduce(columns=5, rows=3, limit=limit)

        weights = table.weights
        max_coordinate = limit * (
            abs(weights[:, 0])
            + np.linalg.norm(weights[:, 1:3], axis=1)
            + np.linalg.norm(weights[:, 3:5], axis=1)
        )
        np.testing.assert_allclose(max_coordinate, (1, 1), atol=1e-12)
        for phase_a, phase_b in product((0, -0.83, pi / 2, pi), repeat=2):
            with self.subTest(phase_a=phase_a, phase_b=phase_b):
                gust = limit * np.array((1, sin(phase_a), cos(phase_a), sin(phase_b), cos(phase_b)))
                uv = table.weights @ gust
                self.assertLessEqual(np.max(abs(uv)), 1 + 1e-12)
                pose, frames = sway.paint(table, *uv)
                expected_pose, expected_frames = sway.pose(sway.basis @ gust)
                np.testing.assert_allclose(pose, expected_pose, atol=1e-12)
                np.testing.assert_allclose(frames, expected_frames, atol=1e-12)

    def test_single_axis_ignores_depth_displacement(self):
        force = np.zeros((2, 3, 5))
        force[1, 1, 0] = 4
        force[1, 2, 1] = 100
        sway = respond(((0, 0, 0), (2, 0, 0)), (-1, 0), (0, 1), (20,), force)
        table = sway.reduce(columns=1, rows=7)

        np.testing.assert_allclose(table.weights, ((0, 0, 0, 0, 0), (1, 0, 0, 0, 0)), atol=1e-12)
        np.testing.assert_allclose(table.angles(0, 1)[0], sway.basis[:, :, 0].ravel(), atol=1e-12)

    def test_invalid_load_and_structure_inputs_raise_value_error(self):
        valid = dict(
            points=((0, 0, 0), (2, 0, 0), (2, 1, 0)),
            parent=(-1, 0, 1),
            mass=(0, 2, 3),
            stiffness=(8, 6),
            force=np.zeros((3, 3, 5)),
        )
        invalid = {
            "points": (((0, 0, 0),), ((0, 0, 0), (2, 0, 0), (2, inf, 0))),
            "parent": ((0, 0, 1), (-1, 2, 1), (-1, 0, 2), (-1, -1, 1), (-1.0, 0.0, 1.0)),
            "mass": ((1, 2), (1, -2, 3), (1, 2, nan)),
            "stiffness": ((6,), (0, 6), (8, inf)),
            "force": (np.zeros((3, 3, 4)), np.full((3, 3, 5), nan)),
            "loss": ((0, 0), (-0.1, 0.2), (0.1,), (0.1, nan)),
            "twist": (0, inf),
            "frequencies": ((1,), (1, 0), (1, nan)),
        }
        for field, variants in invalid.items():
            for value in variants:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    respond(**(valid | {field: value}))

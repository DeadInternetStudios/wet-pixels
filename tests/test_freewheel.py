"""Check discrete angular momentum and point transport on synthetic poses."""

import sys
import unittest
from math import cos, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.freewheel import flight, inertia

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional freewheel calculations require NumPy")
class FreewheelTests(unittest.TestCase):
    def deforming_poses(self):
        return dict(
            times=np.array((0.2, 0.27, 0.43, 0.51, 0.78)),
            points=np.array(
                (
                    ((2, -1, 0), (0, 2, 1), (-1, -1, 2), (0, 1, -2), (24, 17, -50)),
                    ((2, 0, -1), (0, 3, 1), (-1, -1, 3), (0, 1, -2), (20, -30, 4)),
                    ((1, 0, -1), (0, 2, 1), (-2, 0, 2), (1, 1, -2), (100, 20, -90)),
                    ((2, 0, -1), (0, 2, 0), (-2, 0, 3), (1, -1, -2), (-90, 80, 54)),
                    ((2, 1, -1), (-1, 2, 0), (-1, 0, 3), (0, -1, -2), (70, -49, 36)),
                )
            ),
            mass=np.array((1, 2, 3, 4, 0)),
            anchor=1,
            orientation=np.array(((1, 2, 2), (2, 1, -2), (-2, 2, -1))) / 3,
            momentum=np.array((0.42, -0.75, 0.61)),
        )

    def test_inertia_about_the_weighted_center(self):
        # The first three points have weighted center zero before translation.
        points = np.array(((3, 0, 0), (0, 3, 0), (-1, -2, 0), (30, -100, 9))) + (10, -5, 6)
        mass = np.array((1, 2, 3, 0))
        expected = np.array(((5, -1, 0), (-1, 2, 0), (0, 0, 7)))

        np.testing.assert_allclose(inertia(points, mass), expected, rtol=0, atol=1e-12)
        np.testing.assert_allclose(inertia(points, 4e307 * mass), expected, rtol=0, atol=1e-12)
        np.testing.assert_allclose(inertia(2.5 * points, mass), 2.5**2 * expected, rtol=0, atol=1e-12)

    def test_adjacent_cross_products_match_momentum_on_both_sides_of_the_anchor(self):
        options = self.deforming_poses()
        path = flight(**options)
        rotations = path.rotation
        transposed = rotations.swapaxes(-2, -1)
        identity = np.broadcast_to(np.eye(3), rotations.shape)
        np.testing.assert_array_equal(rotations[options["anchor"]], options["orientation"])
        np.testing.assert_allclose(transposed @ rotations, identity, rtol=0, atol=1e-12)
        np.testing.assert_allclose(np.linalg.det(rotations), 1, rtol=0, atol=1e-12)

        points, mass = options["points"], options["mass"]
        centers = np.average(points, weights=mass, axis=1)
        np.testing.assert_allclose(path.center, centers, rtol=0, atol=1e-12)
        world = (points - centers[:, None, :]) @ transposed
        measured = np.average(np.cross(world[:-1], world[1:]), weights=mass, axis=1)
        expected = np.diff(options["times"])[:, None] * options["momentum"]
        np.testing.assert_allclose(measured, expected, rtol=0, atol=2e-11)

    def test_uniform_mass_rescaling_preserves_flight(self):
        options = self.deforming_poses()
        baseline = flight(**options)

        for scale in (1e-300, 3e307):
            with self.subTest(scale=scale):
                scaled = flight(**(options | {"mass": scale * options["mass"]}))
                np.testing.assert_allclose(scaled.center, baseline.center, rtol=0, atol=1e-12)
                np.testing.assert_allclose(scaled.rotation, baseline.rotation, rtol=0, atol=1e-12)

    def test_rigid_principal_axis_turn_follows_the_near_solution(self):
        times = (0.1, 0.3, 0.8, 1.2)
        pose = ((2, 0, 0), (-2, 0, 0), (0, 1, 0), (0, -1, 0))
        # With unit total mass, Izz = (4 + 4 + 1 + 1) / 4. Each interval's
        # weighted cross product is Izz * sin(turn) along the z axis.
        for momentum in (0, 3):
            with self.subTest(momentum=momentum):
                angles = np.r_[0, np.cumsum(np.arcsin(momentum * np.diff(times) / 2.5))]
                expected = [((cos(a), -sin(a), 0), (sin(a), cos(a), 0), (0, 0, 1)) for a in angles]
                path = flight(times, (pose,) * len(times), momentum=(0, 0, momentum))

                np.testing.assert_allclose(path.rotation, expected, rtol=0, atol=1e-12)

    def test_reversing_exposure_order_and_momentum_retraces_the_flight(self):
        options = self.deforming_poses()
        baseline = flight(**options)
        reversed_path = flight(
            -options["times"][::-1],
            options["points"][::-1],
            mass=options["mass"],
            anchor=len(options["times"]) - 1 - options["anchor"],
            orientation=options["orientation"],
            momentum=-options["momentum"],
        )

        np.testing.assert_allclose(reversed_path.center, baseline.center[::-1], rtol=0, atol=1e-12)
        np.testing.assert_allclose(reversed_path.rotation, baseline.rotation[::-1], rtol=0, atol=1e-12)

    def test_carry_maps_a_local_offset_around_the_new_world_center(self):
        options = self.deforming_poses()
        path = flight(**options)
        i = options["anchor"]
        center = np.average(options["points"][i], weights=options["mass"], axis=0)
        marker = center + (1, 0, 0)
        origin = np.array((5, 2, -1))
        world_offset = options["orientation"][:, 0]

        np.testing.assert_allclose(path.carry(i, marker), world_offset, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            path.carry(i, (center, marker), origin), (origin, origin + world_offset), rtol=0, atol=1e-12
        )

    def test_rejects_malformed_flight_inputs(self):
        options = self.deforming_poses()
        invalid = (
            {"times": (0.2, 0.27, 0.27, 0.51, 0.78)},
            {"times": (0.2, 0.27, 0.43, 0.51, np.inf)},
            {"points": options["points"][1:]},
            {"points": options["points"][..., :2]},
            {"anchor": -1},
            {"anchor": len(options["times"])},
            {"momentum": (0, np.nan, 0)},
            {"orientation": np.diag((1, 1, -1))},
            {"orientation": np.diag((1, 1, 2))},
            {"mass": (0, 1, 0, 1, 0)},
            {"mass": (1, 2, 3, 4, -1)},
            {"mass": (1, 2, 3, 4)},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                flight(**(options | overrides))

    def test_rejects_collinear_samples_and_unattainable_momentum(self):
        line = ((-1, 0, 0), (0, 0, 0), (2, 0, 0))
        plate = ((2, 0, 0), (-2, 0, 0), (0, 1, 0), (0, -1, 0))

        with self.assertRaisesRegex(ValueError, "constrain all three axes"):
            flight((0, 1), (line, line))
        with self.assertRaisesRegex(ValueError, "closer exposures"):
            flight((0, 1), (plate, plate), momentum=(0, 0, 3))

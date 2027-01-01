"""Check the constrained brush solver on small synthetic rods."""

import sys
import unittest
from math import atan2, cos, sin
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.barbel import trail

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional barbel calculations require NumPy")
class BarbelTests(unittest.TestCase):
    def moving_brush(self):
        return dict(
            times=np.array((0.0, 0.12, 0.29, 0.53)),
            roots=np.array(((0.2, -0.5, 0.1), (0.25, -0.45, 0.08), (0.22, -0.4, 0.13), (0.17, -0.3, 0.15))),
            guide=np.array(
                (
                    ((1.0, 0.3, -0.2), (0.6, 1.0, 0.3), (-0.2, 0.9, 0.7)),
                    ((1.0, 0.4, -0.1), (0.5, 1.0, 0.4), (-0.3, 0.8, 0.7)),
                    ((0.9, 0.5, 0.1), (0.4, 1.0, 0.5), (-0.3, 0.7, 0.9)),
                    ((0.8, 0.6, 0.2), (0.3, 1.0, 0.5), (-0.2, 0.5, 1.0)),
                )
            ),
            lengths=np.array((0.5, 0.8, 0.4)),
            mass=np.array((0.6, 1.1)),
            stiffness=np.array((12.0, 6.0)),
            loss=0.06,
            drag=np.array(((0.0, 0.0), (0.3, 1.4), (0.9, 0.2), (0.1, 0.8))),
            fluid=np.array(((0.6, -0.8, 0.3), (-0.5, 0.1, 0.7))),
            acceleration=np.array(((-0.2, 0.3, 0.7), (0.4, -0.8, 0.2))),
            velocity=np.array(((0.1, 0.2, 0.0), (0.3, 0.2, 0.0), (-0.1, 0.4, 0.2), (0.0, -0.2, 0.5))),
        )

    def test_curved_rest_shape_follows_a_uniformly_moving_root(self):
        times = np.array((0.0, 0.125, 0.375, 0.75))
        speed = np.array((1.0, 0.5, -2.0))
        roots = (2.0, -3.0, 1.0) + times[:, None] * speed
        guide = ((2, 0, 0), (0, 0, -3), (0, 4, 0))
        offsets = np.array(((0, 0, 0), (0.5, 0, 0), (0.5, 0, -1.25), (0.5, 0.75, -1.25)))

        rod = trail(times, roots, guide, (0.5, 1.25, 0.75), (6.0, 2.0))

        np.testing.assert_allclose(rod.points, roots[:, None, :] + offsets, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            rod.velocity, np.broadcast_to(speed, rod.points.shape), rtol=0, atol=1e-12
        )

    def test_root_first_link_and_segment_lengths_remain_constrained(self):
        options = self.moving_brush()
        rod = trail(**options)
        links = np.diff(rod.points, axis=1)
        lengths = np.broadcast_to(options["lengths"], links.shape[:2])
        first = options["guide"][:, 0]
        first = first / np.linalg.norm(first, axis=1, keepdims=True)
        elapsed = np.diff(options["times"])

        np.testing.assert_array_equal(rod.points[:, 0], options["roots"])
        np.testing.assert_allclose(rod.direction[:, 0], first, rtol=0, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(links, axis=2), lengths, rtol=0, atol=1e-12)
        np.testing.assert_allclose(rod.direction, links / lengths[:, :, None], rtol=0, atol=1e-12)
        np.testing.assert_array_equal(rod.velocity[0], options["velocity"])
        np.testing.assert_allclose(
            rod.velocity[1:], np.diff(rod.points, axis=0) / elapsed[:, None, None], rtol=0, atol=1e-12
        )

    def test_one_free_link_matches_the_implicit_step_angle(self):
        dt, length, mass, acceleration = 0.25, 1.5, 3.0, 7.0
        for stiffness, loss in ((0.0, 0.0), (24.0, 0.0), (24.0, 0.2)):
            with self.subTest(stiffness=stiffness, loss=loss):
                # On the circle the objective reduces to two linear terms in
                # cosine and sine. The previous pose has zero bend error.
                angle = atan2(
                    mass * length * dt**2 * acceleration,
                    mass * length**2 + stiffness * dt * (dt + loss),
                )
                expected = (cos(angle), sin(angle), 0.0)
                rod = trail(
                    (0.0, dt),
                    ((0, 0, 0),) * 2,
                    ((0, 0, -1), (1, 0, 0)),
                    (0.5, length),
                    stiffness,
                    mass=mass,
                    loss=loss,
                    acceleration=(0, acceleration, 0),
                )

                np.testing.assert_allclose(rod.direction[1, 1], expected, rtol=0, atol=1e-9)

    def test_axial_compression_can_reverse_one_free_link(self):
        # A unit link under acceleration -2 for one second has its predicted
        # tip exactly one unit behind the pivot, on the constraint sphere.
        rod = trail(
            (0.0, 1.0),
            ((0, 0, 0),) * 2,
            ((1, 0, 0),) * 2,
            (0.5, 1.0),
            0.0,
            acceleration=(-2, 0, 0),
        )

        np.testing.assert_array_equal(rod.direction[:, 1], ((1, 0, 0), (-1, 0, 0)))
        np.testing.assert_array_equal(rod.points[:, -1], ((1.5, 0, 0), (-0.5, 0, 0)))

    def test_common_mass_and_stiffness_scaling_preserves_the_path(self):
        options = self.moving_brush()
        baseline = trail(**options)
        for scale in (0.25, 9.0):
            with self.subTest(scale=scale):
                properties = dict(mass=scale * options["mass"], stiffness=scale * options["stiffness"])
                scaled = trail(**(options | properties))
                np.testing.assert_allclose(scaled.points, baseline.points, rtol=0, atol=1e-8)

    def test_world_rotation_and_translation_commute_with_the_solve(self):
        options = self.moving_brush()
        baseline = trail(**options)
        rotation = np.array(((-10, 2, 11), (10, -5, 10), (5, 14, 2))) / 15
        shift = (4.5, -2.0, 1.25)
        transformed = {
            key: options[key] @ rotation.T for key in ("guide", "fluid", "acceleration", "velocity")
        }
        transformed["roots"] = options["roots"] @ rotation.T + shift

        rotated = trail(**(options | transformed))

        np.testing.assert_allclose(rotated.points, baseline.points @ rotation.T + shift, rtol=0, atol=1e-8)
        np.testing.assert_allclose(rotated.direction, baseline.direction @ rotation.T, rtol=0, atol=1e-8)
        np.testing.assert_allclose(rotated.velocity, baseline.velocity @ rotation.T, rtol=0, atol=1e-8)

    def test_drag_step_matches_the_projected_fluid_response(self):
        dt, length = 0.25, 1.4
        velocity = np.array(((0, 0, 0), (0, 0, 0), (0, 1.3, 0)))
        current = (0.25, -0.5, 1.5)
        for rate, fluid in ((0.0, current), (1.6, (0, 0, 0)), (1.6, current)):
            with self.subTest(rate=rate, fluid=fluid):
                # The free particle's implicit drag step precedes its projection onto the sphere.
                carried = (velocity[-1] + dt * rate * np.asarray(fluid)) / (1.0 + dt * rate)
                target = (length, 0, 0) + dt * carried
                rod = trail(
                    (0.0, dt),
                    ((0, 0, 0),) * 2,
                    ((1, 0, 0),) * 2,
                    (0.5, length),
                    0.0,
                    velocity=velocity,
                    drag=rate,
                    fluid=fluid,
                )

                np.testing.assert_allclose(
                    rod.direction[1, 1], target / np.linalg.norm(target), rtol=0, atol=1e-9
                )

    def test_acceleration_is_registered_to_each_exposure_and_free_joint(self):
        dt = 0.5
        rest = np.array(((1.5, 0, 0), (2.0, 0, 0)))
        target = np.array(((1.3, 0.6, 0), (1.7, 0.6, -0.3)))
        # Both predicted joints lie exactly on the length constraints, so
        # their zero-stiffness implicit step needs no constraint correction.
        acceleration = np.stack((((8, -9, 6), (-5, 7, 4)), (target - rest) / dt**2))
        rod = trail(
            (0.0, dt),
            ((0, 0, 0),) * 2,
            ((1, 0, 0),) * 3,
            (0.5, 1.0, 0.5),
            0.0,
            mass=(2.0, 0.7),
            acceleration=acceleration,
        )

        np.testing.assert_array_equal(rod.points[0, 2:], rest)
        np.testing.assert_allclose(rod.points[1, 2:], target, rtol=0, atol=1e-8)

    def test_force_parameters_follow_length_and_time_units(self):
        options = self.moving_brush()
        baseline = trail(**options)
        size, time = 3.0, 2.5
        speed = size / time
        converted = dict(
            times=time * options["times"],
            roots=size * options["roots"],
            lengths=size * options["lengths"],
            stiffness=speed**2 * options["stiffness"],
            loss=time * options["loss"],
            drag=options["drag"] / time,
            fluid=speed * options["fluid"],
            acceleration=speed / time * options["acceleration"],
            velocity=speed * options["velocity"],
        )

        scaled = trail(**(options | converted))

        np.testing.assert_allclose(scaled.points, size * baseline.points, rtol=0, atol=1e-8)
        np.testing.assert_allclose(scaled.velocity, speed * baseline.velocity, rtol=0, atol=1e-8)

    def test_rejects_malformed_brush_inputs(self):
        options = self.moving_brush()
        invalid = (
            {"times": (0.0, 0.12, 0.12, 0.53)},
            {"times": (0.0, 0.12, 0.29, np.inf)},
            {"roots": options["roots"][:-1]},
            {"lengths": (0.5,)},
            {"lengths": (0.5, 0.0, 0.4)},
            {"guide": ((0, 0, 0), (1, 0, 0), (1, 0, 0))},
            {"guide": ((1, 0, 0), (-1, 0, 0), (0, 1, 0))},
            {"mass": (0.6, 0.0)},
            {"stiffness": (-1.0, 6.0)},
            {"loss": -0.01},
            {"drag": -0.5},
            {"fluid": np.zeros((4, 3, 3))},
            {"acceleration": (0, np.nan, 0)},
            {"velocity": np.zeros((2, 3))},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                trail(**(options | overrides))

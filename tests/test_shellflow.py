"""Check shell motion and detachment against analytic paths."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.shellflow import follow

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional shell flow calculations require NumPy")
class ShellFlowTests(unittest.TestCase):
    def test_slip_follows_a_great_circle_on_a_sphere(self):
        times = np.array((0.2, 0.25, 0.5, 0.75, 1.04))
        age = times - times[0]
        origin = np.array((3, -1, 5))
        radius = 2.5
        initial_speed = 0.8
        for drag in (0, 1.5):
            with self.subTest(drag=drag):
                path = follow(
                    times,
                    np.broadcast_to(origin, (len(times), 3)),
                    radius * np.eye(3),
                    ((2, 0, 0),),
                    gravity=(0, 0, 0),
                    drag=drag,
                    slip=(6, initial_speed, 0),
                )

                speed = initial_speed * np.exp(-drag * age)
                angle = initial_speed * age if drag == 0 else (initial_speed - speed) / drag
                zero = np.zeros_like(age)
                sites = np.column_stack((np.cos(angle), np.sin(angle), zero))
                tangent = np.column_stack((-np.sin(angle), np.cos(angle), zero))
                np.testing.assert_allclose(path.material[:, 0], sites, rtol=0, atol=1e-12)
                np.testing.assert_allclose(path.points[:, 0], origin + radius * sites, rtol=0, atol=1e-12)
                np.testing.assert_allclose(
                    path.velocity[:, 0], radius * speed[:, None] * tangent, rtol=0, atol=1e-12
                )
                np.testing.assert_allclose(path.reaction[:, 0], -radius * speed**2, rtol=0, atol=1e-12)
                np.testing.assert_array_equal(path.release, (len(times),))

    def test_attached_coordinates_agree_under_a_change_of_world_frame(self):
        times = np.array((0, 0.08, 0.19, 0.36, 0.51))
        centres = np.column_stack((2 * times, -(times**2), 1 + times))
        maps = np.array([((2, t, 0.4), (0.25, 3 + t, 0), (0, 0.1, 1)) for t in times])
        gravity = np.array((0.4, -1.2, -3))
        options = dict(sites=((2, 1, 0), (0, -1, 3)), drag=(0, 1.5), slip=((0, 0, 0.4), (0.4, 0, 0)))
        rotation = np.array(((0, -1, 0), (0, 0, 1), (-1, 0, 0)))
        translation = np.array((5, 3, -7))

        world = follow(times, centres, maps, gravity=gravity, **options)
        moved = follow(
            times,
            centres @ rotation.T + translation,
            rotation @ maps,
            gravity=rotation @ gravity,
            **options,
        )

        attached = centres[:, None, :] + np.einsum("tij,tnj->tni", maps, world.material)
        np.testing.assert_allclose(world.points, attached, rtol=0, atol=1e-12)
        np.testing.assert_allclose(np.linalg.norm(world.material, axis=-1), 1, rtol=0, atol=1e-12)
        np.testing.assert_allclose(moved.material, world.material, rtol=0, atol=1e-11)
        np.testing.assert_allclose(
            moved.points, world.points @ rotation.T + translation, rtol=0, atol=1e-11
        )
        np.testing.assert_allclose(moved.velocity, world.velocity @ rotation.T, rtol=0, atol=1e-11)
        np.testing.assert_allclose(moved.reaction, world.reaction, rtol=0, atol=1e-11)
        np.testing.assert_array_equal(moved.release, (len(times), len(times)))

    def test_pinning_reduces_tangential_drive_and_holds_below_threshold(self):
        times = (0, 0.125, 0.3, 0.5)
        site = (1, 0, 0)
        path = follow(
            times,
            np.zeros((len(times), 3)),
            np.eye(3),
            (site, site),
            gravity=(0, -4, 0),
            drag=0,
            pinning=(5, 1),
        )

        # The second bead starts at rest with tangential acceleration of 3.
        dt = times[1] - times[0]
        angle = 0.5 * 3 * dt**2
        np.testing.assert_array_equal(path.material[:, 0], np.broadcast_to(site, (len(times), 3)))
        np.testing.assert_allclose(
            path.material[1, 1], (np.cos(angle), -np.sin(angle), 0), rtol=0, atol=1e-12
        )
        np.testing.assert_allclose(
            path.velocity[1, 1], -3 * dt * np.array((np.sin(angle), np.cos(angle), 0)), rtol=0, atol=1e-12
        )

    def test_pinned_beads_follow_carrier_until_adhesion_is_exceeded(self):
        times = np.array((0, 0.14, 0.45, 0.63, 0.9, 1.18))
        centres = np.column_stack((4 + 0.3 * times + 0.5 * times**2, -3 + 2 * times, 1 + 0.5 * times**2))
        maps = np.array([((2 + t, 0, 3 * t), (0, 2, 0), (0, 0, 3)) for t in times])
        sites = ((1, 0, 0), (-1, 0, 0))
        gravity = np.array((-1, 0, -5))
        path = follow(times, centres, maps, sites, gravity=gravity, drag=0, pinning=10, adhesion=(0.4, 2.5))

        # The normal at the positive site is parallel to (1, 0, -t).
        # The centre accelerates at (1, 0, 1).
        reaction = (2 - 6 * times) / np.sqrt(1 + times**2)
        first = 2
        attached = slice(0, first + 1)
        offset = np.column_stack((2 + times, np.zeros_like(times), np.zeros_like(times)))
        speed = np.column_stack((0.3 + times, np.full_like(times, 2), times))
        np.testing.assert_array_equal(path.release, (first, len(times)))
        np.testing.assert_array_equal(path.material, np.broadcast_to(sites, path.material.shape))
        np.testing.assert_allclose(
            path.points[attached, 0], (centres + offset)[attached], rtol=0, atol=1e-12
        )
        np.testing.assert_allclose(path.points[:, 1], centres - offset, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            path.velocity[attached, 0], speed[attached] + (1, 0, 0), rtol=0, atol=1e-12
        )
        np.testing.assert_allclose(path.velocity[:, 1], speed - (1, 0, 0), rtol=0, atol=1e-12)
        np.testing.assert_allclose(path.reaction[attached, 0], reaction[attached], rtol=0, atol=1e-12)
        np.testing.assert_allclose(path.reaction[:, 1], -reaction, rtol=0, atol=1e-12)
        np.testing.assert_array_equal(path.reaction[first + 1 :, 0], 0)

        age = (times[first + 1 :] - times[first])[:, None]
        launch = centres[first] + offset[first]
        velocity = speed[first] + (1, 0, 0)
        np.testing.assert_allclose(
            path.points[first + 1 :, 0],
            launch + age * velocity + 0.5 * age**2 * gravity,
            rtol=0,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            path.velocity[first + 1 :, 0], velocity + age * gravity, rtol=0, atol=1e-12
        )

    def test_all_beads_can_release_at_the_first_sample(self):
        times = np.array((1, 1.25, 1.5, 2))
        age = (times - times[0])[:, None]
        path = follow(
            times, np.zeros((len(times), 3)), np.eye(3), ((0, 0, -1),), gravity=(0, 0, -4), adhesion=0
        )

        np.testing.assert_array_equal(path.release, (0,))
        np.testing.assert_allclose(path.points[:, 0], (0, 0, -1) + age**2 * (0, 0, -2), rtol=0, atol=1e-12)
        np.testing.assert_allclose(path.velocity[:, 0], age * (0, 0, -4), rtol=0, atol=1e-12)
        np.testing.assert_array_equal(path.material[:, 0], np.broadcast_to((0, 0, -1), (len(times), 3)))
        np.testing.assert_array_equal(path.reaction[:, 0], (-4, 0, 0, 0))

    def test_rejects_malformed_inputs(self):
        options = dict(
            seconds=(0, 0.1, 0.3, 0.5), centres=np.zeros((4, 3)), maps=np.eye(3), sites=((1, 0, 0),)
        )
        invalid = (
            {"seconds": (0, 0.1, 0.3)},
            {"seconds": (0, 0.1, 0.1, 0.5)},
            {"seconds": (0, 0.1, 0.3, np.inf)},
            {"centres": np.zeros((4, 2))},
            {"maps": np.eye(2)},
            {"maps": np.diag((1, 1, 0))},
            {"sites": ((0, 0, 0),)},
            {"sites": ((1, 0),)},
            {"gravity": (0, -1)},
            {"slip": (0, 1, np.nan)},
            {"drag": -1},
            {"pinning": (-1,)},
            {"adhesion": -1},
            {"adhesion": (0, 1)},
            {"slip": (0, 50, 0), "gravity": (0, 0, 0), "drag": 0},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                follow(**(options | overrides))

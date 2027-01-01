from math import cos, inf, nan, pi, sin
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ImportError:
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.tresses import settle


@unittest.skipIf(np is None, "Optional tress calculations require NumPy")
class TressesTests(unittest.TestCase):
    def test_zero_acceleration_preserves_a_curved_rest_pose(self):
        origins = np.broadcast_to((2.0, -3.0), (4, 1, 2))
        bundle = settle(
            origins,
            ((0.0, pi / 2, 0.0),),
            (2.0, 3.0, 1.0),
            period=1.0,
            stiffness=20.0,
            acceleration=(0.0, 0.0),
            max_cycles=1,
        )

        self.assertLessEqual(bundle.closure, 1e-12)
        expected = (((2.0, -3.0), (2.0, -1.0), (5.0, -1.0), (5.0, 0.0)),)
        for time in (0.0, 0.125, 0.5, 0.99):
            with self.subTest(time=time):
                np.testing.assert_allclose(bundle.at(time), expected, rtol=0, atol=1e-12)

    def test_one_link_balances_spring_and_body_torque(self):
        root = (-2.0, 3.0)
        origins = np.broadcast_to(root, (6, 1, 2))
        length, mass, stiffness, drive = 2.3, 1.5, 30.0, 0.125
        for angle, acceleration in (
            (0.3, (3.5, 0.0)),
            (-0.3, (-3.5, 0.0)),
            (0.4, (0.0, 5.0)),
            (0.25, (3.5, 5.0)),
        ):
            with self.subTest(acceleration=acceleration):
                ax, ay = acceleration
                # The force along the tangent supplies exactly the spring torque.
                torque = mass * length * (ax * cos(angle) - ay * sin(angle))
                rest = angle - drive - torque / stiffness
                bundle = settle(
                    origins,
                    ((rest,),),
                    length,
                    period=1.5,
                    stiffness=stiffness,
                    drive=drive,
                    mass=mass,
                    acceleration=acceleration,
                    friction=6.0,
                    tolerance=1e-10,
                    max_cycles=32,
                )

                self.assertLessEqual(bundle.closure, 1e-10)
                tip = (root[0] + length * sin(angle), root[1] + length * cos(angle))
                for time in (0.0, 0.375, 1.24):
                    np.testing.assert_allclose(bundle.at(time), ((root, tip),), rtol=0, atol=1e-8)

    def test_moving_locks_keep_lengths_at_and_between_samples(self):
        origins = np.array(
            (
                ((1.0, 2.0), (4.0, -2.0)),
                ((1.2, 1.9), (3.9, -1.8)),
                ((0.9, 2.1), (3.8, -2.0)),
                ((0.8, 2.2), (4.1, -2.1)),
            )
        )
        lengths = ((2.0, 1.0), (1.25, 2.75))
        bundle = settle(
            origins,
            ((-0.15, 0.35), (0.25, 0.5)),
            lengths,
            period=2.0,
            stiffness=(75.0, 90.0),
            drive=((0.1,), (-0.15,), (-0.1,), (0.15,)),
            acceleration=(1.0, 3.0),
            friction=8.0,
            tolerance=1e-9,
        )

        self.assertEqual(bundle.angles.shape, (4, 2, 2))
        self.assertLessEqual(bundle.closure, 1e-9)
        for index, key_time in enumerate((0.0, 0.5, 1.0, 1.5)):
            np.testing.assert_array_equal(bundle.at(key_time)[:, 0], origins[index])
            for time in (key_time, key_time + 0.25):
                with self.subTest(time=time):
                    points = bundle.at(time)
                    self.assertEqual(points.shape, (2, 3, 2))
                    measured = np.linalg.norm(np.diff(points, axis=1), axis=2)
                    np.testing.assert_allclose(measured, lengths, rtol=0, atol=1e-12)
                    for turn in (-2, -1, 1, 3):
                        np.testing.assert_allclose(bundle.at(time + turn * 2.0), points, rtol=0, atol=1e-12)

        np.testing.assert_allclose(bundle.at(-1e-8), bundle.at(1e-8), rtol=0, atol=1e-7)
        time = 0.25
        points = bundle.at(time)
        self.assertGreater(np.linalg.norm(points[:, 0] - origins[0]), 0.01)
        self.assertGreater(np.linalg.norm(points[:, 0] - origins[1]), 0.01)
        roots = np.array(((11.0, -7.0), (-2.0, 1.0)))
        moved = bundle.at(time, roots=roots)
        np.testing.assert_array_equal(moved[:, 0], roots)
        np.testing.assert_allclose(moved - roots[:, None, :], points - points[:, :1], rtol=0, atol=1e-12)

    def test_rejects_invalid_solve_inputs(self):
        valid = {
            "origins": np.zeros((4, 1, 2)),
            "angles": ((0.0,),),
            "lengths": 1.0,
            "period": 1.0,
            "stiffness": 10.0,
            "acceleration": (0.0, 0.0),
        }
        invalid = {
            "origins": (np.zeros((3, 1, 2)), np.zeros((4, 2)), np.full((4, 1, 2), inf)),
            "angles": (((0.0,), (0.0,)), ((),), ((nan,),)),
            "lengths": (0.0, inf, (1.0, 2.0)),
            "period": (0.0, nan),
            "stiffness": (0.0, inf),
            "mass": (-1.0, nan),
            "acceleration": ((0.0, 0.0, 0.0), (0.0, inf)),
            "drive": ((0.0, 0.0), nan),
            "friction": (-1.0, inf),
            "loss": (-1.0, nan),
            "iterations": (0, 1.5),
            "max_cycles": (0, True),
            "tolerance": (0.0, inf),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    settle(**(valid | {field: value}))

    def test_rejects_invalid_exposures_and_root_overrides(self):
        bundle = settle(
            np.zeros((4, 1, 2)), ((0.0,),), 1.0, period=1.0, stiffness=10.0, acceleration=(0.0, 0.0)
        )

        for time in (nan, inf, -inf):
            with self.subTest(time=time), self.assertRaises(ValueError):
                bundle.at(time)
        for roots in ((1.0, 2.0), ((1.0, 2.0), (3.0, 4.0)), ((1.0, nan),)):
            with self.subTest(roots=roots), self.assertRaises(ValueError):
                bundle.at(0.1, roots=roots)

    def test_reports_when_cycle_limit_prevents_settling(self):
        with self.assertRaisesRegex(ValueError, "seam"):
            settle(
                np.zeros((4, 1, 2)),
                ((0.0,),),
                1.0,
                period=1.5,
                stiffness=20.0,
                acceleration=(6.0, 0.0),
                tolerance=1e-8,
                max_cycles=1,
            )

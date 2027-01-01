"""Check static equilibrium and rigid link geometry on synthetic strokes."""

import sys
import unittest
from math import pi
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.culm import bend, response

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional culm tools require NumPy")
class BendTests(unittest.TestCase):
    def test_unloaded_stroke_recovers_its_unwrapped_rest_shape(self):
        rest = np.array((0.0, 5 * pi / 2, -2 * pi))
        shape = bend((2.0, 3.0, 1.5), rest, 4.0, np.zeros((3, 2)), start=rest + (0.2, 0.1, -0.3))

        np.testing.assert_allclose(shape.angles, rest, rtol=0, atol=1e-12)
        np.testing.assert_allclose(shape.path, ((0, 0), (0, -2), (3, -2), (3, -3.5)), rtol=0, atol=1e-12)
        np.testing.assert_allclose(shape.torque, (0, 0, 0), rtol=0, atol=1e-12)
        self.assertAlmostEqual(float(shape.potential), 0.0, places=12)

    def test_distributed_loads_balance_joint_moments_and_set_potential(self):
        lengths = (1.25, 0.8, 1.6, 0.45)
        rest = (-0.15, 0.42, 0.1, -0.3)
        stiffness = np.array((5.0, 3.2, 6.1, 2.4))
        loads = np.array(((0.2, -0.15), (-0.45, 0.4), (0.5, -0.6), (0.7, 0.55)))
        tolerance = 1e-12
        shape = bend(lengths, rest, stiffness, loads, tolerance=tolerance)

        np.testing.assert_array_equal(shape.path[0], (0, 0))
        travel = np.diff(shape.path, axis=0)
        np.testing.assert_allclose(np.linalg.norm(travel, axis=1), lengths, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            np.arctan2(travel[:, 0], -travel[:, 1]), shape.angles, rtol=0, atol=1e-12
        )

        moments = []
        for i, joint in enumerate(shape.path[:-1]):
            arms = shape.path[i + 1 :] - joint
            force = loads[i:]
            moments.append(np.sum(arms[:, 0] * force[:, 1] - arms[:, 1] * force[:, 0]))
        np.testing.assert_allclose(
            shape.torque, moments, rtol=0, atol=len(lengths) * max(stiffness) * tolerance
        )
        self.assertLessEqual(shape.residual, max(stiffness) * tolerance)

        change_in_turn = np.diff(shape.angles, prepend=0.0) - np.diff(rest, prepend=0.0)
        np.testing.assert_allclose(shape.torque, stiffness * change_in_turn, rtol=0, atol=1e-12)
        elastic_energy = 0.5 * np.dot(stiffness, change_in_turn**2)
        external_work = np.sum(loads * shape.path[1:])
        self.assertAlmostEqual(float(shape.potential), float(elastic_energy - external_work), places=12)

    def test_opposite_starts_select_mirrored_shapes_under_compression(self):
        # With these parameters, the restoring torque and the load moment agree at ±π/2.
        loads = ((0.0, 3 * pi / 4),)
        left = bend((2.0,), (0.0,), 3.0, loads, start=(-0.1,))
        right = bend((2.0,), (0.0,), 3.0, loads, start=(0.1,))
        centered = bend((2.0,), (0.0,), 3.0, loads)

        np.testing.assert_allclose(right.angles, (pi / 2,), rtol=0, atol=1e-9)
        np.testing.assert_allclose(left.angles, -right.angles, rtol=0, atol=1e-9)
        np.testing.assert_allclose(left.path, right.path * (-1, 1), rtol=0, atol=1e-9)
        np.testing.assert_allclose(left.torque, -right.torque, rtol=0, atol=1e-9)
        self.assertAlmostEqual(float(left.potential), float(right.potential), places=12)
        self.assertLess(right.potential, centered.potential)

    def test_each_broadcast_stroke_matches_an_independent_solve(self):
        lengths = np.array(((0.8, 1.0, 1.2), (1.4, 0.6, 0.9)))[:, None, :]
        rest = (0.0, 0.25, -0.1)
        stiffness = (5.0, 3.0, 2.0)
        loads = np.array((((0, 0), (0, 0), (0, 0)), ((0.0, 0.4), (-0.6, 0.2), (0.7, 0.5))))[None, ...]
        starts = np.array((rest, (0.1, 0.0, 0.2)))[:, None, :]
        original_starts = starts.copy()

        batch = bend(lengths, rest, stiffness, loads, start=starts)

        self.assertEqual(batch.path.shape, (2, 2, 4, 2))
        self.assertEqual(batch.angles.shape, (2, 2, 3))
        self.assertEqual(batch.torque.shape, (2, 2, 3))
        self.assertEqual(batch.potential.shape, (2, 2))
        self.assertEqual(batch.residual.shape, (2, 2))
        np.testing.assert_array_equal(starts, original_starts)
        for i, j in np.ndindex(2, 2):
            single = bend(lengths[i, 0], rest, stiffness, loads[0, j], start=starts[i, 0])
            for name in ("path", "angles", "torque", "potential", "residual"):
                with self.subTest(stroke=(i, j), field=name):
                    np.testing.assert_allclose(
                        getattr(batch, name)[i, j], getattr(single, name), rtol=0, atol=1e-12
                    )

    def test_exhausted_iteration_limit_raises(self):
        with self.assertRaises(RuntimeError):
            bend((2.0,), (0.0,), 3.0, ((0.0, 3 * pi / 4),), start=(0.1,), iterations=1)

    def test_rejects_malformed_inputs(self):
        defaults = dict(
            lengths=(1.0, 2.0), angles=(0.0, 0.25), stiffness=(2.0, 3.0), loads=((0, 0), (0.5, 0))
        )
        invalid = (
            {"lengths": (0.0, 1.0)},
            {"lengths": (1.0, -2.0)},
            {"lengths": (1.0, np.inf)},
            {"angles": (0.0, np.nan)},
            {"stiffness": (2.0, 0.0)},
            {"stiffness": (2.0, -3.0)},
            {"loads": ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))},
            {"loads": ((0.0, 0.0), (1.0, np.inf))},
            {"start": (0.0, 0.1, 0.2)},
            {"start": (0.0, np.nan)},
            {"lengths": (), "angles": (), "stiffness": 1.0, "loads": np.empty((0, 2))},
            {"tolerance": 0.0},
            {"tolerance": np.nan},
            {"iterations": 0},
            {"iterations": 1.5},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                bend(**(defaults | overrides))


@unittest.skipIf(np is None, "Optional culm tools require NumPy")
class ResponseTests(unittest.TestCase):
    def test_constant_load_and_resonant_phase(self):
        for n in (71, 96):
            phase = 2.0 * pi * np.arange(n) * 3.0 / n
            load = np.stack([np.full(n, -1.7), np.cos(phase)])
            x, v = response(load, period=1.5, frequency=[3.0, 2.0], damping=[1.0, 0.25])
            np.testing.assert_allclose(x[0], load[0])
            np.testing.assert_allclose(v[0], 0.0, atol=2.0e-12)
            np.testing.assert_allclose(x[1], 2.0 * np.sin(phase), atol=2.0e-12)
            np.testing.assert_allclose(v[1], 8.0 * pi * np.cos(phase), atol=2.0e-12)

    def test_ringing_across_the_loop(self):
        load = np.zeros(80)
        load[-3:] = 1.0

        def at(drive):
            return response(drive, period=2.0, frequency=4.0, damping=0.36)

        q, r = at(load)
        self.assertGreater(q[0], 0.25)
        self.assertLess(q.min(), -0.07)
        x, v = at(np.roll(load, 13))
        np.testing.assert_allclose(x, np.roll(q, 13), atol=1.0e-12)
        np.testing.assert_allclose(v, np.roll(r, 13), atol=1.0e-12)

    def test_invalid_load_or_mode(self):
        settings = dict(load=[1.0, 2.0, 3.0], period=1.0, frequency=2.0, damping=0.7)
        for key, value in (
            ("load", []),
            ("load", [1.0, np.inf]),
            ("period", 0.0),
            ("frequency", np.nan),
            ("damping", -0.1),
            ("damping", 0.0),
        ):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                response(**(settings | {key: value}))

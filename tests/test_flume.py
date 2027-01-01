"""Exercise the offline tank with static water and a moving sphere."""

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.flume import Flume

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional flume calculations require NumPy")
class FlumeInputTests(unittest.TestCase):
    def test_rejects_invalid_tank_parameters(self):
        options = dict(size=(4, 6, 5), spacing=2.5, depth=2)
        invalid = (
            {"size": (4, 6)},
            {"size": (4, 6, 5.0)},
            {"size": (1024, 1024, 5)},
            {"spacing": 0},
            {"depth": 5},
            {"origin": (0, 0, np.inf)},
            {"samples": 5},
            {"gravity": -1},
            {"pic": 1.1},
            {"friction": -0.1},
            {"tolerance": 0},
            {"iterations": 0},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                Flume(**(options | overrides))


@unittest.skipIf(np is None, "Optional flume calculations require NumPy")
class FlumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("c++") or shutil.which("clang++") or shutil.which("g++")
        if os.name != "posix" or compiler is None:
            raise unittest.SkipTest("The flume requires a local POSIX C++17 compiler")
        probe = subprocess.run(
            [compiler, "-std=c++17", "-fsyntax-only", "-x", "c++", "-"],
            input="static_assert(__cplusplus >= 201703L);\n",
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
        if probe.returncode:
            raise unittest.SkipTest("The local compiler could not compile C++17")

    def test_snapshot_uses_drawing_coordinates_and_copies_marker_state(self):
        tank = Flume((4, 6, 5), 2.5, 2, origin=(17, -3, 11), samples=2)
        state = tank.snapshot()
        count = 4 * 6 * 2 * 2**3
        self.assertEqual(state.shape, (count, 6))
        self.assertEqual(tank.volume, 1.25**3)
        self.assertEqual(len(state) * tank.volume, 4 * 6 * 2 * 2.5**3)
        self.assertEqual(len(np.unique(state[:, :3], axis=0)), count)
        for axis, (lower, samples) in enumerate(zip((12, -10.5, 6), (8, 12, 4))):
            expected = lower + (np.arange(samples) + 0.5) * 1.25
            np.testing.assert_array_equal(np.unique(state[:, axis]), expected)
        np.testing.assert_array_equal(state[:, 3:], 0)

        initial = state.copy()
        state[:] = 99
        np.testing.assert_array_equal(tank.snapshot(), initial)

    def test_rejects_invalid_substeps_without_changing_markers(self):
        tank = Flume((4, 6, 5), 1, 2)
        initial = tank.snapshot()
        ball = ((0, 0, 2, 1),)
        for seconds in (0, np.nan, 1.01):
            with self.subTest(seconds=seconds), self.assertRaises(ValueError):
                tank.advance(seconds)
        bad_clouds = (((0, 0, 2),), ((0, 0, 2, 0),), ((0, 0, np.inf, 1),))
        for cloud in bad_clouds:
            with self.subTest(cloud=cloud), self.assertRaises(ValueError):
                tank.advance(1 / 120, cloud, cloud)
        for after in ((), ((0.75, 0, 2, 1.5),)):
            with self.subTest(after=after), self.assertRaises(ValueError):
                tank.advance(1 / 120, ball, after)
        np.testing.assert_array_equal(tank.snapshot(), initial)

    def test_still_water_stays_level_under_gravity(self):
        tolerance = 4e-5
        tank = Flume((8, 6, 8), 1, 3, tolerance=tolerance)
        initial = tank.snapshot()
        for _ in range(12):
            report = tank.advance(1 / 120)
            self.assertEqual(report.cells, 8 * 6 * 3)
            self.assertGreater(report.iterations, 0)
            self.assertLessEqual(report.residual, tolerance)
            self.assertLess(report.travel, 1e-4)

        state = tank.snapshot()
        np.testing.assert_allclose(state[:, :3], initial[:, :3], rtol=0, atol=1e-4)
        np.testing.assert_allclose(state[:, 3:], 0, rtol=0, atol=1e-3)

    def test_entering_sphere_raises_water_and_conserves_markers(self):
        options = dict(size=(10, 8, 10), spacing=1.5, depth=4, gravity=0)
        tank, replay = Flume(**options), Flume(**options)
        shift = np.array((23.125, 7, -4.5, 0))
        translated = Flume(**options, origin=shift[:3])
        corners = np.array(((-7.5, -6, -6), (7.5, 6, 9)))
        shape = tank.snapshot().shape
        balls = np.array([(0.375, -0.75, 3 - 0.75 * i, 2.25) for i in range(9)])[:, None, :]

        for step, (before, after) in enumerate(zip(balls[:-1], balls[1:]), 1):
            with self.subTest(step=step):
                report = tank.advance(1 / 60, before, after)
                self.assertEqual(replay.advance(1 / 60, before, after), report)
                translated.advance(1 / 60, before + shift, after + shift)

                state = tank.snapshot()
                shifted = translated.snapshot()
                self.assertEqual(state.shape, shape)
                self.assertTrue(np.isfinite(state).all())
                self.assertTrue((state[:, :3] >= corners[0]).all())
                self.assertTrue((state[:, :3] < corners[1]).all())
                np.testing.assert_array_equal(replay.snapshot(), state)
                np.testing.assert_allclose(shifted[:, :3], state[:, :3] + shift[:3], rtol=0, atol=1e-6)
                np.testing.assert_allclose(shifted[:, 3:], state[:, 3:], rtol=0, atol=1e-6)

        self.assertGreater(tank.snapshot()[:, 2].max(), 0)

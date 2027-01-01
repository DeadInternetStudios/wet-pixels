import sys
import unittest
from math import inf, nan
from pathlib import Path

try:
    import numpy as np
except ImportError:
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.undulation import beat


@unittest.skipIf(np is None, "Optional vertebra tools require NumPy")
class UndulationTests(unittest.TestCase):
    def test_locked_head_and_constant_lengths(self):
        for phase in np.linspace(0, 1, 21):
            body = beat(103.0, phase, shoulder=0.294, links=17, origin=(2, 4, 9))
            np.testing.assert_allclose(body.at(30.0, -3.0, 1.0), (32, 1, 10))
            self.assertEqual(len(body.stations), 18)
            np.testing.assert_allclose(
                np.linalg.norm(np.diff(body.center, axis=0), axis=1),
                np.diff(body.stations),
            )

    def test_closed_cycle_and_opposite_tail_beats(self):
        for t in (0.0, 0.25, -0.1875):
            a, b, c = (beat(32.0, u) for u in (t, t + 1.0, t + 0.5))
            np.testing.assert_allclose(a.at(27.0, 7.0, -4.0), b.at(27.0, 7.0, -4.0))
            np.testing.assert_allclose(a.center, c.center * [1, -1, -1], atol=1e-12)
        # A near-zero displacement is expected when the tail crosses the
        # centre line. Check its full excursion over a complete cycle.
        tips = [beat(32.0, u / 16).center[-1, 2] for u in range(16)]
        self.assertGreater(max(tips) - min(tips), 6.0)

    def test_rest_pose_and_invalid_arguments(self):
        poses = beat(16.0, 0.0, yaw=0.0, pitch=0.0, roll=0.0)
        np.testing.assert_allclose(
            poses.at([0.0, 8.0, 16.0], 2.0, 4.0), [[0.0, 2.0, 4.0], [8.0, 2.0, 4.0], [16.0, 2.0, 4.0]]
        )
        for kwargs in (
            {"shoulder": 1.0},
            {"links": True},
            {"links": 0},
            {"power": -1},
            {"roll": nan},
            {"yaw": inf},
            {"pitch": nan},
        ):
            with self.assertRaises(ValueError):
                beat(8.0, 0.5, **kwargs)


if __name__ == "__main__":
    unittest.main()

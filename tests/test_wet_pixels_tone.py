"""Ramp hue at the stage's own exposure, including the open-light invariant."""

from math import exp, hypot, sqrt
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, explain, tone
from wet_pixels.live_watch import Watch
from wet_pixels.vault import write_json

LEAF = ["#52233a", "#8d2834", "#bf4730", "#f17b3d", "#ffac54"]
NIGHT = (0.1839, 0.2122, 0.3152)


class Tone(unittest.TestCase):
    def test_trace_and_watch_a_ramp_without_rendering(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            doc = Drawing(4, 4, pivot=(0, 4))
            doc.cel("ink").dot(LEAF[2], (1, 1))
            doc.save(root / "layer")
            spec = {
                "size": [32, 32],
                "horizon": 8,
                "tone": {"ramps": "colors.json"},
                "actors": [{"source": "layer", "at": [12, 16], "compose": "require"}],
            }
            plan = root / "plan.json"
            write_json(plan, spec)
            watch = Watch(plan)
            self.assertTrue(watch.changed())
            self.assertFalse(watch.changed())
            ramps = {"schema": 1, "ramps": [{"name": "leaf", "inks": LEAF}]}
            write_json(root / "colors.json", ramps)
            self.assertTrue(watch.changed())
            info = explain.trace(plan, 13, 13, light=False)
            self.assertEqual(info["tone"], {"row": 0, "position": 2, "lift": 2, "drop": 2})
            self.assertNotIn("step", info)
            self.assertIn("ramp", explain.describe(info))
            self.assertFalse(watch.changed())

    def assertVector(self, expected, actual):
        for a, b in zip(expected, actual, strict=True):
            self.assertAlmostEqual(a, b, delta=0.001)

    def test_trace_under_a_warm_lamp(self):
        point = 114.5, 36.5 / 0.894427191, 65 / 0.4472135955
        self.assertVector(point, (114.5, 40.8082, 145.3444))
        delta = -10.5, 33 / 0.894427191 - point[1], 71 / 0.4472135955 - point[2]
        self.assertVector(delta, (-10.5, -3.9131, 13.4164))
        dist = hypot(*delta)
        q = (dist / 60) ** 2
        reach = (1 - q) ** 2 / (1 + 4 * q)
        diffuse = 0.085 + 0.36 + 0.64 * delta[2] / dist
        self.assertVector((dist, reach, diffuse), (17.480, 0.6252, 0.9362))
        energy = [k + c * 5 * reach * diffuse for k, c in zip(NIGHT, tone.pigment(LEAF[-1]))]
        self.assertVector(energy, (3.1104, 1.5437, 0.6328))
        self.assertVector([tone.luma(NIGHT), tone.luma(energy)], [0.2136, 1.8110])
        value = tone.shade(LEAF, 2, energy, NIGHT)
        self.assertVector(
            [value[k] for k in ("stops", "g", "raw_gain", "gain", "t")],
            [3.0837, 1.0527, 3.7311, 3.6667, 0.8820],
        )
        self.assertEqual(value["step"], 2)
        self.assertVector(value["light"], [1.2051, 0.9536, 0.8552])
        self.assertVector(value["out"], [0.9213, 0.3317, 0.0709])

    def test_open_light_keeps_every_ink_exact(self):
        for key in [NIGHT, (1.3, 0.5, 0.2), (0, 0, 0)]:
            for i, ink in enumerate(LEAF):
                result = tone.shade(LEAF, i, key, key)
                self.assertEqual(result["step"], 0)
                self.assertEqual(result["out"], tuple(c * e for c, e in zip(tone.pigment(ink), key)))

    def test_open_and_lit_colors_before_highlights_at_three_hours(self):
        def display(rgb):
            peak = max(rgb)
            scale = (0.76 + 0.24 * (1 - exp(-4.16 * (peak - 0.76)))) / peak if peak > 0.76 else 1
            return bytes(round(255 * sqrt(c * scale)) for c in rgb).hex()

        # Open illumination for the same flat, forward-facing texel at midnight, 18:30 and noon.
        cases = [
            (NIGHT, "52211b", "fe431d", "ef8f42"),
            ((0.31153199, 0.25922249, 0.35161044), "6b241c", "ff421d", "f89344"),
            ((1.20976575, 1.25855114, 1.33482323), "d25037", "ff4b28", "ff7c3d"),
        ]
        lamp = 2.92653066, 1.33146456, 0.31756402
        paint = tone.pigment(LEAF[2])
        for key, sky, ordinary, stepped in cases:
            energy = [k + c for k, c in zip(key, lamp)]
            self.assertEqual(display([p * k for p, k in zip(paint, key)]), sky)
            self.assertEqual(display([p * e for p, e in zip(paint, energy)]), ordinary)
            self.assertEqual(display(tone.shade(LEAF, 2, energy, key)["out"]), stepped)

    def test_limits_and_unquantized_exposure(self):
        for i, expected in enumerate([1, 2, 2, 1, 0]):
            self.assertEqual(tone.shade(LEAF, i, [100] * 3, NIGHT)["step"], expected)
            result = tone.shade(LEAF, i, [0.001] * 3, NIGHT, gain_steps=0)
            self.assertEqual(result["step"], -min(i, 2))
            self.assertAlmostEqual(tone.luma(result["out"]), tone.luma(tone.pigment(LEAF[i])) * 0.001)

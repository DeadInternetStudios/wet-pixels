"""Travel is a delayed lookup on the authored hold clock, including through the cycle seam."""

import math
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.wharf import maple
from wet_pixels import stage, stage_field, stage_motion, stage_parts, stage_preview

GUST = {
    "at_ms": 2000,
    "from_x": 0,
    "speed": 60,
    "gain": 0.8,
    "rise_ms": 500,
    "hold_ms": 600,
    "fall_ms": 1400,
    "slant": 0,
}
BEND = {"hz": 0.9, "damping": 0.35}
TABLE = [
    (4400, 0.0500, 40, (0, 0)),
    (5000, 0.4488, 57, (1, 0)),
    (5300, 0.9874, 72, (1, 0)),
    (5600, 0.9961, 74, (2, 0)),
    (6200, 0.5945, 68, (1, 0)),
    (7000, 0.1615, 39, (0, 0)),
]


def make_plan():
    return {
        "size": [160, 96],
        "horizon": 58,
        "wind": 0.05,
        "cycle_ms": 11880,
        "keys": [{"ms": 0}, {"ms": 3000}, {"ms": 3010}, {"ms": 11870}],
        "gusts": [GUST.copy()],
        "lights": [],
        "actors": [
            {
                "name": f"tree-{x}",
                "source": "maple-source",
                "motion": "maple-motion.json",
                "at": [x, 65],
                "ms": 110,
                "wind": {"bend": BEND.copy()},
            }
            for x in range(30, 151, 30)
        ],
    }


class FieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        maple(cls.root)

    def setUp(self):
        self.plan = make_plan()

    def prepare(self):
        return stage.prepare(self.plan, self.root, stage.Atlas())

    def test_six_reference_rows_in_both_banks_and_all_five_arrivals(self):
        self.plan["actors"].append({**self.plan["actors"][-1], "name": "baked", "compose": "never"})
        scene = self.prepare()
        tree = scene["surfaces"][-2]
        self.assertIn("score", tree)
        self.assertNotIn("score", scene["surfaces"][-1])
        self.assertEqual(len(scene["field"]["curves"]), 1)
        self.assertEqual(len(scene["field"]["curves"][0]), 146)
        for t, q, pose, shift in TABLE:
            values = list(stage_preview.poses(scene, t, with_index=True))
            self.assertEqual([item[3] for item in values[-2:]], [pose, pose])
            self.assertAlmostEqual(stage_field.bend_of(scene, tree, t), q, delta=0.00005)
            data = tree["score"]
            self.assertEqual(stage_parts.offsets(data, data["pose"][pose])[-1], shift)
        for face, arrival in zip(scene["surfaces"][2:7], [3080, 3520, 4070, 4510, 5060]):
            first = next(t for t in range(0, 6000, 110) if stage_field.bend_of(scene, face, t) >= 0.5)
            self.assertEqual(first, arrival)

    def test_one_curve_per_shape_and_response_and_amounts_add(self):
        self.plan["actors"][-1]["wind"]["bend"] = {"hz": 2, "damping": 0.4}
        self.plan["gusts"] += [
            {**GUST, "gain": -0.8},
            {**GUST, "gain": 0, "hold_ms": 300},
        ]
        scene = self.prepare()
        self.assertEqual(len(scene["field"]["curves"]), 4)
        for t in range(0, 12000, 67):
            for face in scene["surfaces"][2:]:
                self.assertAlmostEqual(stage_field.bend_of(scene, face, t), 0.05, places=9)

    def test_cycle_wrap_including_a_late_front_and_hold_stagger(self):
        self.plan["gusts"] = [{**GUST, "at_ms": 11100, "speed": 8, "gain": -0.8}]
        for actor in self.plan["actors"]:
            actor["wind"]["stagger"] = True
        scene = self.prepare()
        other = self.prepare()
        rng = random.Random(17)
        actors = scene["surfaces"][2:]
        self.assertGreater(len({f["offset_ms"] for f in actors}), 1)
        for face, repeat in zip(actors, other["surfaces"][2:]):
            offset = face["offset_ms"]
            self.assertEqual(repeat["offset_ms"], offset)
            self.assertIn(offset, [round(k * 1000 / 60) for k in range(7)])
            samples = [stage_field.bend_of(scene, face, t) for t in range(0, 11880, 110)]
            self.assertLess(min(samples), -0.5)
            for t in [0] + [rng.randrange(11880) for _ in range(100)]:
                q = stage_field.bend_of(scene, face, t)
                self.assertAlmostEqual(q, stage_field.bend_of(scene, face, t + 11880), places=9)
                self.assertAlmostEqual(q, stage_field.bend_of(scene, face, t - (t + offset) % 110))

    def test_no_response_upstream_and_slope_delays_the_raw_wind(self):
        self.plan["gusts"] = [{**GUST, "from_x": 90, "speed": -60, "slant": 0.5}]
        scene = self.prepare()
        self.assertAlmostEqual(stage_field.wind_at(scene, (120, 58), 3250), 0.05)
        self.assertAlmostEqual(stage_field.wind_at(scene, (60, 58), 2750), 0.45)
        self.assertAlmostEqual(stage_field.wind_at(scene, (60, 70), 2750), 0.29)
        self.assertAlmostEqual(stage_field.wind_at(scene, (60, 58), 2750 + 11880), 0.45)

    def test_changing_base_breeze_is_sampled_on_the_hold_clock(self):
        self.plan["gusts"] = []
        self.plan["keys"] = [{"ms": 0, "wind": -0.5}, {"ms": 6000, "wind": 0.8}]
        self.plan["actors"][-1]["wind"]["response_ms"] = 0
        scene = self.prepare()
        for face in scene["surfaces"][2:]:
            bank = face["wind"]
            for t in (0, 105, 467, 6021, 11879, 11920):
                held = t - t % 110
                expected, _ = stage_motion._breeze(scene, face, held, bank)
                self.assertAlmostEqual(stage_field.bend_of(scene, face, t), expected)
                if not bank["response_ms"]:
                    self.assertAlmostEqual(stage_field.wind_at(scene, (40, 60), held), expected)

    def test_independent_integral_of_delayed_input(self):
        # Convolve the continuous delayed envelope with the spring impulse response.
        # Integrate directly on a 1 ms midpoint grid, independent of the stored steps.
        self.plan["gusts"][0]["from_x"] = 1.3
        scene = self.prepare()
        face = scene["surfaces"][-1]
        w = math.tau * 0.9
        a = 0.35 * w
        wd = math.sqrt(w * w - a * a)
        for t in range(4500, 9400, 71):
            age = ((t // 110) * 110 - 2000) / 1000 - 148.7 / 60
            integral = 0
            for i in range(max(0, min(2500, round(age * 1000)))):
                s = (i + 0.5) / 1000
                env = min(s / 0.5, 1, (2.5 - s) / 1.4)
                integral += env * math.exp(-a * (age - s)) * math.sin(wd * (age - s)) * w * w / wd
            want = min(1, 0.05 + 0.8 * integral / 1000)
            self.assertAlmostEqual(stage_field.bend_of(scene, face, t), want, delta=0.002)

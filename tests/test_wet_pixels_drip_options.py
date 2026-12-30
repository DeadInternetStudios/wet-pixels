"""Check fixed-timer drip plans through the public stage compiler."""

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.wharf import maple
from wet_pixels import stage


class DripOptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.root = Path(work.name).resolve()
        maple(cls.root)

    def setUp(self):
        self.timer = {"socket": "spray", "interval_ms": 1500, "start_ms": 39, "drop": 1.5}
        self.actor = {
            "name": "maple",
            "source": "maple-source",
            "motion": "maple-motion.json",
            "at": [64, 72],
            "ms": 110,
            "drip": self.timer,
        }

    def build(self, **settings):
        plan = {"size": [128, 96], "horizon": 58, "lights": [], "actors": [self.actor], **settings}
        with tempfile.TemporaryDirectory(dir=self.root) as output:
            dest = Path(output) / "stage"
            report = stage.build(plan, dest, root=self.root, godot=False)
            return report, json.loads((dest / "stage.json").read_text(encoding="utf-8"))

    def test_accepts_timer_with_or_without_optional_fields(self):
        for drip in (self.timer, {"socket": "spray", "interval_ms": 1500}):
            with self.subTest(drip=drip):
                self.actor["drip"] = drip
                _, scene = self.build()
                actor = next(surface for surface in scene["surfaces"] if surface["name"] == "maple")
                self.assertIn("drip", actor)

    def test_drip_requires_an_object_with_known_fields(self):
        for drip in (None, [], {**self.timer, "store_max": 26}):
            with self.subTest(drip=drip):
                self.actor["drip"] = drip
                with self.assertRaisesRegex(ValueError, r"\bdrip\b"):
                    self.build()

    def test_drip_requires_a_named_socket_and_interval(self):
        for key in ("socket", "interval_ms"):
            with self.subTest(missing=key):
                self.actor["drip"] = {name: value for name, value in self.timer.items() if name != key}
                with self.assertRaisesRegex(ValueError, rf"\b{key}\b"):
                    self.build()
        self.actor["drip"] = {**self.timer, "socket": "absent"}
        with self.assertRaisesRegex(ValueError, r"\bsocket\b"):
            self.build()

    def test_drip_rejects_invalid_timer_values(self):
        for key, invalid in (
            ("interval_ms", (0, -1, 1500.0, True, "1500")),
            ("start_ms", (-1, 39.0, True, "39")),
            ("drop", (0, -1, math.inf, math.nan, True, "1.5")),
        ):
            for value in invalid:
                with self.subTest(key=key, value=value):
                    self.actor["drip"] = {**self.timer, key: value}
                    with self.assertRaisesRegex(ValueError, rf"\b{key}\b"):
                        self.build()

    def test_start_must_be_inside_a_stage_cycle_when_repeating(self):
        cycle_ms = 3000
        cycle = {"cycle_ms": cycle_ms, "keys": [{"ms": 0}, {"ms": 1}]}
        self.actor["drip"] = {**self.timer, "start_ms": cycle_ms - 1}
        self.build(**cycle)
        self.actor["drip"] = {**self.timer, "start_ms": cycle_ms}
        self.build()
        with self.assertRaisesRegex(ValueError, r"\bstart_ms\b"):
            self.build(**cycle)

    def test_drip_requires_a_composed_actor(self):
        self.actor["compose"] = "never"
        with self.assertRaisesRegex(ValueError, r"\bcompos\w*\b"):
            self.build()

    def test_drops_move_water_requires_a_boolean(self):
        for value in (0, 1, 1.0, "true", None, []):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, r"\bdrops_move_water\b"):
                    self.build(drops_move_water=value, interaction={"water": True})

    def test_only_enabled_water_movement_requires_water_interaction(self):
        self.build(drops_move_water=False)
        self.build(drops_move_water=True, interaction={"water": True})
        for settings in ({}, {"interaction": {"water": False, "snow": True}}):
            with self.subTest(settings=settings):
                with self.assertRaisesRegex(ValueError, r"\b(?:interaction|water)\b"):
                    self.build(drops_move_water=True, **settings)

    def test_cap_keeps_the_sixteen_greatest_depths_and_names_the_omission(self):
        actors = [{**self.actor, "name": f"maple-{depth}", "at": [64, depth]} for depth in range(66, 82)]
        nearest = {actor["name"] for actor in actors}
        actors.insert(8, {**self.actor, "name": "far-maple", "at": [64, 64]})
        report, scene = self.build(actors=actors)
        surfaces = {surface["name"]: surface for surface in scene["surfaces"]}
        self.assertNotIn("drip", surfaces["far-maple"])
        self.assertEqual({name for name, surface in surfaces.items() if "drip" in surface}, nearest)
        self.assertIn("far-maple", " ".join(report["warnings"]))

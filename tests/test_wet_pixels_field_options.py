"""Validate travelling wind settings through the public Stage builder."""

import math
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import stage


class StageFieldOptions(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        with Image.new("RGBA", (24, 4), (77, 132, 66, 255)) as sheet:
            sheet.save(self.root / "bank.png")
        self.actor = {"source": "bank.png", "at": [16, 18], "cell": [4, 4], "ms": 40}
        self.bend = {"hz": 0.9, "damping": 0.35}
        self.gust = {
            "at_ms": 0,
            "from_x": 0,
            "speed": 60,
            "gain": 0.8,
            "rise_ms": 500,
            "hold_ms": 600,
            "fall_ms": 1400,
            "slant": 0,
        }

    def build(self, *, wind=None, **settings):
        actor = {**self.actor, "wind": {"phases": 2, "signed": True, **(wind or {})}}
        plan = {
            "size": [32, 24],
            "horizon": 10,
            "lights": [],
            "actors": [actor],
            "cycle_ms": 8000,
            "keys": [{"ms": 0}, {"ms": 1}],
            **settings,
        }
        with tempfile.TemporaryDirectory(dir=self.root) as output:
            return stage.build(plan, Path(output) / "stage", root=self.root, godot=False)

    def test_bend_without_gusts_accepts_both_damping_limits_and_boolean_stagger(self):
        for damping, stagger in ((0.05, False), (0.99, True)):
            with self.subTest(damping=damping, stagger=stagger):
                self.build(wind={"bend": {**self.bend, "damping": damping}, "stagger": stagger})

    def test_bend_checks_frequency_and_damping(self):
        for setting, values in (
            ("hz", (0, -0.5, math.inf, math.nan, True, "0.9")),
            ("damping", (0.049, 0.991, None, False, "0.35")),
        ):
            for value in values:
                with self.subTest(setting=setting, value=value):
                    with self.assertRaisesRegex(ValueError, rf"\b{setting}\b"):
                        self.build(wind={"bend": {**self.bend, setting: value}})

    def test_bend_checks_object_and_keys(self):
        for bend in (None, [], {**self.bend, "stiffness": 2}):
            with self.subTest(bend=bend):
                with self.assertRaisesRegex(ValueError, r"\bbend\b"):
                    self.build(wind={"bend": bend})

    def test_stagger_requires_boolean(self):
        for stagger in (0, 1, "true", None):
            with self.subTest(stagger=stagger):
                with self.assertRaisesRegex(ValueError, r"\bstagger\b"):
                    self.build(wind={"bend": self.bend, "stagger": stagger})

    def test_raw_gusts_accept_both_directions_and_zero_start_or_hold(self):
        self.build(gusts=[self.gust, {**self.gust, "at_ms": 90, "from_x": 32, "speed": -60, "hold_ms": 0}])

    def test_gust_checks_field_values(self):
        for setting, values in (
            ("speed", (0, False, math.inf, "60")),
            ("at_ms", (-1, 0.5, True, "0")),
            ("rise_ms", (-1, 0, 0.5, True)),
            ("hold_ms", (-1, 0.5, True)),
            ("fall_ms", (-1, 0, 0.5, True)),
            ("from_x", ("0",)),
            ("gain", ("0.8",)),
            ("slant", ("0",)),
        ):
            for value in values:
                with self.subTest(setting=setting, value=value):
                    with self.assertRaisesRegex(ValueError, rf"\b{setting}\b"):
                        self.build(gusts=[{**self.gust, setting: value}])

    def test_gust_requires_rise_and_fall(self):
        for setting in ("rise_ms", "fall_ms"):
            gust = self.gust.copy()
            del gust[setting]
            with self.subTest(missing=setting):
                with self.assertRaisesRegex(ValueError, rf"\b{setting}\b"):
                    self.build(gusts=[gust])

    def test_gusts_check_objects_and_keys(self):
        for gusts in (None, {}, [60], [{**self.gust, "width": 50}]):
            with self.subTest(gusts=gusts):
                with self.assertRaisesRegex(ValueError, r"\bgusts?\b"):
                    self.build(gusts=gusts)

    def test_gust_tail_longer_than_cycle_reports_both_lengths(self):
        gust = {**self.gust, "rise_ms": 300, "hold_ms": 200, "fall_ms": 500}
        with self.assertRaises(ValueError) as error:
            self.build(cycle_ms=320, gusts=[gust])
        message = str(error.exception)
        self.assertRegex(message, r"\b1000\b")
        self.assertRegex(message, r"\b320\b")

    def test_build_warns_when_cycle_is_not_a_multiple_of_phase_period(self):
        weather = {"wind": {"bend": self.bend}, "gusts": [self.gust]}
        self.assertFalse(self.build(**weather).get("warnings"))
        # 8040 divides into 40 ms holds, but cannot contain a whole number of 80 ms periods.
        report = self.build(cycle_ms=8040, **weather)
        self.assertRegex(" ".join(report["warnings"]), r"(?i)cycle")

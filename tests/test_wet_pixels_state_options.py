"""Check state opt-in and interaction estimates at the stage compiler boundary."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/pixel/scripts"
sys.path.insert(0, str(SCRIPTS))
from wet_pixels import stage

ADDON = Path("addons/wet_pixels")


def stage_files(folder, *, include_addon=True):
    return {
        path.relative_to(folder): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and (include_addon or not path.is_relative_to(folder / "addons"))
    }


class StateOptions(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.plan = {"size": [32, 40], "horizon": 20, "lights": []}

    def build(self, name, *, godot=True, **changes):
        output = self.root / name
        return output, stage.build({**self.plan, **changes}, output, root=self.root, godot=godot)

    def test_state_is_opt_in_for_the_viewer_only(self):
        default, default_report = self.build("default")
        disabled, disabled_report = self.build("disabled", state=False)
        enabled, enabled_report = self.build("enabled", state=True)

        self.assertEqual(stage_files(default), stage_files(disabled))
        released = SCRIPTS / "wet_pixels/compat_020/stage.gd"
        self.assertEqual((default / ADDON / "stage.gd").read_bytes(), released.read_bytes())
        self.assertFalse((default / ADDON / "stage_journal.gd").exists())
        self.assertTrue((enabled / ADDON / "stage_journal.gd").is_file())
        source = (enabled / ADDON / "stage.gd").read_text(encoding="utf-8")
        self.assertRegex(source, r"(?m)^func save_state\(")
        self.assertEqual(
            stage_files(default, include_addon=False), stage_files(enabled, include_addon=False)
        )
        for report in (default_report, disabled_report, enabled_report):
            self.assertNotIn("interaction", report)

    def test_state_requires_a_boolean_even_when_skipping_the_viewer(self):
        for value in (0, 1, 0.0, 1.0, "true", "false", None, [], {}):
            with self.subTest(state=value):
                with self.assertRaisesRegex(ValueError, r"\bstate\b"):
                    self.build("invalid", godot=False, state=value)
                self.assertFalse((self.root / "invalid").exists())

    def test_interaction_report_estimates_the_patch_and_warns_above_8192_cells(self):
        for width, length in ((2730, 3), (256, 32), (2731, 3), (256, 128)):
            cells = width * length
            with self.subTest(cells=cells):
                _, report = self.build(
                    f"patch-{cells}",
                    godot=False,
                    size=[width + 1, length + 22],
                    interaction={"area": [1, 21, width, length]},
                )
                self.assertEqual(report["interaction"]["cells"], cells)
                self.assertEqual(
                    report["interaction"]["fully_awake_ms_estimate"], round(cells * 0.00064, 5)
                )
                cell_warnings = [w for w in report.get("warnings", ()) if re.search(r"\bcells\b", w, re.I)]
                if cells > 8192:
                    self.assertRegex(" ".join(cell_warnings).replace(",", ""), rf"\b{cells}\b")
                else:
                    self.assertFalse(cell_warnings)

    def test_interaction_report_stays_out_of_compiled_files(self):
        settings = {"size": [2731, 23], "state": True}
        plain, _ = self.build("plain", **settings)
        output, report = self.build("interactive", interaction={}, **settings)
        self.assertEqual(report["interaction"]["cells"], 8193)
        self.assertEqual(report["interaction"]["fully_awake_ms_estimate"], 5.24352)
        self.assertEqual(stage_files(output).keys(), stage_files(plain).keys())

        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        project_scene = (output / "stage.tscn").read_text(encoding="utf-8")
        recipe = json.loads(project_scene.split("\nrecipe = ", 1)[1])
        for data in (scene, recipe):
            self.assertIn("interaction", data)
            for key in ("cells", "fully_awake_ms_estimate"):
                self.assertNotIn(key, data)
                self.assertNotIn(key, data["interaction"])
            for warning in report["warnings"]:
                self.assertNotIn(warning, data.get("warnings", ()))

    def test_interaction_limit_still_rejects_32769_cells(self):
        with self.assertRaisesRegex(ValueError, r"\b32768\b"):
            self.build("over-limit", godot=False, size=[3641, 29], interaction={})
        self.assertFalse((self.root / "over-limit").exists())

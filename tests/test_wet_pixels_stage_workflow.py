"""Exercise the path from an existing sheet to a safely updatable game folder."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import cli, pack_index


def tree(root):
    return {
        f.relative_to(root).as_posix(): f.read_bytes() if f.is_file() else None for f in root.rglob("*")
    }


class StageWorkflow(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.game = self.root / "Game With Spaces"
        self.game.mkdir()
        (self.game / "project.godot").write_bytes(
            b'config_version=5\n[application]\nconfig/name="My game"\n'
        )
        self.pack = self.root / "Original files"
        self.pack.mkdir()
        self.source = self.pack / "Walk Right.png"
        paint = Image.new("RGBA", (32, 16), (0, 0, 0, 0))
        paint.paste((255, 17, 5, 255), (3, 2, 12, 15))
        paint.paste((1, 255, 36, 255), (19, 5, 25, 11))
        paint.save(self.source)
        self.timing = self.source.with_suffix(".aseprite")
        header = struct.pack("<IHHHHH", 160, 0xA5E0, 2, 16, 16, 32).ljust(128, b"\0")
        self.timing.write_bytes(
            header + b"".join(struct.pack("<IHHH2xI", 16, 0xF1FA, 0, t, 0) for t in (65, 115))
        )
        self.plan = self.root / "plans" / "room.json"
        self.synced = self.game / "wet_pixels/stages/dock"
        self.addon = self.game / "addons/wet_pixels"

    def call(self, *args, code=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            ret = cli.main([str(a) for a in args])
        self.assertEqual(ret, code, out.getvalue() + err.getvalue())
        if code == 2:
            return err.getvalue()
        return json.loads(out.getvalue())

    def draft(self, *args):
        return self.call("plan", self.source, "--name", "runner", "--cycle", *args, "-o", self.plan)

    def sync(self, *args, code=0):
        return self.call("godot", "sync-stage", "dock", self.plan, "--project", self.game, *args, code=code)

    def test_interaction_plan_keeps_a_large_viewport_bounded_around_the_foot(self):
        self.call("plan", self.source, "--interaction", "--size", 768, 480, "-o", self.plan)
        data = json.loads(self.plan.read_text(encoding="utf-8"))
        patch = data["interaction"]
        self.assertEqual(patch["surface"], "ground")
        x, y = data["actors"][0]["at"]
        left, top, width, length = patch["area"]
        self.assertLessEqual(width * length, 32768)
        self.assertTrue(left <= x < left + width and top <= y < top + length)
        self.assertGreaterEqual(top, data["horizon"])
        self.assertLessEqual(top + length, 480)

    def test_loose_plan_relocates_and_preserves_every_hold(self):
        report = self.draft()
        self.assertEqual((report["frames"], report["duration_ms"], report["pivot"]), (2, 180, [8, 15]))
        spec = json.loads(self.plan.read_text())
        self.assertEqual(spec["actors"][0]["source"], "../Original files/Walk Right.png")
        self.assertEqual(spec["actors"][0]["timing"], "../Original files/Walk Right.aseprite")
        self.assertEqual(len(spec["lights"]), 2)
        self.assertTrue(all(bulb["orbit"] == [0, 0, 0] for bulb in spec["lights"]))
        self.assertEqual(report["cycle_ms"], 24000)
        before = self.plan.read_bytes()
        self.call("plan", self.source, "-o", self.plan, code=2)
        self.assertEqual(before, self.plan.read_bytes())
        moved = self.root / "renamed"
        moved.mkdir()
        shutil.move(self.pack, moved / self.pack.name)
        shutil.move(self.plan.parent, moved / "plans")
        out = self.root / "stage"
        self.call("stage", moved / "plans/room.json", "-o", out)
        actor = json.loads((out / "stage.json").read_text())["surfaces"][-1]
        self.assertEqual([f["ms"] for f in actor["frames"]], [65, 115])
        self.assertEqual(actor["name"], "runner")

    def test_one_zip_member_autoselects_same_path_timing_and_never_extracts_source(self):
        archive = self.root / "Private Pack.zip"
        with ZipFile(archive, "w") as z:
            z.write(self.source, "pack/Walk.png")
            z.write(self.timing, "pack/Walk.ase")
            z.writestr("other/Walk.ase", "different location")
            z.writestr("sample/project.godot", "irrelevant")
        before = archive.read_bytes()
        report = self.call("plan", archive, "-o", self.plan)
        self.assertEqual(report["timing"], "pack/Walk.ase")
        self.assertEqual(report["duration_ms"], 180)
        self.sync()
        self.assertEqual(before, archive.read_bytes())
        self.assertNotIn(b"Private Pack.zip", (self.synced / "stage.tscn").read_bytes())
        self.assertFalse((self.root / "sample").exists())

    def test_member_plan_finds_its_timing_without_reading_other_pngs(self):
        def timing(ms):
            cels = [{"frame": {"x": x, "y": 0, "w": 16, "h": 16}, "duration": ms} for x in (0, 16)]
            return json.dumps({"frames": cels})

        library = self.root / "Library"
        for folder, ms in (("hero", 70), ("other", 90)):
            (library / folder).mkdir(parents=True)
            shutil.copyfile(self.source, library / folder / "Walk.png")
            (library / folder / "Walk.json").write_text(timing(ms))
        with ZipFile(library / "hero" / "Extra.zip", "w") as z:
            z.writestr("LICENSE", "Terms")
            for folder, ms in (("pack", 110), ("else", 130)):
                z.write(self.source, folder + "/Walk.png")
                z.writestr(folder + "/Walk.json", timing(ms))
        for member, found, duration in (
            ("other/Walk.png", "other/Walk.json", 180),
            ("hero/Extra.zip!pack/Walk.png", "hero/Extra.zip!pack/Walk.json", 220),
        ):
            plan = self.root / f"{duration}.json"
            scanner = patch.object(pack_index, "_add_png", wraps=pack_index._add_png)
            with self.subTest(member=member), scanner as scan:
                report = self.call("plan", library, "--member", member, "-o", plan)
                self.assertEqual((report["timing"], report["duration_ms"]), (found, duration))
                scan.assert_not_called()

    def test_reject_ambiguous_pack_or_timing_and_accept_explicit_overrides(self):
        shutil.copyfile(self.source, self.pack / "idle.png")
        self.assertIn("--member", self.call("plan", self.pack, "-o", self.plan, code=2))
        self.source.with_suffix(".json").write_text("{}")
        self.assertIn("--timing", self.call("plan", self.source, "-o", self.plan, code=2))
        self.assertFalse(self.plan.exists())
        report = self.draft("--ms", 200, "--cell", 16, 16)
        self.assertEqual(report["duration_ms"], 400)
        self.assertIsNone(report["timing"])

    def test_larger_sheets_fit_without_resampling_or_implicit_cropping(self):
        source = self.pack / "tall.png"
        Image.new("RGB", (93, 207), "#7788cc").save(source)
        self.assertIn("clips", self.call("plan", source, "--size", 128, 96, "-o", self.plan, code=2))
        self.assertFalse(self.plan.exists())
        report = self.call("plan", source, "-o", self.plan)
        self.assertEqual(report["cell"], [93, 207])
        self.assertGreater(report["size"][1] * 3 // 4, 207)
        scene = json.loads(self.plan.read_text())
        foot = scene["actors"][0]["at"][1]
        self.assertGreater(foot, scene["horizon"])
        self.assertGreaterEqual(foot - 207, 0)
        self.assertLessEqual(foot + 207 + 26, scene["size"][1])

    def test_dry_run_install_resync_and_edit_guards(self):
        src_before = tree(self.pack)
        self.draft()
        game_before = tree(self.game)
        preview = self.sync("--dry-run")
        self.assertEqual(tree(self.game), game_before)
        self.assertTrue(preview["addon"]["created"])
        result = self.sync()
        self.assertEqual(result["created"], ["paint.png", "response.png", "slope.png", "stage.tscn"])
        self.assertEqual(result["scene"], "res://wet_pixels/stages/dock/stage.tscn")
        self.assertEqual((self.game / "project.godot").read_bytes(), game_before["project.godot"])
        self.assertIn("interactive = false", (self.synced / "stage.tscn").read_text())
        for name in ("sources.json", "stage.json", "project.godot", "Walk Right.aseprite"):
            self.assertFalse((self.synced / name).exists())
        snapshot = tree(self.game)
        result = self.sync()
        self.assertEqual(result["created"] + result["updated"] + result["addon"]["updated"], [])
        self.assertEqual(tree(self.game), snapshot)
        spec = json.loads(self.plan.read_text())
        spec["interactive"] = True
        spec["lights"][0]["power"] = 1.37
        self.plan.write_text(json.dumps(spec))
        self.assertEqual(self.sync()["updated"], ["stage.tscn"])
        self.assertIn("interactive = true", (self.synced / "stage.tscn").read_text())
        (self.synced / "paint.png").write_bytes(b"artist edit")
        prior = tree(self.game)
        self.assertIn("locally edited", self.sync(code=2))
        self.assertEqual(tree(self.game), prior)
        self.assertEqual(tree(self.pack), src_before)

    def test_destination_conflict_does_not_install_half_a_project(self):
        self.draft()
        self.synced.mkdir(parents=True)
        (self.synced / "stage.tscn").write_text("a local scene")
        prior = tree(self.game)
        self.assertIn("foreign", self.sync(code=2))
        self.assertEqual(tree(self.game), prior)

    def test_foreign_addon_stops_before_writing_a_stage(self):
        self.draft()
        self.addon.mkdir(parents=True)
        (self.addon / "stage.gd").write_text("local code")
        prior = tree(self.game)
        self.assertIn("foreign", self.sync(code=2))
        self.assertEqual(tree(self.game), prior)

    def test_matching_unmanaged_addon_is_left_unmanaged(self):
        self.draft()
        shutil.copytree(ROOT / "skills/pixel/scripts/wet_pixels/addons/wet_pixels", self.addon)
        prior = tree(self.addon)
        self.assertFalse(self.sync()["addon"]["managed"])
        self.assertEqual(tree(self.addon), prior)

    def test_missing_engine_is_optional_until_required(self):
        bad = self.root / "no-such-godot"
        report = self.call("doctor", "--json", "--bin", bad, code=1)
        self.assertFalse(report["godot_ready"])
        self.assertTrue(report["ok"])
        self.assertEqual(tree(self.game).keys(), {"project.godot"})

    def test_launcher_explains_missing_pillow_without_traceback(self):
        result = subprocess.run(
            [sys.executable, "-ISB", str(ROOT / "pixel.py"), "doctor"],
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pip install", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

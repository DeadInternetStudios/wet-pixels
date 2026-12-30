"""Exercise the Wet Pixels launcher with temporary drawing and PNG files."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

LAUNCHER = Path(__file__).resolve().parents[1] / "pixel.py"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot(folder):
    return {path.relative_to(folder): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


class WetPixelsCLITests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, LAUNCHER, *map(str, args)],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.startswith("pixel: "), result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def png(self, name, color):
        path = self.root / name
        Image.new("RGBA", (1, 1), color).save(path)
        return path

    def test_sync_stages_assets_without_running_godot(self):
        project = (self.root / "Game With Spaces").resolve()
        project.mkdir()
        (project / "project.godot").write_text("config_version=5\n")
        sky = self.png("sky.png", "#9aaada")
        self.run_cli("palette", sky, "-o", "strip.png")
        self.run_cli("new", "--size", 5, 7, "--clip", "turn", "--frames", 3, "-o", "turn")
        actor = project / "wet_pixels/hero"
        args = [
            "godot",
            "sync",
            "hero",
            sky,
            "turn",
            "--project",
            project,
            "--palette",
            "strip.png",
            "--columns",
            2,
        ]
        before = snapshot(project)
        proposed = json.loads(self.run_cli(*args, "--dry-run"))
        self.assertIn("actor.tscn", proposed["created"])
        self.assertEqual(snapshot(project), before)
        report = json.loads(self.run_cli(*args))
        self.assertEqual(report["created"], proposed["created"])
        self.assertEqual(report["scene"], "res://wet_pixels/hero/actor.tscn")
        self.assertEqual(report["clips"], ["idle", "turn"])
        self.assertEqual(report["size"], [5, 7])
        self.assertTrue((actor / "palette.keys.png").is_file())
        self.assertEqual(read_json(actor / "actor.json")["clips"]["turn"]["columns"], 2)
        self.assertFalse((project / "addons").exists())
        self.png("sky.png", "#ed91a0")
        edited = actor / "actor.tscn"
        original = edited.read_bytes()
        edited.write_bytes(original + b"\n")
        before = snapshot(project)
        self.run_cli(*args, status=2)
        self.assertEqual(snapshot(project), before)
        edited.write_bytes(original)
        self.assertIn("idle.png", json.loads(self.run_cli(*args))["updated"])
        self.run_cli("godot", "sync", "../escape", sky, "--project", project, status=2)
        before = snapshot(project)
        self.run_cli("godot", "sync", "bad", sky, sky, "--project", project, status=2)
        self.assertEqual(snapshot(project), before)

    def test_audit_swatches_across_variants(self):
        tile = self.png("tile.png", (21, 54, 65, 33))
        report = json.loads(self.run_cli("swatches", tile))
        self.assertEqual(report["missing"][0]["color"], "#153641")
        self.assertEqual(report["partial"], 1)
        self.run_cli("palette", tile, "-o", "strip.png")
        palette = self.root / "palette.json"
        palette.write_text('{"coat": "#153641"}', encoding="utf-8")
        self.run_cli("new", "--size", 3, 5, "--palette", palette, "-o", "suit")
        for allowed in ("suit", "strip.png", palette):
            stats = json.loads(self.run_cli("swatches", tile, "--against", allowed))
            self.assertEqual((stats["distinct"], stats["missing"], stats["unused"]), (1, [], []))
        self.run_cli("swatches", tile, "--limit", 0, "-o", "inventory.json")
        self.assertEqual(read_json(self.root / "inventory.json")["missing"], [])
        self.run_cli("swatches", tile, "--limit", -1, status=2)

    def test_text_swatch_sources_and_stable_batch_read(self):
        (self.root / "deck.gpl").write_text("GIMP Palette\n10 20 30 Deep sea\n40 50 60 Fog\n")
        (self.root / "other.hex").write_text("0a141e\n28323c\n")
        self.run_cli("new", "--size", 2, 1, "--palette", "deck.gpl", "-o", "paint")
        self.assertEqual(json.loads(self.run_cli("info", "paint"))["palette"]["Deep sea"], "#0a141e")
        self.run_cli("new", "--size", 2, 1, "--palette", "other.hex", "-o", "other")
        self.assertEqual(len(json.loads(self.run_cli("info", "other"))["palette"]), 2)
        sheet = Image.new("RGBA", (4, 1))
        a, b = (10, 20, 30, 255), (40, 50, 60, 255)
        sheet.putdata([a, b, b, a])
        sheet.save(self.root / "art.png")
        self.run_cli("import", "art.png", "--cell", 2, 1, "-o", "poses")
        for palette in ("deck.gpl", "other.hex"):
            audit = json.loads(self.run_cli("swatches", "poses", "--against", palette))
            self.assertEqual(audit["off_palette"], 0)
        for args in ([], ["--stack"]):
            batch = json.loads(self.run_cli("read", "poses", "--frames", 0, 1, *args))
            first, second = [item["visible"] if args else item for item in batch]
            self.assertEqual(first["key"], second["key"])
            self.assertEqual(first["rows"][0], second["rows"][0][::-1])
            if not args:
                (self.root / "patch.json").write_text(json.dumps(batch))
                self.run_cli("write", "poses", "patch.json", "-o", "unchanged")
                self.assertEqual(self.run_cli("info", "poses"), self.run_cli("info", "unchanged"))

    def test_new_and_info_preserve_requested_metadata(self):
        drawing = self.root / "blank drawing"
        palette = self.root / "palette.json"
        palette.write_text('{"sky": "#104070"}', encoding="utf-8")
        self.run_cli(
            "new",
            "--size",
            2,
            1,
            "--frames",
            2,
            "--ms",
            75,
            "--pivot",
            -1,
            1,
            "--clip",
            "sample",
            "--palette",
            palette,
            "-o",
            drawing,
        )

        info = json.loads(self.run_cli("info", drawing))
        self.assertEqual(info["size"], [2, 1])
        self.assertEqual(info["pivot"], [-1, 1])
        self.assertEqual(info["clip"], "sample")
        self.assertEqual(info["palette"], {"sky": "#104070"})
        self.assertEqual([frame["ms"] for frame in info["frames"]], [75, 75])
        self.assertEqual(info["layers"], [{"name": "ink", "role": "paint"}])
        self.assertRegex(info["fingerprint"], r"^[0-9a-f]{64}$")
        self.assertEqual(json.loads(self.run_cli("read", drawing, "--frame", 1))["rows"], ["~~"])

    def test_paint_stack_is_read_only_and_respects_the_pin(self):
        sys.path.insert(0, str(LAUNCHER.parent / "skills/pixel/scripts"))
        self.addCleanup(sys.path.pop, 0)
        from wet_pixels import Drawing

        page = Drawing(8, 8)
        page.add_layer("guide", role="guide")
        page.add_layer("cover")
        page.frames[0].sockets = {"eye": [4, 3]}
        page.cel("ink").rect("#00ff00", 2, 3, 5, 3)
        page.cel("guide").rect("#000000", 2, 3, 5, 3)
        page.cel("cover").dot("#ff0022", (4, 3))
        source = self.root / "work"
        page.save(source)
        stack = self.root / "stack.json"
        status = self.run_cli(
            "read", source, "--stack", "--ruler", "--pin", "eye", "--region", -1, 0, 2, 1, "-o", stack
        )
        self.assertIn("front to back", status)
        view = read_json(stack)
        self.assertNotIn("before", view["visible"])
        self.assertEqual(view["visible"]["at"], [3, 3])
        self.assertEqual(view["stack"]["at"], [3, 3])
        self.assertEqual(
            [view["visible"]["key"][c] for c in view["visible"]["rows"][0]], ["#00ff00", "#ff0022"]
        )
        self.assertEqual(
            [view["stack"]["key"][c] for c in view["stack"]["rows"][0]], [["ink"], ["cover", "ink"]]
        )
        candidate = self.root / "rewritten"
        self.assertIn("read-only", self.run_cli("write", source, stack, "-o", candidate, status=2))
        self.assertFalse(candidate.exists())

    def test_import_preserves_png_pixels_and_source(self):
        source = self.png("sample.png", (16, 32, 48, 96))
        original = source.read_bytes()
        drawing = self.root / "imported"
        self.run_cli("import", source, "-o", drawing)

        self.assertEqual(
            json.loads(self.run_cli("info", drawing)), json.loads(self.run_cli("info", source))
        )
        grid = json.loads(self.run_cli("read", drawing))
        self.assertEqual(grid["size"], [1, 1])
        self.assertEqual(grid["key"][grid["rows"][0]], "#10203060")
        self.assertEqual(source.read_bytes(), original)

    def test_read_and_write_branch_rejects_stale_grid(self):
        source = self.root / "source"
        self.run_cli("new", "--size", 2, 1, "-o", source)
        original = snapshot(source)
        patch = self.root / "grid.json"
        self.run_cli("read", source, "--region", 1, 0, 1, 1, "-o", patch)
        grid = read_json(patch)
        self.assertEqual(
            (grid["layer"], grid["frame"], grid["at"], grid["size"]), ("ink", 0, [1, 0], [1, 1])
        )
        self.assertEqual(grid["rows"], ["~"])
        patch.write_text(json.dumps({**grid, "rows": ["X"], "key": {"X": "#123456"}}), encoding="utf-8")

        branch = self.root / "branch"
        self.run_cli("write", source, patch, "-o", branch)
        written = json.loads(self.run_cli("read", branch))
        row = written["rows"][0]
        self.assertEqual(row[0], "~")
        self.assertEqual(written["key"][row[1]], "#123456")
        branch_files = snapshot(branch)

        rejected = self.root / "rejected"
        self.assertIn("region changed", self.run_cli("write", branch, patch, "-o", rejected, status=2))
        self.assertIn("already exists", self.run_cli("write", source, patch, "-o", source, status=2))
        self.assertFalse(rejected.exists())
        self.assertEqual(snapshot(source), original)
        self.assertEqual(snapshot(branch), branch_files)

    def test_invalid_source_and_output_paths_fail_without_writing(self):
        missing = self.root / "missing.png"
        output = self.root / "imported"
        self.assertIn(missing.name, self.run_cli("import", missing, "-o", output, status=2))
        self.assertFalse(output.exists())

        occupied = self.root / "existing.txt"
        occupied.write_bytes(b"keep")
        self.assertIn("already exists", self.run_cli("new", "--size", 1, 1, "-o", occupied, status=2))
        self.assertIn(
            occupied.name, self.run_cli("new", "--size", 1, 1, "-o", occupied / "child", status=2)
        )
        self.assertEqual(occupied.read_bytes(), b"keep")

    def test_retouch_reapplies_erasures_and_reports_conflicts(self):
        source = self.png("source.png", "#102030")
        edited = self.png("edited.png", "#00000000")
        changed = self.png("changed.png", "#405060")
        pngs = {path: path.read_bytes() for path in (source, edited, changed)}
        patch = self.root / "retouch.json"
        self.run_cli("retouch", source, edited, "-o", patch)
        self.assertEqual(
            read_json(patch)["edits"],
            [{"frame": 0, "layer": "ink", "pixels": [[0, 0, "#102030", "#00000000"]]}],
        )
        patch_bytes = patch.read_bytes()

        reapplied = self.root / "reapplied"
        self.run_cli("reapply", source, patch, "-o", reapplied)
        self.assertEqual(json.loads(self.run_cli("read", reapplied))["rows"], ["~"])

        rejected = self.root / "disputed"
        report = self.root / "disputed.conflicts"
        error = self.run_cli("reapply", changed, patch, "-o", rejected, status=2)
        self.assertIn(report.name, error)
        self.assertFalse(rejected.exists())
        self.assertEqual(
            read_json(report / "cells.json"),
            [
                {
                    "frame": 0,
                    "layer": "ink",
                    "at": [0, 0],
                    "under": "#102030",
                    "new": "#405060",
                    "artist": "#00000000",
                }
            ],
        )
        with Image.open(report / "proof.png") as proof:
            self.assertEqual(proof.format, "PNG")
            proof.verify()
        self.assertEqual({path: path.read_bytes() for path in pngs}, pngs)
        self.assertEqual(patch.read_bytes(), patch_bytes)
        choices = self.root / "choices.json"
        cell = read_json(report / "cells.json")[0]
        choices.write_text(json.dumps([{**cell, "take": "#fee053"}]))
        self.run_cli("reapply", source, patch, "--resolve", choices, "-o", rejected, status=2)
        self.assertFalse(rejected.exists())
        self.run_cli("reapply", changed, patch, "--resolve", choices, "-o", rejected)
        result = json.loads(self.run_cli("read", rejected))
        self.assertEqual(result["key"][result["rows"][0]], "#fee053")
        self.assertEqual({path: path.read_bytes() for path in pngs}, pngs)

    def test_ruler_shows_positions_and_also_saves_editable_patches(self):
        source = self.root / "source"
        self.run_cli("new", "--size", 13, 11, "--frames", 2, "-o", source)
        flags = ("--frames", 1, 0, "--region", 8, 8, 5, 3)
        ordinary = json.loads(self.run_cli("read", source, *flags))
        patch = self.root / "patches.json"
        text = self.run_cli("read", source, *flags, "--ruler", "-o", patch)
        self.assertIn("ink / cel 1", text)
        self.assertIn("ink / cel 0", text)
        self.assertIn("89012", text)
        self.assertEqual(read_json(patch), ordinary)
        self.run_cli("write", source, patch, "-o", self.root / "copy")

    def test_components_outputs_facts_with_coordinates(self):
        png = self.root / "two.png"
        im = Image.new("RGBA", (10, 5))
        for x in range(5, 9):
            for y in range(1, 4):
                if (x, y) != (7, 2):
                    im.putpixel((x, y), (155, 71, 22, 255))
        im.putpixel((5, 0), (50, 40, 0, 4))
        im.save(png)
        source = self.root / "doc"
        self.run_cli("import", png, "--cell", 5, 5, "-o", source)
        data = json.loads(self.run_cli("components", source, "--frames", 1, "--layer", "ink"))
        self.assertEqual(data["layer"], "ink")
        self.assertEqual(
            data["frames"],
            [
                {
                    "frame": 1,
                    "holes": 1,
                    "islands": 1,
                    "small": [{"kind": "hole", "at": [2, 2], "size": 1, "bounds": [2, 2, 1, 1]}],
                }
            ],
        )
        report = self.root / "report.json"
        self.run_cli("components", source, "--largest", 0, "--threshold", 255, "-o", report)
        self.assertEqual([r["islands"] for r in read_json(report)["frames"]], [0, 1])
        self.assertEqual(read_json(report)["frames"][1]["small"], [])
        self.run_cli("components", source, "--frames", -1, status=2)
        self.run_cli("components", source, "--threshold", 0, status=2)

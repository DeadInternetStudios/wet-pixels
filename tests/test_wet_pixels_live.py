"""Exercise live stage publication and recovery without starting Godot."""

import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "skills/pixel/scripts/wet_pixels"
sys.path.insert(0, str(PACKAGE.parent))
from wet_pixels.live import Live


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes() if path.is_file() else None
        for path in folder.rglob("*")
    }


def surfaces(folder):
    return {face["name"]: face for face in read_json(folder / "stage.json")["surfaces"]}


class LiveStage(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name).resolve()
        self.source = root / "Source drawings"
        self.source.mkdir()
        self.plan = self.source / "room.json"
        self.urn = self.source / "Urn.png"
        self.reed = self.source / "Reed.png"
        self.project = root / "Live project"
        Image.new("RGBA", (7, 6), (143, 83, 53, 255)).save(self.urn)
        Image.new("RGBA", (7, 6), (81, 122, 74, 255)).save(self.reed)
        self.spec = {
            "size": [64, 48],
            "horizon": 24,
            "actors": [
                {"name": "urn", "source": self.urn.name, "at": [20, 36]},
                {"name": "reed", "source": self.reed.name, "at": [40, 36]},
            ],
            "lights": [],
        }
        self.save_plan()
        self.live = Live(self.plan, self.project)

    def save_plan(self):
        self.plan.write_text(json.dumps(self.spec), encoding="utf-8")

    def test_click_follows_the_runtime_override_and_uses_the_displayed_generation(self):
        state = self.live.start()
        hit = {
            "generation": state["generation"],
            "actor": "urn",
            "face": 2,
            "pose": 0,
            "screen": [50, 15],
            "cell": [1, 2],
            "flipped": True,
            "ms": 600,
        }
        report = self.live.inspect(hit)
        self.assertIn("Urn.png", report)
        self.assertIn("(1, 2)", report)
        self.assertIn("#8f5335", report)

    def assert_generation(self, state, generation):
        name = f"g{generation:04d}"
        self.assertEqual(state, {"generation": generation, "folder": name, "error": None})
        self.assertEqual(read_json(self.project / "live.json"), state)
        folder = self.project / name
        compiled = ("stage.json", "paint.png", "slope.png", "response.png")
        for file in compiled:
            self.assertTrue((folder / file).is_file(), file)
        self.assertTrue((folder / ".gdignore").is_file())
        for path in folder.iterdir():
            self.assertTrue(path.is_file(), path)
            self.assertNotIn(path.suffix, {".godot", ".gd", ".gdshader", ".import", ".tscn", ".uid"})
        return folder

    def assert_failed_rebuild(self, previous, saved):
        source = snapshot(self.source)
        state = self.live.rebuild()
        generation = previous["generation"] + 1
        folder = previous["folder"]
        self.assertEqual(
            {**state, "error": None}, {"generation": generation, "folder": folder, "error": None}
        )
        self.assertIsInstance(state["error"], str)
        self.assertTrue(state["error"].strip())
        self.assertEqual(read_json(self.project / "live.json"), state)
        self.assertEqual(snapshot(self.project / folder), saved)
        self.assertFalse((self.project / f"g{generation:04d}").exists())
        self.assertEqual(snapshot(self.source), source)
        return state

    def assert_paint(self, folder, face, expected):
        left, top = face["frames"][0]["uv"]
        width, height = face["cell"]
        with Image.open(folder / "paint.png") as paint:
            self.assertEqual(paint.size, tuple(read_json(folder / "stage.json")["atlas"]))
            self.assertLessEqual(left + width, paint.width)
            self.assertLessEqual(top + height, paint.height)
            region = paint.crop((left, top, left + width, top + height))
        self.assertEqual(region.tobytes(), Image.new("RGBA", region.size, expected).tobytes())

    def test_baked_plan_starts_a_standalone_project_with_current_addon(self):
        source = snapshot(self.source)
        self.assertFalse(self.project.exists())

        folder = self.assert_generation(self.live.start(), 1)

        configuration = (self.project / "project.godot").read_text(encoding="utf-8")
        main_scene = re.search(r'^run/main_scene="res://([^"\n]*live\.tscn)"$', configuration, re.M)
        self.assertIsNotNone(main_scene)
        self.assertTrue((self.project / main_scene[1]).is_file())
        addon = Path("addons/wet_pixels")
        for filename in ("stage.gd", "stage_compose.gd"):
            self.assertEqual(
                (self.project / addon / filename).read_bytes(), (PACKAGE / addon / filename).read_bytes()
            )
        self.assertNotIn("score", surfaces(folder)["reed"])
        self.assertFalse((folder / "ident.png").exists())
        self.assert_paint(folder, surfaces(folder)["reed"], (81, 122, 74, 255))
        self.assertEqual(snapshot(self.source), source)

    def test_malformed_plan_keeps_last_generation_until_repaired(self):
        good = self.live.start()
        folder = self.assert_generation(good, 1)
        saved = snapshot(folder)
        self.plan.write_text('{"actors":', encoding="utf-8")

        failed = self.assert_failed_rebuild(good, saved)
        self.plan.write_text("[]", encoding="utf-8")
        self.assert_failed_rebuild(failed, saved)

        self.spec["hour"] = 6
        self.save_plan()
        source = snapshot(self.source)
        recovered = self.assert_generation(self.live.rebuild(), 4)
        self.assertEqual(read_json(recovered / "stage.json")["hour"], 6)
        self.assertEqual(snapshot(self.source), source)

    def test_missing_drawing_keeps_last_generation_until_restored(self):
        good = self.live.start()
        self.assert_generation(good, 1)
        color = (67, 144, 117, 255)
        Image.new("RGBA", (7, 6), color).save(self.reed)
        good = self.live.rebuild()
        folder = self.assert_generation(good, 2)
        saved = snapshot(folder)
        self.reed.unlink()

        failed = self.assert_failed_rebuild(good, saved)
        self.assertIn(self.reed.name, failed["error"])

        color = (37, 171, 190, 255)
        Image.new("RGBA", (7, 6), color).save(self.reed)
        source = snapshot(self.source)
        recovered = self.assert_generation(self.live.rebuild(), 4)
        self.assert_paint(recovered, surfaces(recovered)["reed"], color)
        self.assertEqual(snapshot(self.source), source)

    def test_repaint_to_match_another_sprite_keeps_both_rectangles(self):
        first = self.assert_generation(self.live.start(), 1)
        old = surfaces(first)
        color = (81, 122, 74, 255)
        Image.new("RGBA", (7, 6), color).save(self.urn)
        source = snapshot(self.source)

        second = self.assert_generation(self.live.rebuild(), 2)

        new = surfaces(second)
        for name in ("urn", "reed"):
            with self.subTest(surface=name):
                self.assertEqual(new[name]["frames"][0]["uv"], old[name]["frames"][0]["uv"])
                self.assert_paint(second, new[name], color)
        self.assertEqual(snapshot(self.source), source)

    def test_resize_keeps_unaffected_surfaces_at_their_previous_uv(self):
        first = self.assert_generation(self.live.start(), 1)
        old = surfaces(first)
        color = (224, 153, 64, 255)
        Image.new("RGBA", (7, 14), color).save(self.reed)

        second = self.assert_generation(self.live.rebuild(), 2)

        new = surfaces(second)
        for name in old.keys() - {"reed"}:
            with self.subTest(surface=name):
                self.assertEqual(new[name]["frames"][0]["uv"], old[name]["frames"][0]["uv"])
        self.assertEqual(new["reed"]["cell"], [7, 14])
        self.assert_paint(second, new["reed"], color)
        self.assert_paint(second, new["urn"], (143, 83, 53, 255))


if __name__ == "__main__":
    unittest.main()

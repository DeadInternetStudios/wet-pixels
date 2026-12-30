"""Compiled motion plans match the independently baked first room."""

import json
import sys
import tempfile
import unittest
from base64 import b64decode
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.first_room import make_plan
from wet_pixels import stage, stage_preview


def maple(records):
    return next(record for record in records if record["name"] == "maple")


class StageComposition(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.plan = make_plan(self.root)
        self.maple = maple(self.plan["actors"])

    def use_maple_motion(self):
        self.maple.update(source="maple-source", motion="maple-motion.json", ms=110)
        del self.maple["wind"]["phases"]

    def build(self, name):
        plan = self.root / f"{name}.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        output = self.root / name
        report = stage.build(plan, output)
        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        return report, scene, output

    def assert_baked(self, report, scene, output):
        self.assertEqual(maple(report["actors"])["mode"], "baked")
        actor = maple(scene["surfaces"])
        self.assertEqual(len(actor["frames"]), 84)
        self.assertNotIn("score", actor)
        self.assertNotIn("pages", scene)
        self.assertFalse((output / "ident.png").exists())
        return actor

    def test_maple_compiles_from_relative_motion_file(self):
        _, baked, baked_output = self.build("baked")
        self.use_maple_motion()
        report, scene, output = self.build("composed")
        summary = maple(report["actors"])
        self.assertEqual((summary["mode"], summary["duration_ms"]), ("composed", 1320))
        actor, baked_actor = maple(scene["surfaces"]), maple(baked["surfaces"])
        self.assertEqual(actor["wind"], baked_actor["wind"])
        self.assertEqual((actor["cell"], actor["pivot"]), (baked_actor["cell"], baked_actor["pivot"]))

        score = actor["score"]
        self.assertEqual(
            (score["schema"], score["hold_ms"], score["phases"], score["levels"]), (1, 110, 12, 3)
        )
        self.assertEqual(len(score["parts"]), 5)
        self.assertEqual(len(score["pose"]), 84)
        self.assertEqual(len(actor["frames"]), 39)
        self.assertEqual(list(dict.fromkeys(score["pose"])), list(range(39)))
        self.assertEqual(len(b64decode(score["offsets"], validate=True)), 39 * 5 * 2 * 2)

        baked_frames = baked_actor["frames"]
        self.assertGreater(len({tuple(frame["sockets"]["spray"]) for frame in baked_frames}), 1)
        for pose, (arrangement, expected) in enumerate(zip(score["pose"], baked_frames, strict=True)):
            with self.subTest(pose=pose, arrangement=arrangement):
                frame = actor["frames"][arrangement]
                self.assertNotIn("uv", frame)
                for key in ("ms", "sockets", "patches"):
                    self.assertEqual(frame[key], expected[key], key)

        project = (output / "stage.tscn").read_text(encoding="utf-8")
        self.assertRegex(
            project,
            r'\[ext_resource type="Texture2D" path="(?:res://)?ident\.png" id="([^\"]+)"\]'
            r'[\s\S]*\nident = ExtResource\("\1"\)',
        )
        recipe = json.loads(
            next(
                line.removeprefix("recipe = ")
                for line in project.splitlines()
                if line.startswith("recipe = ")
            )
        )
        self.assertEqual(recipe["pages"], scene["pages"])
        self.assertEqual(maple(recipe["surfaces"]), actor)

        self.assertEqual(scene["keys"], [])
        self.assertNotIn("weather_track", actor)
        with (
            Image.open(output / "ident.png") as ident,
            Image.open(output / "paint.png") as atlas,
            Image.open(baked_output / "paint.png") as baked_atlas,
        ):
            self.assertEqual(atlas.getpixel((0, 0))[3], 0)
            for row in range(7):
                strength = (row - 3) / 3
                for phase in range(12):
                    for ms in (phase * 110, (phase + 1) * 110 - 1):
                        with self.subTest(row=row, phase=phase, ms=ms):
                            actual = stage_preview.layout(
                                {**scene, "wind": strength}, atlas, ms, ident=ident
                            )
                            expected = stage_preview.layout({**baked, "wind": strength}, baked_atlas, ms)
                            self.assertEqual(actual.tobytes(), expected.tobytes())
            actual = stage_preview.layout(scene, atlas, 1320)
            expected = stage_preview.layout(baked, baked_atlas, 1320)
            self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_require_composes_swapped_paint_and_original_ink_response(self):
        self.use_maple_motion()
        self.maple["wind"]["phases"] = 12
        self.maple.update(
            compose="require",
            material=[0.2, 0.4, 0.6],
            inks={"#bf4730": "light"},
            swap={"#bf4730": "#001122"},
        )
        report, scene, output = self.build("styled")
        self.assertEqual(maple(report["actors"])["mode"], "composed")
        score = maple(scene["surfaces"])["score"]
        tips = next(part for part in score["parts"] if part["name"] == "tips")
        x, y, _, _ = tips["ident"]
        left, top = tips["at"]
        with (
            Image.open(output / "ident.png") as ident,
            Image.open(output / "paint.png") as paint,
            Image.open(output / "response.png") as response,
            Image.open(output / "slope.png") as slope,
        ):
            for (u, v), color, material in (
                ((16, 27), (0, 17, 34, 255), (36, 255, 0)),
                ((14, 25), (241, 123, 61, 255), (51, 102, 153)),
            ):
                with self.subTest(texel=(u, v)):
                    r, g, b, a = ident.getpixel((x + u - left, y + v - top))
                    self.assertEqual(a, 255)
                    address = r | ((b & 15) << 8), g | ((b >> 4) << 8)
                    self.assertEqual(paint.getpixel(address), color)
                    self.assertEqual(response.getpixel(address), material)
                    self.assertEqual(slope.getpixel(address), (128, 128, 0))

    def test_never_bakes_the_motion(self):
        _, baked, _ = self.build("baked")
        self.use_maple_motion()
        self.maple["compose"] = "never"
        report, scene, output = self.build("never")
        actor = self.assert_baked(report, scene, output)
        baked_actor = maple(baked["surfaces"])
        self.assertEqual(actor["wind"], baked_actor["wind"])
        for index, (frame, expected) in enumerate(zip(actor["frames"], baked_actor["frames"], strict=True)):
            with self.subTest(frame=index):
                self.assertIn("uv", frame)
                for key in ("ms", "sockets", "patches"):
                    self.assertEqual(frame[key], expected[key], key)

    def assert_falls_back(self, label, pattern):
        report, scene, output = self.build(label)
        actor = self.assert_baked(report, scene, output)
        self.assertRegex(maple(report["actors"])["reason"], pattern)
        self.maple["compose"] = "require"
        with self.assertRaisesRegex(ValueError, pattern):
            self.build(f"{label}-required")
        return actor, output

    def test_relief_bakes_unless_composition_is_required(self):
        self.use_maple_motion()
        self.maple.update(compose="auto", relief=0.5)
        self.assert_falls_back("relief", r"\brelief\b")

    def test_soft_alpha_bakes_unless_composition_is_required(self):
        self.use_maple_motion()
        tips = self.root / "maple-source/layers/tips/0000.png"
        with Image.open(tips) as original:
            modified = original.copy()
        dot = (29, 51, 77, 192)
        modified.putpixel((6, 8), dot)
        modified.save(tips)

        actor, output = self.assert_falls_back("soft", "layer tips has soft alpha")
        x, y = actor["frames"][36]["uv"]
        with Image.open(output / "paint.png") as paint:
            self.assertEqual(paint.getpixel((x + 6, y + 8)), dot)

    def test_conflicting_phases_name_both_counts(self):
        self.use_maple_motion()
        self.maple["wind"]["phases"] = 4
        with self.assertRaises(ValueError) as failure:
            self.build("bad-phases")
        message = str(failure.exception)
        for pattern in (r"\bphases?\b", r"\b4\b", r"\b12\b"):
            self.assertRegex(message, pattern)

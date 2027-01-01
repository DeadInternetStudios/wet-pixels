"""Verify the portable Godot files produced from a registered Press atlas."""

import json
import re
import sys
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.drawing import Drawing
from wet_pixels.export import press_files
from wet_pixels.press import proof


class PressExportTests(unittest.TestCase):
    def setUp(self):
        windup = Drawing(3, 2, count=2, ms=40, pivot=(1, 2), clip="wind-up")
        windup.frames[1].ms = 100
        windup.frames[1].sockets = {"tip": [5, -2]}
        windup.frames[1].contacts = {"toe": [2, 2]}
        windup.frames[1].boxes = {"body": [0, 0, 3, 2]}
        windup.frames[1].events = ["touch"]
        windup.cel(i=1).dot("#c87323", (0, 1))

        land = Drawing(3, 2, count=3, ms=45, pivot=(1, 2), clip="land", loop=False)
        land.frames[1].ms = 205
        land.cel(i=0).dot("#843925", (1, 1))
        registered = proof([windup, land], columns=2)
        self.index = registered.index
        self.png = registered.png

    def test_builds_two_actions_from_one_atlas(self):
        files = press_files(self.index, self.png)
        self.assertEqual(set(files), {"actor.png", "actor.tres", "actor.tscn"})

        scene = files["actor.tscn"].decode("utf-8")
        scene_refs = re.findall(r'\[ext_resource type="SpriteFrames" path="([^"]+)" id="([^"]+)"\]', scene)
        self.assertEqual([path for path, _ in scene_refs], ["actor.tres"])
        self.assertIn(f'sprite_frames = ExtResource("{scene_refs[0][1]}")', scene)
        self.assertIn('type="AnimatedSprite2D"', scene)
        self.assertIn('animation = &"wind-up"', scene)
        self.assertIn('autoplay = "wind-up"', scene)
        self.assertIn("centered = false", scene)
        self.assertIn("offset = Vector2(-1, -2)", scene)

        frames = files["actor.tres"].decode("utf-8")
        refs = re.findall(r'\[ext_resource type="Texture2D" path="([^"]+)" id="([^"]+)"\]', frames)
        self.assertEqual([path for path, _ in refs], ["actor.png"])
        atlas = re.escape(refs[0][1])
        regions = dict(
            re.findall(
                r'\[sub_resource type="AtlasTexture" id="([^"]+)"\]\n'
                rf'atlas = ExtResource\("{atlas}"\)\nregion = Rect2\(([^)]+)\)',
                frames,
            )
        )
        actions = re.findall(
            r'"frames": \[(.*?)\],\s*"loop": (true|false),\s*"name": &"([^"]+)",\s*"speed": ([\d.]+)',
            frames,
            re.S,
        )
        self.assertEqual([name for _, _, name, _ in actions], ["wind-up", "land"])
        self.assertEqual(len(regions), 5)
        expected = (
            ("true", 50.0, [40, 100], ["0, 0, 3, 2", "3, 0, 3, 2"]),
            ("false", 200.0, [45, 205, 45], ["0, 2, 3, 2", "3, 2, 3, 2", "0, 4, 3, 2"]),
        )
        for (frame_list, loop, name, speed), (expected_loop, rate, holds, rects) in zip(
            actions, expected, strict=True
        ):
            with self.subTest(clip=name):
                self.assertEqual(loop, expected_loop)
                self.assertEqual(float(speed), rate)
                exposures = re.findall(
                    r'"duration": ([\d.]+), "texture": SubResource\("([^"]+)"\)', frame_list
                )
                self.assertEqual([float(duration) * 1000 / rate for duration, _ in exposures], holds)
                self.assertEqual([regions[ref] for _, ref in exposures], rects)

    def test_embeds_registration_and_optional_notes_without_mutating_the_inputs(self):
        with Image.open(BytesIO(self.png)) as sheet, BytesIO() as data:
            info = PngImagePlugin.PngInfo()
            info.add_text("fixture", "preserve this PNG chunk")
            sheet.save(data, format="PNG", pnginfo=info)
            png = data.getvalue()
        notes = {"caption": 'Café "take two"', "approved": ["wind-up", "land"]}
        for has_notes in (False, True):
            with self.subTest(has_notes=has_notes):
                index = deepcopy(self.index)
                if has_notes:
                    index["notes"] = notes
                original = deepcopy(index)
                files = press_files(index, png)
                self.assertEqual(index, original)
                self.assertEqual(files["actor.png"], png)

                scene = files["actor.tscn"].decode("utf-8")
                prefix = "metadata/wet_pixels = "
                metadata_line = next(line for line in scene.splitlines() if line.startswith(prefix))
                metadata = json.loads(metadata_line.removeprefix(prefix))
                self.assertEqual(metadata["schema"], 1)
                self.assertEqual(metadata["initial"], "wind-up")
                self.assertEqual(metadata["size"], [3, 2])
                self.assertEqual(metadata["pivot"], [1, 2])
                self.assertEqual("notes" in metadata, has_notes)
                self.assertEqual(metadata.get("notes"), index.get("notes"))
                for source in original["clips"]:
                    clip = metadata["clips"][source["clip"]]
                    self.assertEqual({key: clip[key] for key in source}, source)
                    self.assertEqual(clip["sheets"], {"paint": "actor.png"})
                    self.assertEqual(clip["pivot"], [1, 2])

    def test_rejects_rectangles_off_the_atlas_grid(self):
        for rect in ([6, 0, 3, 2], [0, 6, 3, 2], [1, 0, 3, 2]):
            with self.subTest(rect=rect):
                index = deepcopy(self.index)
                index["clips"][0]["frames"][0]["rect"] = rect
                with self.assertRaises(ValueError):
                    press_files(index, self.png)

    def test_rejects_invalid_or_duplicate_clip_tags(self):
        for tag in ("walk/left", "wind-up"):
            with self.subTest(tag=tag):
                index = deepcopy(self.index)
                index["clips"][1]["clip"] = tag
                with self.assertRaises(ValueError):
                    press_files(index, self.png)

    def test_rejects_a_png_with_incompatible_dimensions(self):
        with BytesIO() as data:
            Image.new("RGBA", (6, 4)).save(data, format="PNG")
            with self.assertRaises(ValueError):
                press_files(self.index, data.getvalue())

    def test_rejects_wrong_cumulative_times_and_clip_duration(self):
        for field in ("at_ms", "duration_ms"):
            with self.subTest(field=field):
                index = deepcopy(self.index)
                clip = index["clips"][1]
                timing = clip["frames"][1] if field == "at_ms" else clip
                timing[field] += 1
                with self.assertRaises(ValueError):
                    press_files(index, self.png)

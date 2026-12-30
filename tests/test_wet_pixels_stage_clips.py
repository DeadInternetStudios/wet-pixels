"""Changing an action must preserve the world pivot, the artist's cells and each material."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import stage, stage_preview


class StageClips(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "stage"
        self.idle = Image.new("RGBA", (11, 7), (103, 8, 66, 0))
        self.idle.putpixel((3, 5), (100, 12, 17, 255))
        self.idle.save(self.root / "still.png")
        self.action = Image.new("RGBA", (34, 11), (88, 56, 94, 0))
        self.action.putpixel((12, 8), (100, 12, 17, 255))
        self.action.putpixel((12 + 17, 8), (200, 14, 75, 255))
        self.action.save(self.root / "move.png")
        self.actor = {
            "name": "hero",
            "initial": "idle",
            "at": [25, 44],
            "clips": {
                "sweep": {
                    "source": "move.png",
                    "cell": [17, 11],
                    "pivot": [12, 9],
                    "ms": [75, 125],
                    "loop": False,
                    "material": "metal",
                },
                "idle": {"source": "still.png", "pivot": [3, 6]},
            },
        }
        self.plan = {"size": [60, 54], "horizon": 30, "actors": [self.actor]}

    def compile(self, **changes):
        self.actor.update(changes)
        self.report = stage.build(self.plan, self.out, root=self.root, godot=False)
        self.scene = json.loads((self.out / "stage.json").read_text())
        self.face = self.scene["surfaces"][-1]
        with Image.open(self.out / "paint.png") as atlas:
            self.paint = atlas.copy()

    def test_registered_source_and_matching_material(self):
        self.compile()
        self.assertEqual(self.face["pivot"], [12, 9])
        self.assertEqual(self.face["cell"], [20, 11])
        self.assertEqual(self.report["actors"][0]["clips"]["sweep"]["ms"], 200)
        self.assertEqual(self.face["clips"]["idle"]["first"], 2)
        first = stage_preview.layout(self.scene, self.paint, 9999)
        self.assertEqual(first.getpixel((25, 43)), (100, 12, 17, 255))
        with Image.open(self.out / "response.png") as field:
            for i, frame in enumerate(self.face["frames"]):
                x, y = frame["uv"]
                self.assertEqual(field.getpixel((x + 12, y + 8))[0], 214 if i < 2 else 32)
                if i == 2:
                    area = self.paint.crop((x + 9, y + 3, x + 20, y + 10))
                    self.assertEqual(area.tobytes(), self.idle.tobytes())
                else:
                    area = self.paint.crop((x, y, x + 17, y + 11))
                    self.assertEqual(
                        area.tobytes(), self.action.crop((17 * i, 0, 17 * i + 17, 11)).tobytes()
                    )

    def test_mirrored_pivot_and_loop_boundary(self):
        self.compile(initial="sweep", flip=True, scale=2)
        self.assertFalse(self.face["loop"])
        for ms in (0, 74, 75, 199, 200, 14000):
            image = stage_preview.layout(self.scene, self.paint, ms)
            ink = (100, 12, 17, 255) if ms < 75 else (200, 14, 75, 255)
            for x in (23, 24):
                for y in (42, 43):
                    self.assertEqual(image.getpixel((x, y)), ink)
        starts, holds = stage_preview.exposures(self.scene, 0, 455, 1)
        self.assertEqual(starts, [0, 75])
        self.assertEqual(holds, [75, 380])

    def test_offline_preview_only_uses_selected_action(self):
        self.compile()
        self.assertEqual(len(stage_preview._frames(self.face)), 1)
        self.assertEqual(stage_preview.exposures(self.scene, 0, 455, 1), ([0], [455]))
        self.assertEqual(stage_preview._cel(self.face, 80), self.face["frames"][2])

    def test_ambiguous_clip_setup_fails_without_writing(self):
        for changes in (
            {"initial": "missing"},
            {"clips": {}},
            {"clips": {"bad/name": {}}},
            {"clips": {"idle": {"foo": "bar"}}},
            {"clips": {"idle": {"source": "move.png", "loop": 0}}},
            {"clips": []},
            {"clips": {"idle": 55}},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    stage.build(
                        {**self.plan, "actors": [{**self.actor, **changes}]}, self.out, root=self.root
                    )
                self.assertFalse(self.out.exists())

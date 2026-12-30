"""Page allocation, registration, and reuse by non-Godot export paths."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage, stage_gif, stage_parts, stage_preview
from wet_pixels.vault import read_json


class PageLayout(unittest.TestCase):
    def test_shelves_are_stable_and_leave_a_border_on_every_side(self):
        faces = [{"cell": list(size), "score": {}} for size in [(6, 8), (253, 245), (253, 254), (1, 8)]]
        self.assertEqual(stage_parts.pages(faces), {"size": [256, 256], "layers": 3})
        self.assertEqual(
            [face["score"]["page"] for face in faces],
            [
                {"layer": 2, "at": [1, 1]},
                {"layer": 1, "at": [1, 1]},
                {"layer": 0, "at": [1, 1]},
                {"layer": 2, "at": [9, 1]},
            ],
        )

    def test_a_big_cell_chooses_the_next_power_of_two(self):
        faces = [{"cell": [255, 254], "score": {}}, {"cell": [253, 254], "score": {}}]
        self.assertEqual(stage_parts.pages(faces), {"size": [512, 512], "layers": 1})
        self.assertEqual(faces[1]["score"]["page"]["at"], [258, 1])

    def test_budget_prefers_smaller_banks_and_keeps_required_actors(self):
        faces = [
            {"name": str(i), "cell": [w, 510], "score": {}} for i, w in enumerate([256, 258, *([510] * 31)])
        ]
        pages, baked = stage_parts.page_budget(faces, {"0"})
        self.assertEqual(pages, {"size": [512, 512], "layers": 32})
        self.assertEqual(baked, ["1"])
        with self.assertRaisesRegex(ValueError, "page budget"):
            stage_parts.page_budget(faces, {f["name"] for f in faces})

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.actor = {"source": "cel", "motion": "tracks.json", "ms": 40, "at": [16, 29]}
        self.doc = Drawing(8, 8)
        self.doc.frames[0].sockets = {"mark": (4, 3)}
        self.doc.frames[0].contacts = {"foot": (3, 7)}
        self.doc.frames[0].events = ["pulse"]
        self.doc.frames[0].boxes = {"edge": (2, 2, 3, 3)}
        self.motion = {"tracks": {"ink": [[0, 0], [1, 0], [1, 0]]}, "levels": 1}

    def compile(self, **options):
        (self.root / "tracks.json").write_text(json.dumps(self.motion), encoding="utf-8")
        self.doc.save(self.root / "cel")
        plan = {"size": [32, 32], "actors": [{**self.actor, **options}], "wind": 1}
        output = self.root / "out"
        report = stage.build(plan, output, root=self.root, godot=False)
        return read_json(output / "stage.json"), report["actors"][0]

    def test_empty_ink_with_moving_socket_does_not_merge_different_marks(self):
        self.motion["sockets"] = {"mark": "ink"}
        scene, actor = self.compile()
        self.assertEqual(actor["mode"], "baked")
        frames = scene["surfaces"][-1]["frames"]
        self.assertEqual([frames[i]["sockets"]["mark"][0] for i in [1, 4, 7]], [3, 4, 5])

    def test_transparent_actor_keeps_one_empty_page(self):
        scene, actor = self.compile(compose="require")
        self.assertEqual(actor["mode"], "composed")
        self.assertEqual(len(scene["surfaces"][-1]["frames"]), 1)
        with Image.open(self.root / "out" / "ident.png") as ident:
            self.assertEqual(ident.size, (1, 1))
            self.assertIsNone(ident.getbbox())

    def test_non_atlas_clock_and_gif_mask(self):
        self.doc.cel().image.putpixel((3, 4), (0, 255, 127, 255))
        scene, actor = self.compile(offset_ms=40, scale=2, flip=True)
        face = scene["surfaces"][-1]
        self.assertEqual(actor["frames"], 9)
        self.assertEqual(actor["duration_ms"], 120)
        self.assertEqual(face["wind"]["phases"], 3)
        self.assertTrue(face["wind"]["signed"])
        self.assertEqual(face["frames"][0]["contacts"], {"foot": [3, 7]})
        self.assertEqual(face["frames"][0]["events"], ["pulse"])
        self.assertEqual(face["frames"][0]["boxes"], {"edge": [2, 2, 3, 3]})
        self.assertEqual(stage_preview.exposures(scene, 0, 160, 1), ([0, 40, 80, 120], [40] * 4))
        with Image.open(self.root / "out" / "paint.png") as atlas:

            def get(index):
                return stage_preview.layout(scene, atlas, index * 80).convert("RGB")

            mask0 = stage_gif._mask(scene, atlas, (32, 32), 0)
            mask1 = stage_gif._mask(scene, atlas, (32, 32), 80)
            self.assertEqual(mask0.getbbox(), (18, 21, 20, 23))
            self.assertEqual(mask1.getbbox(), (16, 21, 18, 23))
            path = self.root / "probe.gif"
            self.assertEqual(stage_gif.write(path, scene, atlas, get, [0, 80], [80, 40], 1), 120)
            with Image.open(path) as gif:
                self.assertEqual(gif.n_frames, 2)

    def test_motion_never_silently_ignores_a_second_cel(self):
        self.doc.insert(1, copy_from=0)
        with self.assertRaisesRegex(ValueError, "one.*cel"):
            self.compile()

    def test_invalid_socket_is_rejected_on_the_composed_path(self):
        self.motion["sockets"] = {"missing": "ink"}
        with self.assertRaisesRegex(ValueError, "socket"):
            self.compile(compose="require")

    def test_bad_compose_strategy_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "auto.*require.*never"):
            self.compile(compose="fast")

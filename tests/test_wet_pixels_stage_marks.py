"""Drawing registration survives stage compilation and synchronization."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, Exposure, godot, stage, stage_preview


EXPOSURE_KEYS = {"ms", "sockets", "contacts", "boxes", "events"}


class StageMarks(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.sources = self.root / "Private Drawings"
        self.plan = self.root / "shot.json"
        self.out = self.root / "stage"

    def drawing(self, filename, size, pivot, frames, *, loop=True):
        doc = Drawing(*size, count=len(frames), pivot=pivot, loop=loop)
        doc.frames = [Exposure(**frame) for frame in frames]
        for cel in doc.layers[0].images:
            cel.putpixel((1, 1), (255, 255, 255, 255))
        path = self.sources / filename
        doc.save(path)
        return str(path.relative_to(self.root))

    def compile(self, *actors):
        plan = {"size": [64, 56], "horizon": 24, "actors": actors, "lights": []}
        self.plan.write_text(json.dumps(plan), encoding="utf-8")
        stage.build(self.plan, self.out)

    def read_scene(self, path):
        source = path.read_text(encoding="utf-8")
        for private in (str(self.root), self.sources.name, *(p.name for p in self.sources.iterdir())):
            self.assertNotIn(private, source)
        if path.suffix == ".tscn":
            source = source.split("\nrecipe = ", 1)[1].splitlines()[0]
        return json.loads(source)

    def actor(self, scene, name):
        return next(face for face in scene["surfaces"] if face["name"] == name)

    def assert_exposures(self, actor, expected):
        self.assertEqual(
            [{k: v for k, v in frame.items() if k in EXPOSURE_KEYS} for frame in actor["frames"]],
            expected,
        )

    def test_single_drawing_keeps_local_marks_with_flip_and_scale(self):
        frames = [
            {
                "ms": 45,
                "sockets": {"hand": [5, 1], "eye": [6, 2]},
                "contacts": {"toe": [4, 8], "heel": [-1, 6]},
                "boxes": {"body": [-2, 1, 6, 7]},
                "events": ["scuff", "step", "scuff"],
            },
            {"ms": 95, "events": ["settle"]},
        ]
        source = self.drawing("private-performer", (9, 8), (4, 6), frames)
        self.compile({"name": "performer", "source": source, "at": [25, 38], "flip": True, "scale": 2})
        for path in (self.out / "stage.json", self.out / "stage.tscn"):
            with self.subTest(output=path.name):
                self.assert_exposures(self.actor(self.read_scene(path), "performer"), frames)

    def clip_actor(self):
        rest = self.drawing(
            "private-rest-cels",
            (10, 7),
            (6, 4),
            [
                {
                    "ms": 55,
                    "sockets": {"knot": [4, 2], "pin": [9, 0]},
                    "contacts": {"toe": [2, 7]},
                    "boxes": {"body": [-1, 0, 9, 6]},
                    "events": ["brace"],
                }
            ],
        )
        reach = self.drawing(
            "private-reach-cels",
            (8, 9),
            (2, 7),
            [
                {
                    "ms": 65,
                    "sockets": {"knot": [5, 1], "pin": [-1, 3]},
                    "contacts": {"toe": [1, 8], "palm": [8, -1]},
                    "boxes": {"body": [0, 1, 6, 7], "swing": [-2, -1, 5, 4]},
                    "events": ["reach", "take", "reach"],
                },
                {"ms": 110, "sockets": {"knot": [2, 6]}, "events": ["release"]},
            ],
            loop=False,
        )
        return {
            "name": "performer",
            "at": [32, 40],
            "flip": True,
            "scale": 2,
            "initial": "reach",
            "clips": {"rest": {"source": rest}, "reach": {"source": reach}},
        }

    def test_clips_pad_marks_and_keep_holds_in_standalone_and_synced_output(self):
        self.compile(self.clip_actor())
        game = self.root / "Game"
        game.mkdir()
        (game / "project.godot").write_text("config_version=5\n", encoding="utf-8")
        report = godot.sync_stage(game, "shot", self.plan)
        synced_scene = game / report["scene"].removeprefix("res://")
        for path in (self.out / "stage.json", self.out / "stage.tscn", synced_scene):
            with self.subTest(output=path.relative_to(self.root)):
                actor = self.actor(self.read_scene(path), "performer")
                self.assertEqual(actor["pivot"], [6, 7])
                self.assertEqual(actor["cell"], [12, 10])
                self.assertEqual(actor["initial"], "reach")
                for label, expected in (("rest", (0, 1, 55, True)), ("reach", (1, 2, 175, False))):
                    clip = actor["clips"][label]
                    self.assertEqual((clip["first"], clip["count"], clip["ms"], clip["loop"]), expected)
                self.assert_exposures(
                    actor,
                    [
                        {
                            "ms": 55,
                            "sockets": {"knot": [4, 5], "pin": [9, 3]},
                            "contacts": {"toe": [2, 10]},
                            "boxes": {"body": [-1, 3, 9, 6]},
                            "events": ["brace"],
                        },
                        {
                            "ms": 65,
                            "sockets": {"knot": [9, 1], "pin": [3, 3]},
                            "contacts": {"toe": [5, 8], "palm": [12, -1]},
                            "boxes": {"body": [4, 1, 6, 7], "swing": [2, -1, 5, 4]},
                            "events": ["reach", "take", "reach"],
                        },
                        {"ms": 110, "sockets": {"knot": [6, 6]}, "events": ["release"]},
                    ],
                )

    def test_attached_actor_follows_registered_clip_sockets(self):
        follower = self.drawing("private-follower", (3, 4), (1, 3), [{"ms": 50}])
        self.compile(
            self.clip_actor(),
            {"name": "follower", "source": follower, "attach": {"actor": "performer", "socket": "knot"}},
        )
        scene = self.read_scene(self.out / "stage.json")
        parent = self.actor(scene, "performer")
        self.assertEqual([frame["sockets"]["knot"] for frame in parent["frames"]], [[4, 5], [9, 1], [6, 6]])
        for ms, anchor in ((0, (26, 28)), (64, (26, 28)), (65, (32, 38)), (175, (32, 38))):
            with self.subTest(ms=ms):
                child, _, (left, depth, lift, _) = next(
                    pose for pose in stage_preview.poses(scene, ms) if pose[0]["name"] == "follower"
                )
                px, py = child["pivot"]
                self.assertEqual((left + px, depth - lift - child["span"][1] + py), anchor)

    def test_untagged_actor_keeps_atlas_frames_without_empty_mark_fields(self):
        frames = [{"ms": 30}, {"ms": 70}]
        source = self.drawing("private-untagged", (5, 5), (2, 4), frames)
        self.compile({"name": "plain", "source": source})
        for path in (self.out / "stage.json", self.out / "stage.tscn"):
            with self.subTest(output=path.name):
                actor = self.actor(self.read_scene(path), "plain")
                self.assert_exposures(actor, frames)
                self.assertTrue(all(len(frame["uv"]) == 2 for frame in actor["frames"]))

"""Stage plans preserve lamp sockets and free-light settings."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, Exposure, stage


class StageLamps(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.out = self.root / "stage"
        self.actor = {
            "name": "keeper",
            "source": self.drawing("keeper", {"hand": [2, 1]}, {"hand": [4, 2]}),
        }
        self.binding = {"actor": "keeper", "socket": "hand"}

    def drawing(self, name, *sockets):
        doc = Drawing(6, 6, count=len(sockets), pivot=(3, 5))
        doc.frames = [Exposure(ms=60, sockets=marks) for marks in sockets]
        for cel in doc.layers[0].images:
            cel.putpixel((3, 3), (255, 255, 255, 255))
        doc.save(self.root / name)
        return name

    def compile(self, *lights, actors=None):
        plan = {"size": [64, 56], "horizon": 24, "actors": [self.actor] if actors is None else actors}
        stage.build({**plan, "lights": list(lights)}, self.out, root=self.root)
        return json.loads((self.out / "stage.json").read_text(encoding="utf-8"))

    def test_attachment_round_trips_into_stage_and_standalone_recipe(self):
        keeper = {
            "name": "keeper",
            "clips": {
                "idle": {"source": self.actor["source"]},
                "reach": {"source": self.drawing("reach", {"hand": [5, 1]})},
            },
        }
        holder = {
            "name": "holder",
            "source": self.drawing("holder", {"wick": [1, 0]}),
            "attach": self.binding,
        }
        scene = self.compile(
            {"name": "hand-lamp", "attach": self.binding},
            {"name": "wick-lamp", "attach": {"actor": "holder", "socket": "wick", "depth": -256}},
            {"name": "front-lamp", "attach": {**self.binding, "depth": 256}, "draggable": False},
            actors=[keeper, holder],
        )
        recipe = (self.out / "stage.tscn").read_text(encoding="utf-8").split("\nrecipe = ", 1)[1]
        expected = {
            "hand-lamp": {**self.binding, "depth": 1},
            "wick-lamp": {"actor": "holder", "socket": "wick", "depth": -256},
            "front-lamp": {**self.binding, "depth": 256},
        }
        for output, lights in (
            ("stage.json", scene["lights"]),
            ("stage.tscn", json.loads(recipe)["lights"]),
        ):
            with self.subTest(output=output):
                self.assertEqual({lamp["name"]: lamp["attach"] for lamp in lights}, expected)
                for lamp in lights:
                    self.assertIs(lamp["draggable"], False)

    def test_free_lamps_keep_their_coordinates_and_orbits(self):
        motion = {"at": [29, 42], "height": 7, "orbit": [2, 3, -4], "phase": 0.25, "period_ms": 1200}
        scene = self.compile({"name": "free", **motion}, {"name": "fixed", **motion, "draggable": False})
        lamps = {lamp["name"]: lamp for lamp in scene["lights"]}
        self.assertIs(lamps["free"].get("draggable", True), True)
        self.assertIs(lamps["fixed"]["draggable"], False)
        for lamp in lamps.values():
            self.assertEqual({key: lamp[key] for key in motion}, motion)

    def test_attachment_requires_the_named_socket_in_every_exposure(self):
        source = self.drawing("missing-hand", {"hand": [2, 1]}, {"foot": [2, 5]})
        with self.assertRaises(ValueError):
            self.compile({"attach": self.binding}, actors=[{**self.actor, "source": source}])

    def test_attachment_requires_the_named_socket_in_noninitial_clips(self):
        keeper = {
            "name": "keeper",
            "initial": "idle",
            "clips": {
                "idle": {"source": self.actor["source"]},
                "step": {"source": self.drawing("step", {"foot": [2, 5]})},
            },
        }
        with self.assertRaises(ValueError):
            self.compile({"attach": self.binding}, actors=[keeper])

    def test_malformed_attachments_are_rejected(self):
        for binding in (
            None,
            ["keeper", "hand"],
            {"actor": "keeper"},
            {"socket": "hand"},
            {**self.binding, "actor": 1},
            {**self.binding, "actor": "absent"},
            {**self.binding, "actor": "ground"},
            {**self.binding, "socket": "hand socket"},
            {**self.binding, "socket": "foot"},
            {**self.binding, "follow_flip": True},
            *({**self.binding, "depth": depth} for depth in (-257, 257, 0.5, True, "1")),
        ):
            with self.subTest(attach=binding), self.assertRaises(ValueError):
                self.compile({"attach": binding})

    def test_attachment_rejects_explicit_placement_and_dragging(self):
        for key, value in (
            ("at", [29, 42]),
            ("height", 0),
            ("orbit", [0, 0, 0]),
            ("phase", 0),
            ("period_ms", 8000),
            ("draggable", True),
            ("draggable", 0),
            ("unknown", False),
        ):
            with self.subTest(setting=key, value=value), self.assertRaises(ValueError):
                self.compile({"attach": self.binding, key: value})

    def test_free_lamps_require_a_boolean_draggable_setting(self):
        for value in (0, 1, None, "false"):
            with self.subTest(draggable=value), self.assertRaises(ValueError):
                self.compile({"draggable": value})

    def test_sky_is_opt_in_and_only_belongs_to_the_backdrop(self):
        def prepare(spec):
            return stage.prepare(spec, self.root, stage.Atlas())["surfaces"][0]

        tile = {"color": "#164662"}
        self.assertNotIn("distant", prepare({"backdrop": tile}))
        sky = {**tile, "distant": True}
        self.assertIs(prepare({"backdrop": sky})["distant"], True)
        self.assertTrue(sky["distant"])
        for invalid in ({"ground": sky}, {"backdrop": {**tile, "distant": "yes"}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                prepare(invalid)

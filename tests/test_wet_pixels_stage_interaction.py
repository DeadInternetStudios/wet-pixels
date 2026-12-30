"""Compile opt-in surface interaction and actor settings from stage plans."""

from base64 import b64decode
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.first_room import build
from wet_pixels import Drawing, stage, stage_preview


class StageInteraction(unittest.TestCase):
    def test_room_shelters_the_doorstep_without_cutting_the_street_out_of_the_weather(self):
        for composed in (False, True):
            with self.subTest(composed=composed):
                room = self.root / str(composed)
                build(room, composed=composed)
                scene = json.loads((room / "game/stage.json").read_text(encoding="utf-8"))
                faces = {face["name"]: face for face in scene["surfaces"]}
                patch = scene["interaction"]
                left, back, width, length = patch["area"]
                bed = b64decode(patch["bed"])
                doorstep = faces["courier"]["depth"]
                roof = faces["awning-top"]
                self.assertEqual(roof["depth"], doorstep + 1)
                self.assertEqual(roof["depth"] - roof["span"][1], back)
                for x in range(roof["left"], roof["left"] + roof["span"][0]):
                    i = 2 * ((doorstep - back) * width + x - left)
                    self.assertEqual(bed[i : i + 2], bytes((1, 0)))
                    for z in range(doorstep + 1, back + length):
                        i += width * 2
                        self.assertEqual(bed[i], 3, (x, z))
                        self.assertGreater(bed[i + 1], 0, (x, z))

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.out = self.root / "stage"
        self.plan = {"size": [32, 40], "horizon": 20, "lights": []}
        self.platform = {"name": "terrace", "at": [16, 31], "size": [8, 4, 6], "lift": 2}
        drawing = Drawing(4, 4, count=2, pivot=(2, 3))
        for i, contact in enumerate(("toe", "heel")):
            drawing.frames[i].contacts[contact] = (2, 3)
            drawing.frames[i].sockets["knot"] = (1, 1)
            drawing.layers[0].images[i].putpixel((1, 1), (255, 255, 255, 255))
        drawing.save(self.root / "dancer")
        self.actor = {"name": "dancer", "source": "dancer", "at": [16, 27]}

    def compile(self, out=None, *, godot=False, **changes):
        out = self.out if out is None else out
        stage.build({**self.plan, **changes}, out, root=self.root, godot=godot)
        return json.loads((out / "stage.json").read_text(encoding="utf-8"))

    def assert_rejected(self, **changes):
        with tempfile.TemporaryDirectory(dir=self.root) as work:
            out = Path(work) / "stage"
            with self.assertRaises(ValueError):
                self.compile(out, **changes)
            self.assertFalse(out.exists())

    def test_existing_plan_omits_interaction_and_other_opt_in_fields(self):
        scene = self.compile(actors=[self.actor])
        self.assertNotIn("interaction", scene)
        self.assertNotIn("environment", scene)
        self.assertTrue({"footsteps", "snow_catch", "drift"}.isdisjoint(scene["surfaces"][-1]))

    def test_interaction_defaults_to_the_whole_ground_and_round_trips_into_the_recipe(self):
        scene = self.compile(godot=True, interaction={}, environment={"sun_energy": 0.5})
        interaction = scene["interaction"]
        self.assertEqual(set(interaction), {"surface", "area", "water", "snow", "lift", "bed"})
        self.assertEqual(interaction["surface"], "ground")
        self.assertEqual(interaction["area"], [0, 20, 32, 20])
        self.assertEqual(interaction["lift"], 0)
        self.assertIs(interaction["water"], True)
        self.assertIs(interaction["snow"], True)
        self.assertEqual(b64decode(interaction["bed"], validate=True), bytes((3, 237)) * 640)
        self.assertEqual(scene["environment"]["shelter"], "fixed")
        self.assertEqual(scene["environment"]["sun_energy"], 0.5)
        recipe = json.loads((self.out / "stage.tscn").read_text(encoding="utf-8").split("\nrecipe = ")[1])
        self.assertEqual(recipe["interaction"], interaction)
        self.assertEqual(recipe["environment"], scene["environment"])

    def test_raised_bed_samples_tiled_alpha_material_and_overhead_cover(self):
        ink = (34, 51, 68)
        paint = (12, 34, 56, 255)
        bed = Image.new("RGBA", (3, 2))
        bed.putdata([(*ink, 127), (*ink, 128), paint, paint, (*ink, 255), (0, 0, 0, 0)])
        bed.save(self.root / "bed.png")
        roof = Image.new("RGBA", (2, 1))
        roof.putdata([(*ink, 127), (*ink, 128)])
        roof.save(self.root / "roof.png")
        platform = {
            **self.platform,
            "top": {"source": "bed.png", "material": [0, 0, 1], "inks": {"#223344": [0, 0, 0.25]}},
        }
        canopy = {"name": "canopy", "at": [17, 28], "size": [4, 4, 2], "lift": 8, "top": "roof.png"}
        below = {"name": "below", "at": [16, 31], "size": [8, 2, 6]}
        area = [14, 26, 6, 2]

        scene = self.compile(
            platforms=[below, platform, canopy],
            interaction={"surface": "terrace-top", "area": area, "water": True, "snow": True},
            wind=1,
        )

        interaction = scene["interaction"]
        self.assertEqual(interaction["surface"], "terrace-top")
        self.assertEqual(interaction["area"], area)
        self.assertEqual(interaction["lift"], 6)
        self.assertIs(interaction["snow"], True)
        data = b64decode(interaction["bed"], validate=True)
        # The crop starts two columns and one row into the terrace. The canopy covers x=16 and x=18.
        self.assertEqual(
            list(zip(data[::2], data[1::2], strict=True)),
            [(0, 0), (3, 255), (1, 0), (0, 0), (1, 0), (3, 64)]
            + [(3, 255), (0, 0), (1, 0), (3, 255), (0, 0), (3, 64)],
        )

    def test_snow_only_clears_the_water_channel_at_the_area_limit(self):
        size = [256, 145]
        snow_only = {"water": False, "snow": True}
        self.assert_rejected(size=size, horizon=16, interaction=snow_only)
        scene = self.compile(size=size, horizon=17, interaction=snow_only)
        interaction = scene["interaction"]
        self.assertEqual(interaction["area"], [0, 17, 256, 128])
        self.assertIs(interaction["water"], False)
        self.assertEqual(b64decode(interaction["bed"], validate=True), bytes((3, 0)) * 32768)

    def test_interaction_requires_an_object_boolean_channels_and_a_horizontal_surface(self):
        for config in (
            None,
            True,
            {"water": False, "snow": False},
            {"water": 1},
            {"water": True, "snow": "false"},
            {"water": True, "unknown": 1},
            *({"water": True, "surface": value} for value in (None, "dancer", "missing", "terrace-front")),
        ):
            with self.subTest(interaction=config):
                self.assert_rejected(interaction=config, platforms=[self.platform], actors=[self.actor])

    def test_interaction_area_must_be_an_integer_rectangle_inside_the_face(self):
        for area in (
            None,
            [0, 20, 1],
            [True, 20, 1, 1],
            [0, 20, 1.0, 1],
            [0, 20, 0, 1],
            [-1, 20, 1, 1],
            [0, 19, 1, 1],
            [32, 20, 1, 1],
            [0, 40, 1, 1],
        ):
            with self.subTest(area=area):
                self.assert_rejected(interaction={"water": True, "area": area})

    def test_shelter_accepts_both_modes_and_interaction_requires_fixed(self):
        for shelter in (None, True, "unknown"):
            with self.subTest(shelter=shelter):
                self.assert_rejected(environment={"shelter": shelter})
        self.assert_rejected(environment={"shelter": "wind"}, interaction={"water": True})
        for shelter in ("wind", "fixed"):
            with self.subTest(shelter=shelter):
                scene = self.compile(self.root / shelter, environment={"shelter": shelter})
                self.assertEqual(scene["environment"]["shelter"], shelter)

    def test_snow_catch_and_attachment_follow_flip_round_trip(self):
        parent = {**self.actor, "snow_catch": 0}
        attach = {"actor": "dancer", "socket": "knot", "follow_flip": True}
        follower = {"source": "dancer", "snow_catch": 1, "attach": attach}
        scene = self.compile(actors=[parent, follower])
        parent_face, follower_face = scene["surfaces"][-2:]
        self.assertEqual(parent_face["snow_catch"], 0)
        self.assertEqual(follower_face["snow_catch"], 1)
        self.assertIs(follower_face["attach"]["follow_flip"], True)

    def test_snow_catch_and_attachment_follow_flip_reject_invalid_values(self):
        for catch in (-0.01, 1.01, True, "1", float("nan")):
            with self.subTest(snow_catch=catch):
                self.assert_rejected(actors=[{**self.actor, "snow_catch": catch}])
        for follow_flip in (None, 1, "true"):
            with self.subTest(follow_flip=follow_flip):
                attach = {"actor": "dancer", "socket": "knot", "follow_flip": follow_flip}
                self.assert_rejected(actors=[self.actor, {"source": "dancer", "attach": attach}])

    def test_footsteps_require_interaction_and_unique_contacts_from_any_frame(self):
        self.assert_rejected(actors=[{**self.actor, "footsteps": ["heel"]}])
        for names in (None, [], "toe", ["toe", "toe"], ["toe", "missing"], ["toe", {}]):
            with self.subTest(footsteps=names):
                self.assert_rejected(
                    interaction={"water": True}, actors=[{**self.actor, "footsteps": names}]
                )
        names = ["heel", "toe"]
        scene = self.compile(interaction={"snow": True}, actors=[{**self.actor, "footsteps": names}])
        self.assertEqual(scene["surfaces"][-1]["footsteps"], names)

    def test_drift_starts_inside_the_area_at_or_above_its_face(self):
        interaction = {"surface": "terrace-top", "area": [14, 26, 6, 2], "snow": True}
        stage_options = {"interaction": interaction, "platforms": [self.platform]}
        for point, lift in (([13, 26], 6), ([20, 26], 6), ([14, 25], 6), ([14, 28], 6), ([14, 26], 5)):
            with self.subTest(at=point, lift=lift):
                actor = {**self.actor, "drift": {}, "at": point, "lift": lift}
                self.assert_rejected(actors=[actor], **stage_options)
        for point, lift, frame, speed, gain in (([14, 26], 6, 0, 1, 4), ([19, 27], 8, 1, 200, 0)):
            with self.subTest(at=point, lift=lift):
                drift = {"rest_frame": frame, "fall_speed": speed, "wind_gain": gain}
                actor = {**self.actor, "drift": drift, "at": point, "lift": lift}
                scene = self.compile(self.root / f"drift-{frame}", actors=[actor], **stage_options)
                compiled = scene["surfaces"][-1]["drift"]
                self.assertEqual({key: compiled[key] for key in drift}, drift)

    def test_resting_pose_is_visible_and_matches_the_portable_paint_view(self):
        resting = {**self.actor, "drift": {"rest_frame": 1}}
        scene = self.compile(interaction={}, actors=[resting])
        for ms in (0, 100, 200):
            _, frame, _ = next(stage_preview.poses(scene, ms, actors_only=True))
            self.assertIn("heel", frame["contacts"])
        drawing = Drawing(4, 4)
        drawing.layers[0].images[0].putpixel((1, 1), (255, 255, 255, 127))
        drawing.save(self.root / "transparent")
        self.assert_rejected(interaction={}, actors=[{"source": "transparent", "drift": {}}])

    def test_drift_requires_interaction_and_valid_options(self):
        self.assert_rejected(actors=[{**self.actor, "drift": {}}])
        for drift in (
            None,
            {"rest_frame": -1},
            {"rest_frame": 2},
            {"rest_frame": True},
            {"fall_speed": 0.99},
            {"fall_speed": 201},
            {"wind_gain": -0.01},
            {"wind_gain": 4.01},
            {"unknown": 1},
        ):
            with self.subTest(drift=drift):
                self.assert_rejected(interaction={"snow": True}, actors=[{**self.actor, "drift": drift}])
        scene = self.compile(interaction={"snow": True}, actors=[{**self.actor, "drift": {}}])
        self.assertIn("drift", scene["surfaces"][-1])

    def test_drift_is_mutually_exclusive_with_other_actor_modes(self):
        configs = {
            "wind": [{**self.actor, "wind": {}}],
            "footsteps": [{**self.actor, "footsteps": ["toe"]}],
            "clips": [{"at": self.actor["at"], "clips": {"idle": {"source": "dancer"}}}],
            "attach": [self.actor, {"source": "dancer", "attach": {"actor": "dancer", "socket": "knot"}}],
        }
        for mode, actors in configs.items():
            with self.subTest(mode=mode):
                self.assert_rejected(
                    actors=[*actors[:-1], {**actors[-1], "drift": {}}], interaction={"snow": True}
                )


if __name__ == "__main__":
    unittest.main()

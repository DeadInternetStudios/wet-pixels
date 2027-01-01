"""Exercise native effect cues in stage recipes and engine-free paint previews."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, Exposure, files, stage, stage_preview, vfx


SIZE = (160, 104)
PLAN = {"size": list(SIZE), "horizon": 30, "lights": [], "wind": 0}
BOLT = {
    "kind": "energy",
    "variant": "bolt",
    "at": [40, 74],
    "lift": 18,
    "offset": [2, -2],
    "to": [34, -8],
    "duration_ms": 257,
    "fps": 12,
    "wind": 0,
}
BODY_COLOR = (174, 76, 118, 255)


class VfxStageTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def compile(self, label, **settings):
        source = self.root / f"{label}.json"
        source.write_text(json.dumps({**PLAN, **settings}), encoding="utf-8")
        output = self.root / label
        report = stage.build(source, output)
        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        return report, scene, output

    def drawing(self, label, frames):
        drawing = Drawing(22, 20, count=len(frames), pivot=(12, 18), loop=False)
        drawing.frames = frames
        for i, cel in enumerate(drawing.layers[0].images):
            ink = ImageDraw.Draw(cel)
            ink.rectangle((2, 3, 19, 17), fill=BODY_COLOR)
            ink.rectangle((9 + 2 * i, 7, 11 + 2 * i, 12), fill=(0, 0, 0, 0))
        drawing.save(self.root / label)
        return label

    def actor(self, *, incomplete=False):
        action = self.drawing(
            "action",
            [Exposure(ms=70, sockets={"hand": [5, 7]}), Exposure(ms=140, sockets={"hand": [14, 10]})],
        )
        sockets = {} if incomplete else {"hand": [7, 8]}
        rest = self.drawing("rest", [Exposure(ms=60, sockets=sockets)])
        return {
            "name": "host",
            "at": [70, 75],
            "lift": 12,
            "flip": True,
            "scale": 2,
            "compose": "require",
            "initial": "action",
            "clips": {"rest": {"source": rest}, "action": {"source": action}},
        }

    def assert_pixels(self, actual, expected):
        self.assertEqual((actual.mode, actual.size), (expected.mode, expected.size))
        self.assertIsNone(ImageChops.difference(actual, expected).getbbox(alpha_only=False))

    def place_cel(self, atlas, rect, anchor, *, flip=False):
        left, top, width, height, dx, dy = rect
        self.assertGreaterEqual(min(left, top), 0)
        self.assertLessEqual(left + width, atlas.width)
        self.assertLessEqual(top + height, atlas.height)
        cel = atlas.crop((left, top, left + width, top + height))
        self.assertEqual(cel.getbbox(), (0, 0, width, height))
        if flip:
            cel = cel.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            dx = -dx - width
        output = Image.new("RGBA", SIZE)
        output.paste(cel, (anchor[0] + dx, anchor[1] + dy))
        return output

    def test_invalid_cues_fail_before_a_stage_is_published(self):
        actor = self.actor(incomplete=True)
        effect = {"kind": "fire", "name": "torch"}
        cases = (
            ([effect, {**effect, "kind": "embers"}], "distinct VFX names"),
            ([{**effect, "attach": {"actor": "missing"}}], "Missing vfx actor missing"),
            ([{**effect, "attach": {"actor": "wall"}}], "Missing vfx actor wall"),
            ([{**effect, "attach": {"actor": "host", "socket": "hand"}}], "socket hand on every frame"),
            ([{**effect, "attach": {"actor": "host"}, "at": [20, 50]}], "Omit at and lift"),
        )
        for index, (cues, error) in enumerate(cases):
            label = f"invalid-{index}"
            with self.subTest(cues=cues), self.assertRaisesRegex(ValueError, error):
                self.compile(label, actors=[actor], vfx=cues)
            self.assertFalse((self.root / label).exists())

    def test_empty_cue_list_keeps_the_old_stage_output(self):
        report, scene, plain = self.compile("plain")
        empty_report, empty_scene, empty = self.compile("empty", vfx=[])

        self.assertNotIn("vfx", report)
        self.assertNotIn("vfx", scene)
        self.assertNotIn("vfx_bank", scene)
        self.assertFalse((plain / "vfx.png").exists())
        self.assertEqual(empty_scene, scene)
        self.assertEqual(
            {k: v for k, v in empty_report.items() if k != "folder"},
            {k: v for k, v in report.items() if k != "folder"},
        )
        self.assertEqual(
            {p.relative_to(empty): p.read_bytes() for p in empty.rglob("*") if p.is_file()},
            {p.relative_to(plain): p.read_bytes() for p in plain.rglob("*") if p.is_file()},
        )

    def test_all_catalog_effects_compile_together(self):
        kinds = [entry["kind"] for entry in vfx.catalog()]
        cues = [{"kind": kind, "duration_ms": 250, "fps": 12, "scale": 0.75} for kind in kinds]
        report, scene, _ = self.compile("catalog", vfx=cues)
        self.assertEqual(report["vfx"]["cues"], 25)
        self.assertEqual([cue["kind"] for cue in scene["vfx"]], kinds)
        clips = scene["vfx_bank"]["clips"]
        for cue in scene["vfx"]:
            with self.subTest(kind=cue["kind"]):
                frames = clips[cue["clip"]]
                self.assertEqual(len(frames), 3)
                self.assertTrue(any("back" in frame or "front" in frame for frame in frames))

    def test_fixed_effects_match_the_native_grid_when_flipped_and_offset(self):
        # A local atlas has its own origin. The sky, the floor and the width
        # of a weather field must still agree with the standalone drawing.
        cues = [
            {
                "kind": entry["kind"],
                **({"variant": variant} if variant else {}),
                "duration_ms": 240,
                "fps": 12,
                "wind": 0.3,
                "at": [59, 67],
                "flip": True,
                "lift": 5,
                "offset": [3, 20],
                "scale": 0.7,
            }
            for entry in vfx.catalog()
            for variant in entry["variants"] or [None]
        ]
        _, scene, output = self.compile("registered", vfx=cues)
        with Image.open(output / "vfx.png") as atlas:
            for effect, cue in zip(cues, scene["vfx"], strict=True):
                clip = scene["vfx_bank"]["clips"][cue["clip"]]
                for cel, ms in zip(clip, (0, 80, 160), strict=True):
                    native = vfx.layers(effect, ms, size=SIZE)
                    for side in ("back", "front"):
                        with self.subTest(effect=effect, ms=ms, side=side):
                            plane = getattr(native, side).image
                            if side not in cel:
                                self.assertIsNone(plane.getbbox())
                                continue
                            actual = self.place_cel(atlas, cel[side], (56, 82), flip=True)
                            self.assert_pixels(actual.convert("RGBa"), plane.convert("RGBa"))

    def test_sky_effects_can_replay_away_from_the_screen_edge(self):
        cues = [
            {"kind": kind, "at": [1, 73], "duration_ms": 400, "fps": 10, "wind": 0}
            for kind in ("lightning", "holy-light")
        ]
        _, scene, output = self.compile("sky", vfx=cues)
        with Image.open(output / "vfx.png") as atlas:
            for effect, cue in zip(cues, scene["vfx"], strict=True):
                clip = scene["vfx_bank"]["clips"][cue["clip"]]
                for cel, ms in zip(clip, range(0, 400, 100), strict=True):
                    target = (83, 73)
                    native = vfx.layers({**effect, "at": target}, ms, size=SIZE)
                    for side in ("back", "front"):
                        with self.subTest(kind=effect["kind"], ms=ms, side=side):
                            plane = getattr(native, side).image
                            if side not in cel:
                                self.assertIsNone(plane.getbbox())
                                continue
                            actual = self.place_cel(atlas, cel[side], target)
                            self.assert_pixels(actual.convert("RGBa"), plane.convert("RGBa"))

    def test_transparent_atlas_reuses_cels_across_placement_facing_and_timing(self):
        first = {**BOLT, "name": "first"}
        replay = {
            **BOLT,
            "name": "replay",
            "at": [122, 82],
            "offset": [4, -2],
            "flip": True,
            "duration_ms": 300,
            "fps": 10,
            "start_ms": 311,
            "loop": True,
        }
        dormant = {**BOLT, "name": "dormant", "autoplay": False}
        dark = {**BOLT, "name": "dark", "light": 0, "autoplay": False}
        report, scene, output = self.compile("effects", vfx=[first, replay, dormant, dark])
        _, plain, baseline = self.compile("plain")

        self.assertEqual({k: v for k, v in scene.items() if k not in {"vfx", "vfx_bank"}}, plain)
        for stem in ("paint", "slope", "response"):
            with self.subTest(map=stem):
                self.assertEqual(
                    (output / f"{stem}.png").read_bytes(), (baseline / f"{stem}.png").read_bytes()
                )
        project = (output / "stage.tscn").read_text(encoding="utf-8")
        recipe = json.loads(
            next(
                line.removeprefix("recipe = ")
                for line in project.splitlines()
                if line.startswith("recipe = ")
            )
        )
        self.assertEqual(recipe["vfx"], scene["vfx"])
        self.assertEqual(recipe["vfx_bank"], scene["vfx_bank"])
        self.assertRegex(
            project,
            r'\[ext_resource type="Texture2D" path="vfx\.png" id="(\d+)"\]'
            r'[\s\S]*\nvfx = ExtResource\("\1"\)',
        )

        cues = {c["name"]: c for c in scene["vfx"]}
        clip = cues["first"]["clip"]
        self.assertEqual(cues["replay"]["clip"], clip)
        self.assertEqual(cues["dormant"]["clip"], clip)
        self.assertNotEqual(cues["dark"]["clip"], clip)
        bank = scene["vfx_bank"]
        frames = bank["clips"][clip]
        self.assertEqual(len(frames), 3)
        self.assertTrue(all("lamp" not in f for f in bank["clips"][cues["dark"]["clip"]]))
        with Image.open(output / "vfx.png") as atlas:
            self.assertEqual(report["vfx"], {"cues": 4, "clips": 2, "atlas": list(atlas.size)})
            self.assertEqual((atlas.mode, list(atlas.size)), ("RGBA", bank["size"]))
            self.assertEqual(atlas.getchannel("A").getextrema()[0], 0)
            anchor_x, anchor_y = 42, 54
            for frame, elapsed in zip(frames, (0, 86, 172), strict=True):
                sample = vfx.layers(BOLT, elapsed, size=SIZE)
                for side in ("back", "front"):
                    with self.subTest(side=side, elapsed=elapsed):
                        actual = self.place_cel(atlas, frame[side], (anchor_x, anchor_y))
                        expected = getattr(sample, side).image
                        self.assert_pixels(actual, expected)
                x, y, radius, power, rgb = sample.light
                self.assertEqual(frame["lamp"], [x - anchor_x, y - anchor_y, radius, power, *rgb])

        with Image.open(output / "paint.png") as paint:
            for ms, effect, elapsed in (
                (0, BOLT, 0),
                (256, BOLT, 256),
                (257, None, 0),
                (310, None, 0),
                (311, replay, 0),
                (610, replay, 299),
                (611, replay, 0),
            ):
                with self.subTest(ms=ms):
                    expected = stage_preview.layout(plain, paint, ms)
                    if effect is not None:
                        standalone = {
                            k: v for k, v in effect.items() if k not in {"name", "start_ms", "autoplay"}
                        }
                        sample = vfx.layers(standalone, elapsed, size=SIZE)
                        for plane in (sample.back, sample.front):
                            expected.paste(plane.image.convert("RGB"), mask=plane.image.getchannel("A"))
                    self.assert_pixels(stage_preview.layout(scene, paint, ms), expected)

    def test_socket_tracks_scaled_mirrored_exposures_and_composites_on_both_sides(self):
        actor = self.actor()
        _, plain, baseline = self.compile("host-only", actors=[actor])
        beam = {
            "kind": "energy",
            "variant": "beam",
            "offset": [2, 3],
            "to": [24, -2],
            "duration_ms": 161,
            "fps": 6,
            "wind": 0,
        }
        mount = {**beam, "start_ms": 20, "attach": {"actor": "host", "socket": "hand"}}
        report, scene, output = self.compile("mounted", actors=[actor], vfx=[mount])
        self.assertEqual(report["actors"][0]["mode"], "composed")
        self.assertEqual((output / "ident.png").read_bytes(), (baseline / "ident.png").read_bytes())

        no_host = {**plain, "surfaces": [face for face in plain["surfaces"] if face["name"] != "host"]}
        action = files.open_art(self.root / "action")
        clip = scene["vfx"][0]["clip"]
        (frame,) = scene["vfx_bank"]["clips"][clip]
        with (
            Image.open(output / "paint.png") as paint,
            Image.open(output / "ident.png") as ident,
            Image.open(output / "vfx.png") as bank,
        ):
            for ms, anchor in ((70, (64, 50)), (19, None), (69, (82, 44)), (181, None), (180, (64, 50))):
                with self.subTest(ms=ms):
                    actual = stage_preview.layout(scene, paint, ms, ident=ident)
                    ownership = stage_preview.layout(scene, paint, ms, ident=ident, ownership=True)
                    plain_ownership = stage_preview.layout(plain, paint, ms, ident=ident, ownership=True)
                    self.assertTrue(
                        ownership.tobytes() == plain_ownership.tobytes(), "VFX changed paint ownership"
                    )
                    if anchor is None:
                        self.assert_pixels(actual, stage_preview.layout(plain, paint, ms, ident=ident))
                        continue
                    body = action.flatten(int(ms >= 70)).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    actor_image = Image.new("RGBA", SIZE)
                    actor_image.paste(body.resize((44, 40), Image.Resampling.NEAREST), (50, 27))
                    actor_mask = actor_image.getchannel("A")
                    back = self.place_cel(bank, frame["back"], anchor, flip=True)
                    front = self.place_cel(bank, frame["front"], anchor, flip=True)
                    self.assertIsNotNone(ImageChops.multiply(back.getchannel("A"), actor_mask).getbbox())
                    self.assertIsNotNone(ImageChops.multiply(front.getchannel("A"), actor_mask).getbbox())
                    expected = stage_preview.layout(no_host, paint, ms, ident=ident)
                    for layer in (back, actor_image, front):
                        expected.paste(layer.convert("RGB"), mask=layer.getchannel("A"))
                    self.assert_pixels(actual, expected)

    def test_short_cue_holds_survive_low_rate_take_and_repeated_seeks(self):
        _, scene, _ = self.compile("take", vfx=[{**BOLT, "start_ms": 33, "loop": True}])
        times, holds = stage_preview.exposures(scene, 0, 596, 1)
        self.assertEqual(times, [0, 33, 119, 205, 290, 376, 462, 547])
        self.assertEqual(sum(holds), 596)
        self.assertEqual(stage_preview.exposures(scene, 309, 270, 1)[0], [309, 376, 462, 547])

    def test_pickup_carries_local_sprite_through_the_bank_without_leaking_its_path(self):
        from wet_pixels.live_watch import Watch

        icon = Image.new("RGBA", (7, 5), (21, 42, 63, 255))
        item = self.root / "talisman.png"
        icon.save(item)
        cue = {"kind": "pickup", "sprite": item.name, "fps": 10, "duration_ms": 1000, "wind": 0}
        _, scene, output = self.compile("items", vfx=[cue])
        watch = Watch(self.root / "items.json")
        watch.changed()
        self.assertFalse(watch.changed())
        self.assertNotIn(item.name, (output / "stage.tscn").read_text(encoding="utf-8"))
        with Image.open(output / "vfx.png") as atlas:
            self.assertIn(
                (21, 42, 63, 255), {color for _, color in atlas.getcolors(atlas.width * atlas.height)}
            )
        before = vfx.frame({**cue, "sprite": icon}, 175, size=SIZE)
        self.assert_pixels(before, vfx.frame({**cue, "sprite": item}, 175, size=SIZE))
        icon.putpixel((1, 1), (255, 255, 255, 255))
        icon.save(item)
        self.assertTrue(watch.changed())
        for invalid in ({"variant": "coin"}, {"kind": "snow"}, {"sprite": Image.new("L", (65, 10))}):
            with self.assertRaises(ValueError):
                vfx.frame({**cue, **invalid}, 175, size=SIZE)
        self.assertEqual(scene["vfx"][0]["variant"], "custom")

    def test_ranked_status_mount_uses_its_own_pose_masks(self):
        host = self.actor()
        neighbour = {"name": "neighbour", "source": "rest", "at": [88, 75], "lift": 12, "scale": 2}
        freeze = {
            "kind": "ice",
            "variant": "freeze",
            "attach": {"actor": "host", "socket": "hand"},
            "duration_ms": 250,
            "fps": 12,
        }
        sparkle = {"kind": "sparkle", "attach": {"actor": "neighbour"}, "duration_ms": 250, "fps": 12}
        _, scene, output = self.compile(
            "rank-mount", ranks=True, actors=[host, neighbour], vfx=[freeze, sparkle]
        )

        (rank,) = [face for face in scene["faces"] if "members" in face]
        self.assertEqual([scene["surfaces"][i]["name"] for i in rank["members"]], ["host", "neighbour"])
        masks = scene["vfx_bank"]["masks"]
        self.assertEqual(set(masks), {"host"})
        self.assertEqual(len(masks["host"]), 3)
        host_face = scene["surfaces"][rank["members"][0]]
        with Image.open(output / "vfx.png") as bank:
            for name in ("rest", "action"):
                source = files.open_art(self.root / name)
                first = host_face["clips"][name]["first"]
                for index in range(source.count):
                    with self.subTest(clip=name, exposure=index):
                        x, y, w, h = masks["host"][first + index]
                        mask = bank.crop((x, y, x + w, y + h)).getchannel("A")
                        self.assert_pixels(mask, source.flatten(index).getchannel("A"))


if __name__ == "__main__":
    unittest.main()

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage, stage_gif, stage_preview


class StageWind(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "stage"
        self.plan = {"size": [60, 52], "horizon": 24, "lights": []}

    def compile(self, label="stage", **changes):
        out = self.root / label
        stage.build({**self.plan, **changes}, out, root=self.root, godot=False)
        scene = json.loads((out / "stage.json").read_text())
        with Image.open(out / "paint.png") as atlas:
            return scene, atlas.copy()

    def assert_rejected(self, **changes):
        with self.assertRaises(ValueError):
            self.compile(**changes)
        self.assertFalse(self.out.exists())

    def wind_sheet(self, *, columns=((0, 3),) * 4):
        colors = ((115, 16, 24, 255), (114, 42, 18, 255), (14, 92, 41, 255), (23, 131, 72, 255))
        art = Image.new("RGBA", (20, 4))
        for i, (color, frame_columns) in enumerate(zip(colors, columns)):
            for x in frame_columns:
                art.putpixel((5 * i + x, 1), color)
        art.save(self.root / "sheet.png")
        actor = {
            "source": "sheet.png",
            "at": [24, 36],
            "cell": [5, 4],
            "pivot": [1, 3],
            "scale": 2,
            "ms": [40, 90, 40, 90],
            "loop": True,
            "wind": {"phases": 2},
        }
        return actor, colors

    def test_constant_wind_selects_and_mirrors_around_the_authored_pivot(self):
        actor, colors = self.wind_sheet()
        for i, (wind, direction, flip, mirrored) in enumerate(
            (
                (0, 1, False, False),
                (1, 1, False, False),
                (-1, 1, False, True),
                (-1, 1, True, False),
                (-1, 0, False, False),
                (1, -1, False, True),
            )
        ):
            with self.subTest(wind=wind, direction=direction, flip=flip):
                config = {**actor, "flip": flip, "wind": {"phases": 2, "direction": direction, "gain": 1}}
                scene, atlas = self.compile(f"wind-{i}", wind=wind, actors=[config])
                laid_out = stage_preview.layout(scene, atlas, 0)
                row = [laid_out.getpixel((x, 32)) for x in range(laid_out.width)]
                columns = (18, 19, 24, 25) if mirrored else (22, 23, 28, 29)
                self.assertEqual(
                    {x: color for x, color in enumerate(row) if color in colors},
                    dict.fromkeys(columns, colors[2 if wind else 0]),
                )

    def test_six_strengths_round_up_at_an_exact_midpoint(self):
        art = Image.new("RGBA", (6, 1))
        for i in range(6):
            art.putpixel((i, 0), (100 + i, 44, 55, 255))
        art.save(self.root / "levels.png")
        actor = {"source": "levels.png", "at": [25, 32], "cell": [1, 1], "pivot": [0, 1], "wind": {}}
        scene, atlas = self.compile(actors=[actor])
        for wind, level in [(0.69999, 3), (0.7, 4), (0.70001, 4), (0.9, 5), (-0.7, 4)]:
            with self.subTest(wind=wind):
                preview = stage_preview.layout({**scene, "wind": wind}, atlas)
                self.assertEqual(preview.getpixel((24 if wind < 0 else 25, 31)), (100 + level, 44, 55, 255))

    def test_selected_group_uses_authored_phase_holds(self):
        actor, colors = self.wind_sheet()
        scene, atlas = self.compile(wind=1, actors=[actor])

        for ms, phase in ((0, 0), (39, 0), (40, 1), (129, 1), (130, 0), (170, 1)):
            with self.subTest(ms=ms):
                self.assertEqual(
                    stage_preview.layout(scene, atlas, ms).getpixel((22, 32)), colors[2 + phase]
                )
        self.assertEqual(stage_preview.exposures(scene, 0, 260, 1), ([0, 40, 130, 170], [40, 90, 40, 90]))

    def test_build_reports_one_wind_group_duration(self):
        actor, _ = self.wind_sheet()
        report = stage.build({**self.plan, "actors": [actor]}, self.out, root=self.root, godot=False)
        self.assertEqual(report["actors"][0]["duration_ms"], 130)

    def test_empty_wind_settings_use_one_phase_per_group(self):
        actor, colors = self.wind_sheet()
        actor.update(wind={}, ms=40)

        scene, atlas = self.compile(wind=-1, actors=[actor])

        self.assertEqual(stage_preview.layout(scene, atlas, 0).getpixel((18, 32)), colors[3])

    def test_malformed_wind_settings_fail_before_publish(self):
        actor, _ = self.wind_sheet()
        for config in (
            None,
            True,
            {"phases": 2, "unknown": True},
            {"phases": 0},
            {"phases": 2.0},
            {"phases": 3},
            {"phases": 2, "direction": 2},
            {"phases": 2, "direction": True},
            {"phases": 2, "gain": -0.5},
            {"phases": 2, "gain": 16.5},
            {"phases": 2, "wet_weight": -0.1},
            {"phases": 2, "wet_weight": 1.1},
            {"phases": 2, "response_ms": -1},
            {"phases": 2, "response_ms": 600001},
            {"phases": 2, "response_ms": 1.5},
        ):
            with self.subTest(wind=config):
                self.assert_rejected(actors=[{**actor, "wind": config}])
        for changes in (
            {"ms": 40, "wind": {"phases": 4}},
            {"ms": [40, 90, 90, 40]},
        ):
            with self.subTest(actor=changes):
                self.assert_rejected(actors=[{**actor, **changes}])
        clip = {key: actor[key] for key in ("source", "cell", "ms")}
        self.assert_rejected(actors=[{"clips": {"idle": clip}, "wind": {"phases": 2}}])

    def mount(self, *, incomplete=False):
        parent_color = (96, 21, 100, 255)
        follower_color = (31, 136, 108, 255)
        parent_doc = Drawing(6, 5, count=2, ms=60, pivot=(2, 4))
        for i, knot in enumerate(((4, 1), (1, 3))):
            if not incomplete or i == 0:
                parent_doc.frames[i].sockets["knot"] = knot
            parent_doc.layers[0].images[i].putpixel(knot, parent_color)
        parent_doc.save(self.root / "parent")
        piece = Image.new("RGBA", (4, 3))
        piece.putpixel((2, 1), follower_color)
        piece.putpixel((3, 1), follower_color)
        piece.save(self.root / "piece.png")
        parent = {"name": "parent", "source": "parent", "at": [28, 40], "lift": 3, "scale": 2}
        follower = {
            "name": "follower",
            "source": "piece.png",
            "pivot": [2, 1],
            "scale": 2,
            "attach": {"actor": "parent", "socket": "knot"},
        }
        return parent, follower, parent_color, follower_color

    def test_followers_track_the_scaled_socket_and_keep_the_requested_depth(self):
        parent, follower, parent_color, follower_color = self.mount()
        for label, top_color in (("behind", parent_color), ("ahead", follower_color)):
            config = (
                follower
                if label == "behind"
                else {**follower, "attach": {**follower["attach"], "depth": 1}}
            )
            scene, atlas = self.compile(label, actors=[parent, config])
            for ms, (x, y) in ((0, (32, 31)), (59, (32, 31)), (60, (26, 35)), (120, (32, 31))):
                with self.subTest(depth=label, ms=ms):
                    image = stage_preview.layout(scene, atlas, ms)
                    self.assertEqual(image.getpixel((x, y)), top_color)
                    self.assertEqual(image.getpixel((x + 2, y + 1)), follower_color)
                    self.assertNotEqual(image.getpixel((x + 4, y)), follower_color)

    def test_palette_mask_tracks_wind_group_facing_and_moving_socket(self):
        parent, follower, parent_color, _ = self.mount()
        actor, colors = self.wind_sheet(columns=((1, 3), (2,), (1, 4), (0, 4)))
        actor.pop("at")
        actor.update(pivot=[1, 1], attach=follower["attach"], wind={"phases": 2, "response_ms": 0})
        keys = [{"ms": 0, "wind": 0}, {"ms": 40, "wind": -1}, {"ms": 60, "wind": 1}]
        scene, atlas = self.compile(actors=[parent, actor], cycle_ms=120, keys=keys)
        size = tuple(scene["size"])
        inks = {*colors, parent_color}  # The socket pixel can cover part of the attached drawing.
        for ms, point, cel in ((0, (36, 31), 0), (40, (24, 31), 3), (59, (38, 31), 3), (60, (32, 35), 3)):
            with self.subTest(ms=ms):
                paint = stage_preview.layout(scene, atlas, ms)
                self.assertEqual(paint.getpixel(point), colors[cel])
                pixels = paint.load()
                expected = bytes(
                    255 if pixels[x, y] in inks else 0 for y in range(size[1]) for x in range(size[0])
                )
                self.assertEqual(stage_gif._mask(scene, atlas, size, ms).tobytes(), expected)

    def test_attachments_require_a_valid_earlier_actor_socket(self):
        parent, follower, _, _ = self.mount()
        attach = follower["attach"]
        for changes in (
            {"attach": True},
            {"attach": {"actor": "parent"}},
            {"attach": {**attach, "unknown": 1}},
            {"attach": {**attach, "actor": "missing"}},
            {"attach": {**attach, "socket": "missing"}},
            {"attach": {**attach, "depth": -257}},
            {"attach": {**attach, "depth": 257}},
            {"attach": {**attach, "depth": 0.5}},
            {"at": [28, 40]},
            {"lift": 0},
        ):
            with self.subTest(follower=changes):
                self.assert_rejected(actors=[parent, {**follower, **changes}])
        self.assert_rejected(actors=[follower, parent])

    def test_a_socket_missing_from_a_later_frame_is_rejected(self):
        parent, follower, _, _ = self.mount(incomplete=True)
        self.assert_rejected(actors=[parent, follower])

from base64 import b64decode
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage


def crop_cel(atlas, actor, index):
    x, y = actor["frames"][index]["uv"]
    w, h = actor["cell"]
    return atlas.crop((x, y, x + w, y + h))


def marked_pixels(cel):
    blue = cel.getchannel("B")
    return {(x, y) for y in range(blue.height) for x in range(blue.width) if blue.getpixel((x, y))}


class StageFabric(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.ink = (52, 94, 189, 255)
        self.art = Image.new("RGBA", (8, 4), (*self.ink[:3], 0))
        for x, y, alpha in ((1, 1, 255), (2, 1, 128), (3, 1, 127), (5, 1, 255), (6, 2, 255)):
            self.art.putpixel((x, y), (*self.ink[:3], alpha))
        self.art.save(self.root / "art.png")
        self.actor = {"source": "art.png", "cell": [4, 4], "pivot": [3, 3]}
        self.plan = {"size": [48, 40], "horizon": 24, "actors": [self.actor]}

    def compile_surfaces(self, label="stage", **changes):
        out = self.root / label
        stage.build({**self.plan, **changes}, out, root=self.root, godot=False)
        scene = json.loads((out / "stage.json").read_text())
        return out, scene["surfaces"]

    def compile(self, label="stage", **changes):
        out, surfaces = self.compile_surfaces(label, **changes)
        return out, surfaces[-1]

    def cutout_top(self, size, hole):
        tile = Image.new("RGBA", size, self.ink)
        tile.putpixel(hole, (0, 0, 0, 0))
        tile.save(self.root / "roof.png")
        return {"source": "roof.png"}

    def test_false_matches_omitted_output(self):
        plain, _ = self.compile("plain")
        disabled, face = self.compile(actors=[{**self.actor, "fabric": False}])
        self.assertNotIn("fabric", face)
        self.assertEqual(
            {path.name: path.read_bytes() for path in plain.iterdir()},
            {path.name: path.read_bytes() for path in disabled.iterdir()},
        )

    def test_true_marks_visible_paint_and_preserves_the_other_channels(self):
        normal = Image.new("RGBA", (4, 4), (97, 157, 41, 96))
        normal.save(self.root / "normal.png")
        response = Image.new("RGBA", (4, 4), (147, 54, 203, 255))
        response.save(self.root / "response.png")
        sources = [self.root / name for name in ("art.png", "normal.png", "response.png")]
        before = [path.read_bytes() for path in sources]
        actor = {**self.actor, "normal": "normal.png", "response": "response.png"}

        plain, _ = self.compile("plain", actors=[actor])
        out, face = self.compile(actors=[{**actor, "fabric": True}])

        self.assertEqual(before, [path.read_bytes() for path in sources])
        self.assertEqual({path.name for path in plain.iterdir()}, {path.name for path in out.iterdir()})
        for name in ("paint.png", "response.png"):
            self.assertEqual((plain / name).read_bytes(), (out / name).read_bytes(), name)
        expected = ({(1, 1), (2, 1)}, {(1, 1), (2, 2)})
        with (
            Image.open(plain / "slope.png") as dry,
            Image.open(out / "slope.png") as slope,
            Image.open(out / "paint.png") as paint,
        ):
            for channel in ("R", "G"):
                self.assertEqual(dry.getchannel(channel).tobytes(), slope.getchannel(channel).tobytes())
            for i, marked in enumerate(expected):
                with self.subTest(frame=i):
                    self.assertEqual(marked_pixels(crop_cel(slope, face, i)), marked)
                    self.assertEqual(
                        crop_cel(paint, face, i).tobytes(),
                        self.art.crop((4 * i, 0, 4 * (i + 1), 4)).tobytes(),
                    )

    def test_selectors_intersect_visible_layers_and_source_colors(self):
        doc = Drawing(6, 3)
        ink = doc.layers[0].images[0]
        for x in (0, 1, 2):
            ink.putpixel((x, 0), self.ink)
        ink.putpixel((3, 0), (149, 37, 22, 255))
        doc.add_layer("trim").images[0].putpixel((1, 0), self.ink)
        doc.add_layer("seam").images[0].putpixel((4, 1), (161, 41, 45, 255))
        doc.save(self.root / "drawing")
        mask = Image.new("RGB", doc.size, "white")
        mask.putpixel((2, 0), (0, 0, 0))
        mask.save(self.root / "mask.png")
        actor = {
            "source": "drawing",
            "swap": {"#345ebd": "#006655"},
            "fabric": {
                "layers": ["ink", "seam"],
                "colors": ["#345ebd", "#a1292d"],
                "mask": "mask.png",
                "soak_ms": 1,
                "dry_ms": 600000,
                "strength": 0.75,
            },
        }

        out, face = self.compile(actors=[actor])

        self.assertEqual(face["fabric"], {"soak_ms": 1, "dry_ms": 600000, "strength": 0.75})
        with Image.open(out / "slope.png") as slope, Image.open(out / "paint.png") as paint:
            self.assertEqual(marked_pixels(crop_cel(slope, face, 0)), {(0, 0), (4, 1)})
            self.assertEqual(crop_cel(paint, face, 0).getpixel((0, 0)), (0, 102, 85, 255))

    def test_mask_can_follow_a_sheet_or_repeat_a_cell(self):
        mask = Image.new("RGB", self.art.size, "black")
        mask.putpixel((1, 1), (255, 255, 255))
        mask.putpixel((6, 2), (255, 255, 255))
        mask.save(self.root / "sheet.png")
        mask.crop((0, 0, 4, 4)).save(self.root / "cell.png")

        for filename, second in (("sheet.png", (2, 2)), ("cell.png", (1, 1))):
            with self.subTest(mask=filename):
                actor = {**self.actor, "fabric": {"mask": filename}}
                out, face = self.compile(filename + "-stage", actors=[actor])
                with Image.open(out / "slope.png") as slope:
                    self.assertEqual(marked_pixels(crop_cel(slope, face, 0)), {(1, 1)})
                    self.assertEqual(marked_pixels(crop_cel(slope, face, 1)), {second})

    def test_clip_padding_aligns_fabric_with_paint(self):
        idle = Image.new("RGBA", (3, 5), (11, 33, 75, 0))
        idle.putpixel((1, 3), self.ink)
        idle.save(self.root / "idle.png")
        actor = {
            "fabric": True,
            "flip": True,
            "scale": 2,
            "clips": {
                "sweep": {**self.actor, "ms": [45, 120]},
                "idle": {"source": "idle.png", "pivot": [1, 4]},
            },
        }

        out, face = self.compile(actors=[actor])

        self.assertEqual(face["pivot"], [3, 4])
        self.assertEqual(face["cell"], [5, 5])
        self.assertEqual([frame["ms"] for frame in face["frames"]], [45, 120, 100])
        expected = ({(1, 2), (2, 2)}, {(1, 2), (2, 3)}, {(3, 3)})
        with Image.open(out / "slope.png") as slope, Image.open(out / "paint.png") as paint:
            for i, marked in enumerate(expected):
                with self.subTest(frame=i):
                    self.assertEqual(marked_pixels(crop_cel(slope, face, i)), marked)
                    cell = crop_cel(paint, face, i)
                    for point in marked:
                        self.assertGreaterEqual(cell.getpixel(point)[3], 128)

    def test_shelter_uses_the_repeated_top_cutout_at_the_registered_pivot(self):
        tile_size = (11, 3)
        hole = (9, 1)
        canopy = {
            "name": "canopy",
            "at": [18, 36],
            "size": [30, 10, 8],
            "top": self.cutout_top(tile_size, hole),
        }
        solid = {"name": "solid", "at": [40, 36], "size": [10, 10, 8]}
        actor = {**self.actor, "fabric": True, "flip": True, "scale": 2}
        # The canopy starts at x=3 and z=28. The second aperture is at (23, 32).
        actors = [
            {**actor, "name": "aperture", "at": [23, 32]},
            {**actor, "name": "next-to-aperture", "at": [22, 32]},
            {**actor, "name": "other-row", "at": [23, 33]},
            {**actor, "name": "raised", "at": [22, 32], "lift": 10},
            {**actor, "name": "under-solid", "at": [40, 32]},
        ]

        _, surfaces = self.compile_surfaces(platforms=[canopy, solid], actors=actors, wind=0, rain=1)

        by_name = {face["name"]: face for face in surfaces}
        mask = Image.frombytes("1", tile_size, b64decode(by_name["canopy-top"]["shelter"], validate=True))
        self.assertEqual(
            {(x, y) for y in range(mask.height) for x in range(mask.width) if not mask.getpixel((x, y))},
            {hole},
        )
        self.assertNotIn("shelter", by_name["solid-top"])
        self.assertEqual(
            {face["name"] for face in surfaces if face.get("sheltered")},
            {"next-to-aperture", "other-row", "under-solid"},
        )

    def test_attached_fabric_shares_the_root_actors_shelter(self):
        wearer = Drawing(6, 4, count=2, pivot=(1, 3))
        for i, knot in enumerate(((4, 2), (5, 3))):
            wearer.frames[i].sockets["knot"] = knot
            wearer.layers[0].images[i].putpixel(knot, self.ink)
        wearer.save(self.root / "wearer")
        strap = Drawing(3, 3, pivot=(1, 1))
        strap.frames[0].sockets["tip"] = (1, 1)
        strap.layers[0].images[0].putpixel((1, 1), self.ink)
        strap.save(self.root / "strap")
        middle = {"name": "strap", "source": "strap", "attach": {"actor": "wearer", "socket": "knot"}}
        child = {**self.actor, "fabric": True, "attach": {"actor": "strap", "socket": "tip"}}
        canopy = {"at": [15, 34], "size": [8, 6, 6]}

        # The canopy spans x=11 through x=18. Both socket poses lie on the opposite side of its edge.
        for label, x, sheltered in (("under-canopy", 18, True), ("outside-canopy", 10, False)):
            with self.subTest(wearer_x=x):
                parent = {"name": "wearer", "source": "wearer", "at": [x, 31]}
                _, face = self.compile(
                    label, platforms=[canopy], actors=[parent, middle, child], wind=0, rain=1
                )
                self.assertEqual(face.get("sheltered", False), sheltered)

    def test_weather_track_preserves_brief_rain_exposure_through_one_pixel_openings(self):
        sweep_ms = 192
        cycle_ms = 2 * sweep_ms
        canopy = {"at": [60, 36], "size": [120, 100, 8], "top": self.cutout_top((24, 1), (8, 0))}
        actor = {**self.actor, "fabric": True, "at": [60, 32]}

        _, face = self.compile(
            size=[120, 40],
            platforms=[canopy],
            actors=[actor],
            cycle_ms=cycle_ms,
            keys=[{"ms": 0, "wind": -1, "rain": 0.25}, {"ms": sweep_ms, "wind": 1, "rain": 0.75}],
        )

        track = face["weather_track"]
        stops = [row[0] for row in track[1:]] + [cycle_ms]
        exposed = {
            ms: rain for (start, rain, *_), stop in zip(track, stops) if rain for ms in range(start, stop)
        }
        # A 100px height sweeps the ray from x=108 to x=12 at 2ms per pixel. The
        # openings are at x=104, 80, 56, and 32. The return sweep mirrors the exposure.
        openings = (6, 54, 102, 150)
        expected = {ms for start in openings for ms in (start, start + 1)}
        self.assertEqual(set(exposed), expected | {cycle_ms - 1 - ms for ms in expected})
        for start in openings:
            expected_rain = 0.25 + 0.5 * (start + 1) / sweep_ms
            for passage in (start, cycle_ms - start - 2):
                with self.subTest(passage=passage):
                    self.assertAlmostEqual((exposed[passage] + exposed[passage + 1]) / 2, expected_rain)

    def test_no_fabric_keeps_shelter_data_out_of_the_stage(self):
        canopy = {"at": [20, 34], "size": [10, 12, 4], "top": self.cutout_top((3, 1), (0, 0))}
        actor = {**self.actor, "at": [20, 32], "wind": {}}

        _, surfaces = self.compile_surfaces(
            platforms=[canopy],
            actors=[actor],
            rain=0.75,
            wind=0,
            cycle_ms=100,
            keys=[{"ms": 0}, {"ms": 50}],
        )

        for face in surfaces:
            self.assertNotIn("shelter", face)
            self.assertNotIn("sheltered", face)
        self.assertEqual({row[1] for row in surfaces[-1]["weather_track"]}, {0.75})

    def test_malformed_fabric_is_rejected_before_writing(self):
        Image.new("RGB", (5, 4), "white").save(self.root / "wrong-size.png")
        doc = Drawing(4, 4)
        doc.add_layer("surface", "normal")
        doc.save(self.root / "drawing")
        for fabric in (
            None,
            1,
            [],
            {"unknown": True},
            {"layers": "ink"},
            {"layers": []},
            {"layers": ["ink", "ink"]},
            {"layers": ["missing"]},
            {"layers": ["surface"]},
            {"colors": "#345ebd"},
            {"colors": []},
            {"colors": ["#345ebd", "#345EBD"]},
            {"colors": ["#345ebdFF"]},
            {"colors": [[52, 94, 189]]},
            {"mask": 4},
            {"mask": "wrong-size.png"},
            {"soak_ms": 0},
            {"soak_ms": 2.5},
            {"dry_ms": 600001},
            {"dry_ms": True},
            {"strength": -0.01},
            {"strength": 1.01},
            {"strength": True},
            {"strength": float("nan")},
        ):
            with self.subTest(fabric=fabric), self.assertRaises(ValueError):
                self.compile(actors=[{"source": "drawing", "fabric": fabric}])
            self.assertFalse((self.root / "stage").exists())

    def test_fabric_is_only_an_actor_setting(self):
        paint = {"color": "#293244", "fabric": True}
        for changes in (
            {"fabric": True},
            {"backdrop": paint},
            {"day_backdrop": paint},
            {"ground": paint},
            {"platforms": [{"at": [24, 34], "size": [6, 4, 3], "top": paint}]},
            {"actors": [{"clips": {"idle": {**self.actor, "fabric": True}}}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.compile(**changes)
            self.assertFalse((self.root / "stage").exists())

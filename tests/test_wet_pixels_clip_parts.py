"""Authored cels share ink addresses while keeping their own registration and timing."""

import json
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, Exposure, stage, stage_preview

RED = (163, 65, 47, 255)
BLUE = (29, 86, 149, 255)
MARKS = {"ms", "sockets", "contacts", "boxes", "events"}


def layered_cels():
    doc = Drawing(9, 8, count=6, pivot=(4, 6), loop=False)
    ink = doc.layer("ink").images
    doc.add_layer("blank").images[1].putpixel((0, 0), (*RED[:3], 0))
    trim = doc.add_layer("trim").images
    for i, (box, color) in enumerate(
        [
            ((1, 1, 3, 2), RED),
            ((3, 2, 5, 3), RED),
            ((4, 3, 6, 4), BLUE),
            ((1, 3, 2, 5), RED),
            ((1, 1, 3, 2), RED),
        ]
    ):
        ink[i].paste(color, box)
    for i in (0, 1, 2, 4):
        trim[i].paste(RED, (5, 3, 7, 4))
    doc.frames = [
        Exposure(41, sockets={"pin": [1, 1]}, contacts={"toe": [2, 6]}),
        Exposure(87, boxes={"part": [-1, 2, 5, 3]}, events=["tap", "lift", "tap"]),
        Exposure(52),
        Exposure(115),
        Exposure(63, sockets={"pin": [2, 1]}, events=["hold"]),
        Exposure(29, events=["clear"]),
    ]
    return doc


class ClipParts(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def save(self, name, doc):
        doc.save(self.root / name)
        return name

    def build(self, label, **actor):
        output = self.root / label
        plan = {"size": [48, 40], "horizon": 24, "actors": [{"name": "subject", **actor}]}
        report = stage.build(plan, output, root=self.root, godot=False)
        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        return report["actors"][0], scene, output

    def assert_baked(self, summary, scene, output, count):
        self.assertEqual(summary["mode"], "baked")
        face = scene["surfaces"][-1]
        self.assertNotIn("score", face)
        self.assertNotIn("pages", scene)
        self.assertFalse((output / "ident.png").exists())
        self.assertEqual(len(face["frames"]), count)
        self.assertTrue(all("uv" in frame for frame in face["frames"]))
        return face

    def assert_paint(self, face, frames, output, expected):
        ident_path = output / "ident.png"
        with (
            Image.open(output / "paint.png") as atlas,
            Image.open(ident_path) if "score" in face else nullcontext() as ident,
        ):
            for i, (frame, image) in enumerate(zip(frames, expected, strict=True)):
                with self.subTest(cel=i):
                    actual = stage_preview.texture(face, frame, atlas, ident)
                    self.assertEqual((actual.mode, actual.size), (image.mode, image.size))
                    self.assertEqual(actual.tobytes(), image.tobytes())

    def assert_marks(self, frames, expected):
        self.assertEqual([{k: v for k, v in frame.items() if k in MARKS} for frame in frames], expected)

    def test_exact_crops_share_identity_without_combining_layers_shapes_or_marks(self):
        doc = layered_cels()
        summary, scene, output = self.build("composed", source=self.save("cels", doc), compose="require")
        self.assertEqual(summary["mode"], "composed")
        face = scene["surfaces"][-1]
        score = face["score"]
        parts = score["parts"]
        self.assertEqual((face["cell"], face["pivot"], face["loop"]), ([9, 8], [4, 6], False))
        self.assertEqual((summary["frames"], summary["duration_ms"]), (6, 387))
        self.assertEqual((summary["parts"], summary["texels"], summary["baked_texels"]), (4, 8, 432))
        self.assertEqual(len(parts), 4)
        self.assertEqual(len({tuple(part["ident"]) for part in parts}), 4)
        self.assertEqual(len({tuple(part["uv"]) for part in parts}), 4)
        self.assertEqual(len(score["pose"]), doc.count)
        self.assertEqual(len(score["parts_of"]), doc.count)
        used = [score["parts_of"][i] for i in score["pose"]]
        red, trim = used[0]
        blue, _ = used[2]
        (vertical,) = used[3]
        self.assertEqual({red, trim, blue, vertical}, set(range(4)))
        self.assertEqual(used, [[red, trim], [red, trim], [blue, trim], [vertical], [red, trim], []])
        self.assertEqual(
            [parts[i]["name"] for i in (red, trim, blue, vertical)], ["ink", "trim", "ink", "ink"]
        )
        self.assertEqual(
            [parts[i]["ident"][2:] for i in (red, trim, blue, vertical)], [[2, 1]] * 3 + [[1, 2]]
        )

        frames = [face["frames"][i] for i in score["pose"]]
        self.assertTrue(all("uv" not in frame for frame in frames))
        self.assert_marks(frames, [{k: v for k, v in row.items() if v} for row in doc.info()["frames"]])
        self.assert_paint(face, frames, output, [doc.flatten(i) for i in range(doc.count)])

    def test_named_clips_keep_pivot_padding_and_each_sources_paint_order(self):
        rest = Drawing(6, 5, pivot=(4, 2))
        rest.cel().image.paste(RED, (1, 1, 3, 2))
        rest.add_layer("trim").images[0].paste(BLUE, (2, 1, 4, 2))
        rest.frames[0] = Exposure(53, sockets={"pin": [2, 1]}, boxes={"part": [1, 0, 3, 4]})
        reach = Drawing(5, 7, count=2, pivot=(1, 5), loop=False)
        trim = reach.add_layer("trim", before="ink").images
        for i, y in enumerate((2, 4)):
            reach.cel(i=i).image.paste(RED, (1, y, 3, y + 1))
            trim[i].paste(BLUE, (2, y, 4, y + 1))
        reach.frames = [
            Exposure(73, sockets={"pin": [1, 3]}, contacts={"toe": [0, 6]}, events=["raise"]),
            Exposure(119, boxes={"part": [-1, 2, 4, 3]}, events=["hold"]),
        ]
        clips = {name: {"source": self.save(name, doc)} for name, doc in (("rest", rest), ("reach", reach))}
        summary, scene, output = self.build("named", clips=clips, initial="reach", compose="auto")
        self.assertEqual(summary["mode"], "composed")
        face = scene["surfaces"][-1]
        self.assertEqual((summary["parts"], summary["frames"]), (2, 3))
        self.assertEqual(
            (face["cell"], face["pivot"], face["initial"], face["loop"]), ([8, 8], [4, 5], "reach", False)
        )
        self.assertEqual(
            face["clips"],
            {
                "rest": {"first": 0, "count": 1, "ms": 53, "loop": True},
                "reach": {"first": 1, "count": 2, "ms": 192, "loop": False},
            },
        )
        score = face["score"]
        used = [score["parts_of"][i] for i in score["pose"]]
        ink, trim = used[0]
        self.assertNotEqual(ink, trim)
        self.assertEqual(used, [[ink, trim], [trim, ink], [trim, ink]])
        frames = [face["frames"][i] for i in score["pose"]]
        self.assert_marks(
            frames,
            [
                {"ms": 53, "sockets": {"pin": [2, 4]}, "boxes": {"part": [1, 3, 3, 4]}},
                {"ms": 73, "sockets": {"pin": [4, 3]}, "contacts": {"toe": [3, 6]}, "events": ["raise"]},
                {"ms": 119, "boxes": {"part": [2, 2, 4, 3]}, "events": ["hold"]},
            ],
        )
        padded = []
        for doc, offset in ((rest, (0, 3)), (reach, (3, 0))):
            for i in range(doc.count):
                image = Image.new("RGBA", (8, 8))
                image.paste(doc.flatten(i), offset)
                padded.append(image)
        self.assert_paint(face, frames, output, padded)

    def test_omitting_compose_and_never_both_bake(self):
        doc = layered_cels()
        source = self.save("cels", doc)
        expected = [doc.flatten(i) for i in range(doc.count)]
        for label, config in (("omitted", {}), ("never", {"compose": "never"})):
            with self.subTest(mode=label):
                summary, scene, output = self.build(label, source=source, **config)
                face = self.assert_baked(summary, scene, output, doc.count)
                self.assert_paint(face, face["frames"], output, expected)

    def test_soft_alpha_fabric_and_maps_bake_or_report_why_composition_fails(self):
        plain, soft = layered_cels(), layered_cels()
        soft.cel(i=1).image.putpixel((3, 2), (*RED[:3], 128))
        self.save("plain", plain)
        self.save("soft", soft)
        Image.new("RGBA", plain.size, (128, 128, 255, 255)).save(self.root / "normal.png")
        Image.new("RGBA", plain.size, (140, 50, 90, 255)).save(self.root / "response.png")
        for label, actor, doc, reason in (
            ("alpha", {"source": "soft"}, soft, "soft alpha"),
            ("fabric", {"source": "plain", "fabric": True}, plain, "fabric"),
            ("normal", {"source": "plain", "normal": "normal.png"}, plain, "normal"),
            ("response", {"source": "plain", "response": "response.png"}, plain, "response"),
        ):
            with self.subTest(feature=label):
                summary, scene, output = self.build(label, **actor, compose="auto")
                face = self.assert_baked(summary, scene, output, doc.count)
                self.assertIn("reason", summary)
                self.assertRegex(summary["reason"], reason)
                self.assert_paint(face, face["frames"], output, [doc.flatten(i) for i in range(doc.count)])
                with self.assertRaisesRegex(ValueError, reason):
                    self.build(f"required-{label}", **actor, compose="require")

"""Exercise native effects composed with an editable drawing."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing, Exposure, files, vfx


def performer(holds=(65, 115)):
    source = Drawing(96, 72, count=len(holds), pivot=(45, 59), palette={"coat": "#356572"}, clip="swing")
    source.add_layer("trim")
    for role in ("guide", "mask", "normal", "specular"):
        source.add_layer(role, role)
    for i, hold in enumerate(holds):
        x = i * 8
        source.frames[i] = Exposure(
            hold,
            sockets={"hand": [58 + x, 35 - i * 10]},
            contacts={"foot": [43 + x, 57]},
            boxes={"body": [-2 + x, 29, 15, 27]},
            events=["ready" if i == 0 else "swing"],
        )
        ink = ImageDraw.Draw(source.cel("ink", i).image)
        ink.rectangle((39 + x, 29, 53 + x, 55), fill=(53, 101, 114, 255))
        ink.rectangle((44 + x, 35, 48 + x, 39), fill=(5, 6, 7, 0))
        ImageDraw.Draw(source.cel("trim", i).image).rectangle(
            (55 + x, 38, 58 + x, 45), fill=(242, 174, 76, 96)
        )
        for role in ("guide", "mask", "normal", "specular"):
            ImageDraw.Draw(source.cel(role, i).image).rectangle((6, 7, 10, 14), fill=(82, 17, 119, 255))
    return source


def padded(image, padding):
    result = Image.new("RGBA", (image.width + 2 * padding, image.height + 2 * padding))
    result.paste(image, (padding, padding))
    return result


class VfxComposeTests(unittest.TestCase):
    def assert_pixels(self, actual, expected):
        self.assertEqual((actual.size, actual.mode), (expected.size, expected.mode))
        self.assertEqual(actual.tobytes(), expected.tobytes())

    def assert_effect_layers(self, drawing, index, name, effect, elapsed, actor):
        expected = vfx.layers(effect, elapsed, size=drawing.size, actor=actor)
        self.assert_pixels(drawing.cel(f"{name}-back", index).image, expected.back.image)
        self.assert_pixels(drawing.cel(f"{name}-front", index).image, expected.front.image)

    def test_combine_source_and_effect_holds_with_registered_layers(self):
        source = performer()
        before = source.fingerprint()
        fire = {"kind": "fire", "duration_ms": 100, "fps": 20}
        impact = {"kind": "impact", "duration_ms": 100, "fps": 20, "offset": [3, -2]}
        composed = vfx.compose(
            source, [fire, {**impact, "name": "hit", "socket": "hand", "start_ms": 30}], padding=24
        )

        self.assertEqual((composed.size, composed.pivot), ((144, 120), (69, 83)))
        self.assertEqual(
            (composed.clip, composed.palette, composed.loop), (source.clip, source.palette, False)
        )
        original_layers = [(layer.name, layer.role) for layer in source.layers]
        self.assertEqual(
            [(layer.name, layer.role) for layer in composed.layers],
            [
                ("fire-1-back", "paint"),
                ("hit-back", "paint"),
                *original_layers,
                ("fire-1-front", "paint"),
                ("hit-front", "paint"),
            ],
        )
        self.assertEqual(
            [(ms, exposure.ms) for ms, exposure in composed.timeline()],
            [(0, 30), (30, 20), (50, 15), (65, 15), (80, 20), (100, 30), (130, 20), (150, 30)],
        )
        self.assertEqual(composed.duration, 180)
        for index, (ms, exposure) in enumerate(composed.timeline()):
            with self.subTest(ms=ms):
                pose = int(ms >= 65)
                hand = (82 + pose * 8, 59 - pose * 10)
                self.assertEqual(tuple(exposure.sockets["hand"]), hand)
                self.assertEqual(tuple(exposure.contacts["foot"]), (67 + pose * 8, 81))
                self.assertEqual(tuple(exposure.boxes["body"]), (22 + pose * 8, 53, 15, 27))
                self.assertEqual(exposure.events, {0: ["ready"], 65: ["swing"]}.get(ms, []))
                for layer in source.layers:
                    self.assert_pixels(
                        composed.cel(layer.name, index).image, padded(layer.images[pose], 24)
                    )
                actor = padded(source.flatten(pose), 24)
                self.assert_effect_layers(
                    composed, index, "fire-1", {**fire, "at": composed.pivot}, ms, actor
                )
                if 30 <= ms < 130:
                    self.assert_effect_layers(
                        composed, index, "hit", {**impact, "at": hand, "lift": 0}, ms - 30, actor
                    )
                else:
                    self.assertIsNone(composed.cel("hit-back", index).image.getbbox())
                    self.assertIsNone(composed.cel("hit-front", index).image.getbbox())
        self.assertEqual(source.fingerprint(), before)

        composed.cel("ink").image.putpixel((0, 0), (1, 2, 3, 255))
        composed.frames[0].sockets["hand"] = (0, 0)
        composed.frames[0].events.append("edit")
        composed.palette["coat"] = "#000000"
        self.assertEqual(composed.cel("ink", 1).image.getpixel((0, 0)), (0, 0, 0, 0))
        self.assertEqual(tuple(composed.frames[1].sockets["hand"]), (82, 59))
        self.assertEqual(source.fingerprint(), before)

    def test_each_effect_uses_the_source_paint_mask(self):
        source = performer((300,))
        fire = {"kind": "fire", "duration_ms": 160, "fps": 20}
        freeze = {"kind": "ice", "variant": "freeze", "duration_ms": 160, "fps": 20, "at": [29, 67]}
        composed = vfx.compose(source, [fire, freeze], padding=12)

        actor = padded(source.flatten(), 12)
        self.assertEqual((composed.duration, composed.loop), (160, False))
        for index, (ms, _) in enumerate(composed.timeline()):
            with self.subTest(ms=ms):
                self.assert_effect_layers(composed, index, "fire-1", {**fire, "at": (57, 71)}, ms, actor)
                self.assert_effect_layers(composed, index, "ice-2", freeze, ms, actor)
                self.assert_pixels(composed.cel("ink", index).image, padded(source.cel("ink").image, 12))

    def test_still_duration_uses_last_cue_finish(self):
        source = performer((300,))
        effects = ["fire", {"kind": "rain", "start_ms": 120, "duration_ms": 1520}]
        composed = vfx.compose(source, effects)
        self.assertEqual((composed.duration, composed.loop), (1640, False))
        self.assertEqual((composed.frames[0].events, composed.frames[-1].events), (["ready"], []))
        shortened = vfx.compose(source, effects, duration_ms=97)
        self.assertEqual((shortened.duration, shortened.loop), (97, False))
        self.assertIsNone(shortened.cel("rain-2-back").image.getbbox())
        self.assertIsNone(shortened.cel("rain-2-front").image.getbbox())

    def test_complete_source_and_effect_cycles_remain_looping(self):
        source = performer((65, 135))
        fire = {"kind": "fire", "duration_ms": 100, "fps": 20}
        composed = vfx.compose(source, [fire], duration_ms=400)

        self.assertEqual((composed.duration, composed.loop), (400, True))
        self.assertEqual(
            [(ms, exposure.events) for ms, exposure in composed.timeline() if exposure.events],
            [(0, ["ready"]), (65, ["swing"]), (200, ["ready"]), (265, ["swing"])],
        )
        for ms in (0, 50, 65, 100, 150):
            with self.subTest(ms=ms):
                self.assert_pixels(
                    composed.flatten(composed.at(ms)), composed.flatten(composed.at(ms + 200))
                )

    def test_invalid_composition_settings(self):
        source = performer()
        del source.frames[1].sockets["hand"]
        cases = (
            ([{"kind": "impact", "socket": "hand"}], {}, "socket"),
            ([{"kind": "impact", "socket": "hand", "at": [1, 2]}], {}, "socket|at"),
            ([{"kind": "fire", "name": "flare"}, {"kind": "ice", "name": "flare"}], {}, "name|flare"),
            (["fire"], {"padding": -1}, "padding"),
            (["fire"], {"duration_ms": 0}, "duration"),
        )
        for effects, options, error in cases:
            with self.subTest(effects=effects, options=options), self.assertRaisesRegex(ValueError, error):
                vfx.compose(source, effects, **options)

    def test_cli_writes_drawing_snapshot_and_apng_with_exact_holds(self):
        source = performer()
        expected = vfx.compose(source, ["fire"], padding=24)
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            source_path = root / "Source drawing"
            files.save(source, source_path)
            args = [
                sys.executable,
                "-B",
                ROOT / "pixel.py",
                "vfx",
                "fire",
                "--on",
                source_path,
                "--padding",
                "24",
            ]
            drawing, snapshot, movie = (
                root / name for name in ("Editable drawing", "still.png", "movie.apng")
            )
            for output, options in ((drawing, []), (snapshot, ["--at-ms", "65"]), (movie, [])):
                with self.subTest(output=output.name):
                    run = subprocess.run(
                        [*args, *options, "-o", output],
                        cwd=root,
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    self.assertEqual(run.returncode, 0, run.stderr)
                    report = json.loads(run.stdout)
                    self.assertEqual(report["size"], list(expected.size))

            self.assertEqual(files.open_art(drawing).fingerprint(), expected.fingerprint())
            self.assertEqual(files.open_art(source_path).fingerprint(), source.fingerprint())
            with Image.open(snapshot) as image:
                self.assertEqual(image.n_frames, 1)
                self.assert_pixels(image, expected.flatten(expected.at(65)))
            with Image.open(movie) as image:
                self.assertEqual((image.n_frames, image.info["loop"]), (expected.count, 1))
                for index, exposure in enumerate(expected.frames):
                    with self.subTest(index=index):
                        image.seek(index)
                        self.assertEqual(image.info["duration"], exposure.ms)
                        self.assert_pixels(image, expected.flatten(index))

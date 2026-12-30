"""Check exact RGB palette strips and recolored branches with local fixtures."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))

from wet_pixels.drawing import Drawing
from wet_pixels.palette import Palette


class PaletteTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_seed_uses_visible_paint_on_every_layer_and_cel(self):
        named = (210, 23, 11)
        earlier = (6, 34, 11)
        later = (11, 43, 9)
        drawing = Drawing(3, 1, count=2, palette={"named": named, "unused": (24, 16, 2)})
        drawing.cel().image.putdata([(*named, 255), (5, 8, 7, 0), (*named, 80)])
        drawing.cel("ink", 1).image.putpixel((0, 0), (*later, 110))
        drawing.add_layer("paper").images[1].putpixel((1, 0), (*earlier, 255))
        drawing.add_layer("guide", "guide").images[0].putpixel((0, 0), (3, 2, 1, 255))

        strip = Palette.from_drawing(drawing, alternatives=2).strip()

        self.assertEqual((strip.mode, strip.size), ("RGB", (3, 3)))
        self.assertEqual(strip.tobytes(), bytes((*named, *earlier, *later)) * 3)

    def test_json_and_png_roundtrip_keeps_rows_and_columns(self):
        source = self.root / "keys.json"
        source.write_text(
            json.dumps({"#082040": ["#102030", [5, 6, 7]], "#010203": ["#987654", "#abcdef"]})
        )
        palette = Palette.load(source)
        strip = palette.strip()
        self.assertEqual((strip.mode, strip.size), ("RGB", (2, 3)))
        self.assertEqual(strip.tobytes(), bytes.fromhex("082040010203 102030987654 050607abcdef"))
        self.assertEqual(
            palette.strip(sorted_keys=True).tobytes(),
            bytes.fromhex("010203082040 987654102030 abcdef050607"),
        )

        path = self.root / "keys.png"
        strip.save(path)
        loaded = Palette.load(path)
        self.assertEqual(loaded.strip().tobytes(), strip.tobytes())
        self.assertEqual(loaded.mapping(2), {(8, 32, 64): (5, 6, 7), (1, 2, 3): (171, 205, 239)})

    def test_duplicate_sources_are_rejected_in_json_and_png(self):
        source = self.root / "duplicate.json"
        for content in (
            '{"#0a1b2c": ["#fedcba"], "#0a1b2c": ["#123456"]}',
            '{"#0a1b2c": ["#fedcba"], "#0A1B2CFF": ["#123456"]}',
        ):
            with self.subTest(content=content):
                source.write_text(content, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "(?i)duplicate"):
                    Palette.load(source)

        path = self.root / "duplicate.png"
        strip = Image.new("RGB", (2, 2))
        strip.putdata([(10, 27, 44), (10, 27, 44), (254, 220, 186), (18, 52, 86)])
        strip.save(path)
        with self.assertRaisesRegex(ValueError, "Duplicate source colour"):
            Palette.load(path)

    def test_phases_round_to_256_steps_and_include_the_last_key(self):
        source = (0, 255, 1)
        palette = Palette({source: [(255, 0, 2), (254, 1, 1)]})
        cases = {
            0: source,
            1 / 1024: source,
            1 / 512: (1, 254, 1),
            0.5: (128, 128, 2),
            1: (255, 0, 2),
            1.5: (255, 1, 2),
            2 - 1 / 1024: (254, 1, 1),
            2: (254, 1, 1),
        }
        for phase, replacement in cases.items():
            with self.subTest(phase=phase):
                self.assertEqual(palette.mapping(phase), {source: replacement})

    def test_apply_preserves_coverage_and_leaves_close_colors_and_hidden_rgb(self):
        source = (12, 34, 56)
        other = (30, 40, 50)
        target = (65, 87, 109)
        close = (12, 34, 57, 255)
        original = [(*source, 255), (*source, 17), (*source, 0), (*other, 255), close]
        image = Image.new("RGBA", (len(original), 1))
        image.putdata(original)
        before = image.tobytes()
        palette = Palette({source: [other], other: [target]})

        result = palette.apply(image, 1)

        self.assertEqual((result.mode, result.size), (image.mode, image.size))
        self.assertEqual(
            result.tobytes(), bytes((*other, 255, *other, 17, *source, 0, *target, 255, *close))
        )
        self.assertEqual(image.tobytes(), before)
        identity = palette.apply(image, 0)
        self.assertEqual(identity.tobytes(), before)
        self.assertIsNot(identity, image)

    def test_reveal_arrives_at_painted_delays_and_passes_through_all_keys(self):
        image = Image.new("RGBA", (5, 65), (0, 0, 0, 178))
        original = image.tobytes()
        delay = Image.frombytes("L", image.size, bytes([255, 0, 126, 128, 130]) * 65)
        strip = Palette({"#000000": ["#c02000", "#0000ff"]})
        for front, phase in [(0, 2), (259, 0)]:
            actual = strip.reveal(image, delay, front, start=2, end=0, width=4)
            self.assertEqual(actual.tobytes(), strip.apply(image, phase).tobytes())
        middle = strip.reveal(image, delay, 130, start=2, end=0, width=4)
        self.assertEqual(
            middle.tobytes(), bytes.fromhex("0000ffb2 000000b2 000000b2 c02000b2 0000ffb2") * 65
        )
        self.assertEqual(original, image.tobytes())

    def test_reveal_step_rounding_and_hidden_rgb(self):
        image = Image.new("RGBA", (256, 1), (255, 128, 3, 255))
        image.putpixel((127, 0), (255, 128, 3, 0))
        image.putpixel((135, 0), (246, 145, 0, 255))
        delay = Image.frombytes("L", image.size, bytes(range(256)))
        strip = Palette({"#ff8003": ["#000aff", "#ff01ff"]})
        for span in (1, 7, 86, 255):
            result = strip.reveal(image, delay, 151, start=0.25, end=1.75, width=span)
            for x in range(256):
                t = 0.25 + min(1, max(0, (151 - x) / span)) * 1.5
                expected = strip.apply(image.crop((x, 0, x + 1, 1)), t)
                self.assertEqual(result.getpixel((x, 0)), expected.getpixel((0, 0)))
        for args in ({"width": 0}, {"width": 256}, {"front": -1}, {"front": 272}, {"start": 2.1}):
            with self.assertRaises(ValueError):
                strip.reveal(image, delay, **({"front": 2} | args))
        for bad in (delay.convert("RGB"), delay.crop((0, 0, 2, 1))):
            with self.assertRaises(ValueError):
                strip.reveal(image, bad, 20)

    def test_branch_preserves_registration_timing_and_auxiliary_layers(self):
        source = (11, 28, 45)
        target = (79, 94, 109)
        drawing = Drawing(
            2,
            1,
            count=2,
            ms=50,
            pivot=(-1, 1),
            clip="sample",
            loop=False,
            palette={"ink": (*source, 95), "unmapped": (1, 2, 3), "hidden": (*source, 0)},
        )
        drawing.cel("ink", 0).image.putpixel((0, 0), (*source, 95))
        drawing.add_layer("edge", before="ink").images[1].putpixel((1, 0), (*source, 255))
        for role in ("guide", "mask", "normal", "specular"):
            drawing.add_layer(role, role).images[0].putpixel((0, 0), (*source, 255))
        cue = drawing.frames[1]
        cue.ms = 121
        cue.sockets = {"mark": [-1, 2]}
        cue.contacts = {"base": [1, 1]}
        cue.boxes = {"area": [-1, 0, 2, 1]}
        cue.events = ["read"]
        original = drawing.fingerprint()

        branch = Palette({source: [target]}).branch(drawing, 1)

        expected_swatches = {"ink": "#4f5e6d5f", "unmapped": "#010203", "hidden": "#0b1c2d00"}
        self.assertEqual(branch.info(), {**drawing.info(), "palette": expected_swatches})
        self.assertEqual(branch.cel("ink", 0).at(0, 0), (*target, 95))
        self.assertEqual(branch.cel("edge", 1).at(1, 0), (*target, 255))
        for layer in drawing.layers:
            if layer.role != "paint":
                with self.subTest(role=layer.role):
                    self.assertEqual(
                        [im.tobytes() for im in branch.layer(layer.name).images],
                        [im.tobytes() for im in layer.images],
                    )

        path = self.root / "branch"
        branch.save(path)
        self.assertEqual(Drawing.load(path).fingerprint(), branch.fingerprint())
        branch.frames[1].sockets["mark"][0] = 0
        branch.cel("guide", 0).image.putpixel((0, 0), (*target, 255))
        branch.palette["ink"] = "#000000"
        self.assertEqual(drawing.fingerprint(), original)

    def test_invalid_key_shapes_swatches_and_phases(self):
        for colors in (
            {},
            {"#010203": []},
            {"#010203": "#405060"},
            {"#010203": ["#405060"] * 64},
            {"#010203": ["#405060"], "#808080": ["#aabbcc", "#112233"]},
            {"#0102037f": ["#405060"]},
            {"#010203": ["#40506000"]},
            {"#010203": [(256, 0, 0)]},
        ):
            with self.subTest(colors=colors), self.assertRaises(ValueError):
                Palette(colors)

        palette = Palette({"#010203": ["#405060"]})
        for phase in (-0.001, 1.001, float("nan"), float("inf"), True, "1"):
            with self.subTest(phase=phase), self.assertRaises(ValueError):
                palette.mapping(phase)
        with self.assertRaisesRegex(ValueError, "RGBA"):
            palette.apply(Image.new("RGB", (1, 1)), 1)

        drawing = Drawing(1, 1)
        with self.assertRaises(ValueError):
            Palette.from_drawing(drawing)
        drawing.cel().image.putpixel((0, 0), (1, 2, 3, 255))
        for alternatives in (0, 64, True, 1.0):
            with self.subTest(alternatives=alternatives), self.assertRaises(ValueError):
                Palette.from_drawing(drawing, alternatives)

    def test_png_requires_multiple_opaque_rows(self):
        path = self.root / "invalid.png"
        Image.new("RGB", (1, 1)).save(path)
        with self.assertRaisesRegex(ValueError, "2 to 64 rows"):
            Palette.load(path)
        strip = Image.new("RGBA", (1, 2), (1, 2, 3, 255))
        strip.putpixel((0, 1), (64, 80, 96, 100))
        strip.save(path)
        with self.assertRaisesRegex(ValueError, "opaque RGB"):
            Palette.load(path)

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, ROOT / "pixel.py", *map(str, args)],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result

    def test_cli_seeds_png_and_recolors_to_a_fresh_drawing(self):
        source = self.root / "source.png"
        paint, hidden = (10, 20, 30, 64), (33, 22, 11, 0)
        image = Image.new("RGBA", (2, 1))
        image.putdata([paint, hidden])
        image.save(source)
        original = source.read_bytes()

        strip_path = self.root / "strip.png"
        self.run_cli("palette", source, "--alternatives", 2, "-o", strip_path)
        with Image.open(strip_path) as seeded:
            self.assertEqual((seeded.mode, seeded.size), ("RGB", (1, 3)))
            self.assertEqual(seeded.tobytes(), bytes(paint[:3]) * 3)
            strip = seeded.copy()
        strip.putpixel((0, 1), (30, 40, 50))
        strip.save(strip_path)
        edited = strip_path.read_bytes()

        branch = self.root / "branch"
        self.run_cli("recolor", source, strip_path, "--phase", 0.5, "-o", branch)
        self.assertEqual(Drawing.load(branch).cel().image.tobytes(), bytes((20, 30, 40, 64, *hidden)))
        self.assertIn("already exists", self.run_cli("palette", source, "-o", strip_path, status=2).stderr)
        self.assertIn(
            "already exists", self.run_cli("recolor", source, strip_path, "-o", source, status=2).stderr
        )
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(strip_path.read_bytes(), edited)

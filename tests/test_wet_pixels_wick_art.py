"""Painted endpoints, energy gradients, CLI proof and portable Sprite2D."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, cli
from wet_pixels.wick_art import WickPair, light_field, read_guide


class WickPaintTest(unittest.TestCase):
    def setUp(self):
        self.dark = Image.new("RGBA", (11, 7), "#194465")
        self.lit = self.dark.copy()
        for x in range(1, 9):
            original = (99, 53, 21, 255) if x % 2 == 0 else (193, 120, 59, 255)
            self.dark.putpixel((x, 4), original)
            self.lit.putpixel((x, 4), (20 * x, 222, 193, 255))
        self.dark.putpixel((9, 4), (255, 255, 255, 255))
        self.lit.putpixel((9, 4), (255, 255, 255, 255))
        self.dark.putpixel((1, 1), (255, 0, 0, 0))
        self.lit.putpixel((1, 1), (0, 255, 0, 0))
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_paint_is_one_of_two_local_choices(self):
        pair = WickPair(self.dark, self.lit, anchor="#ffffff")
        self.assertEqual(pair.plan.changes, 8)
        self.assertFalse(pair.plan.automatic)
        self.assertEqual(pair.plan.path((1, 4)), tuple((x, 4) for x in range(1, 9)))
        self.assertEqual(pair.paint(0), self.dark)
        self.assertEqual(
            pair.lamp().convert("RGB").crop((0, 2, 11, 7)), self.lit.convert("RGB").crop((0, 2, 11, 7))
        )
        for s in range(-2, 16):
            img = pair.lamp((s, 2), power=160)
            for x in range(11):
                p = x, 4
                self.assertIn(img.getpixel(p), (self.dark.getpixel(p), self.lit.getpixel(p)))

    def test_bound_including_diagonals_and_beam_origin(self):
        w, h = 29, 21
        for coords in ((7, 6), (-16, 14), (29, -4)):
            for aim in (None, -512, -145, 0, 116, 512):
                for k in (0, 1, 7, 23, 255):
                    im = light_field((w, h), k, coords, aim=aim, spread=19, ambient=13)
                    values = im.load()
                    self.assertTrue(
                        all(
                            abs(values[x, y] - values[x + u, y + v]) <= k
                            for x in range(w - 1)
                            for y in range(1, h - 1)
                            for u, v in ((1, 0), (0, 1), (1, -1), (1, 1))
                        )
                    )
        self.assertEqual(light_field((1, 1), 2, (0, 0), power=0, ambient=100).getpixel((0, 0)), 100)

    def test_pair_validation(self):
        for alpha in (0, 91):
            lit = self.lit.copy()
            lit.putpixel((2, 2), (22, 255, 111, alpha))
            with self.assertRaises(ValueError):
                WickPair(self.dark, lit)
        with self.assertRaises(ValueError):
            WickPair(self.dark, self.lit, anchor="#01ee0299")
        with self.assertRaises(ValueError):
            WickPair.from_drawing(Drawing(2, 2))
        for kw in [dict(source=(2050, 0)), dict(aim=20), dict(source=(1, 3), aim=513), dict(power=1.5)]:
            with self.assertRaises(ValueError):
                light_field((6, 5), 10, **kw)

    def test_two_pngs_cli_and_native_scene(self):
        self.lit.save(self.root / "b.png")
        self.dark.save(self.root / "a.png")
        out = self.root / "sprite"
        guide = Image.new("L", self.dark.size, 132)
        guide.save(self.root / "guide.png")
        args = [
            "wick",
            str(self.root / "a.png"),
            str(self.root / "b.png"),
            "--guide",
            str(self.root / "guide.png"),
            "--anchor",
            "#ffffff",
            "--seed",
            "3",
            "4",
            "--slope",
            "17",
            "--four",
            "-o",
            str(out),
        ]
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(cli.main(args), 0)
        self.assertEqual(json.loads(stdout.getvalue())["changes"], 8)
        report = json.loads((out / "wick.json").read_text())
        self.assertEqual(report["slope"], 17)
        self.assertEqual(report["automatic"], [])
        with Image.open(out / "proof.png") as sheet:
            self.assertEqual(sheet.size, (55, 7))
            self.assertEqual(sheet.crop((0, 0, 11, 7)), self.dark)
            self.assertEqual(sheet.crop((44, 4, 55, 5)), self.lit.crop((0, 4, 11, 5)))
        scene = (out / "wick.tscn").read_text()
        self.assertNotIn(str(self.root), scene)
        for ref in ("dark.png", "lit.png", "steps.png", "wick.gdshader"):
            self.assertTrue((out / ref).is_file())
            self.assertIn(f'path="{ref}"', scene)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(args), 2)
        with self.assertRaises(ValueError):
            read_guide(self.root / "b.png")

    def test_seed_layer_as_an_editable_mask(self):
        d = Drawing(11, 7, count=2)
        d.add_layer("wick_seeds", "mask")
        d.cel().image.paste(self.dark)
        d.cel(i=1).image.paste(self.lit)
        d.cel("wick_seeds").dot("#fff0da", (4, 4))
        pair = WickPair.from_drawing(d, seeds=[(7, 4)])
        self.assertEqual(pair.plan.path((1, 4))[-1], (4, 4))
        self.assertEqual(pair.plan.path((8, 4))[-1], (7, 4))
        d.cel("wick_seeds").dot("#fff0da71", (2, 4))
        with self.assertRaises(ValueError):
            WickPair.from_drawing(d)

    def test_layered_drawing_and_portable_export(self):
        d = Drawing(11, 7, count=2)
        d.add_layer("wick", "guide")
        d.cel().image.paste(self.dark)
        d.cel(i=1).image.paste(self.lit)
        d.cel("wick").image.paste((50, 50, 50, 255), (0, 0, 11, 7))
        d.cel("wick").image.putpixel((7, 4), (15, 15, 15, 255))
        d.save(self.root / "plates")
        pair = WickPair.from_drawing(d)
        self.assertEqual(pair.plan.automatic, ((7, 4),))
        out = self.root / "ink"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["wick", str(self.root / "plates"), "--no-godot", "-o", str(out)]), 0)
        self.assertEqual(
            {p.name for p in out.iterdir()}, {"proof.png", "wick.json", "steps.png", "lit.png", "dark.png"}
        )
        with Image.open(out / "steps.png") as texture:
            self.assertEqual(texture.copy(), pair.plan.texture())

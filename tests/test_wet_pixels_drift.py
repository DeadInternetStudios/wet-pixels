"""Snow proof. At every depth each mass is reachable from a painted pin."""

from collections import deque
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, read_png
from wet_pixels.drift import Drift, compile_map
from wet_pixels.cli import main


def patch():
    art = Image.new("RGBA", (17, 27))
    for x in range(13):
        for y in range(x % 5, 17 + (x + 3) % 6):
            if x in (3, 4, 5) and 6 <= y <= 12:
                continue
            art.putpixel((x, y), (x * 6, y * 6, 211, 255))
    art.putpixel((15, 18), (33, 33, 66, 255))
    art.putpixel((16, 19), (10, 22, 44, 255))
    return art


class DriftTests(unittest.TestCase):
    def test_wave_stays_anchored_and_never_blends(self):
        im = patch()
        pins = {(1, 5): 18, (9, 16): 2, (15, 18): 220}
        d = Drift(im, compile_map(im, pins, rise=16, left=13, fall=28, right=15))
        self.assertEqual(d.render(255), im)
        self.assertIsNone(d.render(0).getbbox())
        prior = set()
        inks = {v for _, v in im.getcolors(1024)}
        for level in range(256):
            sample = d.render(level)
            self.assertTrue(all(c in inks for _, c in sample.getcolors(1024)))
            active = {(k % 17, k // 17) for k, t in enumerate(sample.getchannel("A").tobytes()) if t}
            self.assertTrue(prior <= active)
            prior = active
            left = set(active)
            q = deque(p for p in pins if p in active)
            while q:
                p = q.popleft()
                if p in left:
                    left.remove(p)
                    x, y = p
                    q.extend((x + u, y + v) for u in (-1, 0, 1) for v in (-1, 0, 1))
            self.assertFalse(left, (level, left))

    def test_separate_runs_do_not_share_a_rim(self):
        im = Image.new("RGBA", (1, 23))
        for y in range(23):
            if y != 10:
                im.putpixel((0, y), (11, 19, y, 255))
        d = Drift(im, compile_map(im, {(0, 4): 1, (0, 11): 11}, rise=10, fall=10))
        early = d.render(21)
        self.assertEqual(early.getpixel((0, 2)), im.getpixel((0, 0)))
        self.assertEqual(early.getpixel((0, 6)), im.getpixel((0, 9)))
        self.assertEqual(early.getpixel((0, 10)), (0, 0, 0, 0))
        self.assertGreaterEqual(early.getpixel((0, 11))[2], 11)
        # Exact identity when a narrow part is already filled.
        other = Image.new("RGBA", (2, 9))
        other.paste("#234455", (0, 0, 2, 2))
        other.putpixel((1, 1), (255, 100, 10, 255))
        other.putpixel((0, 8), (2, 8, 7, 255))
        e = Drift(other, compile_map(other, {(0, 1): 1, (0, 8): 255}))
        self.assertEqual(e.render(40).crop((0, 0, 2, 2)), other.crop((0, 0, 2, 2)))

    def test_pins_are_arrival_deadlines(self):
        im = Image.new("RGBA", (5, 1), "white")
        stamp = compile_map(im, {(2, 0): 1, (0, 0): 179}, left=10, right=50)
        self.assertEqual(list(stamp.getchannel("R").tobytes()), [21, 11, 1, 51, 101])
        self.assertEqual(Drift(im, stamp).render(21).getbbox(), (0, 0, 3, 1))

    def test_bad_materials(self):
        im = patch()
        with self.assertRaisesRegex(ValueError, "Unpinned"):
            compile_map(im, {(1, 2): 2})
        for pins in ({(15, 9): 3}, {(-1, 5): 5}, {(4, 9): 9}, {(15, 18): 0}, {(0, 1): True}):
            with self.assertRaises(ValueError):
                compile_map(im, pins)
        pins = {(1, 2): 2, (15, 18): 241}
        with self.assertRaises(ValueError):
            compile_map(im, pins, rise=-1)
        timing = compile_map(im, pins)
        for color in [(20, 120, 0, 255), (0, 0, 0, 255), (0, 0, 0, 0)]:
            timing.putpixel((1, 2), color)
            with self.assertRaises(ValueError):
                Drift(im, timing)
        im.putpixel((1, 2), (22, 255, 255, 64))
        with self.assertRaisesRegex(ValueError, "hard alpha"):
            compile_map(im, pins)
        for h in (256, 257):
            col = Image.new("RGBA", (1, h), "blue")
            if h == 256:
                self.assertEqual(compile_map(col, {(0, 1): 3}).getpixel((0, 255))[1], 255)
            else:
                with self.assertRaisesRegex(ValueError, "256"):
                    compile_map(col, {(0, 1): 3})

    def test_drawing_and_portable_exports(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            im = patch()
            d = Drawing(*im.size, pivot=(6, 15))
            d.cel().image.paste(im)
            g = d.add_layer("pins", "guide").images[0]
            g.putpixel((1, 5), (21, 0, 0, 255))
            d.save(p / "snow")
            pins = [(15, 18, 202)]
            drift = Drift.from_drawing(d, pins=pins)
            with self.assertRaisesRegex(ValueError, "already present"):
                Drift.from_drawing(d, pins=[(1, 5, 45)])
            (p / "costs.json").write_text(json.dumps({"left": 10}))
            cmd = [
                "drift",
                str(p / "snow"),
                "--pin",
                "15",
                "18",
                "202",
                "--level",
                "81",
                "--costs",
                str(p / "costs.json"),
                "-o",
                str(p / "out"),
            ]
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(cmd), 0)
                self.assertEqual(main(cmd), 2)
                self.assertEqual(main([*cmd[:-1], str(p / "plain"), "--no-godot"]), 0)
            for name in ("out", "plain"):
                path = p / name
                meta = json.loads((path / "drift.json").read_text())
                self.assertEqual(meta["pivot"], [6, 15])
                self.assertEqual(meta["pin_count"], 2)
                self.assertEqual(read_png(path / "preview.png"), drift.render(81))
                self.assertEqual(read_png(path / "coat.png"), im)
                self.assertEqual(read_png(path / "timing.png"), drift.timing)
                self.assertEqual(read_png(path / "proof.png").size, (51, 81))
                for ext in ("tscn", "gdshader"):
                    self.assertEqual((path / ("drift." + ext)).is_file(), name == "out")

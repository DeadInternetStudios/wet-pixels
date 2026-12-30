"""One landmark means the same pixels on model sheets, proofs and editable patches."""

from pathlib import Path
import contextlib
import sys
import io
import json
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import Drawing
from wet_pixels.board import model_sheet
from wet_pixels.files import anchor, read_grid
from wet_pixels.cli import main
from wet_pixels.review import proof, window


class TestModelSheet(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = self.root / "poses.json"
        art = Drawing(11, 10, count=2, palette={"s": "#fa7221", "w": "#6232ef"}, pivot=(5, 7))
        art.add_layer("hat")
        for i, p in enumerate([(3, 5), (8, 2)]):
            art.frames[i].sockets["eye"] = p
            art.frames[i].contacts = {"eye": (1, 1)}
            art.cel("ink", i).dot("s", p)
            art.cel("hat", i).dot("w", p)
        self.art = art
        self.row = dict(
            label="Eyelid", pin="eye", region=[-1, -1, 3, 3], cells=[["a", 0], ["a", 1]], scale=2
        )
        art.save(self.root / "a")

    def render(self, **changes):
        self.plan.write_text(
            json.dumps({"title": "Bird", "rows": [{**self.row, **changes}]}), encoding="utf-8"
        )
        return model_sheet(self.plan)

    def test_alignment_and_order(self):
        art = self.art
        original = art.fingerprint()
        self.assertEqual(anchor(art, 0, "contact:eye"), (1, 1))
        self.assertEqual(anchor(art, 0, "eye"), (3, 5))
        self.assertEqual(anchor(art, 1, "@pivot"), (5, 7))
        for i in [0, 1]:
            box = self.row["region"]
            a = window(art, i, box, "eye")
            b = window(art, i, box, "eye", layers=["ink"])
            c = window(art, i, box, "eye", layers=["hat", "ink"])
            self.assertEqual(a.getbbox(), (1, 1, 2, 2))
            self.assertEqual(a.tobytes(), c.tobytes())
            self.assertEqual(b.getpixel((1, 1)), (250, 114, 33, 255))
            self.assertEqual(a.getpixel((1, 1)), (98, 50, 239, 255))
            self.assertEqual(read_grid(art, layer="ink", frame=i, pin="eye", region=box)["rows"][1], "~s~")
        self.assertEqual(art.fingerprint(), original)
        # One pixel in each 3x3 source, at 2x. Its hat is omitted on the reference.
        im = self.render(layers=["ink"])
        self.assertEqual(dict((c, n) for n, c in im.getcolors(65536)).get((250, 114, 33)), 8)
        pair = proof(art, scale=2, columns=2, pin="eye", region=self.row["region"])
        self.assertEqual(dict((c, n) for n, c in pair.getcolors(65536)).get((98, 50, 239)), 8)

    def test_padding_is_view_only(self):
        box = (-9, -9, 16, 16)
        self.assertEqual(window(self.art, 0, box, "eye").getbbox(), (9, 9, 10, 10))
        with self.assertRaises(ValueError):
            read_grid(self.art, frame=0, pin="eye", region=box)

    def test_reject_unknown_cells_unsafe_path_and_large_output(self):
        for opts in [
            dict(cells=[["../a", 0]]),
            dict(cells=[[str(self.root / "a"), 0]]),
            dict(pin="star"),
            dict(region=[-2, -2, 8192, 8192]),
            dict(layers=["hat", "hat"]),
            dict(layers=["paper"]),
            dict(cells=[["a", 31]]),
            dict(scale=True),
            dict(cells=[]),
        ]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.render(**opts)
        # No discovery or execution of nearby Python.
        (self.root / "a" / "tools").mkdir()
        (self.root / "a" / "tools" / "__init__.py").write_text(
            "raise RuntimeError('unexpected import')", encoding="utf-8"
        )
        self.render()

    def test_array_read_write_same_edit_at_two_positions(self):
        patch = self.root / "patches.json"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                main(
                    [
                        "read",
                        str(self.root / "a"),
                        "--layer",
                        "hat",
                        "--pin",
                        "eye",
                        "--frames",
                        "0",
                        "1",
                        "--region",
                        "-1",
                        "-1",
                        "3",
                        "3",
                        "-o",
                        str(patch),
                    ]
                ),
                0,
            )
            data = json.loads(patch.read_text(encoding="utf-8"))
            self.assertEqual([p["at"] for p in data], [[2, 4], [7, 1]])
            for p in data:
                p["rows"][1] = ".~."
            patch.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(
                main(["write", str(self.root / "a"), str(patch), "-o", str(self.root / "b")]), 0
            )
            other = Drawing.load(self.root / "b")
            for i, f in enumerate(self.art.frames):
                self.assertEqual(other.flatten(i).getpixel(f.sockets["eye"]), (250, 114, 33, 255))
            self.render(cells=[["b", 0], ["a", 1]])
            self.assertEqual(main(["board", str(self.plan), "-o", str(self.root / "poses.png")]), 0)
        with Image.open(self.root / "poses.png") as png:
            colors = {color: n for n, color in png.getcolors(65536)}
            self.assertEqual(colors[(250, 114, 33)], 4)
            self.assertEqual(colors[(98, 50, 239)], 4)

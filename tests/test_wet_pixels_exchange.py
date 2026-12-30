"""A visit to a paint editor preserves the rest of the action."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from layers import save_ora
from wet_pixels import Drawing, cli, files
from wet_pixels.ora_out import write_ora
from wet_pixels.exchange import take


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        original = self.root / "start"
        d = Drawing(16, 16, pivot=(7, 14), count=3, clip="lift", loop=False)
        d.frames[1].events.append("flash")
        d.frames[0].sockets["arm"] = (3, 8)
        d.frames[1].contacts["point"] = (14, 4)
        d.frames[1].ms = 52
        d.add_layer("fold")
        d.add_layer("rough", "guide")
        d.add_layer("light", "mask")
        d.add_layer("shine", "specular")
        d.cel("ink", 1).dot("#da530c", (0, 0))
        d.cel("fold", 1).dot("#13224b", (7, 5))
        d.cel("fold", 0).dot("#13224b", (7, 5))
        d.cel("light", 1).dot("#109bca", (2, 6))
        d.save(original)
        self.start = original
        self.doc = d
        self.ora = self.root / "single.ora"

    def run_cli(self, *args, ok=True):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = cli.main([str(a) for a in args])
        self.assertEqual(status, 0 if ok else 2, err.getvalue())
        return out.getvalue() if ok else err.getvalue()

    def test_returning_one_cel_after_painting_and_erasing(self):
        proof = self.run_cli("cel", self.start, "--frame", 1, "-o", self.ora)
        mark = json.loads(proof)["fingerprint"]
        self.assertEqual(mark, self.doc.fingerprint())
        self.assertEqual(take(self.doc, self.ora, frame=1).fingerprint(), mark)
        d = Drawing.load(self.start)
        d.cel("fold", 1).clear()
        d.cel("ink", 1).dot("#822008", (10, 9))
        d.cel("light", 1).dot("#fff9be", (10, 8))
        revision = self.root / "painted.ora"
        write_ora(d, revision, frame=1)
        destination = self.root / "out"
        call = ["cel", self.start, "--frame", 1, "--take", revision, "--expect", mark, "-o", destination]
        self.run_cli(*call)
        self.assertEqual(Drawing.load(destination).fingerprint(), d.fingerprint())
        self.assertEqual(Drawing.load(self.start).fingerprint(), mark)
        self.run_cli(*call, ok=False)
        self.assertIn(
            "changed",
            self.run_cli(
                "cel",
                destination,
                "--frame",
                1,
                "--take",
                revision,
                "--expect",
                mark,
                "-o",
                self.root / "stale",
                ok=False,
            ),
        )
        self.assertFalse((self.root / "stale").exists())

    def test_fail_incompatible_edits_without_overwriting_drawing(self):
        for fault in ("size", "names", "order", "visibility"):
            d = Drawing.load(self.start)
            if fault == "size":
                d = Drawing(32, 32)
            if fault == "names":
                d.layer("fold").name = "flip"
            if fault == "order":
                d.layers.reverse()
            if fault == "visibility":
                d.layer("fold").role = "guide"
            path = self.root / f"{fault}.ora"
            write_ora(d, path)
            with self.assertRaises(ValueError):
                take(self.doc, path)
            self.assertEqual(Drawing.load(self.start).fingerprint(), self.doc.fingerprint())

    def test_static_import_converts_hidden_layers_to_guides(self):
        write_ora(self.doc, self.ora, frame=1)
        self.run_cli("import", self.ora, "--ms", 120, "--clip", "still", "-o", self.root / "single")
        doc = Drawing.load(self.root / "single")
        self.assertEqual(doc.duration, 120)
        self.assertEqual(doc.clip, "still")
        self.assertEqual(doc.flatten().tobytes(), self.doc.flatten(1).tobytes())
        self.assertEqual([x.role for x in doc.layers], ["paint", "paint", "guide", "guide", "guide"])
        self.assertEqual(doc.cel("light").image, self.doc.cel("light", 1).image)
        with self.assertRaisesRegex(ValueError, "slice"):
            files.open_art(self.ora, cell=(16, 16))

    def test_loose_names_never_become_paths(self):
        keys = ["12", "con", "Storm Cloud", "Storm Cloud", "x" * 99, "x" * 98, "♥", "雪", "../../snow", ""]
        save_ora(self.ora, [(k, Image.new("RGBA", (1, 1))) for k in keys])
        d = files.open_art(self.ora)
        self.assertEqual(
            [a.name for a in d.layers[:4]], ["layer-12", "layer-con", "storm-cloud", "storm-cloud-2"]
        )
        self.assertEqual(len(set(a.name for a in d.layers)), len(keys))
        d.save(self.root / "copy")
        self.assertEqual(Drawing.load(self.root / "copy").fingerprint(), d.fingerprint())

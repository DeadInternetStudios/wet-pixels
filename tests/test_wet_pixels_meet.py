"""Sub-frame gaps, independent cel lengths and physical coverage."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.meet import Mark, meet
from wet_pixels.cli import main


def slide(track):
    doc = Drawing(6, 2, pivot=(1, 1), count=len(track))
    for j, (ms, x) in enumerate(track):
        f = doc.frames[j]
        f.ms = ms
        f.sockets["hand"] = (x, 0)
        doc.cel("ink", j).image.putpixel((x, 0), (255, 255, 255, 255))
    return doc


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.one = slide([(47, 2), (53, 3)])
        self.two = slide([(17, 1), (29, 1), (54, 2)])
        self.left = Mark(self.one, "hand", (12, 3))
        self.right = Mark(self.two, "hand", (13, 3))

    def test_one_ms_failure_between_rendered_stills(self):
        result = meet(self.left, self.right)
        self.assertEqual(result["checked_ms"], 100)
        self.assertEqual(result["intervals"], 4)
        self.assertEqual(result["missed_ms"], 1)
        self.assertEqual(
            result["misses"],
            [
                {
                    "ms": [46, 47],
                    "cels": [0, 2],
                    "at": [[13, 2], [14, 2]],
                    "drift": [1, 0],
                    "paint": [True, True],
                }
            ],
        )
        self.assertEqual(
            result["holds"], [{"ms": [0, 46], "at": [13, 2]}, {"ms": [47, 100], "at": [14, 2]}]
        )
        self.assertFalse(result["ok"])
        self.assertTrue(meet(self.left, self.right, window=(6, 46))["ok"])
        self.assertTrue(meet(self.left, self.right, window=[46, 47], gap=[1, 0])["ok"])

    def test_named_cues_use_real_time(self):
        for doc in (self.one, self.two):
            doc.frames[0].events = ["touch"]
            doc.frames[-1].events = ["release"]
        with self.assertRaisesRegex(ValueError, "47 ms and 46 ms"):
            meet(self.left, self.right, events=("touch", "release"))
        self.two.frames[1].ms += 1
        self.assertTrue(meet(self.left, self.right, events=("touch", "release"))["ok"])
        with self.assertRaisesRegex(ValueError, "unequal"):
            meet(self.left, self.right)

    def test_invisible_marks_even_if_a_different_layer_fills_the_hole(self):
        self.one.add_layer("tag")
        self.one.cel("tag", 0).image.putpixel((2, 0), (2, 3, 4, 43))
        tagged = Mark(self.one, "hand", (12, 3), "tag")
        self.assertTrue(meet(tagged, self.right, window=[0, 46], threshold=43)["ok"])
        bad = meet(tagged, self.right, window=[0, 46], threshold=44)
        self.assertEqual(bad["missed_ms"], 46)
        self.assertEqual(bad["misses"][0]["paint"], [False, True])
        self.assertTrue(meet(self.left, self.right, window=[0, 46], threshold=44)["ok"])
        slack = Mark(self.one, "@pivot", (0, 0))
        self.assertFalse(meet(slack, slack)["ok"])
        self.assertTrue(meet(slack, slack, threshold=0)["ok"])

    def test_malformed_windows_and_pins(self):
        for args in (
            dict(window=(50, 50)),
            dict(window=(-1, 80)),
            dict(window=(5, 103)),
            dict(window=[False, 80]),
            dict(threshold=256),
            dict(gap=(1.1, 0)),
            dict(events=("aa", "bb"), window=[1, 2]),
        ):
            with self.assertRaises(ValueError):
                meet(self.left, self.right, **args)
        with self.assertRaisesRegex(ValueError, "missing"):
            meet(self.left, Mark(self.two, "missing", (0, 0)))

    def test_cli_writes_evidence_and_returns_one_for_a_miss(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            self.one.save(folder / "a")
            self.two.save(folder / "b")
            args = [
                "meet",
                str(folder / "a"),
                str(folder / "b"),
                "--at",
                "12",
                "3",
                "13",
                "3",
                "--pins",
                "hand",
                "hand",
                "--layers",
                "ink",
                "ink",
            ]
            with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
                self.assertEqual(main(args + ["--window", "0", "46"]), 0)
                self.assertTrue(json.loads(out.getvalue())["ok"])
                report = folder / "miss.json"
                self.assertEqual(main(args + ["-o", str(report)]), 1)
                self.assertEqual(json.loads(report.read_text())["missed_ms"], 1)
                self.assertEqual(main(args + ["-o", str(report)]), 2)


if __name__ == "__main__":
    unittest.main()

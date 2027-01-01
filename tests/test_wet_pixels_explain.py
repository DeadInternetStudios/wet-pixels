"""Identity tracing must use the visible ink and the same pose clock as the stage."""

import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]

from examples.wharf import maple
from wet_pixels import Drawing, cli, explain, fixes, stage, stage_preview
from wet_pixels.vault import read_json


class Explain(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        maple(self.root)
        self.source = self.root / "maple-source"
        self.tracks = self.root / "maple-motion.json"
        self.plan = self.root / "room.json"
        self.actor = {
            "name": "maple",
            "source": self.source.name,
            "motion": self.tracks.name,
            "at": [150, 65],
            "ms": 110,
            "material": "wood",
        }
        self.data = {"size": [160, 96], "actors": [self.actor], "wind": 1, "lights": []}
        self.save()

    def save(self):
        self.plan.write_text(json.dumps(self.data), encoding="utf-8")

    def test_maple_cli_needs_no_engine(self):
        with redirect_stdout(StringIO()) as out:
            result = cli.main(
                [
                    "why",
                    str(self.plan),
                    "114",
                    "28",
                    "--ms",
                    "5600",
                    "--no-light",
                    "--json",
                    "--bin",
                    str(self.root / "missing-godot"),
                ]
            )
        self.assertEqual(result, 0)
        info = json.loads(out.getvalue())
        self.assertEqual((info["actor"], info["part"]), ("maple", "tips"))
        self.assertEqual((info["cell"], info["source"]), ([18, 27], [16, 27]))
        self.assertEqual((info["pose"], info["phase"], info["offset"], info["uses"]), (74, 2, [2, 0], 1))
        self.assertEqual(info["file"], "maple-source/layers/tips/0000.png")
        self.assertEqual((info["ink"], info["material"], info["normal"]), ("#bf4730", "wood", [0, 0, 1]))
        self.assertEqual([layer["part"] for layer in info["covers"]], ["inner", "ink"])
        self.assertNotIn("light", info)

    def test_probe_locates_the_actual_stroke_on_a_later_sheet(self):
        d = Drawing(8, 8, count=8, pivot=(4, 7))
        for i in range(8):
            d.cel("ink", i).image.putpixel((3, 4), (24 + i, 34, 170, 255))
        d.save(self.root / "beds", sheets=(2, 2))
        self.actor.pop("motion")
        self.actor.pop("ms")
        self.actor.update(source="beds", at=[60, 74])
        self.save()
        info = explain.trace(self.plan, 59, 71, ms=753, light=False)
        self.assertEqual(info["pose"], 7)
        self.assertEqual(info["in_cel"], [3, 4])
        self.assertEqual(info["file"], "beds/layers/ink/sheet-0001.png")
        self.assertEqual(info["source"], [11, 12])
        self.assertEqual(info["ink"], "#1f22aa")

    def test_changed_ink_and_changed_offset_are_traceable(self):
        doc = Drawing.load(self.source)
        doc.cel("tips").dot("#cc00aa", (16, 27))
        doc.save(self.root / "changed")
        self.actor["source"] = "changed"
        self.save()
        self.assertEqual(explain.trace(self.plan, 114, 28, ms=5600, light=False)["ink"], "#cc00aa")
        tracks = read_json(self.tracks)
        tracks["tracks"]["tips"][2][0] += 1
        self.tracks.write_text(json.dumps(tracks), encoding="utf-8")
        info = explain.trace(self.plan, 115, 28, ms=5600, light=False)
        self.assertEqual((info["source"], info["offset"], info["ink"]), ([16, 27], [3, 0], "#cc00aa"))

    def test_trace_distinguishes_source_correction_and_swap(self):
        image = Drawing.load(self.root / "maple").flatten(74)
        image.putpixel((18, 27), (10, 20, 30, 255))
        image.save(self.root / "edited.png")
        fixes.propose(self.source, self.tracks, 74, self.root / "edited.png", self.root / "p")
        fixes.accept(self.root / "p", self.root / "fix.json", [], "")
        self.actor.update(fixes="fix.json", swap={"#0a141e": "#43abff"})
        self.save()
        info = explain.trace(self.plan, 114, 28, ms=5600, light=False)
        self.assertEqual((info["ink"], info["paint"], info["fixes"]), ("#bf4730", "#43abff", ["fix-0001"]))

    def test_backwards_wind_mirror_scale_and_paint_order(self):
        self.actor.update(flip=True, scale=2, at=[62, 130])
        self.data.update(size=[200, 140], wind=-1)
        self.save()
        project = self.root / "stage"
        stage.build(self.plan, project, godot=False)
        scene = read_json(project / "stage.json")
        with Image.open(project / "paint.png") as atlas:
            frame = stage_preview.layout(scene, atlas, 5600)
        for x, y in ((133, 57), (132, 56), (1, 1), (190, 135)):
            info = explain.trace(self.plan, x, y, ms=5600, light=False)
            self.assertEqual(info["paint"], "#" + bytes(frame.getpixel((x, y))[:3]).hex())
            if x in (132, 133):
                self.assertEqual((info["part"], info["source"]), ("tips", [16, 27]))
        self.data["actors"].append({"name": "front", "color": "#11aa66", "at": [132, 130], "lift": 73})
        self.save()
        self.assertEqual(explain.trace(self.plan, 132, 56, ms=5600, light=False)["actor"], "front")
        with self.assertRaises(ValueError):
            explain.trace(self.plan, -1, 0, light=False)

    def test_origin_uses_posix_file_paths(self):
        sub = self.root / "sub"
        sub.mkdir()
        dot = sub / "dot.png"
        Image.new("RGBA", (1, 1), (10, 20, 30, 255)).save(dot)
        nested = sub / "maple-source"
        Drawing.load(self.source).save(nested)

        # POSIX-style relative paths (both single PNG and layered drawing).
        self.data = {
            "size": [20, 20],
            "horizon": 4,
            "actors": [{"name": "dot", "source": "sub/dot.png", "at": [10, 12]}],
            "lights": [],
        }
        self.save()
        info = explain.trace(self.plan, 10, 11, light=False)
        self.assertEqual(info["file"], "sub/dot.png")

        self.actor.update(source="sub/maple-source", motion=self.tracks.name)
        self.data = {"size": [160, 96], "actors": [self.actor], "wind": 1, "lights": []}
        self.save()
        info = explain.trace(self.plan, 114, 28, ms=5600, light=False)
        self.assertEqual(info["file"], "sub/maple-source/layers/tips/0000.png")

        # Windows-style paths (verified cross-platform via PureWindowsPath).
        class WindowsBase:
            def __init__(self, root):
                self.root = root

            def __truediv__(self, other):
                return self.root.joinpath(*other.parts)

        base = WindowsBase(self.root)
        with patch.object(explain, "Path", PureWindowsPath):
            png_info = {"pose": 0, "source": [0, 0]}
            explain._origin(
                png_info,
                {"actors": [{"name": "dot", "source": r"sub\dot.png"}]},
                base,
                {"name": "dot"},
            )
            self.assertEqual(png_info["file"], "sub/dot.png")

            dir_info = {"pose": 0, "part": "tips", "source": [16, 27]}
            explain._origin(
                dir_info,
                {"actors": [{"name": "maple", "source": r"sub\maple-source"}]},
                base,
                {"name": "maple"},
            )
            self.assertEqual(dir_info["file"], "sub/maple-source/layers/tips/0000.png")

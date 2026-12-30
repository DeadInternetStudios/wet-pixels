"""Verify the files produced by the Wet Pixels export API and launcher."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "skills" / "pixel" / "scripts"))

from wet_pixels.drawing import Drawing
from wet_pixels.export import export


class ExportTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bundle = self.root / "actor bundle"

    def bundle_file(self, reference):
        self.assertNotIn(":", reference)
        self.assertNotIn("\\", reference)
        self.assertFalse(Path(reference).is_absolute())
        path = self.bundle / reference
        self.assertTrue(path.resolve().is_relative_to(self.bundle.resolve()), reference)
        self.assertTrue(path.is_file(), reference)
        return path

    def test_registered_sheets_preserve_frame_order_roles_and_metadata(self):
        step = Drawing(2, 2, count=3, ms=40, pivot=(1, 2), clip="step", loop=False)
        rest = Drawing(3, 1, pivot=(-1, 0), clip="rest")
        for role in ("normal", "specular", "guide", "mask"):
            step.add_layer(role, role)
        for i in range(step.count):
            step.cel("ink", i).dot((20 * (i + 1), 32, 96, 128), (0, 0))
            step.cel("normal", i).dot((90, 100 + i, 220), (1, 0))
            step.cel("specular", i).dot((30 + i, 30, 30), (0, 1))
            step.cel("guide", i).dot("#ffffff", (1, 1))
            step.cel("mask", i).dot("#ff0000", (1, 1))
        step.frames[1].ms = 110
        step.frames[1].sockets = {"hand": [-1, 1]}
        step.frames[1].contacts = {"foot": [0, 2]}
        step.frames[1].boxes = {"body": [0, 0, 2, 2]}
        step.frames[1].events = ["step"]
        step.frames[2].ms = 70

        result = export([step, rest], self.bundle, columns=2)
        actor = json.loads((self.bundle / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(actor, result)
        self.assertEqual(
            {key: actor[key] for key in ("schema", "initial", "pivot", "size")},
            {"schema": 1, "initial": "step", "pivot": [1, 2], "size": [5, 3]},
        )
        self.assertEqual(set(actor["clips"]), {"step", "rest"})
        clip = actor["clips"]["step"]
        self.assertEqual(
            {key: clip[key] for key in ("clip", "size", "pivot", "loop", "duration_ms", "columns", "rows")},
            dict(clip="step", size=[2, 2], pivot=[1, 2], loop=False, duration_ms=220, columns=2, rows=2),
        )
        self.assertEqual(clip["source"], step.fingerprint())
        self.assertEqual([frame["at_ms"] for frame in clip["frames"]], [0, 40, 150])
        self.assertEqual(
            [frame["rect"] for frame in clip["frames"]], [[0, 0, 2, 2], [2, 0, 2, 2], [0, 2, 2, 2]]
        )
        for saved, original in zip(clip["frames"], step.info()["frames"], strict=True):
            self.assertEqual({key: saved[key] for key in original}, original)

        self.assertEqual(set(clip["sheets"]), {"paint", "normal", "specular"})
        for role, reference in clip["sheets"].items():
            with self.subTest(role=role), Image.open(self.bundle_file(reference)) as page:
                self.assertEqual((page.format, page.mode, page.size), ("PNG", "RGBA", (4, 4)))
                for i, frame in enumerate(clip["frames"]):
                    x, y, width, height = frame["rect"]
                    crop = page.crop((x, y, x + width, y + height))
                    self.assertEqual(crop.tobytes(), step.flatten(i, role).tobytes())
                self.assertIsNone(page.crop((2, 2, 4, 4)).getbbox())
        self.assertEqual(set(actor["clips"]["rest"]["sheets"]), {"paint"})

        scene, frames = (self.bundle_file(name) for name in ("actor.tscn", "actor.tres"))
        paths = r'\bpath\s*=\s*"([^"]+)"'
        scene_refs = {
            self.bundle_file(name) for name in re.findall(paths, scene.read_text(encoding="utf-8"))
        }
        sheet_refs = {
            self.bundle_file(name) for name in re.findall(paths, frames.read_text(encoding="utf-8"))
        }
        self.assertIn(frames, scene_refs)
        self.assertLessEqual(
            {
                self.bundle_file(name)
                for action in actor["clips"].values()
                for name in action["sheets"].values()
            },
            sheet_refs,
        )

    def test_existing_output_directory_is_preserved(self):
        self.bundle.mkdir()
        drawing = Drawing(1, 1)

        with self.assertRaises(FileExistsError):
            export(drawing, self.bundle)
        self.assertEqual(list(self.bundle.iterdir()), [])

        manifest = self.bundle / "actor.json"
        manifest.write_bytes(b"existing file")

        with self.assertRaises(FileExistsError):
            export(drawing, self.bundle)

        self.assertEqual(list(self.bundle.iterdir()), [manifest])
        self.assertEqual(manifest.read_bytes(), b"existing file")

    def test_duplicate_clip_names_are_rejected(self):
        with self.assertRaises(ValueError):
            export([Drawing(1, 1, clip="idle"), Drawing(2, 1, clip="idle")], self.bundle)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_columns_and_cel_sizes_are_rejected(self):
        drawing = Drawing(2, 2)
        for columns in (0, -1, True, 1.5, 8193):
            with self.subTest(columns=columns):
                with self.assertRaises(ValueError):
                    export(drawing, self.bundle, columns=columns)
                self.assertEqual(list(self.root.iterdir()), [])

        drawing.layer("ink").images[0] = Image.new("RGBA", (1, 2))
        with self.assertRaises(ValueError):
            export(drawing, self.bundle)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_a_later_oversized_sheet_leaves_no_partial_bundle(self):
        first = Drawing(1, 1, clip="first")
        oversized = Drawing(4097, 1, count=2, clip="oversized")

        with self.assertRaisesRegex(ValueError, "atlas"):
            export([first, oversized], self.bundle, columns=2)

        self.assertEqual(list(self.root.iterdir()), [])

    def test_cli_exports_a_drawing_and_png_without_native_files(self):
        drawing = self.root / "source drawing"
        Drawing(2, 1, count=3, pivot=(0, 1), clip="walk").save(drawing)
        png = self.root / "source.png"
        Image.new("RGBA", (1, 1), (64, 32, 16, 255)).save(png)
        result = subprocess.run(
            [
                sys.executable,
                REPO / "pixel.py",
                "export",
                drawing.name,
                png.name,
                "--columns",
                "2",
                "--no-godot",
                "-o",
                self.bundle.name,
            ],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            {"folder": self.bundle.name, "clips": ["walk", "idle"], "pivot": [0, 1], "size": [2, 1]},
        )
        actor = json.loads((self.bundle / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(actor["clips"]["walk"]["columns"], 2)
        sheets = {self.bundle_file(clip["sheets"]["paint"]) for clip in actor["clips"].values()}
        self.assertEqual(
            {path for path in self.bundle.rglob("*") if path.is_file() and not path.name.startswith(".")},
            sheets | {self.bundle / "actor.json"},
        )
        with Image.open(self.bundle_file(actor["clips"]["idle"]["sheets"]["paint"])) as page:
            self.assertEqual(page.getpixel((0, 0)), (64, 32, 16, 255))

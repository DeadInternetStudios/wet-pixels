"""Exercise the stage CLI with a real compiler and synthetic Godot Web output."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import cli, web_export


def write_export(project, work):
    """Write the files the external exporter would return, without running Godot."""
    paint = (project / "paint.png").read_bytes()
    directory_offset = 112 + len(paint)
    header = struct.pack("<4sIIIIIQQ", b"GDPC", 4, 4, 8, 0, 2, 112, directory_offset)
    path = b"res://paint.png\0"
    directory = struct.pack("<II", 1, len(path)) + path + struct.pack("<QQ20x", 0, len(paint))
    output = work / "export"
    output.mkdir()
    for name, data in {
        "index.js": (
            b'const binary = "godot.web.template_release.wasm32.nothreads.wasm";\n'
            b"function _godot_js_pwa_cb(p_update_cb){p_update_cb()}\n"
        ),
        "index.wasm": b"\0asm\x01\0\0\0\0\x05\x04test",
        "index.pck": header.ljust(112, b"\0") + paint + directory,
        "index.audio.worklet.js": b"registerProcessor('godot-processor', class {});\n",
        "index.audio.position.worklet.js": (
            b"registerProcessor('godot-position-reporting-processor', class {});\n"
        ),
        "notices.txt": b"Godot Engine 4.8-stable (official)\nPermission is hereby granted.\n",
    }.items():
        (output / name).write_bytes(data)
    return output


class StageHTMLTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.art = self.root / "Test pose.png"
        self.color = (21, 54, 65, 255)
        Image.new("RGBA", (3, 5), self.color).save(self.art)
        self.plan = self.root / "Test stage.json"
        self.plan.write_text(
            json.dumps(
                {"size": [40, 24], "actors": [{"name": "actor", "source": self.art.name, "ms": 65}]}
            ),
            encoding="utf-8",
        )
        self.inputs = {path: path.read_bytes() for path in (self.plan, self.art)}
        self.output = self.root / "Offline stage.html"

    def call(self, source, *args, status=0):
        argv = ["stage", str(source), *map(str, args), "-o", str(self.output)]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            result = cli.main(argv)
        self.assertEqual(result, status, out.getvalue() + err.getvalue())
        if status:
            self.assertEqual(out.getvalue(), "")
            self.assertTrue(err.getvalue().startswith("pixel: "), err.getvalue())
            return err.getvalue()
        self.assertEqual(err.getvalue(), "")
        return json.loads(out.getvalue())

    def assert_files(self, *outputs):
        self.assertCountEqual(self.root.iterdir(), [*self.inputs, *outputs])
        for path, data in self.inputs.items():
            self.assertEqual(path.read_bytes(), data)

    def assert_scratch_removed(self, export):
        export.assert_called_once()
        project, work = export.call_args.args
        self.assertFalse(project.exists(), project)
        self.assertFalse(work.exists(), work)

    def assert_html_export(self, source, size, hold, *options):
        binary = str(self.root / "Custom Godot")

        def export_from_stage(project, work, **_options):
            scene = json.loads((project / "stage.json").read_text(encoding="utf-8"))
            self.assertEqual(scene["size"], size)
            (actor,) = [surface for surface in scene["surfaces"] if surface["kind"] == "actor"]
            self.assertEqual(actor["name"], "actor")
            (frame,) = actor["frames"]
            self.assertEqual(frame["ms"], hold)
            with Image.open(project / "paint.png") as atlas:
                self.assertEqual(atlas.getpixel(tuple(frame["uv"])), self.color)
            self.assertTrue((project / "project.godot").is_file())
            return write_export(project, work)

        with patch.object(web_export, "export", side_effect=export_from_stage) as export:
            report = self.call(source, *options, "--bin", binary)
        self.assert_scratch_removed(export)
        self.assertEqual(export.call_args.kwargs["executable"], binary)
        width, height = size
        page = self.output.read_text(encoding="utf-8")
        self.assertIn(f'<canvas id="canvas" width="{width}" height="{height}"', page)
        self.assertIn('id="wet-pixels-pack"', page)
        self.assertNotIn("{{width}}", page)
        self.assertNotIn("{{height}}", page)
        self.assertEqual(
            report,
            {
                "file": str(self.output),
                "size": size,
                "bytes": self.output.stat().st_size,
                "browser": "Chrome",
            },
        )
        self.assert_files(self.output)

    def test_exports_json_plan_to_html(self):
        self.assert_html_export(self.plan, [40, 24], 65)

    def test_exports_png_at_requested_viewport_size(self):
        self.output = self.output.with_suffix(".HTML")
        self.assert_html_export(self.art, [52, 36], 75, "--size", 52, 36, "--ms", 75)

    def test_rejects_no_godot_and_preview_options(self):
        cases = [
            (("--no-godot",), "Omit --no-godot"),
            (("--at-ms", 0), "interactive stage"),
            (("--duration-ms", 120), "interactive stage"),
            (("--fps", 24), "interactive stage"),
            (("--zoom", 2), "interactive stage"),
        ]
        with patch.object(web_export, "export", side_effect=AssertionError("Unexpected Godot export")):
            for args, message in cases:
                with self.subTest(args=args):
                    self.assertIn(message, self.call(self.plan, *args, status=2))
                    self.assert_files()

    def test_refuses_to_replace_an_existing_html_file(self):
        self.output.write_bytes(b"keep this")
        with patch.object(web_export, "export", side_effect=AssertionError("Unexpected Godot export")):
            self.assertIn("already exists", self.call(self.plan, status=2))
        self.assertEqual(self.output.read_bytes(), b"keep this")
        self.assert_files(self.output)

    def test_export_failure_removes_scratch_and_writes_no_html(self):
        def fail(project, work, **_options):
            self.assertTrue((project / "project.godot").is_file())
            (work / "partial-export").write_bytes(b"partial payload")
            raise OSError("Godot Web export failed")

        with patch.object(web_export, "export", side_effect=fail) as export:
            self.assertIn("Godot Web export failed", self.call(self.plan, status=2))
        self.assert_scratch_removed(export)
        self.assert_files()

    def test_preserves_html_created_during_export(self):
        def export_after_collision(project, work, **_options):
            with self.output.open("xb") as competing:
                competing.write(b"other writer")
            return write_export(project, work)

        with patch.object(web_export, "export", side_effect=export_after_collision) as export:
            self.assertIn(self.output.name, self.call(self.plan, status=2))
        self.assert_scratch_removed(export)
        self.assertEqual(self.output.read_bytes(), b"other writer")
        self.assert_files(self.output)


if __name__ == "__main__":
    unittest.main()

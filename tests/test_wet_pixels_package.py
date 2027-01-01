"""Tests for standalone archives using a temporary package tree."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "package_program.py"
spec = importlib.util.spec_from_file_location("package_program", SCRIPT)
package_program = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package_program)


class ProgramPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.package = self.root / "skills/pixel/scripts/wet_pixels"
        self.addon = self.package / "addons/wet_pixels"
        for path, content in {
            self.package / "__init__.py": "",
            self.package / "cli.py": "def main(): pass\n",
            self.package / "flume.py": '"""Flume helper."""\n',
            self.package / "flume.cpp": "int main() { return 0; }\n",
            self.package / "flume": "local executable",
            self.package / "native/flume.cpp": "local source",
            self.package / "stage_fabric.py": '"""Fabric runtime."""\n',
            self.package / "stage_motion.py": '"""Motion runtime."""\n',
            self.package / "wind.py": '"""Wind pose authoring."""\n',
            self.addon / "plugin.cfg": "[plugin]\n",
            self.addon / "plugin.gd": "extends EditorPlugin\n",
            self.addon / "stage_fabric.gd": "extends RefCounted\n",
            self.addon / "nested/icon.svg": "<svg/>\n",
            self.addon / "nested/ignored.gd.uid": "uid",
            self.addon / ".hidden": "hidden",
            self.addon / "__pycache__/ignored.pyc": "cache",
            self.root / "pixel.py": "print('hello')\n",
        }.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
        self.output = self.root / "out"

    def test_archives_are_reproducible_filtered_and_valid(self):
        assets = (
            "screen/reel.html",
            "screen/reel.css",
            "screen/reel.js",
            "screen/ghost.png",
            "screen/ballot.html",
            "screen/ballot.css",
            "screen/ballot.js",
            "screen/web.html",
            "screen/web_boot.js",
            "screen/web_notices.gd",
        )
        for name in (
            *assets,
            "screen/registry.json",
            "screen/frames/draft.png",
            "screen/frames/reel.html",
            "screen/frames/ballot.html",
            "screen/ballot.json",
            "screen/draft.py",
            "screen/ghost.png.import",
        ):
            path = self.package / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
        self.assertEqual(package_program.package_program(self.output, self.root), (22, 4))
        program = self.output / "wet-pixels.zip"
        godot = self.output / "wet-pixels-godot.zip"
        previous = (program.read_bytes(), godot.read_bytes())
        package_program.package_program(self.output, self.root)
        self.assertEqual(previous, (program.read_bytes(), godot.read_bytes()))
        with ZipFile(program) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(
                set(archive.namelist()),
                {
                    "wet_pixels/",
                    "pixel.py",
                    "wet_pixels/__init__.py",
                    "wet_pixels/cli.py",
                    "wet_pixels/flume.py",
                    "wet_pixels/flume.cpp",
                    "wet_pixels/stage_fabric.py",
                    "wet_pixels/stage_motion.py",
                    "wet_pixels/wind.py",
                    "wet_pixels/addons/wet_pixels/plugin.cfg",
                    "wet_pixels/addons/wet_pixels/plugin.gd",
                    "wet_pixels/addons/wet_pixels/stage_fabric.gd",
                    "wet_pixels/addons/wet_pixels/nested/icon.svg",
                    *(f"wet_pixels/{name}" for name in assets),
                },
            )
            for name in assets:
                self.assertEqual(archive.read(f"wet_pixels/{name}"), name.encode())
            self.assertEqual(
                archive.read("wet_pixels/flume.cpp"), (self.package / "flume.cpp").read_bytes()
            )
        with ZipFile(godot) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(
                set(archive.namelist()),
                {
                    "addons/",
                    "addons/wet_pixels/plugin.cfg",
                    "addons/wet_pixels/plugin.gd",
                    "addons/wet_pixels/stage_fabric.gd",
                    "addons/wet_pixels/nested/icon.svg",
                },
            )

    def test_missing_required_file_does_not_replace_existing_archives(self):
        package_program.package_program(self.output, self.root)
        program = self.output / "wet-pixels.zip"
        original = program.read_bytes()
        (self.addon / "plugin.gd").unlink()
        with self.assertRaisesRegex(ValueError, "plugin.gd"):
            package_program.package_program(self.output, self.root)
        self.assertEqual(program.read_bytes(), original)

    def test_symlinks_are_rejected_even_when_hidden(self):
        (self.addon / ".link").symlink_to(self.addon / "plugin.gd")
        with self.assertRaisesRegex(ValueError, "Symbolic links"):
            package_program.package_program(self.output, self.root)

    def test_output_archive_symlink_is_rejected(self):
        self.output.mkdir()
        (self.output / "wet-pixels.zip").symlink_to(self.root / "pixel.py")
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            package_program.package_program(self.output, self.root)


if __name__ == "__main__":
    unittest.main()

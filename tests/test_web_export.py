"""Check stage Web export inputs and output validation without running Godot."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import web_export


class WebExport(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.project = self.root / "Compiled stage"
        self.work = self.root / "Web build"
        self.work.mkdir()
        self.game = self.work / "game"
        self.runtime = {
            "project.godot",
            "stage.tscn",
            "paint.png",
            "slope.png",
            "response.png",
            "addons/wet_pixels/stage.gd",
            "addons/wet_pixels/stage.gdshader",
            "addons/wet_pixels/stage_weather.gdshaderinc",
            "addons/wet_pixels/stage_new_module.gd",
        }
        for path in self.runtime:
            self.write_project(path)

    def write_project(self, relative):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")

    def install_template(self, folder, version="4.8.stable"):
        folder.mkdir(parents=True)
        (folder / "version.txt").write_text(version + "\n", encoding="utf-8")
        with ZipFile(folder / "web_nothreads_release.zip", "w") as archive:
            archive.writestr("godot.js", b"fixture")
        return folder

    def test_copies_only_standard_runtime(self):
        for path in (
            "stage.json",
            "sources.json",
            "private-pack.aseprite",
            "extra.png",
            "extra.gd",
            "extra.tscn",
            ".godot/extra",
            "paint.png.import",
            "addons/wet_pixels/stage.gd.uid",
            "addons/wet_pixels/capture.gd",
            "addons/wet_pixels/plugin.cfg",
            "addons/wet_pixels/nested/stage.gd",
        ):
            self.write_project(path)
        web_export._copy_runtime(self.project, self.game)
        copied = {path.relative_to(self.game).as_posix() for path in self.game.rglob("*") if path.is_file()}
        self.assertEqual(copied, self.runtime)
        for relative in copied:
            self.assertEqual((self.game / relative).read_bytes(), (self.project / relative).read_bytes())

    def test_requires_complete_stage(self):
        (self.project / "slope.png").unlink()
        with self.assertRaisesRegex(ValueError, "slope.png"):
            web_export._copy_runtime(self.project, self.game)
        self.assertFalse(self.game.exists())

    def test_rejects_linked_runtime_file(self):
        outside = self.root / "private.png"
        outside.write_bytes(b"private")
        paint = self.project / "paint.png"
        paint.unlink()
        try:
            paint.symlink_to(outside)
        except OSError:
            self.skipTest("Symlinks are unavailable")
        with self.assertRaisesRegex(ValueError, "unsafe .*paint.png"):
            web_export._copy_runtime(self.project, self.game)
        self.assertFalse(self.game.exists())

    def test_rejects_nonempty_or_nested_scratch(self):
        (self.work / "keep").touch()
        with self.assertRaisesRegex(ValueError, "empty scratch"):
            web_export.export(self.project, self.work)
        for scratch in (self.project, self.project / "nested", self.root):
            with self.subTest(scratch=scratch), self.assertRaisesRegex(ValueError, "separate scratch"):
                web_export.export(self.project, scratch)
        self.assertEqual(list(self.work.iterdir()), [self.work / "keep"])

    def test_uses_standard_platform_template_locations(self):
        cases = [
            ("darwin", {}, "Library/Application Support/Godot"),
            ("linux", {}, ".local/share/godot"),
            ("linux", {"XDG_DATA_HOME": str(self.root / "data")}, "data/godot"),
            ("win32", {}, "AppData/Roaming/Godot"),
            ("win32", {"APPDATA": str(self.root / "roaming")}, "roaming/Godot"),
        ]
        for platform, env, relative in cases:
            with self.subTest(platform=platform, env=env), patch.object(sys, "platform", platform):
                result = web_export._standard_templates(self.root, env)
                self.assertEqual(result, self.root / relative / "export_templates/4.8.stable")

    def test_discovers_default_install_and_honors_overrides(self):
        env = self.root / "Environment templates" / "4.8.stable"
        explicit = self.install_template(self.root / "Explicit templates" / "4.8.stable")
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "home", return_value=self.root):
            default = self.install_template(web_export._standard_templates(self.root, os.environ))
            self.assertEqual(web_export._find_templates(None), default)
            self.install_template(env)
            os.environ["WET_PIXELS_GODOT_TEMPLATES"] = str(env)
            self.assertEqual(web_export._find_templates(None), env)
            self.assertEqual(web_export._find_templates(explicit), explicit)

    def test_requires_the_matching_web_release_template(self):
        folder = self.root / "4.8.stable"
        with self.assertRaisesRegex(ValueError, "web_nothreads_release.zip"):
            web_export._find_templates(folder)
        self.install_template(folder, version="4.7.stable")
        with self.assertRaisesRegex(ValueError, "Expected the Godot 4.8.stable"):
            web_export._find_templates(folder)
        (folder / "version.txt").write_text("4.8.stable", encoding="utf-8")
        (folder / "web_nothreads_release.zip").write_bytes(b"not an archive")
        with self.assertRaisesRegex(ValueError, "Expected the Godot 4.8.stable"):
            web_export._find_templates(folder)

    def test_rejects_private_paths_in_exported_pack(self):
        output = self.work / "export"
        output.mkdir()
        for name, data in {
            "index.wasm": b"\0asm\1\0\0\0wasm",
            "index.audio.worklet.js": b"audio",
            "index.audio.position.worklet.js": b"position",
            "index.js": b"godot.web.template_release.wasm32.nothreads.wasm",
            "notices.txt": b"Godot Engine 4.8-stable (official)\nPermission is hereby granted\n",
        }.items():
            (output / name).write_bytes(data)
        for marker in (b"sources.json", b"stage.json", os.fsencode(self.project.as_posix())):
            with self.subTest(marker=marker):
                (output / "index.pck").write_bytes(b"GDPC" + marker)
                with self.assertRaisesRegex(ValueError, "authoring metadata or a build path"):
                    web_export._validate_export(output, self.project, self.work)


if __name__ == "__main__":
    unittest.main()

"""Verify that only compiled runtime files reach game and Web projects."""

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import install, web_export


class CompiledFiles(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.compiled = self.root / "compiled stage"
        self.compiled.mkdir()
        self.runtime = {
            "stage.tscn": b"compiled scene",
            "paint.png": b"paint atlas",
            "slope.png": b"slope atlas",
            "response.png": b"response atlas",
        }
        self.web_runtime = {
            "project.godot": b"standalone project",
            "addons/wet_pixels/stage.gd": b"runtime script",
        }
        self.private = ("sources.json", "stage.json", "original.png", "ident.png.import")
        for name, data in {**self.runtime, **self.web_runtime}.items():
            path = self.compiled / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        for name in self.private:
            (self.compiled / name).write_bytes(b"authoring data")
        self.project = self.root / "existing game"
        self.project.mkdir()
        (self.project / "project.godot").write_bytes(b"existing project")
        self.web_game = self.root / "Web game"
        self.ident = self.compiled / "ident.png"

    def test_sync_includes_the_optional_ident_atlas(self):
        ident = b"identity atlas"
        self.ident.write_bytes(ident)
        expected = {**self.runtime, "ident.png": ident}

        report = install.sync_stage_files(self.project, "room", self.compiled)

        self.assertEqual(report["created"], sorted(expected))
        self.assertEqual(report["scene"], "res://wet_pixels/stages/room/stage.tscn")
        destination = self.project / "wet_pixels/stages/room"
        for name, data in expected.items():
            self.assertEqual((destination / name).read_bytes(), data)
        for name in (*self.private, "project.godot", "addons"):
            self.assertFalse((destination / name).exists(), name)
        self.assertEqual((self.project / "project.godot").read_bytes(), b"existing project")

    def test_web_copy_includes_the_optional_ident_atlas(self):
        ident = b"identity atlas"
        self.ident.write_bytes(ident)

        web_export._copy_runtime(self.compiled, self.web_game)

        copied = {
            path.relative_to(self.web_game).as_posix(): path.read_bytes()
            for path in self.web_game.rglob("*")
            if path.is_file()
        }
        self.assertEqual(copied, {**self.runtime, **self.web_runtime, "ident.png": ident})

    def assert_rejects_ident_link(self, target):
        try:
            self.ident.symlink_to(target)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.subTest(operation="sync"):
            with self.assertRaisesRegex(ValueError, "symlink.*ident[.]png"):
                install.sync_stage_files(self.project, "room", self.compiled)
            self.assertEqual(list(self.project.iterdir()), [self.project / "project.godot"])
        with self.subTest(operation="Web copy"):
            with self.assertRaisesRegex(ValueError, "unsafe stage runtime file: ident[.]png"):
                web_export._copy_runtime(self.compiled, self.web_game)
            self.assertFalse(self.web_game.exists())

    def test_refuses_a_symlink_to_an_existing_ident_atlas(self):
        outside = self.root / "outside.png"
        outside.write_bytes(b"private external bytes")
        self.assert_rejects_ident_link(outside)

    def test_refuses_a_dangling_ident_atlas_symlink(self):
        self.assert_rejects_ident_link(self.root / "missing.png")

    def test_legacy_addon_matches_the_release_and_upgrades_in_place(self):
        report = install.install(self.project, legacy=True)

        package = Path(install.__file__).parent
        released = (package / "compat_020/manifest.json").read_bytes()
        released_files = json.loads(released)["files"]
        self.assertEqual(len(released_files), 26)
        self.assertEqual(report["created"], sorted(released_files))
        addon = self.project / "addons/wet_pixels"
        manifest = addon / ".wet-pixels-install.json"
        self.assertEqual(manifest.read_bytes(), released)
        for name, hashes in released_files.items():
            self.assertEqual([sha256((addon / name).read_bytes()).hexdigest()], hashes, name)

        report = install.install(self.project)

        bundle = package / "addons/wet_pixels"
        expected = {}
        for name in sorted(released_files.keys() | set(report["created"])):
            data = (bundle / name).read_bytes()
            self.assertEqual((addon / name).read_bytes(), data, name)
            expected[name] = [sha256(data).hexdigest()]
        changed = sorted(name for name, hashes in released_files.items() if expected[name] != hashes)
        self.assertTrue(changed)
        self.assertEqual(report["updated"], changed)
        self.assertEqual(json.loads(manifest.read_bytes())["files"], expected)

    def test_legacy_addon_rejects_a_custom_source(self):
        with self.assertRaisesRegex(ValueError, "legacy installs require the bundled add-on"):
            install.install(self.project, source=self.compiled / "addons/wet_pixels", legacy=True)
        self.assertFalse((self.project / "addons").exists())


if __name__ == "__main__":
    unittest.main()

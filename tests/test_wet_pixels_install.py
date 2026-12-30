import json
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import install as installer


class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.project = self.root / "project"
        self.project.mkdir()
        self.marker = self.project / "project.godot"
        self.marker.write_bytes(b"; local project\n")
        self.source = self.root / "bundle"
        self.source.mkdir()
        (self.source / "plugin.cfg").write_bytes(b"[plugin]\n")
        (self.source / "plugin.gd").write_bytes(b"@tool\nextends EditorPlugin\n")
        self.destination = self.project / "addons" / "wet_pixels"

    def install(self, **options):
        return installer.install(self.project, source=self.source, **options)

    def symlink(self, path, target, *, directory=False):
        try:
            path.symlink_to(target, target_is_directory=directory)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")

    def test_dry_run_and_repeat_install(self):
        report = self.install(dry_run=True)
        self.assertEqual(report["project"], str(self.project.resolve()))
        self.assertEqual(report["destination"], str(self.destination.resolve()))
        self.assertEqual(report["created"], ["plugin.cfg", "plugin.gd"])
        self.assertEqual(report["updated"], [])
        self.assertEqual(report["unchanged"], [])
        self.assertTrue(report["dry_run"])
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertFalse(self.destination.parent.exists())

        self.assertEqual(self.install()["created"], report["created"])
        for name in report["created"]:
            self.assertEqual((self.destination / name).read_bytes(), (self.source / name).read_bytes())
        self.assertEqual(self.marker.read_bytes(), b"; local project\n")
        with patch.object(installer, "_write", side_effect=AssertionError("repeat install wrote a file")):
            repeated = self.install()
        self.assertEqual(repeated["created"], [])
        self.assertEqual(repeated["updated"], [])
        self.assertEqual(repeated["unchanged"], report["created"])

    def test_default_source_is_relative_to_the_installer(self):
        package = self.root / "package"
        bundled = package / "addons" / "wet_pixels"
        bundled.parent.mkdir(parents=True)
        self.source.rename(bundled)
        with patch.object(installer, "__file__", str(package / "install.py")):
            report = installer.install(self.project)
        self.assertEqual(report["created"], ["plugin.cfg", "plugin.gd"])

    def test_upgrade_preserves_sidecars_and_obsolete_files(self):
        (self.source / "capture.gd").write_bytes(b"old capture")
        self.install()
        preserved = {"local.txt": b"local", "plugin.gd.uid": b"uid://old", "icon.png.import": b"import"}
        for name, data in preserved.items():
            (self.destination / name).write_bytes(data)
        for name in ("plugin.gd.uid", "icon.png.import"):
            (self.source / name).write_bytes(b"generated in the bundle")
        (self.source / "capture.gd").unlink()
        (self.source / "plugin.gd").write_bytes(b"revision")
        (self.source / "resources").mkdir()
        (self.source / "resources" / "asset.tres").write_bytes(b"resource")

        preview = self.install(dry_run=True)
        self.assertEqual(preview["created"], ["resources/asset.tres"])
        self.assertEqual(preview["updated"], ["plugin.gd"])
        self.assertEqual(preview["unchanged"], ["plugin.cfg"])
        self.assertNotEqual((self.destination / "plugin.gd").read_bytes(), b"revision")
        self.assertFalse((self.destination / "resources").exists())

        self.assertEqual(self.install(), {**preview, "dry_run": False})
        self.assertEqual((self.destination / "plugin.gd").read_bytes(), b"revision")
        self.assertEqual((self.destination / "resources" / "asset.tres").read_bytes(), b"resource")
        self.assertEqual((self.destination / "capture.gd").read_bytes(), b"old capture")
        for name, data in preserved.items():
            self.assertEqual((self.destination / name).read_bytes(), data)

    def test_refuses_foreign_file_with_identical_contents(self):
        self.destination.mkdir(parents=True)
        foreign = self.destination / "plugin.gd"
        foreign.write_bytes((self.source / "plugin.gd").read_bytes())
        with self.assertRaisesRegex(ValueError, "foreign or locally edited"):
            self.install()
        self.assertEqual(foreign.read_bytes(), (self.source / "plugin.gd").read_bytes())
        self.assertFalse((self.destination / "plugin.cfg").exists())
        self.assertFalse((self.destination / installer._MANIFEST).exists())

    def test_refuses_local_edit_before_copying_other_files(self):
        self.install()
        target = self.destination / "plugin.gd"
        target.write_bytes(b"edited")
        (self.source / "plugin.gd").write_bytes(b"edited")
        (self.source / "capture.gd").write_bytes(b"new capture")
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run), self.assertRaisesRegex(ValueError, "locally edited"):
                self.install(dry_run=dry_run)
        self.assertEqual(target.read_bytes(), b"edited")
        self.assertFalse((self.destination / "capture.gd").exists())

    def test_refuses_file_and_directory_collisions(self):
        self.destination.mkdir(parents=True)
        (self.destination / "plugin.gd").mkdir()
        with self.assertRaisesRegex(ValueError, "file collides with a directory"):
            self.install()
        (self.destination / "plugin.gd").rmdir()
        (self.destination / "resources").write_bytes(b"local")
        (self.source / "resources").mkdir()
        (self.source / "resources" / "asset.tres").write_bytes(b"resource")
        with self.assertRaisesRegex(ValueError, "directory collides with a file"):
            self.install()
        self.assertEqual((self.destination / "resources").read_bytes(), b"local")
        self.assertFalse((self.destination / "plugin.cfg").exists())

    def test_requires_project_marker_and_bundle_files(self):
        self.marker.unlink()
        with self.assertRaisesRegex(ValueError, "project.godot"):
            self.install()
        self.marker.write_text("; local project\n", encoding="utf-8")
        (self.source / "plugin.gd").unlink()
        with self.assertRaisesRegex(ValueError, "missing plugin.gd"):
            self.install()
        self.assertFalse(self.destination.parent.exists())

    def test_refuses_symlinks_in_addon_directories(self):
        outside = self.root / "outside"
        outside.mkdir()
        for link in (self.destination.parent, self.destination, self.destination / "nested"):
            with self.subTest(link=link):
                link.parent.mkdir(parents=True, exist_ok=True)
                self.symlink(link, outside, directory=True)
                try:
                    with self.assertRaisesRegex(ValueError, "symlink"):
                        self.install()
                    self.assertEqual(list(outside.iterdir()), [])
                finally:
                    link.unlink()

    def test_refuses_symlinked_source_file_even_when_dangling(self):
        self.symlink(self.source / "capture.gd", self.root / "missing.gd")
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.install()
        self.assertFalse(self.destination.parent.exists())

    def test_refuses_traversal_in_manifest(self):
        self.destination.mkdir(parents=True)
        manifest = self.destination / installer._MANIFEST
        content = json.dumps({"version": 1, "files": {"../../project.godot": ["0" * 64]}})
        manifest.write_text(content, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid add-on ownership manifest"):
            self.install()
        self.assertEqual(self.marker.read_bytes(), b"; local project\n")
        self.assertEqual(manifest.read_text(encoding="utf-8"), content)
        self.assertFalse((self.destination / "plugin.cfg").exists())

    def test_retries_an_interrupted_upgrade(self):
        self.install()
        (self.source / "plugin.cfg").write_bytes(b"new config")
        (self.source / "plugin.gd").write_bytes(b"new script")
        write = installer._write

        def interrupt(path, data, previous):
            if path.name == "plugin.gd":
                raise OSError("simulated write failure")
            write(path, data, previous)

        with (
            patch.object(installer, "_write", side_effect=interrupt),
            self.assertRaisesRegex(OSError, "simulated write failure"),
        ):
            self.install()
        self.assertEqual((self.destination / "plugin.cfg").read_bytes(), b"new config")
        self.assertNotEqual((self.destination / "plugin.gd").read_bytes(), b"new script")
        report = self.install()
        self.assertEqual(report["updated"], ["plugin.gd"])
        self.assertEqual(report["unchanged"], ["plugin.cfg"])
        self.assertEqual((self.destination / "plugin.gd").read_bytes(), b"new script")

    def test_concurrent_installs_copy_each_file_once(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(self.install)
            second = executor.submit(self.install)
            reports = [first.result(), second.result()]
        self.assertCountEqual([report["created"] for report in reports], [["plugin.cfg", "plugin.gd"], []])
        self.assertCountEqual(
            [report["unchanged"] for report in reports], [["plugin.cfg", "plugin.gd"], []]
        )


if __name__ == "__main__":
    unittest.main()

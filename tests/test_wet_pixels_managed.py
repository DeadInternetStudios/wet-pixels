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


class ManagedAssetTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.marker = self.project / "project.godot"
        self.marker.write_bytes(b"; local project\n")
        self.source = self.root / "compiler-output"
        self.source.mkdir()
        (self.source / "actor.json").write_bytes(b"{}")
        (self.source / "idle.atlas").write_bytes(b"original")
        self.destination = self.project / "wet_pixels" / "actor"
        self.manifest = self.destination / installer._ASSET_MANIFEST

    def sync(self, *, dry_run=False):
        return installer.sync_asset(self.project, "actor", self.source, dry_run=dry_run)

    def symlink(self, path, target, *, directory=False):
        try:
            path.symlink_to(target, target_is_directory=directory)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")

    def test_create_update_and_retain_obsolete_outputs(self):
        preview = self.sync(dry_run=True)
        self.assertEqual(
            preview,
            {
                "project": str(self.project),
                "destination": str(self.destination),
                "dry_run": True,
                "created": ["actor.json", "idle.atlas"],
                "updated": [],
                "unchanged": [],
                "retained": [],
            },
        )
        self.assertFalse(self.destination.parent.exists())
        self.assertEqual(self.sync(), {**preview, "dry_run": False})
        (self.destination / "notes.txt").write_bytes(b"local")
        (self.source / "idle.atlas").unlink()
        (self.source / "run.atlas").write_bytes(b"new output")
        (self.source / "actor.json").write_bytes(b'{"changed":true}')

        ownership = self.manifest.read_bytes()
        preview = self.sync(dry_run=True)
        self.assertEqual(preview["created"], ["run.atlas"])
        self.assertEqual(preview["updated"], ["actor.json"])
        self.assertEqual(preview["retained"], ["idle.atlas"])
        self.assertEqual(self.manifest.read_bytes(), ownership)
        self.assertEqual((self.destination / "actor.json").read_bytes(), b"{}")
        self.assertFalse((self.destination / "run.atlas").exists())
        self.assertEqual(self.sync(), {**preview, "dry_run": False})
        self.assertEqual((self.destination / "idle.atlas").read_bytes(), b"original")
        self.assertEqual((self.destination / "notes.txt").read_bytes(), b"local")
        self.assertEqual(self.marker.read_bytes(), b"; local project\n")
        with patch.object(installer, "_write", side_effect=AssertionError("repeat sync wrote a file")):
            repeated = self.sync()
        self.assertEqual(repeated["unchanged"], ["actor.json", "run.atlas"])
        self.assertEqual(repeated["retained"], ["idle.atlas"])

    def test_conflicts_leave_all_outputs_untouched(self):
        self.destination.mkdir(parents=True)
        target = self.destination / "idle.atlas"
        target.write_bytes(b"original")
        for dry_run in (True, False):
            with self.assertRaisesRegex(ValueError, "foreign or locally edited"):
                self.sync(dry_run=dry_run)
        self.assertFalse((self.destination / "actor.json").exists())
        self.assertFalse(self.manifest.exists())
        target.unlink()
        self.sync()
        target.write_bytes(b"local edit")
        (self.source / "actor.json").write_bytes(b'{"changed":true}')
        ownership = self.manifest.read_bytes()
        for dry_run in (True, False):
            with self.assertRaisesRegex(ValueError, "foreign or locally edited"):
                self.sync(dry_run=dry_run)
        self.assertEqual((self.destination / "actor.json").read_bytes(), b"{}")
        self.assertEqual(target.read_bytes(), b"local edit")
        self.assertEqual(self.manifest.read_bytes(), ownership)

    def test_requires_project_marker_actor_file_and_safe_slug(self):
        for name in ("../actor", "Actor", "con"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "invalid slug"):
                installer.sync_asset(self.project, name, self.source)
        self.marker.unlink()
        with self.assertRaisesRegex(ValueError, "project.godot"):
            self.sync()
        self.marker.write_bytes(b"; local project\n")
        (self.source / "actor.json").unlink()
        with self.assertRaisesRegex(ValueError, "missing actor.json"):
            self.sync()
        self.assertFalse(self.destination.parent.exists())

    def test_refuses_subdirectories_links_and_reserved_names_in_source(self):
        nested = self.source / "nested"
        nested.mkdir()
        with self.assertRaisesRegex(ValueError, "regular asset file"):
            self.sync()
        nested.rmdir()
        reserved = self.source / installer._ASSET_MANIFEST
        reserved.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "invalid asset filename"):
            self.sync()
        reserved.unlink()
        link = self.source / "copy.atlas"
        os.link(self.source / "idle.atlas", link)
        with self.assertRaisesRegex(ValueError, "hard link"):
            self.sync()
        link.unlink()
        self.symlink(link, self.root / "missing.atlas")
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.sync()
        self.assertFalse(self.destination.parent.exists())

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO creation unavailable")
    def test_refuses_a_fifo_in_source(self):
        os.mkfifo(self.source / "pipe")
        with self.assertRaisesRegex(ValueError, "regular file or directory"):
            self.sync(dry_run=True)
        self.assertFalse(self.destination.parent.exists())

    def test_refuses_linked_source_or_project_ancestors_and_destinations(self):
        outside = self.root / "outside"
        outside.mkdir()
        alias = self.root / "alias"
        self.symlink(alias, self.root, directory=True)
        for project, source in ((alias / "project", self.source), (self.project, alias / self.source.name)):
            with (
                self.subTest(project=project, source=source),
                self.assertRaisesRegex(ValueError, "symlink"),
            ):
                installer.sync_asset(project, "actor", source)
        for link in (self.destination.parent, self.destination, self.destination / "actor.json"):
            link.parent.mkdir(parents=True, exist_ok=True)
            self.symlink(link, outside, directory=True)
            try:
                with self.assertRaisesRegex(ValueError, "symlink"):
                    self.sync(dry_run=True)
            finally:
                link.unlink()
        self.assertEqual(list(outside.iterdir()), [])

    def test_refuses_path_overlap(self):
        self.destination.mkdir(parents=True)
        child = self.destination / "pack"
        child.mkdir()
        for source in (self.destination, self.destination.parent, child):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "overlaps"):
                installer.sync_asset(self.project, "actor", source)
        self.assertFalse(self.manifest.exists())

    def test_refuses_destination_case_aliases_and_invalid_manifest_names(self):
        self.destination.mkdir(parents=True)
        alias = self.destination / "Actor.json"
        alias.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "name conflict"):
            self.sync(dry_run=True)
        alias.unlink()
        for names in (("../../project.godot",), ("nested/file",), ("actor.json", "Actor.json")):
            payload = json.dumps({"version": 1, "files": {name: ["0" * 64] for name in names}})
            self.manifest.write_text(payload, encoding="utf-8")
            with (
                self.subTest(names=names),
                self.assertRaisesRegex(ValueError, "invalid asset ownership manifest"),
            ):
                self.sync()
            self.assertEqual(self.manifest.read_text(encoding="utf-8"), payload)
            self.assertFalse((self.destination / "actor.json").exists())

    def test_can_retry_an_interrupted_upgrade(self):
        self.sync()
        (self.source / "actor.json").write_bytes(b'{"changed":true}')
        (self.source / "idle.atlas").write_bytes(b"updated")
        write = installer._write

        def interrupt(path, data, previous):
            if path.name == "idle.atlas":
                raise OSError("simulated write failure")
            write(path, data, previous)

        with patch.object(installer, "_write", side_effect=interrupt), self.assertRaises(OSError):
            self.sync()
        report = self.sync()
        self.assertEqual(report["updated"], ["idle.atlas"])
        self.assertEqual(report["unchanged"], ["actor.json"])
        self.assertEqual((self.destination / "idle.atlas").read_bytes(), b"updated")

    def test_concurrent_syncs_share_ownership(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            reports = list(executor.map(lambda _: self.sync(), range(2)))
        filenames = ["actor.json", "idle.atlas"]
        self.assertCountEqual([report["created"] for report in reports], [filenames, []])
        self.assertCountEqual([report["unchanged"] for report in reports], [filenames, []])


if __name__ == "__main__":
    unittest.main()

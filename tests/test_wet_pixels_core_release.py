"""Exercise the core release and installer against a small source checkout."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from tools.package_core import ROOT, package

SKILL = "skills/pixel/"
RUNTIME = f"{SKILL}scripts/wet_pixels/"
ADDON = f"{RUNTIME}addons/wet_pixels/"
MANIFEST = "tools/core-files.txt"
ARCHIVES = ("wet-pixels-source.zip", "pixel.zip", "wet-pixels-godot.zip", "wet-pixels.zip")


class CoreReleaseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name).resolve()
        self.checkout = self.scratch / "checkout"
        self.releases = self.scratch / "releases"
        self.releases.mkdir()
        self.output = self.releases / "first"
        self.sources = {
            "README.md": b"# Wet Pixels\n",
            "docs/install.md": b"# Installation\n",
            "pixel.py": b"from wet_pixels.cli import main\nmain()\n",
            f"{SKILL}SKILL.md": b"---\nname: pixel\n---\n",
            f"{SKILL}agents/openai.yaml": b"interface: {}\n",
            f"{RUNTIME}__init__.py": b"",
            f"{RUNTIME}cli.py": b"def main(): pass\n",
            f"{RUNTIME}screen/reel.js": b"'use strict';\n",
            f"{ADDON}plugin.cfg": b"[plugin]\n",
            f"{ADDON}plugin.gd": b"extends EditorPlugin\n",
        }
        for script in ("tools/package_core.py", "tools/package_program.py", "tools/install_skill.py"):
            self.sources[script] = (ROOT / script).read_bytes()
        manifest = "# Reviewed files\n\n" + "\n".join([*self.sources, MANIFEST]) + "\n"
        self.sources[MANIFEST] = manifest.encode("utf-8")
        for name, content in self.sources.items():
            self.write_checkout_file(name, content)
        for name in (
            f"{SKILL}assets/packs/unreleased/pack.toml",
            f"{RUNTIME}draft.py",
            f"{ADDON}draft.gd",
        ):
            self.write_checkout_file(name, b"unlisted\n")

    def write_checkout_file(self, name, content):
        path = self.checkout / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def assert_archive(self, name, directory, files):
        with ZipFile(self.output / name) as archive:
            self.assertCountEqual(archive.namelist(), [directory, *files])
            self.assertEqual({entry.date_time for entry in archive.infolist()}, {(1980, 1, 1, 0, 0, 0)})
            self.assertIsNone(archive.testzip())
            self.assertEqual({path: archive.read(path) for path in files}, files)

    def assert_unpublished(self):
        self.assertEqual(list(self.releases.iterdir()), [])

    def run_tool(self, script, *args):
        result = subprocess.run(
            [sys.executable, "-B", "-I", "-S", str(script), *args],
            cwd=self.scratch,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def replace_with_symlink(self, relative):
        path = self.checkout / relative
        target = self.scratch / path.name
        path.rename(target)
        try:
            path.symlink_to(target, target_is_directory=target.is_dir())
        except OSError as error:
            if sys.platform != "win32":
                raise
            self.skipTest(f"Creating a symlink requires platform permissions ({error}).")

    def test_builds_reproducible_core_release(self):
        self.assertEqual(package(self.output, root=self.checkout), len(self.sources))
        source_tree = self.output / "wet-pixels"
        second = self.releases / "second"
        self.run_tool(source_tree / "tools/package_core.py", "--out", str(second))
        self.assertCountEqual(
            [path.name for path in self.output.iterdir()],
            [*ARCHIVES, "SHA256SUMS", "wet-pixels"],
        )
        for name in (*ARCHIVES, "SHA256SUMS"):
            with self.subTest(artifact=name):
                self.assertEqual((self.output / name).read_bytes(), (second / name).read_bytes())
        self.assertEqual(
            (self.output / "SHA256SUMS").read_bytes(),
            "".join(
                f"{hashlib.sha256((self.output / name).read_bytes()).hexdigest()}  {name}\n"
                for name in sorted(ARCHIVES)
            ).encode("ascii"),
        )

        self.assertEqual(
            {
                path.relative_to(source_tree).as_posix(): path.read_bytes()
                for path in source_tree.rglob("*")
                if path.is_file()
            },
            self.sources,
        )
        self.assert_archive(
            "wet-pixels-source.zip",
            "wet-pixels/",
            {f"wet-pixels/{name}": content for name, content in self.sources.items()},
        )
        self.assert_archive(
            "pixel.zip",
            "pixel/",
            {
                f"pixel/{name.removeprefix(SKILL)}": content
                for name, content in self.sources.items()
                if name.startswith(SKILL)
            },
        )
        self.assert_archive(
            "wet-pixels-godot.zip",
            "addons/",
            {
                f"addons/wet_pixels/{name.removeprefix(ADDON)}": content
                for name, content in self.sources.items()
                if name.startswith(ADDON)
            },
        )
        self.assert_archive(
            "wet-pixels.zip",
            "wet_pixels/",
            {
                "pixel.py": self.sources["pixel.py"],
                **{
                    f"wet_pixels/{name.removeprefix(RUNTIME)}": content
                    for name, content in self.sources.items()
                    if name.startswith(RUNTIME)
                },
            },
        )

    def test_release_archives_include_the_root_license(self):
        package(self.output)
        root_license = (ROOT / "LICENSE").read_bytes()
        members = {
            "wet-pixels-source.zip": "wet-pixels/LICENSE",
            "pixel.zip": "pixel/scripts/wet_pixels/addons/wet_pixels/LICENSE",
            "wet-pixels-godot.zip": "addons/wet_pixels/LICENSE",
            "wet-pixels.zip": "wet_pixels/addons/wet_pixels/LICENSE",
        }
        for name, member in members.items():
            with self.subTest(archive=name), ZipFile(self.output / name) as archive:
                self.assertEqual(archive.read(member), root_license)

    def test_installer_matches_packaged_skill(self):
        package(self.output, root=self.checkout)
        project = self.scratch / "game project"
        project.mkdir()
        for args, parent in [((), ".agents"), (("--agent", "claude"), ".claude")]:
            with self.subTest(parent=parent):
                self.run_tool(self.checkout / "tools/install_skill.py", "--project", project.name, *args)
                installation = project / parent / "skills/pixel"
                installed = {
                    f"pixel/{path.relative_to(installation).as_posix()}": path.read_bytes()
                    for path in installation.rglob("*")
                    if path.is_file()
                }
                self.assertIn("pixel/SKILL.md", installed)
                self.assert_archive("pixel.zip", "pixel/", installed)

    def test_existing_release_is_left_intact(self):
        self.output.mkdir()
        marker = self.output / "wet-pixels.zip"
        marker.write_bytes(b"previous archive")
        with self.assertRaisesRegex(ValueError, "new release directory"):
            package(self.output, root=self.checkout)
        self.assertEqual(list(self.output.iterdir()), [marker])
        self.assertEqual(marker.read_bytes(), b"previous archive")

    def test_linked_manifest_does_not_publish(self):
        self.replace_with_symlink(MANIFEST)
        with self.assertRaisesRegex(ValueError, "Linked release path"):
            package(self.output, root=self.checkout)
        self.assert_unpublished()

    def test_linked_listed_directory_does_not_publish(self):
        self.replace_with_symlink("docs")
        with self.assertRaisesRegex(ValueError, "Linked release path"):
            package(self.output, root=self.checkout)
        self.assert_unpublished()

    def test_invalid_or_duplicate_manifest_entry_does_not_publish(self):
        for entry in ("../outside.txt", "/absolute.txt", "docs//install.md", "README.md", "readme.md"):
            with self.subTest(entry=entry):
                self.write_checkout_file(MANIFEST, self.sources[MANIFEST] + f"{entry}\n".encode("utf-8"))
                with self.assertRaisesRegex(ValueError, "Invalid or duplicate release path"):
                    package(self.output, root=self.checkout)
                self.assert_unpublished()

    def test_missing_listed_file_does_not_publish(self):
        (self.checkout / "docs/install.md").unlink()
        with self.assertRaises(FileNotFoundError):
            package(self.output, root=self.checkout)
        self.assert_unpublished()

    def test_missing_required_program_entry_does_not_publish(self):
        plugin = f"{ADDON}plugin.gd\n".encode("ascii")
        self.write_checkout_file(MANIFEST, self.sources[MANIFEST].replace(plugin, b""))
        with self.assertRaisesRegex(ValueError, r"Missing required program files .*plugin\.gd"):
            package(self.output, root=self.checkout)
        self.assert_unpublished()


if __name__ == "__main__":
    unittest.main()

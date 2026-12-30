import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from tools.install_skill import ROOT, SKILL_DIRECTORY, install_skill
from tools.package_core import skill_files


class SkillInstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.scratch = Path(temporary.name).resolve()
        self.project = self.scratch / "game project"
        self.project.mkdir()
        self.destination = self.project / SKILL_DIRECTORY

    def run_installer(self, *args, project=None, status=0):
        project = self.project.name if project is None else project
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(ROOT / "tools/install_skill.py"), "--project", project, *args],
            cwd=self.scratch,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def symlink(self, path, target):
        try:
            path.symlink_to(target, target_is_directory=True)
        except OSError as error:
            if sys.platform != "win32":
                raise
            self.skipTest(f"Creating a symlink requires platform permissions ({error}).")

    def test_dry_run_and_install_match_the_core_skill(self):
        skill = ROOT / "skills/pixel"
        sources = {path.relative_to(skill): path.read_bytes() for path in skill_files(ROOT)}
        for project_name, layout, agent_args in (
            ("default game", Path(".agents/skills/pixel"), ()),
            ("codex game", Path(".agents/skills/pixel"), ("--agent", "codex")),
            ("claude game", Path(".claude/skills/pixel"), ("--agent", "claude")),
        ):
            with self.subTest(project=project_name):
                project = self.scratch / project_name
                project.mkdir()
                destination = project / layout

                result = self.run_installer(*agent_args, "--dry-run", project=project_name)
                self.assertIn("Would install", result.stdout)
                self.assertIn(str(destination), result.stdout)
                self.assertEqual(list(project.iterdir()), [])

                result = self.run_installer(*agent_args, project=project_name)
                self.assertIn("Installed", result.stdout)
                self.assertIn(str(destination), result.stdout)
                self.assertEqual(list(project.iterdir()), [project / layout.parts[0]])
                installed = {
                    path.relative_to(destination): path.read_bytes()
                    for path in destination.rglob("*")
                    if path.is_file()
                }
                self.assertEqual(installed, sources)

    def test_installed_skill_can_proof_and_export_the_sample_without_godot(self):
        skill, _ = install_skill(self.project, agent="claude")
        scripts = skill / "scripts"
        ghost = scripts / "wet_pixels/screen/ghost.png"
        env = dict(os.environ, PYTHONPATH=str(scripts), WET_PIXELS_GODOT=str(self.scratch / "missing"))

        def run_pixel(*args):
            result = subprocess.run(
                [sys.executable, "-B", "-m", "wet_pixels", *args],
                cwd=self.project,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

        run_pixel("import", ghost, "--clip", "ghost", "-o", "build/ghost")
        run_pixel("proof", "build/ghost", "--scale", "3", "-o", "build/proof.png")
        run_pixel("export", "build/ghost", "--no-godot", "-o", "build/sheets")
        with Image.open(self.project / "build/proof.png") as proof:
            proof.verify()
        sheets = self.project / "build/sheets"
        actor = json.loads((sheets / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(actor["initial"], "ghost")
        self.assertEqual(actor["pivot"], [8, 16])
        clip = actor["clips"]["ghost"]
        self.assertEqual(clip["frames"][0]["rect"], [0, 0, 17, 16])
        with Image.open(ghost) as original, Image.open(sheets / clip["sheets"]["paint"]) as sheet:
            self.assertEqual(sheet.size, original.size)
            self.assertEqual(sheet.convert("RGBA").tobytes(), original.convert("RGBA").tobytes())

    def test_refuses_unknown_agent(self):
        result = self.run_installer("--agent", "../other", status=2)
        self.assertIn("invalid choice", result.stderr)
        with self.assertRaisesRegex(ValueError, "Unknown agent"):
            install_skill(self.project, agent="../other")
        self.assertEqual(list(self.project.iterdir()), [])

    def test_refuses_missing_project(self):
        result = self.run_installer(project="missing game", status=2)
        self.assertIn("Project directory does not exist", result.stderr)
        self.assertFalse((self.scratch / "missing game").exists())

    def test_refuses_existing_destination(self):
        self.destination.mkdir(parents=True)
        manifest = self.destination / "SKILL.md"
        manifest.write_bytes(b"existing skill")
        result = self.run_installer(status=2)
        self.assertIn("Skill destination already exists", result.stderr)
        self.assertEqual(list(self.destination.iterdir()), [manifest])
        self.assertEqual(manifest.read_bytes(), b"existing skill")

    def test_refuses_dangling_destination(self):
        self.destination.parent.mkdir(parents=True)
        missing = self.scratch / "missing target"
        self.symlink(self.destination, missing)
        result = self.run_installer(status=2)
        self.assertIn("Skill destination already exists", result.stderr)
        self.assertTrue(self.destination.is_symlink())
        self.assertFalse(missing.exists())

    def test_refuses_linked_parent(self):
        outside = self.scratch / "outside project"
        outside.mkdir()
        for directory, args in ((".agents", ()), (".claude", ("--agent", "claude"))):
            with self.subTest(directory=directory):
                self.symlink(self.project / directory, outside)
                result = self.run_installer(*args, status=2)
                self.assertIn("symbolic links", result.stderr)
                self.assertEqual(list(outside.iterdir()), [])

    def test_failed_install_keeps_existing_parent_and_allows_retry(self):
        self.destination.parent.mkdir(parents=True)
        other_skill = self.destination.parent / "other-skill"
        other_skill.mkdir()
        copy = shutil.copyfileobj

        def fail_manifest(source, destination):
            if Path(destination.name).name == "SKILL.md":
                destination.write(b"partial")
                raise OSError("copy interrupted")
            copy(source, destination)

        with patch("tools.install_skill.shutil.copyfileobj", side_effect=fail_manifest):
            with self.assertRaisesRegex(OSError, "copy interrupted"):
                install_skill(self.project)

        self.assertEqual(list(self.destination.parent.iterdir()), [other_skill])
        self.run_installer()
        self.assertTrue((self.destination / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()

"""Check Wet Pixels runtime diagnostics without launching Godot."""

from contextlib import redirect_stdout
from io import StringIO
import json
import os
import re
from pathlib import Path
from shutil import copytree, ignore_patterns
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import __version__, cli, doctor

PACKAGE = Path(doctor.__file__).parent


class DoctorTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.missing_engine = self.root / "missing-godot"
        self.templates = self.root / "4.8.stable"

    def cli_report(self, *args, code=0):
        with redirect_stdout(StringIO()) as out:
            result = cli.main(["doctor", "--json", *args])
        self.assertEqual(result, code, out.getvalue())
        return json.loads(out.getvalue())

    def test_core_is_ready_without_godot(self):
        with patch("wet_pixels.web_export._find_templates") as find_templates:
            report = doctor.diagnose(executable=self.missing_engine)
        find_templates.assert_not_called()
        self.assertTrue(report["ok"])
        self.assertTrue(report["bundle"]["ok"])
        self.assertEqual(report["wet_pixels"], __version__)
        self.assertTrue(report["python"])
        self.assertTrue(report["pillow"])
        self.assertFalse(report["godot_ready"])
        self.assertEqual(report["godot"]["requested"], str(self.missing_engine))
        self.assertIn("WET_PIXELS_GODOT", report["godot"]["error"])
        self.assertIsNone(report["project"])
        self.assertNotIn("web_ready", report)
        self.assertNotIn("web", report)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertIn("Core ready", doctor.summary(report))

    def test_web_check_is_opt_in_and_reports_missing_template(self):
        with (
            patch.dict(os.environ, WET_PIXELS_GODOT_TEMPLATES=str(self.templates)),
            patch.object(doctor.godot, "_engine", return_value=self.root / "godot"),
        ):
            self.assertNotIn("web", self.cli_report("--require-godot"))
            report = self.cli_report("--require-web", code=1)

        self.assertTrue(report["ok"])
        self.assertTrue(report["godot_ready"])
        self.assertFalse(report["web_ready"])
        self.assertIsNone(report["web"]["templates"])
        self.assertIn(str(self.templates), report["web"]["error"])
        self.assertTrue(any("Editor > Manage Export Templates" in remedy for remedy in report["remedies"]))

    def test_web_readiness_requires_godot_and_the_template(self):
        self.templates.mkdir()
        (self.templates / "version.txt").write_text("4.8.stable\n", encoding="utf-8")
        with ZipFile(self.templates / "web_nothreads_release.zip", "w") as archive:
            archive.writestr("test", b"test template")
        with patch.dict(os.environ, WET_PIXELS_GODOT_TEMPLATES=str(self.templates)):
            with patch.object(doctor.godot, "_engine", return_value=self.root / "godot"):
                ready = self.cli_report("--require-web")
            missing_engine = self.cli_report("--require-web", "--bin", str(self.missing_engine), code=1)

        self.assertTrue(ready["web_ready"])
        self.assertEqual(ready["web"], {"templates": str(self.templates), "error": None})
        self.assertIn("Web template found", doctor.summary(ready))
        self.assertFalse(missing_engine["web_ready"])
        self.assertEqual(missing_engine["web"], ready["web"])
        self.assertIn("Required Godot 4.8 stable version check failed", doctor.summary(missing_engine))

    def test_executable_with_unexpected_version_is_reported(self):
        report = doctor.diagnose(executable=sys.executable)
        self.assertTrue(report["ok"])
        self.assertFalse(report["godot_ready"])
        self.assertIsNone(report["godot"]["executable"])
        self.assertIn("4.8 stable", report["godot"]["error"])
        self.assertIn("Python ", report["godot"]["error"])

    @unittest.skipUnless(os.name == "posix", "requires POSIX executable scripts")
    def test_version_probe_uses_an_isolated_home(self):
        if any(character.isspace() for character in sys.executable):
            self.skipTest("the interpreter path contains spaces")
        probe = self.root / "version probe"
        probe.write_text(
            f"#!{sys.executable} -B\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "assert sys.argv[1:] == ['--version']\n"
            "home = Path(os.environ['HOME'])\n"
            "assert home.is_dir() and home.name == 'profile'\n"
            "assert Path(os.environ['XDG_CONFIG_HOME']).parent == home\n"
            "print('4.8.1.stable.official.testing')\n",
            encoding="utf-8",
        )
        probe.chmod(0o700)

        report = doctor.diagnose(executable=probe)
        self.assertTrue(report["godot_ready"], report["godot"]["error"])
        self.assertEqual(report["godot"]["executable"], str(probe))
        self.assertIn("version check passed", doctor.summary(report))

    @unittest.skipUnless(os.name == "posix", "requires POSIX executable permissions")
    def test_unlaunchable_executable_is_reported(self):
        executable = self.root / "unexpected-format"
        executable.write_bytes(b"invalid executable\n")
        executable.chmod(0o700)

        report = doctor.diagnose(executable=executable)
        self.assertTrue(report["ok"])
        self.assertFalse(report["godot_ready"])
        self.assertIn(str(executable), report["godot"]["error"])

    def test_project_marker_and_addon_contents_are_checked_without_writes(self):
        project = self.root / "Local Project"
        project.mkdir()

        def inspect():
            return doctor.diagnose(executable=self.missing_engine, project=project)["project"]

        self.assertFalse(inspect()["has_project"])

        marker = project / "project.godot"
        marker.write_bytes(b"config_version=5\n")
        status = inspect()
        self.assertTrue(status["has_project"])
        self.assertFalse(status["addon_matches"])
        self.assertIn("stage.gdshaderinc", status["addon_missing"])
        self.assertEqual(list(project.iterdir()), [marker])

        addon = copytree(PACKAGE / "addons/wet_pixels", project / "addons/wet_pixels")
        self.assertTrue(inspect()["addon_matches"])
        (addon / "stage.gdshaderinc").unlink()
        (addon / "stage_compose.gd").unlink()
        (addon / "live.tscn").unlink()
        (addon / "stage_fabric.gd").unlink()
        (addon / "landscape/canopy.gd").unlink()
        (addon / "landscape/shed.gd").unlink()
        changed = addon / "stage_weather.gdshaderinc"
        changed.write_bytes(b"local edit\n")
        before = {path: path.read_bytes() for path in project.rglob("*") if path.is_file()}

        status = inspect()
        self.assertFalse(status["addon_matches"])
        self.assertEqual(
            status["addon_missing"],
            [
                "landscape/canopy.gd",
                "landscape/shed.gd",
                "live.tscn",
                "stage.gdshaderinc",
                "stage_compose.gd",
                "stage_fabric.gd",
            ],
        )
        self.assertEqual(status["addon_different"], ["stage_weather.gdshaderinc"])
        self.assertEqual({path: path.read_bytes() for path in project.rglob("*") if path.is_file()}, before)

    def test_relocated_package_reports_missing_stage_and_web_runtime_files(self):
        missing = [
            "addons/wet_pixels/landscape/canopy.gd",
            "addons/wet_pixels/landscape/shed.gd",
            "addons/wet_pixels/live.gd",
            "addons/wet_pixels/stage.gdshaderinc",
            "addons/wet_pixels/stage_compose.gd",
            "addons/wet_pixels/stage_drape.gd",
            "addons/wet_pixels/stage_drift.gd",
            "addons/wet_pixels/stage_fabric.gd",
            "addons/wet_pixels/stage_pose.gd",
            "addons/wet_pixels/stage_shallows.gd",
            "addons/wet_pixels/stage_surface.gd",
            "addons/wet_pixels/stage_weather.gdshaderinc",
            "screen/web.html",
            "screen/web_boot.js",
            "screen/web_notices.gd",
        ]
        portable = copytree(PACKAGE, self.root / "wet_pixels", ignore=ignore_patterns("__pycache__"))
        for name in missing:
            (portable / name).unlink()

        program = (
            "import json, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "from wet_pixels.doctor import diagnose\n"
            "print(json.dumps(diagnose(executable=sys.argv[2])))\n"
        )
        job = subprocess.run(
            [sys.executable, "-IB", "-c", program, str(self.root), str(self.missing_engine)],
            cwd=self.root,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(job.returncode, 0, job.stdout + job.stderr)
        report = json.loads(job.stdout)
        self.assertFalse(report["ok"])
        self.assertEqual(report["bundle"]["missing"], missing)
        self.assertIn("Re-extract", doctor.summary(report))

    def test_landscape_entry_preloads_are_inventoried(self):
        source = PACKAGE / "addons/wet_pixels/landscape/landscape.gd"
        loaded = re.findall(r'preload\("([^"]+)"\)', source.read_text(encoding="utf-8"))
        self.assertTrue(loaded)
        missing = [name for name in loaded if f"landscape/{name}" not in doctor._ADDON_FILES]
        self.assertEqual(missing, [])

    def test_web_check_reports_missing_export_module(self):
        with patch.dict(sys.modules, {"wet_pixels.web_export": None}):
            report = doctor.diagnose(executable=self.missing_engine, require_web=True)
        self.assertFalse(report["web_ready"])
        self.assertIn("web_export", report["web"]["error"])
        self.assertIn("Reinstall Wet Pixels", doctor.summary(report))


if __name__ == "__main__":
    unittest.main()

"""Check Sprite Fusion attribution in release inputs and exported Web notices."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.package_core import ROOT, _files, skill_files
from tools.package_program import files_in, program_files

sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import install, web_export

PACKAGE = ROOT / "skills/pixel/scripts/wet_pixels"
ADDON = PACKAGE / "addons/wet_pixels"
NOTICE = ADDON / "SPRITE_FUSION_LICENSE.txt"
GODOT_NOTICE = b"Godot Engine 4.8-stable (official)\nPermission is hereby granted.\n"


class VFXNoticeTests(unittest.TestCase):
    def test_notice_is_selected_for_all_release_archives(self):
        for name, sources in (
            ("wet-pixels-source.zip", _files(ROOT)),
            ("pixel.zip", skill_files(ROOT)),
            ("wet-pixels.zip", program_files(PACKAGE)),
            ("wet-pixels-godot.zip", files_in(ADDON)),
        ):
            with self.subTest(archive=name):
                self.assertTrue(NOTICE in sources, f"{NOTICE.name} is missing from {name}")

    def export(self, root, *, vfx=False, legacy=False, godot_notice=GODOT_NOTICE):
        project, work, templates = root / "stage", root / "work", root / "templates"
        for folder in (project, work, templates):
            folder.mkdir(parents=True)
        for name in ("project.godot", "stage.tscn", "paint.png", "slope.png", "response.png"):
            (project / name).write_bytes(b"stage fixture")
        install.install(project, legacy=legacy)
        if vfx:
            (project / "vfx.png").write_bytes(b"effects atlas fixture")

        (templates / "version.txt").write_text("4.8.stable\n", encoding="utf-8")
        with ZipFile(templates / "web_nothreads_release.zip", "w") as archive:
            archive.writestr("godot.js", b"fixture")

        def run(args, env, timeout):
            if "--version" in args:
                return "4.8.stable.fixture\n"
            if "--export-release" in args:
                output = args[-1].parent
                for name, data in {
                    "index.wasm": b"\x00asm\x01\x00\x00\x00fixture",
                    "index.pck": b"GDPCfixture",
                    "index.js": b"godot.web.template_release.wasm32.nothreads.wasm",
                    "index.audio.worklet.js": b"fixture",
                    "index.audio.position.worklet.js": b"fixture",
                }.items():
                    (output / name).write_bytes(data)
            if "--script" in args:
                args[-1].write_bytes(godot_notice)
            return ""

        with patch.object(web_export.godot, "_run", side_effect=run):
            output = web_export.export(project, work, executable=sys.executable, templates=templates)
        return (output / "notices.txt").read_bytes()

    def test_vfx_notice_is_appended_to_the_godot_notice(self):
        notice = NOTICE.read_bytes()
        self.assertIn(b"https://www.spritefusion.com/pixel-art-vfx", notice)
        self.assertIn(b"Copyright (c) 2026 Hugo Duprez", notice)
        with TemporaryDirectory() as scratch:
            self.assertEqual(self.export(Path(scratch), vfx=True), GODOT_NOTICE + b"\n\n" + notice)

    def test_stages_without_vfx_keep_the_godot_notice(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy), TemporaryDirectory() as scratch:
                self.assertEqual(self.export(Path(scratch), legacy=legacy), GODOT_NOTICE)

    def test_vfx_notice_does_not_replace_an_incomplete_godot_notice(self):
        with TemporaryDirectory() as scratch:
            with self.assertRaisesRegex(ValueError, "missing the runtime license notices"):
                self.export(Path(scratch), vfx=True, godot_notice=b"Godot Engine 4.8-stable (official)\n")


if __name__ == "__main__":
    unittest.main()

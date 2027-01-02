"""Use disposable local packs to exercise inventory and bounded member reads."""

import hashlib
import io
import json
import os
import stat
import struct
import sys
import unittest
import warnings
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.pack_index import catalog, read_png, read_sidecar, sidecars


def png(size, color):
    with io.BytesIO() as data:
        Image.new("RGBA", size, color).save(data, format="PNG")
        return data.getvalue()


class PackIndexTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.pack = self.root / "Packs"
        self.pack.mkdir()
        self.hero = png((7, 5), (24, 98, 36, 255))
        self.tree = png((9, 12), (31, 15, 20, 255))

    def test_inventory_mixes_loose_assets_zips_and_metadata(self):
        (self.pack / "a loose.png").write_bytes(self.hero)
        (self.pack / "README.md").write_text("Notes", encoding="utf-8")
        (self.pack / "layout.ase").write_bytes(b"aseprite data")
        shelf = self.pack / "Spring Sale"
        shelf.mkdir()
        (shelf / "Credits.txt").write_text("Credits", encoding="utf-8")
        archive = shelf / "Forest.ZIP"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as pack:
            pack.writestr("art/trees.png", self.tree)
            pack.writestr("art/café.PNG", self.hero)
            pack.writestr("License-MIT.txt", "Terms")
            pack.writestr("art/café.json", '{"frames":{}}')
            pack.writestr("art/trees.aseprite", b"unread aseprite data")
            pack.writestr("other.exe", b"unread payload")

        base = "Spring Sale/Forest.ZIP!"
        report = catalog(self.pack)
        self.assertEqual(report["source_kind"], "directory")
        self.assertEqual(report["skipped"], [])
        self.assertEqual(
            report["assets"],
            [
                self.asset("Spring Sale/Forest.ZIP!art/café.PNG", self.hero, (7, 5)),
                self.asset(base + "art/trees.png", self.tree, (9, 12)),
                self.asset("a loose.png", self.hero, (7, 5), base + "art/café.PNG"),
            ],
        )
        self.assertEqual(
            report["documents"],
            [
                {"id": "README.md", "kind": "readme"},
                {"id": "Spring Sale/Credits.txt", "kind": "credits"},
                {"id": base + "License-MIT.txt", "kind": "license"},
            ],
        )
        self.assertEqual(
            report["sidecars"],
            [
                {"id": base + "art/café.json", "kind": "json"},
                {"id": base + "art/trees.aseprite", "kind": "aseprite"},
                {"id": "layout.ase", "kind": "aseprite"},
            ],
        )
        self.assertEqual(read_png(self.pack, report["assets"][0]["id"]), self.hero)
        self.assertEqual(read_png(self.pack, "a loose.png"), self.hero)
        self.assertEqual(read_sidecar(self.pack, base + "art/café.json"), b'{"frames":{}}')
        self.assertEqual(read_sidecar(self.pack, "layout.ase"), b"aseprite data")
        self.assertEqual(read_sidecar(archive, "art/trees.aseprite"), b"unread aseprite data")
        with self.assertRaises(ValueError):
            read_sidecar(self.pack, base + "art/café.PNG")
        moved = self.root / "Moved"
        self.pack.rename(moved)
        self.assertEqual(catalog(moved), report)
        self.assertEqual(json.loads(json.dumps(report)), report)
        self.assertEqual(
            sorted(path.relative_to(moved).as_posix() for path in moved.rglob("*")),
            [
                "README.md",
                "Spring Sale",
                "Spring Sale/Credits.txt",
                "Spring Sale/Forest.ZIP",
                "a loose.png",
                "layout.ase",
            ],
        )

    def test_standalone_inputs_use_bare_ids(self):
        image = self.pack / "hero!.PNG"
        image.write_bytes(self.hero)
        archive = self.pack / "art.zip"
        with zipfile.ZipFile(archive, "w") as pack:
            pack.writestr("sheets/hero!.PNG", self.hero)

        for source, kind, member in (
            (image, "png", "hero!.PNG"),
            (archive, "zip", "sheets/hero!.PNG"),
        ):
            with self.subTest(source=source):
                report = catalog(source)
                self.assertEqual(report["source_kind"], kind)
                self.assertEqual(report["assets"], [self.asset(member, self.hero, (7, 5))])
                self.assertEqual(read_png(source, member), self.hero)

    def test_archive_separator_cannot_collide_with_a_loose_file(self):
        archive = self.pack / "Art!100%.zip"
        with zipfile.ZipFile(archive, "w") as pack:
            pack.writestr("hero!.png", self.hero)
        (self.pack / (archive.name + "!hero!.png")).write_bytes(self.tree)
        ids = [asset["id"] for asset in catalog(self.pack)["assets"]]
        self.assertEqual(ids, ["Art%21100%25.zip!hero!.png", "Art%21100%25.zip%21hero%21.png"])
        self.assertEqual([read_png(self.pack, member) for member in ids], [self.hero, self.tree])

    def test_unsafe_zip_paths_are_refused_in_inventory_and_selection(self):
        archive = self.pack / "paths.zip"
        unsafe = (
            "../escape.png",
            "/abs.png",
            "art/../up.png",
            "art//image.png",
            "C:/drive.png",
            "C:drive.png",
            "art\\x.png",
            "NUL.png",
            "art. /escape.png",
            "nulXchar.png",
        )
        with zipfile.ZipFile(archive, "w") as pack:
            for name in unsafe:
                pack.writestr(name.replace("\\", "|"), self.hero)
            pack.writestr("good.png", self.tree)
        payload = archive.read_bytes().replace(b"nulXchar.png", b"nul\x00char.png")
        archive.write_bytes(payload.replace(b"art|x.png", b"art\\x.png"))
        unsafe = (*unsafe[:-1], "nul\0char.png")

        report = catalog(archive)
        self.assertEqual(report["assets"], [self.asset("good.png", self.tree, (9, 12))])
        self.assertEqual(
            report["skipped"], [{"id": name, "reason": "unsafe member path"} for name in sorted(unsafe)]
        )
        for name in unsafe:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "unsafe member path"):
                read_png(archive, name)
        with self.assertRaisesRegex(ValueError, "unsafe member path"):
            read_png(self.pack, "../Packs/paths.zip!good.png")

    def test_symlinks_are_refused_at_the_source_and_below_it(self):
        outside = self.root / "Outside"
        outside.mkdir()
        image = outside / "art.png"
        image.write_bytes(self.hero)
        (outside / "art.json").write_bytes(b"{}")
        try:
            (self.pack / "linked.png").symlink_to(image)
            (self.pack / "linked").symlink_to(outside, target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        report = catalog(self.pack)
        self.assertEqual(report["assets"], [])
        self.assertEqual([item["id"] for item in report["skipped"]], ["linked", "linked.png"])
        for member in ("linked.png", "linked/art.png"):
            with self.subTest(member=member), self.assertRaisesRegex(ValueError, "symlink"):
                read_png(self.pack, member)
        with self.assertRaisesRegex(ValueError, "symlink"):
            read_sidecar(self.pack, "linked/art.json")
        with self.assertRaisesRegex(ValueError, "symlink"):
            catalog(self.pack / "linked")
        with self.assertRaisesRegex(ValueError, "symlink"):
            catalog(self.pack / "linked" / "art.png")

    def test_sidecars_match_the_catalog_for_one_folder_or_archive(self):
        for folder in ("", "set!100%", "set!100%/deeper", "other"):
            shelf = self.pack / folder
            shelf.mkdir(exist_ok=True)
            for name in ("hero!%.png", "hero!%.json", "hero!%.ASE", "notes.txt"):
                (shelf / name).write_bytes(self.hero)
        archive = self.pack / "set!100%" / "Art!.zip"
        with zipfile.ZipFile(archive, "w") as pack:
            for name in ("README.txt", "a/hero.png", "a/hero.json", "b/hero.aseprite"):
                pack.writestr(name, self.hero)

        rows = [row["id"] for row in catalog(self.pack)["sidecars"]]
        for folder in ("", "set%21100%25/", "set%21100%25/deeper/"):
            member = folder + "hero%21%25.png"
            with self.subTest(member=member):
                expected = [i for i in rows if "!" not in i and i[: i.rfind("/") + 1] == folder]
                self.assertEqual(len(expected), 2)
                self.assertEqual(sidecars(self.pack, member), expected)
        prefix = "set%21100%25/Art%21.zip!"
        self.assertEqual(
            sidecars(self.pack, prefix + "a/hero.png"), [i for i in rows if i.startswith(prefix)]
        )
        self.assertEqual(
            sidecars(archive, "a/hero.png"), [row["id"] for row in catalog(archive)["sidecars"]]
        )
        self.assertEqual(sidecars(self.pack / "hero!%.png", "hero!%.png"), [])

    def test_sidecars_leave_out_symlinks(self):
        outside = self.root / "art.json"
        outside.write_bytes(b"{}")
        (self.pack / "art.ase").write_bytes(b"aseprite data")
        try:
            (self.pack / "art.json").symlink_to(outside)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        self.assertEqual(sidecars(self.pack, "art.png"), ["art.ase"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO creation unavailable")
    def test_regular_file_requirement_prevents_opening_a_pipe(self):
        os.mkfifo(self.pack / "pipe.png")
        self.assertEqual(
            catalog(self.pack)["skipped"], [{"id": "pipe.png", "reason": "expected a regular file"}]
        )
        with self.assertRaisesRegex(ValueError, "regular file"):
            read_png(self.pack, "pipe.png")

    def test_duplicate_archive_names_symlinks_and_nested_archives_are_skipped(self):
        archive = self.pack / "ambiguous.zip"
        link = zipfile.ZipInfo("link.png")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(archive, "w") as pack:
            pack.writestr("dupe.png", self.hero)
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                pack.writestr("dupe.png", self.tree)
            pack.writestr(link, "../outside.png")
            pack.writestr("nested.zip", b"unused")
        report = catalog(self.pack)
        self.assertEqual(report["assets"], [])
        self.assertEqual(
            report["skipped"],
            [
                {"id": "ambiguous.zip!dupe.png", "reason": "duplicate ZIP member name"},
                {"id": "ambiguous.zip!link.png", "reason": "ZIP symlink"},
                {"id": "ambiguous.zip!nested.zip", "reason": "nested ZIP archive"},
            ],
        )
        for name, message in (("dupe.png", "duplicate ZIP"), ("link.png", "ZIP symlink")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                read_png(archive, name)

    def test_corrupt_pngs_and_zips_do_not_stop_the_inventory(self):
        corrupt = bytearray(self.hero)
        corrupt[corrupt.index(b"IDAT") + 4] ^= 1
        (self.pack / "corrupt.png").write_bytes(corrupt)
        (self.pack / "broken.zip").write_bytes(b"not an archive")
        (self.pack / "truncated.png").write_bytes(self.hero[:-1])
        (self.pack / "valid.png").write_bytes(self.tree)
        report = catalog(self.pack)
        self.assertEqual(report["assets"], [self.asset("valid.png", self.tree, (9, 12))])
        self.assertEqual(
            report["skipped"],
            [
                {"id": "broken.zip", "reason": "File is not a zip file"},
                {"id": "corrupt.png", "reason": "corrupt PNG"},
                {"id": "truncated.png", "reason": "invalid PNG trailer"},
            ],
        )
        self.assertEqual(catalog(self.pack / "broken.zip")["skipped"][0]["id"], ".")
        with self.assertRaisesRegex(ValueError, "corrupt PNG"):
            read_png(self.pack, "corrupt.png")

    def test_zip_limits_apply_to_catalog_and_selected_reads(self):
        archive = self.pack / "packed.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as pack:
            pack.writestr("expanded.json", bytes(2 * 1024 * 1024))
            pack.writestr("ok.png", self.hero)
        report = catalog(archive)
        self.assertEqual(report["assets"], [self.asset("ok.png", self.hero, (7, 5))])
        self.assertEqual(report["sidecars"], [])
        self.assertIn("compression ratio", report["skipped"][0]["reason"])
        with self.assertRaisesRegex(ValueError, "compression ratio"):
            read_sidecar(archive, "expanded.json")

        oversized = self.pack / "oversized.zip"
        record = bytearray(archive.read_bytes()[-22:])
        claimed_size = 8 * 1024 * 1024
        struct.pack_into("<I", record, 12, claimed_size)
        with oversized.open("wb") as stream:
            stream.seek(claimed_size)
            stream.write(record)
        self.assertIn("ZIP directory exceeds", catalog(oversized)["skipped"][0]["reason"])
        with self.assertRaisesRegex(ValueError, "ZIP directory exceeds"):
            read_png(oversized, "ok.png")

    @staticmethod
    def asset(member, data, size, duplicate_of=None):
        return {
            "id": member,
            "size": len(data),
            "width": size[0],
            "height": size[1],
            "sha256": hashlib.sha256(data).hexdigest(),
            "duplicate_of": duplicate_of,
        }

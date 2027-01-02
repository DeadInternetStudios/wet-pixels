import hashlib
import json
import os
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from wet_pixels import edition


class EditionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.root = self.base / "Editable Assets"
        self.receipt = self.base / "private" / "receipt.json"
        self.receipt.parent.mkdir()

    def publish(self, files):
        return edition.publish(self.root, files, receipt=self.receipt)

    def test_exact_paths_and_incremental_updates(self):
        name = "Équipe #2/01 'idle' [front].ora"
        files = [(name, b"frame"), ("shared/second.png", b"second")]
        if os.name != "nt":
            files.append((r"Paths/render: 03 \ test.ase", b"exact"))

        self.assertEqual(self.publish(iter(files)), {"added": len(files), "updated": 0, "unchanged": 0})
        for path, data in files:
            asset = self.root / path
            self.assertEqual(asset.read_bytes(), data)
            self.assertIn(asset.name, os.listdir(asset.parent))
        document = json.loads(self.receipt.read_bytes())
        self.assertEqual(document["root"], str(self.root))
        self.assertEqual(document["files"], {p: hashlib.sha256(data).hexdigest() for p, data in files})

        local = self.root / "shared" / "notes.txt"
        local.write_bytes(b"keep")
        unchanged = self.root / files[1][0]
        old_inode = unchanged.stat().st_ino
        os.utime(unchanged, ns=(1_000_000_000, 2_000_000_000))
        local_stat = local.stat()
        changed = self.root / name
        changed.chmod(0o640)
        files[0] = (name, b"new frame")
        self.assertEqual(self.publish(files), {"added": 0, "updated": 1, "unchanged": len(files) - 1})
        self.assertEqual(changed.read_bytes(), b"new frame")
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(changed.stat().st_mode), 0o640)
        self.assertEqual(unchanged.stat().st_ino, old_inode)
        self.assertEqual(unchanged.stat().st_mtime_ns, 2_000_000_000)
        self.assertEqual(local.stat().st_ino, local_stat.st_ino)
        self.assertEqual(local.stat().st_mtime_ns, local_stat.st_mtime_ns)
        self.assertEqual(local.read_bytes(), b"keep")

        receipt_stat = self.receipt.stat()
        with patch.object(edition, "_stage", side_effect=AssertionError("idempotent publish wrote output")):
            self.assertEqual(
                self.publish(reversed(files)), {"added": 0, "updated": 0, "unchanged": len(files)}
            )
        self.assertEqual(self.receipt.stat().st_ino, receipt_stat.st_ino)
        self.assertEqual(self.receipt.stat().st_mtime_ns, receipt_stat.st_mtime_ns)

    def test_recreates_a_missing_file_and_refuses_omissions(self):
        files = [("a.png", b"a"), ("sub/b.png", b"b")]
        self.publish(files)
        before = self.receipt.read_bytes()
        missing = self.root / files[1][0]
        missing.unlink()
        missing.parent.rmdir()
        with self.assertRaisesRegex(edition.PublishError, "omits 1 owned file"):
            self.publish([("a.png", b"other")])
        self.assertEqual((self.root / files[0][0]).read_bytes(), b"a")
        self.assertFalse(missing.exists())
        self.assertEqual(self.receipt.read_bytes(), before)
        self.assertEqual(self.publish(files), {"added": 1, "updated": 0, "unchanged": 1})
        self.assertEqual(missing.read_bytes(), b"b")

    def test_refuses_local_edits_and_unowned_files_before_writing(self):
        self.publish([("a.png", b"first"), ("b.png", b"second")])
        target = self.root / "b.png"
        target.write_bytes(b"local edit")
        receipt = self.receipt.read_bytes()
        with self.assertRaisesRegex(edition.PublishError, "locally edited"):
            self.publish([("a.png", b"new first"), ("fresh.png", b"fresh"), ("b.png", b"local edit")])
        self.assertEqual(target.read_bytes(), b"local edit")
        self.assertEqual((self.root / "a.png").read_bytes(), b"first")
        self.assertFalse((self.root / "fresh.png").exists())
        self.assertEqual(self.receipt.read_bytes(), receipt)

        target.write_bytes(b"second")
        local = self.root / "unowned.png"
        local.write_bytes(b"same")
        with self.assertRaisesRegex(edition.PublishError, "unowned"):
            self.publish([("a.png", b"new first"), ("b.png", b"second"), ("unowned.png", b"same")])
        self.assertEqual((self.root / "a.png").read_bytes(), b"first")
        self.assertEqual(local.read_bytes(), b"same")
        self.assertEqual(self.receipt.read_bytes(), receipt)

    def test_refuses_relative_escapes_and_aliases(self):
        for name in ("", "/absolute.png", "../outside", "a/../outside", "./a", "a//b", "a/", "nul\0"):
            with (
                self.subTest(name=name),
                self.assertRaisesRegex(edition.PublishError, "invalid edition path"),
            ):
                self.publish([("first.png", b"first"), (name, b"invalid")])
            self.assertFalse(self.root.exists())
            self.assertFalse(self.receipt.exists())

        for first, second in (
            ("same.png", "same.png"),
            ("Face.png", "face.PNG"),
            ("é.png", "e\u0301.png"),
            ("Folder/left.png", "folder/right.png"),
            ("sub", "sub/file.png"),
        ):
            with (
                self.subTest(first=first, second=second),
                self.assertRaisesRegex(edition.PublishError, "duplicate or conflicting edition path"),
            ):
                self.publish([(first, b"first"), (second, b"second")])
            self.assertFalse(self.root.exists())
            self.assertFalse(self.receipt.exists())

    def test_refuses_existing_aliases_and_preserves_unrelated_tree(self):
        self.root.mkdir()
        (self.root / "Other").mkdir()
        local = self.root / "Other" / "é.png"
        local.write_bytes(b"local")
        for name in ("other/new.png", "Other/e\u0301.png", "Other/É.PNG"):
            with self.subTest(name=name), self.assertRaisesRegex(edition.PublishError, "spelling conflict"):
                self.publish([(name, b"invalid")])
            self.assertEqual(list(local.parent.iterdir()), [local])
            self.assertEqual(local.read_bytes(), b"local")
            self.assertFalse(self.receipt.exists())

        self.publish([("new/file.png", b"new")])
        self.assertEqual(local.read_bytes(), b"local")

    def test_refuses_symlinks_in_managed_paths(self):
        outside = self.base / "outside"
        outside.mkdir()
        try:
            self.root.symlink_to(outside, target_is_directory=True)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaisesRegex(edition.PublishError, "symlink"):
            self.publish([("file.png", b"no")])
        self.root.unlink()
        self.root.mkdir()

        link = self.root / "alias"
        link.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(edition.PublishError, "symlink"):
            self.publish([("alias/file.png", b"no")])
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse(self.receipt.exists())

        self.publish([("file.png", b"real")])
        (self.root / "file.png").unlink()
        (self.root / "file.png").symlink_to(outside / "missing.png")
        with self.assertRaisesRegex(edition.PublishError, "symlink"):
            self.publish([("file.png", b"real")])
        self.receipt.unlink()
        self.receipt.symlink_to(outside / "missing.json")
        with self.assertRaisesRegex(edition.PublishError, "symlink"):
            self.publish([("other.png", b"no")])
        self.assertEqual(list(outside.iterdir()), [])

    def test_refuses_wrong_or_malformed_receipts(self):
        self.publish([("owned.png", b"original")])
        valid = json.loads(self.receipt.read_bytes())
        invalid = (
            b"{",
            b'{"version":1,"version":1}',
            json.dumps({**valid, "version": True}).encode(),
            json.dumps({**valid, "files": {"../escape": "a" * 64}}).encode(),
            json.dumps({**valid, "files": {"owned.png": "bad digest"}}).encode(),
            json.dumps({**valid, "files": {"owned.png": "a" * 64, "Owned.PNG": "b" * 64}}).encode(),
        )
        for payload in invalid:
            self.receipt.write_bytes(payload)
            with (
                self.subTest(payload=payload),
                self.assertRaisesRegex(edition.PublishError, "invalid edition receipt"),
            ):
                self.publish([("owned.png", b"change")])
            self.assertEqual(self.receipt.read_bytes(), payload)
            self.assertEqual((self.root / "owned.png").read_bytes(), b"original")

        other = self.base / "other root"
        wrong = json.dumps({**valid, "root": str(other)}).encode()
        self.receipt.write_bytes(wrong)
        with self.assertRaisesRegex(edition.PublishError, "belongs to a different root"):
            self.publish([("owned.png", b"change")])
        self.assertEqual(self.receipt.read_bytes(), wrong)
        with self.assertRaisesRegex(edition.PublishError, "must be separate paths"):
            edition.publish(self.root, [("owned.png", b"change")], receipt=self.root / "inside.json")

    def test_detects_changes_while_consuming_the_file_iterator(self):
        self.publish([("held.png", b"existing")])
        before = self.receipt.read_bytes()
        held = self.root / "held.png"

        def files():
            yield "held.png", b"existing"
            held.write_bytes(b"locally changed mid-publish")
            yield "new.png", b"new"

        with self.assertRaisesRegex(edition.PublishError, "changed during publish"):
            self.publish(files())
        self.assertEqual(held.read_bytes(), b"locally changed mid-publish")
        self.assertFalse((self.root / "new.png").exists())
        self.assertEqual(self.receipt.read_bytes(), before)

    def test_failed_update_rolls_back_replaced_and_added_files(self):
        self.publish([("first.png", b"first"), ("last.png", b"last")])
        before = self.receipt.read_bytes()
        first = self.root / "first.png"
        old_inode = first.stat().st_ino
        last = self.root / "last.png"
        real_replace = os.replace

        def replace(source, target):
            if target == last:
                raise OSError("simulated write failure")
            real_replace(source, target)

        with (
            patch.object(edition.os, "replace", side_effect=replace),
            self.assertRaisesRegex(OSError, "simulated write failure"),
        ):
            self.publish([("first.png", b"change"), ("new/sub/added.png", b"new"), ("last.png", b"change")])
        self.assertEqual(first.read_bytes(), b"first")
        self.assertEqual(first.stat().st_ino, old_inode)
        self.assertEqual(last.read_bytes(), b"last")
        self.assertFalse((self.root / "new").exists())
        self.assertEqual(self.receipt.read_bytes(), before)
        self.assertEqual(list(self.base.glob(".wet-pixels-edition-*")), [])

    def test_failed_new_tree_rename_rolls_back_receipt(self):
        files = [("present.png", b"original")]
        with patch.object(edition.os, "rename", side_effect=OSError("simulated rename failure")):
            with self.assertRaisesRegex(OSError, "simulated rename failure"):
                self.publish(files)
        self.assertFalse(self.root.exists())
        self.assertFalse(self.receipt.exists())

        self.publish(files)
        before = self.receipt.read_bytes()
        (self.root / "present.png").unlink()
        self.root.rmdir()
        with patch.object(edition.os, "rename", side_effect=OSError("simulated rename failure")):
            with self.assertRaisesRegex(OSError, "simulated rename failure"):
                self.publish([("present.png", b"updated")])
        self.assertFalse(self.root.exists())
        self.assertEqual(self.receipt.read_bytes(), before)
        self.assertEqual(list(self.base.glob(".wet-pixels-edition-*")), [])
        self.assertEqual(list(self.receipt.parent.glob(".wet-pixels-edition-*")), [])

    def test_failed_receipt_replace_rolls_back_an_existing_tree(self):
        self.publish([("owned.png", b"original")])
        before = self.receipt.read_bytes()
        real_replace = os.replace

        def replace(source, target):
            if target == self.receipt:
                raise OSError("simulated receipt failure")
            real_replace(source, target)

        with (
            patch.object(edition.os, "replace", side_effect=replace),
            self.assertRaisesRegex(OSError, "simulated receipt failure"),
        ):
            self.publish([("owned.png", b"updated"), ("new.png", b"new")])
        self.assertEqual((self.root / "owned.png").read_bytes(), b"original")
        self.assertFalse((self.root / "new.png").exists())
        self.assertEqual(self.receipt.read_bytes(), before)

    def test_concurrent_publishes_use_one_receipt(self):
        files = [("first.png", b"a"), ("last.png", b"b")]
        with ThreadPoolExecutor(max_workers=2) as workers:
            first = workers.submit(self.publish, files)
            second = workers.submit(self.publish, files)
            reports = [first.result(), second.result()]
        self.assertCountEqual(
            reports,
            [{"added": 2, "updated": 0, "unchanged": 0}, {"added": 0, "updated": 0, "unchanged": 2}],
        )

    def test_windows_stat_check_uses_birth_time_when_fstat_ctime_diverges(self):
        base = dict(st_dev=1, st_ino=2, st_mode=stat.S_IFREG | 0o644, st_size=12, st_mtime_ns=200)
        lstat_info = SimpleNamespace(**base, st_ctime_ns=100, st_birthtime_ns=100)
        fstat_info = SimpleNamespace(**base, st_ctime_ns=200, st_birthtime_ns=100)
        replaced_info = SimpleNamespace(**base, st_ctime_ns=200, st_birthtime_ns=150)

        with patch.object(edition.os, "name", "nt"):
            edition._expect(fstat_info, lstat_info, self.receipt)
            with self.assertRaisesRegex(edition.PublishError, "changed during publish"):
                edition._expect(replaced_info, lstat_info, self.receipt)

        with patch.object(edition.os, "name", "posix"):
            with self.assertRaisesRegex(edition.PublishError, "changed during publish"):
                edition._expect(fstat_info, lstat_info, self.receipt)


if __name__ == "__main__":
    unittest.main()

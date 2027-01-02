import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import files
from wet_pixels.vault import _LOCK_FILE, Conflict, canonical, read_json, slug, write_json


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "game.json"

    def test_slugs_are_short_and_portable(self):
        for value in ("a", "actor-01_night", "a" * 63, "com10"):
            self.assertEqual(slug(value), value)
        for value in ("", "Actor", "1hero", "hero.1", "../hero", "a\n", "a" * 64, "aux", "com1", "lpt9"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                slug(value)

    def test_json_is_sorted_utf8_and_pretty_on_disk(self):
        data = {"z": [True, None], "a": "café"}
        self.assertEqual(canonical(data), '{"a":"café","z":[true,null]}'.encode("utf-8"))
        write_json(self.path, data)
        self.assertEqual(
            self.path.read_bytes(),
            '{\n  "a": "café",\n  "z": [\n    true,\n    null\n  ]\n}\n'.encode("utf-8"),
        )
        self.assertEqual(read_json(self.path), data)

    def test_create_and_update_compare_parsed_data(self):
        with self.assertRaises(Conflict):
            write_json(self.path, {}, expected={})
        self.assertFalse(self.path.exists())

        old = {"title": "Game", "active": True}
        write_json(self.path, old, expected=None)
        with self.assertRaises(Conflict):
            write_json(self.path, {}, expected=None)
        self.assertEqual(read_json(self.path), old)

        self.path.write_text('{"title":"Game","active":true}', encoding="utf-8")
        write_json(self.path, ["new"], expected=old)
        with self.assertRaises(Conflict):
            write_json(self.path, ["stale"], expected=old)
        self.assertEqual(read_json(self.path), ["new"])
        write_json(self.path, {"title": "Replacement"})
        self.assertEqual(read_json(self.path), {"title": "Replacement"})

    def test_boolean_and_numeric_values_are_distinct(self):
        write_json(self.path, {"active": True})
        with self.assertRaises(Conflict):
            write_json(self.path, {}, expected={"active": 1})
        self.assertIs(read_json(self.path)["active"], True)

    def test_invalid_json_remains_untouched(self):
        for payload in (
            b'{"nested":{"x":1,"x":2}}',
            b"[NaN]",
            b"Infinity",
            b"-Infinity",
            b"1e999",
            b'{"x":',
            b'"\xff"',
        ):
            with self.subTest(payload=payload):
                self.path.write_bytes(payload)
                with self.assertRaises(ValueError):
                    read_json(self.path)
                with self.assertRaises(ValueError):
                    write_json(self.path, {}, expected={})
                self.assertEqual(self.path.read_bytes(), payload)

    def test_nonfinite_data_is_rejected_before_writing(self):
        write_json(self.path, {"saved": True})
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                canonical([value])
            with self.assertRaises(ValueError):
                write_json(self.path, [value])
        self.assertEqual(read_json(self.path), {"saved": True})

    def test_symlinks_are_refused_even_when_dangling(self):
        source = self.path.with_name("source.json")
        source.write_bytes(b'{"keep":true}')
        try:
            self.path.symlink_to(source)
        except OSError as error:
            if os.name != "nt":
                raise
            self.skipTest(f"symlink creation unavailable: {error}")
        with self.assertRaises(ValueError):
            read_json(self.path)
        with self.assertRaises(ValueError):
            write_json(self.path, {})
        self.assertEqual(source.read_bytes(), b'{"keep":true}')
        source.unlink()
        with self.assertRaises(ValueError):
            write_json(self.path, {}, expected=None)
        self.assertTrue(self.path.is_symlink())

    def test_concurrent_updates_have_one_winner(self):
        saved = {"version": 0}
        write_json(self.path, saved, expected=None)
        start = Barrier(4)

        def update(number):
            start.wait(timeout=5)
            try:
                write_json(self.path, {"version": number}, expected=saved)
            except Conflict:
                return None
            return number

        with ThreadPoolExecutor(max_workers=4) as executor:
            winners = [number for number in executor.map(update, range(1, 5)) if number is not None]
        self.assertEqual(len(winners), 1)
        self.assertEqual(read_json(self.path), {"version": winners[0]})
        self.assertEqual(list(self.path.parent.glob(".wet-pixels-*.tmp")), [])

    def test_publish_removes_windows_write_lock_files(self):
        out = self.path.parent / "published"
        with files.publish(out) as stage:
            write_json(stage / "data.json", {"ok": True}, expected=None)
            nested = stage / "nested"
            nested.mkdir()
            write_json(nested / "child.json", {"nested": True}, expected=None)
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["data.json", "nested"])
        self.assertEqual(sorted(p.name for p in (out / "nested").iterdir()), ["child.json"])
        self.assertEqual(list(out.rglob(_LOCK_FILE)), [])

        simulated = self.path.parent / "simulated-nt"
        windows = SimpleNamespace(name="nt", walk=os.walk, rename=os.rename)
        with patch.object(files, "os", windows):
            with files.publish(simulated) as stage:
                (stage / "keep.json").write_text("{}", encoding="utf-8")
                (stage / _LOCK_FILE).write_bytes(b"")
                nested = stage / "sub"
                nested.mkdir()
                (nested / _LOCK_FILE).write_bytes(b"")
        self.assertEqual(sorted(p.name for p in simulated.iterdir()), ["keep.json", "sub"])
        self.assertEqual(list(simulated.rglob(_LOCK_FILE)), [])

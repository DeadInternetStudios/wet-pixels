"""Validation regressions for editable drawing and retouch records."""

import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels import retouch
from wet_pixels.drawing import Drawing


class RecordTests(unittest.TestCase):
    def test_drawing_load_rejects_null_manifest_fields(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "drawing"
            Drawing(2, 1).save(path)
            manifest = path / "drawing.json"
            valid = json.loads(manifest.read_text(encoding="utf-8"))
            for key in ("pivot", "palette"):
                with self.subTest(field=key):
                    manifest.write_text(json.dumps({**valid, key: None}), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        Drawing.load(path)

    def test_retouch_requires_a_list_of_edits(self):
        base = Drawing(2, 1)
        record = retouch.make(base, base)
        candidate, conflicts = retouch.apply(base, record)
        self.assertEqual(candidate.fingerprint(), base.fingerprint())
        self.assertEqual(conflicts, [])
        for edits in ({}, "", None):
            with self.subTest(edits=edits), self.assertRaisesRegex(ValueError, "edits must be a list"):
                retouch.apply(base, {**record, "edits": edits})

    def test_retouch_rejects_malformed_pixel_lists_and_records(self):
        base = Drawing(2, 1)
        done = deepcopy(base)
        done.cel().dot("#abcdef", (0, 0), (1, 0))
        record = retouch.make(base, done)
        valid = record["edits"][0]
        for pixels in ({}, "", None):
            with self.subTest(pixels=pixels), self.assertRaisesRegex(ValueError, "pixels must be a list"):
                retouch.apply(base, {**record, "edits": [{**valid, "pixels": pixels}]})

        before = base.fingerprint()
        pixels = [valid["pixels"][0], None]
        with self.assertRaisesRegex(ValueError, "Retouch pixels are"):
            retouch.apply(base, {**record, "edits": [{**valid, "pixels": pixels}]})
        self.assertEqual(base.fingerprint(), before)

    def test_retouch_make_rejects_a_missing_edited_cel(self):
        base = Drawing(2, 1, count=2)
        done = deepcopy(base)
        done.layer("ink").images.pop()
        with self.assertRaisesRegex(ValueError, "cel count for ink"):
            retouch.make(base, done)

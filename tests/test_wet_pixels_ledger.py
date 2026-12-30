import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import ledger, vault


def correction(**changes):
    return {
        "scope": "ink",
        "proposed": "ink",
        "part": "tips",
        "at": [16, 27],
        "before": "#bf4730",
        "after": "#8d2834",
        "ring": [None, "#bf4730", "#bf4730", None, None, None, None, None],
        **changes,
    }


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "maple.fixes.json"
        self.source = "Maple Source.1"

    def test_reads_version_one_history_without_proposed_scope(self):
        entries = [
            {"id": "fix-0001", "batch": "b-01", "op": "set", **correction(note="stray highlight")},
            {
                "id": "fix-0002",
                "batch": "b-01",
                "op": "set",
                **correction(
                    scope="overlap",
                    over="tips",
                    under="bough",
                    delta=[1, 0],
                    before=None,
                    note="gap by the fork",
                ),
            },
            {"id": "fix-0003", "batch": "b-02", "op": "revert", "target": "fix-0002"},
        ]
        for entry in entries[:2]:
            del entry["proposed"]
        record = {"schema": 1, "source": "maple-source", "entries": entries}
        vault.write_json(self.path, record, expected=None)
        self.assertEqual(ledger.load(self.path), record)
        self.assertEqual(ledger.active(record), entries[:1])

    def test_append_assigns_a_batch_and_preserves_every_scope_and_optional_field(self):
        proposals = [
            correction(context={"near": ["tips"]}),
            correction(scope="overlap", over="tips", under="bough", delta=[1, -2], at=[-1, 8]),
            correction(scope="arrangement", parts=["bough", "tips"], offsets=[[0, 0], [1, -2]]),
            correction(scope="pose", row=0, phase=1, cell=[2, 3], before=None, after=None),
        ]
        saved = ledger.append(self.path, self.source, proposals, expected=None, note="édits")
        labeled = [
            {**entry, "id": f"fix-{number:04d}", "batch": "b-01", "op": "set", "note": "édits"}
            for number, entry in enumerate(proposals, 1)
        ]
        self.assertEqual(saved, {"schema": 1, "source": self.source, "entries": labeled})
        self.assertEqual(ledger.load(self.path), saved)
        self.assertEqual(ledger.active(saved), labeled)
        proposals[0]["context"]["near"].append("bough")
        self.assertEqual(saved["entries"][0]["context"], {"near": ["tips"]})

        later = ledger.append(self.path, self.source, [correction()], expected=saved)
        later["entries"][0]["context"]["near"].clear()
        self.assertEqual(saved["entries"][0]["context"], {"near": ["tips"]})
        self.assertEqual(ledger.load(self.path)["entries"][0]["context"], {"near": ["tips"]})

    def test_revert_appends_to_history_and_skips_already_reverted_batch_entries(self):
        first = ledger.append(self.path, self.source, [correction(), correction()], expected=None)
        second = ledger.append(self.path, self.source, [correction()], expected=first)
        third = ledger.revert(self.path, "fix-0001")
        self.assertEqual(third["entries"][:3], second["entries"])
        self.assertEqual(
            third["entries"][3],
            {
                "id": "fix-0004",
                "batch": "b-03",
                "op": "revert",
                "target": "fix-0001",
            },
        )
        fourth = ledger.revert(self.path, batch="b-01")
        self.assertEqual(fourth["entries"][:4], third["entries"])
        self.assertEqual(
            fourth["entries"][4],
            {
                "id": "fix-0005",
                "batch": "b-04",
                "op": "revert",
                "target": "fix-0002",
            },
        )
        fifth = ledger.append(self.path, self.source, [correction(), correction()], expected=fourth)
        sixth = ledger.revert(self.path, batch="b-05")
        self.assertEqual(sixth["entries"][:7], fifth["entries"])
        self.assertEqual(
            sixth["entries"][7:],
            [
                {"id": "fix-0008", "batch": "b-06", "op": "revert", "target": "fix-0006"},
                {"id": "fix-0009", "batch": "b-06", "op": "revert", "target": "fix-0007"},
            ],
        )
        self.assertEqual(ledger.active(sixth), second["entries"][2:3])
        self.assertEqual(ledger.load(self.path), sixth)

    def test_invalid_revert_leaves_the_file_untouched(self):
        ledger.append(self.path, self.source, [correction()], expected=None)
        ledger.revert(self.path, "fix-0001")
        saved = self.path.read_bytes()
        for request in (
            {},
            {"target": "fix-0001"},
            {"target": "fix-0002"},
            {"target": "fix-0010"},
            {"batch": "b-01"},
            {"batch": "b-10"},
            {"target": "fix-0001", "batch": "b-01"},
        ):
            with self.subTest(request=request), self.assertRaises(ValueError):
                ledger.revert(self.path, **request)
            self.assertEqual(self.path.read_bytes(), saved)

    def test_invalid_proposals_fail_before_writing_any_member_of_the_batch(self):
        initial = ledger.append(self.path, self.source, [correction()], expected=None)
        saved = self.path.read_bytes()
        for changes in (
            {"part": "../tips"},
            {"at": [True, 1]},
            {"ring": [None] * 7},
            {"ring": ["#ffe1"] * 8},
            {"before": "#ff773388"},
            {"after": "white"},
            {"scope": "frame"},
            {"proposed": None},
            {"id": "fix-9999"},
            {"batch": "b-99"},
            {"op": "set"},
            {"replaces": ["fix-0001"]},
            {"replaces": "fix-9912"},
            {"replaces": "fix-0001", "at": [5, 6]},
            {"scope": "overlap"},
            {"scope": "overlap", "over": "tips", "under": "bough", "delta": [1]},
            {"scope": "arrangement", "offsets": [[0, 0], [1, True]]},
            {"scope": "pose", "row": -1, "phase": 0},
            {"scope": "pose", "row": 0, "phase": False},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ledger.append(
                    self.path, self.source, [correction(), correction(**changes)], expected=initial
                )
            self.assertEqual(self.path.read_bytes(), saved)
        for field in ("before", "after", "proposed"):
            proposal = correction()
            del proposal[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                ledger.append(self.path, self.source, [proposal], expected=initial)
            self.assertEqual(self.path.read_bytes(), saved)

    def test_invalid_record_is_rejected_without_rewriting_history(self):
        valid = ledger.append(self.path, self.source, [correction()], expected=None)
        entry = valid["entries"][0]
        revert = {"id": "fix-0002", "batch": "b-02", "op": "revert", "target": "fix-0001"}
        for changes in (
            {"schema": True},
            {"source": "../../maple"},
            {"entries": {}},
            {"entries": [entry, entry]},
            {"entries": [revert, entry]},
            {"entries": [entry, revert, {**revert, "id": "fix-0003"}]},
        ):
            with self.subTest(changes=changes):
                invalid = {**valid, **changes}
                vault.write_json(self.path, invalid)
                saved = self.path.read_bytes()
                with self.assertRaises(ValueError):
                    ledger.load(self.path)
                with self.assertRaises(ValueError):
                    ledger.append(self.path, self.source, [correction()], expected=invalid)
                self.assertEqual(self.path.read_bytes(), saved)

    def test_create_requires_absence_and_append_requires_same_source(self):
        for source in ("", ".", "..", "maples/tips", r"maples\tips"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                ledger.append(self.path, source, [correction()], expected=None)
            self.assertFalse(self.path.exists())
        first = ledger.append(self.path, self.source, [correction()], expected=None)
        with self.assertRaises(vault.Conflict):
            ledger.append(self.path, self.source, [correction()], expected=None)
        with self.assertRaises(ValueError):
            ledger.append(self.path, "other-drawing", [correction()], expected=first)
        self.assertEqual(ledger.load(self.path), first)

    def test_two_writers_using_actual_snapshots_have_one_winner(self):
        first = ledger.append(self.path, self.source, [correction()], expected=None)
        ready = Barrier(2)

        def append(color):
            snapshot = ledger.load(self.path)
            ready.wait(timeout=5)
            try:
                return ledger.append(self.path, self.source, [correction(after=color)], expected=snapshot)
            except vault.Conflict as error:
                return error

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(append, ["#010203", "#030201"]))
        winners = [result for result in results if isinstance(result, dict)]
        conflicts = [result for result in results if isinstance(result, vault.Conflict)]
        self.assertEqual((len(winners), len(conflicts)), (1, 1))
        self.assertEqual(ledger.load(self.path), winners[0])
        self.assertEqual(winners[0]["entries"][:1], first["entries"])

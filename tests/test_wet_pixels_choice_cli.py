"""Exercise the ballot report commands with temporary JSON files."""

import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "pixel.py"
sys.path.insert(0, str(ROOT / "skills" / "pixel" / "scripts"))
from wet_pixels.ballot import plan

PAIRS = [
    {"id": trial_id, "a": "baseline", "b": "revision"}
    for trial_id in ("match", "change", "unresolved", "control")
]
PAIRS[-1]["expected"] = "b"
FINGERPRINTS = {"baseline": "baseline-v1", "revision": "revision-v1"}
FIRST = {"match": "a", "change": "b", "unresolved": "tie", "control": "b"}
SECOND = {"match": "a", "change": "a", "unresolved": "skip", "control": "a"}
NOTE = "  Café sign\n翼 at the corner.\t "


def response(key, choices, note=""):
    answers = []
    for trial in key["trials"]:
        trial_id = trial["id"]
        choice = choices[trial_id]
        if choice in ("a", "b"):
            choice = "left" if trial["left"] == choice else "right"
        answer = {"choice": choice}
        if trial_id == "change" and note:
            answer["note"] = note
        answers.append(answer)
    return {"version": key["version"], "token": key["token"], "answers": answers}


class ChoiceCLITests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.key = plan(PAIRS, seed=2, fingerprints=FINGERPRINTS)
        self.key_path = self.write_json("private key.json", self.key)
        self.first = self.write_json("first.json", response(self.key, FIRST, NOTE))
        self.second = self.write_json("second.json", response(self.key, SECOND, "Keep the baseline."))

    def write_json(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", LAUNCHER, *map(str, args)],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            check=False,
            timeout=15,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.startswith("pixel: "), result.stderr)
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_tally_aggregates_responses_with_verbatim_notes(self):
        report = json.loads(self.run_cli("tally", self.key_path, self.first, self.second))

        self.assertEqual(report["token"], self.key["token"])
        self.assertEqual(report["responses"], 2)
        self.assertEqual(report["counts"], {"a": 3, "b": 1, "tie": 1, "skip": 1})
        self.assertEqual(report["catch"], {"correct": 1, "total": 2})
        self.assertEqual([row["id"] for row in report["trials"]], [row["id"] for row in self.key["trials"]])
        changed = next(row for row in report["trials"] if row["id"] == "change")
        self.assertEqual(
            changed["notes"],
            [
                {"choice": "b", "source": "revision", "note": NOTE},
                {"choice": "a", "source": "baseline", "note": "Keep the baseline."},
            ],
        )

    def test_agree_aligns_reviewer_choices_across_shuffles(self):
        other_key = plan(PAIRS, seed=7, fingerprints=FINGERPRINTS)
        other_path = self.write_json("other key.json", other_key)
        shuffled_second = self.write_json("shuffled second.json", response(other_key, SECOND))
        self.assertNotEqual(
            [row["id"] for row in self.key["trials"]], [row["id"] for row in other_key["trials"]]
        )
        for key, expected_side in ((self.key, "a"), (other_key, "b")):
            self.assertEqual(
                next(row["left"] for row in key["trials"] if row["id"] == "match"), expected_side
            )

        args = ("agree", self.key_path, self.first)
        expected = {
            "version": self.key["version"],
            "token": self.key["token"],
            "matches": 1,
            "compared": 2,
            "differ": ["change"],
            "unresolved": ["unresolved"],
            "catch": {"first": {"correct": 1, "total": 1}, "second": {"correct": 0, "total": 1}},
        }
        self.assertEqual(json.loads(self.run_cli(*args, self.second)), expected)
        self.assertEqual(
            json.loads(self.run_cli(*args, shuffled_second, "--second-key", other_path)),
            {**expected, "second_token": other_key["token"]},
        )
        self.assertIn("Response token", self.run_cli(*args, shuffled_second, status=2))

    def test_rejects_drafts_and_stale_responses_before_writing(self):
        draft = response(self.key, SECOND)
        draft["answers"][0]["choice"] = None
        draft_path = self.write_json("draft.json", draft)
        old_key = plan(PAIRS, seed=2, fingerprints={**FINGERPRINTS, "revision": "revision-v0"})
        stale_path = self.write_json("old response.json", response(old_key, SECOND))
        for command in ("tally", "agree"):
            for path, error in ((draft_path, "Answer 1 choice"), (stale_path, "Response token")):
                with self.subTest(command=command, response=path.name):
                    output = self.root / "unwritten" / f"{command}.json"
                    message = self.run_cli(command, self.key_path, self.first, path, "-o", output, status=2)
                    self.assertIn(error, message)
                    self.assertFalse(output.parent.exists())

    def test_report_outputs_require_fresh_paths(self):
        for command, inputs in (("tally", (self.first,)), ("agree", (self.first, self.second))):
            with self.subTest(command=command):
                args = (command, self.key_path, *inputs)
                output = self.root / "reports" / f"{command}.json"
                stdout = json.loads(self.run_cli(*args))
                self.assertEqual(self.run_cli(*args, "-o", output).strip(), str(output))
                self.assertEqual(json.loads(output.read_text(encoding="utf-8")), stdout)
                for existing in (output, self.key_path, *inputs):
                    before = existing.read_bytes()
                    self.assertIn("already exists", self.run_cli(*args, "-o", existing, status=2))
                    self.assertEqual(existing.read_bytes(), before)

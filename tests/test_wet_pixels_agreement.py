"""Compare responses from reviewers of the same drawings."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.ballot import agreement, plan

FINGERPRINTS = {"study": "original-study", "revision": "original-revision"}


def pair(trial_id, **fields):
    return {"id": trial_id, "a": "study", "b": "revision", **fields}


def response(key, choices):
    answers = []
    for trial in key["trials"]:
        choice = choices[trial["id"]]
        if choice in ("a", "b"):
            choice = "left" if trial["left"] == choice else "right"
        answers.append({"choice": choice, "note": "A review note"})
    return {"version": key["version"], "token": key["token"], "answers": answers}


class AgreementTests(unittest.TestCase):
    def test_compares_both_decisive_choices_in_shuffled_trial_order(self):
        choices = {
            "same-a": ("a", "a"),
            "first-difference": ("a", "b"),
            "tie": ("tie", "a"),
            "same-b": ("b", "b"),
            "second-difference": ("b", "a"),
            "skip": ("b", "skip"),
            "planted-first": ("a", "b"),
            "planted-second": ("b", "skip"),
        }
        pairs = [pair(trial_id) for trial_id in choices]
        pairs[-2]["expected"] = "a"
        pairs[-1]["expected"] = "b"
        key = plan(pairs, seed=2, fingerprints=FINGERPRINTS)
        trial_ids = [trial["id"] for trial in key["trials"]]
        self.assertNotEqual(trial_ids, list(choices))
        first = response(key, {trial_id: picks[0] for trial_id, picks in choices.items()})
        second_choices = {trial_id: picks[1] for trial_id, picks in choices.items()}
        second = response(key, second_choices)
        expected = {
            "version": key["version"],
            "token": key["token"],
            "matches": 2,
            "compared": 4,
            "differ": [trial_id for trial_id in trial_ids if trial_id.endswith("-difference")],
            "unresolved": [trial_id for trial_id in trial_ids if trial_id in ("tie", "skip")],
            "catch": {"first": {"correct": 2, "total": 2}, "second": {"correct": 0, "total": 2}},
        }
        self.assertEqual(agreement(key, first, second), expected)

        second_key = plan(pairs, seed=5, fingerprints=FINGERPRINTS)
        reshuffled_second = response(second_key, second_choices)
        self.assertNotEqual(trial_ids, [trial["id"] for trial in second_key["trials"]])
        self.assertNotEqual(
            {trial["id"]: trial["left"] for trial in key["trials"]},
            {trial["id"]: trial["left"] for trial in second_key["trials"]},
        )
        self.assertNotEqual(second["answers"], reshuffled_second["answers"])

        self.assertEqual(
            agreement(key, first, reshuffled_second, second_key=second_key),
            {**expected, "second_token": second_key["token"]},
        )

    def test_returns_zero_counts_without_shared_decisive_choices(self):
        key = plan([pair("one"), pair("two"), pair("three")], seed=2)
        first = response(key, {"one": "a", "two": "skip", "three": "tie"})
        second = response(key, {"one": "tie", "two": "b", "three": "tie"})
        report = agreement(key, first, second)

        self.assertEqual(report["matches"], 0)
        self.assertEqual(report["compared"], 0)
        self.assertEqual(report["differ"], [])
        self.assertEqual(report["unresolved"], [trial["id"] for trial in key["trials"]])
        self.assertEqual(report, agreement(key, first, second, second_key=dict(key)))

    def test_requires_matching_fingerprints_when_tokens_differ(self):
        pairs = [pair("one"), pair("two"), pair("three")]
        choices = {"one": "a", "two": "b", "three": "a"}
        missing = "both include source fingerprints"
        changed = {**FINGERPRINTS, "revision": "new-drawing"}
        for first_fingerprints, second_fingerprints, error in (
            (None, None, missing),
            (None, FINGERPRINTS, missing),
            (FINGERPRINTS, None, missing),
            (FINGERPRINTS, changed, "fingerprints do not match"),
        ):
            with self.subTest(first=first_fingerprints, second=second_fingerprints):
                key = plan(pairs, seed=2, fingerprints=first_fingerprints)
                second_key = plan(pairs, seed=5, fingerprints=second_fingerprints)
                self.assertNotEqual(key["token"], second_key["token"])
                first = response(key, choices)
                second = response(second_key, choices)
                with self.assertRaisesRegex(ValueError, error):
                    agreement(key, first, second, second_key=second_key)

    def test_rejects_changed_pairs(self):
        pairs = [pair("one", question="Choose a study", expected="a"), pair("two")]
        key = plan(pairs, seed=2, fingerprints=FINGERPRINTS)
        first = response(key, {"one": "a", "two": "b"})
        for changed in (
            pairs[1:],
            [*pairs, pair("three")],
            [pair("renamed", question="Choose a study", expected="a"), pairs[1]],
            [{**pairs[0], "a": "revision", "b": "study"}, pairs[1]],
            [{**pairs[0], "question": "Choose a revision"}, pairs[1]],
            [{**pairs[0], "expected": "b"}, pairs[1]],
            [pair("one", question="Choose a study"), pairs[1]],
        ):
            with self.subTest(pairs=changed):
                second_key = plan(changed, seed=5, fingerprints=FINGERPRINTS)
                second = response(second_key, {trial["id"]: "a" for trial in changed})
                with self.assertRaisesRegex(ValueError, "identical pairs by ID"):
                    agreement(key, first, second, second_key=second_key)

    def test_rejects_an_invalid_response_from_either_reviewer(self):
        key = plan([pair("one")], seed=2)
        valid = response(key, {"one": "a"})

        with self.assertRaisesRegex(ValueError, "Answer 1 choice"):
            agreement(key, {**valid, "answers": [{"choice": "a"}]}, valid)
        with self.assertRaisesRegex(ValueError, "Response token"):
            agreement(key, valid, {**valid, "token": "stale"})

    def test_rejects_a_response_bound_to_the_other_key(self):
        pairs = [pair("one"), pair("two"), pair("three")]
        key = plan(pairs, seed=2, fingerprints=FINGERPRINTS)
        second_key = plan(pairs, seed=5, fingerprints=FINGERPRINTS)
        choices = {"one": "a", "two": "b", "three": "a"}
        first = response(key, choices)
        second = response(second_key, choices)
        with self.assertRaisesRegex(ValueError, "Response token"):
            agreement(key, first, first, second_key=second_key)
        with self.assertRaisesRegex(ValueError, "Response token"):
            agreement(key, second, second, second_key=second_key)
        with self.assertRaisesRegex(ValueError, "Key token"):
            agreement(key, first, second, second_key={**second_key, "token": key["token"]})

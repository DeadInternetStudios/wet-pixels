"""Exercise the private ballot key and public response through JSON."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.ballot import aggregate, plan, public, tally


def pair(index):
    return {"id": f"private-{index}", "a": "study", "b": "revision", "question": f"Prompt {index}"}


class BallotTests(unittest.TestCase):
    def test_round_trip_maps_each_choice_and_preserves_notes(self):
        pairs = [pair(index) for index in range(7)]
        del pairs[0]["question"]
        pairs[4]["expected"] = "a"
        pairs[5]["expected"] = "b"
        pairs[6]["expected"] = "b"
        key = json.loads(json.dumps(plan(pairs, seed=41)))
        trials = key["trials"]
        ballot = public(key)
        self.assertEqual(
            ballot,
            {"version": 1, "token": key["token"], "questions": [trial["question"] for trial in trials]},
        )
        self.assertIn("", ballot["questions"])

        choices = dict(zip((item["id"] for item in pairs), ("a", "b", "tie", "skip", "a", "a", "skip")))
        note = "  Keep the outline\ncrisper on the café sign.\t "
        answers = []
        expected = []
        for trial in trials:
            chosen = choices[trial["id"]]
            shown_choice = chosen
            if chosen in ("a", "b"):
                shown_choice = "left" if trial["left"] == chosen else "right"
            answer = {"choice": shown_choice}
            if chosen != "skip":
                answer["note"] = note
            answers.append(answer)
            row = {
                "id": trial["id"],
                "choice": chosen,
                "source": trial.get(chosen),
                "note": answer.get("note", ""),
            }
            if "expected" in trial:
                row["correct"] = chosen == trial["expected"]
            expected.append(row)

        response = json.loads(json.dumps({"version": 1, "token": ballot["token"], "answers": answers}))
        report = tally(key, response)
        self.assertEqual(report, json.loads(json.dumps(report)))
        self.assertEqual(report["results"], expected)
        self.assertEqual(report["counts"], {"a": 1, "b": 1, "tie": 1, "skip": 1})
        self.assertEqual(report["catch"], {"correct": 1, "total": 3})

    def test_seeded_order_and_orientation_are_balanced(self):
        pairs = [pair(index) for index in range(12)]
        for size in range(1, len(pairs) + 1):
            with self.subTest(size=size):
                key = plan(pairs[:size], seed=2)
                trials = key["trials"]
                self.assertEqual(key, plan(pairs[:size], seed=2))
                self.assertCountEqual([row["id"] for row in trials], [row["id"] for row in pairs[:size]])
                left_a = sum(trial["left"] == "a" for trial in trials)
                self.assertLessEqual(abs(2 * left_a - size), 1)
        self.assertEqual(pairs, [pair(index) for index in range(12)])
        self.assertNotEqual(plan(pairs, seed=2), plan(pairs, seed=3))

    def test_rejects_stale_response_and_rearranged_key(self):
        pairs = [pair(1), pair(2)]
        key = plan(pairs, seed=0)
        response = {"version": 1, "token": key["token"], "answers": [{"choice": "left"}, {"choice": "tie"}]}
        changed = plan([pairs[0], {**pairs[1], "b": "later revision"}], seed=0)
        with self.assertRaisesRegex(ValueError, "Response token"):
            tally(changed, response)
        with self.assertRaisesRegex(ValueError, "Key token"):
            public({**key, "trials": key["trials"][::-1]})

    def test_fingerprints_are_private_and_bound_to_the_token(self):
        pairs = [pair(1), {**pair(2), "a": "baseline.png", "b": "study"}]
        fingerprints = {"study": "one", "revision": "two", "baseline.png": "three"}
        key = plan(pairs, seed=2, fingerprints=fingerprints)
        self.assertEqual(set(key), {"version", "token", "trials", "fingerprints"})
        self.assertEqual(key["fingerprints"], fingerprints)
        self.assertEqual(key, plan(pairs, seed=2, fingerprints=dict(reversed(fingerprints.items()))))
        self.assertEqual(
            public(json.loads(json.dumps(key))),
            {
                "version": 1,
                "token": key["token"],
                "questions": [trial["question"] for trial in key["trials"]],
            },
        )

        fingerprints["revision"] = "updated"
        updated = plan(pairs, seed=2, fingerprints=fingerprints)
        self.assertEqual(key["trials"], updated["trials"])
        self.assertEqual(key["fingerprints"]["revision"], "two")
        response = {"version": 1, "token": key["token"], "answers": [{"choice": "skip"}] * len(pairs)}
        self.assertEqual(tally(key, response)["counts"]["skip"], len(pairs))
        self.assertEqual(aggregate(key, [response])["counts"]["skip"], len(pairs))
        for stale_key in (updated, plan(pairs, seed=2)):
            with self.subTest(fingerprints=stale_key.get("fingerprints")):
                with self.assertRaisesRegex(ValueError, "Response token"):
                    tally(stale_key, response)
                with self.assertRaisesRegex(ValueError, "Response token"):
                    aggregate(stale_key, [response])
        with self.assertRaisesRegex(ValueError, "Key token"):
            public({**key, "fingerprints": fingerprints})
        with self.assertRaisesRegex(ValueError, "Key token"):
            aggregate({field: value for field, value in key.items() if field != "fingerprints"}, [response])

    def test_legacy_token_is_still_valid(self):
        key = {
            "version": 1,
            "token": "1f3b8e605cfe9f98",
            "trials": [{"id": "legacy", "a": "study", "b": "revision", "question": "", "left": "a"}],
        }
        self.assertEqual(public(key), {"version": 1, "token": key["token"], "questions": [""]})
        response = {"version": 1, "token": key["token"], "answers": [{"choice": "left"}]}
        self.assertEqual(tally(key, response)["counts"], {"a": 1, "b": 0, "tie": 0, "skip": 0})
        self.assertEqual(aggregate(key, [response])["counts"], {"a": 1, "b": 0, "tie": 0, "skip": 0})

    def test_rejects_malformed_fingerprint_maps(self):
        pairs = [pair(1)]
        key = plan(pairs, seed=1)
        for malformed in (
            [],
            {"study": "one"},
            {"study": "one", "revision": "two", "unreferenced": "three"},
            {"study": "", "revision": "two"},
            {"study": "\t ", "revision": "two"},
            {"study": 1, "revision": "two"},
        ):
            with self.subTest(fingerprints=malformed):
                with self.assertRaisesRegex(ValueError, "Fingerprint"):
                    plan(pairs, seed=1, fingerprints=malformed)
                with self.assertRaisesRegex(ValueError, "Fingerprint"):
                    public({**key, "fingerprints": malformed})
        with self.assertRaisesRegex(ValueError, "Fingerprint"):
            public({**key, "fingerprints": None})

    def test_aggregate_groups_choices_and_verbatim_notes_by_trial(self):
        sign = {**pair(1), "a": "study/sign.png", "b": "revision/sign.png"}
        stairs = {**pair(2), "a": "study/stairs.png", "b": "revision/stairs.png"}
        catch = {**pair(3), "expected": "b"}
        key = plan([sign, stairs, catch], seed=2)
        note = "  The café outline\nis sharper.\t "
        answers_by_trial = {
            sign["id"]: [("a", note), ("b", note), ("tie", "")],
            stairs["id"]: [("skip", " \t"), ("a", None), ("skip", "")],
            catch["id"]: [("b", None), ("a", None), ("skip", "Can't tell.")],
        }
        responses = []
        for index in range(3):
            answers = []
            for trial in key["trials"]:
                choice, feedback = answers_by_trial[trial["id"]][index]
                if choice in ("a", "b"):
                    choice = "left" if trial["left"] == choice else "right"
                answer = {"choice": choice}
                if feedback is not None:
                    answer["note"] = feedback
                answers.append(answer)
            responses.append({"version": 1, "token": key["token"], "answers": answers})

        expected = {
            sign["id"]: {
                **sign,
                "counts": {"a": 1, "b": 1, "tie": 1, "skip": 0},
                "notes": [
                    {"choice": "a", "source": sign["a"], "note": note},
                    {"choice": "b", "source": sign["b"], "note": note},
                ],
            },
            stairs["id"]: {
                **stairs,
                "counts": {"a": 1, "b": 0, "tie": 0, "skip": 2},
                "notes": [{"choice": "skip", "source": None, "note": " \t"}],
            },
            catch["id"]: {
                **catch,
                "counts": {"a": 1, "b": 1, "tie": 0, "skip": 1},
                "notes": [{"choice": "skip", "source": None, "note": "Can't tell."}],
            },
        }
        report = aggregate(key, responses)
        self.assertEqual(
            report,
            {
                "version": 1,
                "token": key["token"],
                "responses": 3,
                "counts": {"a": 2, "b": 1, "tie": 1, "skip": 2},
                "catch": {"correct": 1, "total": 3},
                "trials": [expected[trial["id"]] for trial in key["trials"]],
            },
        )
        self.assertEqual(report, json.loads(json.dumps(report)))

    def test_aggregate_rejects_invalid_batches_and_validates_every_response(self):
        key = plan([pair(1)], seed=1)
        response = {"version": 1, "token": key["token"], "answers": [{"choice": "left"}]}
        for malformed in (None, response, (response,), []):
            with self.subTest(responses=malformed), self.assertRaisesRegex(ValueError, "Responses"):
                aggregate(key, malformed)
        with self.assertRaisesRegex(ValueError, "Response token"):
            aggregate(key, [response, {**response, "token": "stale"}])
        with self.assertRaisesRegex(ValueError, "Answer 1 note"):
            aggregate(key, [response, {**response, "answers": [{"choice": "skip", "note": 3}]}])

    def test_rejects_malformed_pairs_and_duplicate_ids(self):
        baseline = pair(1)
        for malformed in (None, {}, [], [None], [{"id": "x", "a": "only"}], [baseline, baseline]):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                plan(malformed, seed=1)
        for change in ({"id": " "}, {"b": baseline["a"]}, {"question": None}, {"expected": "left"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan([{**baseline, **change}], seed=1)
        with self.assertRaisesRegex(ValueError, "Seed"):
            plan([baseline], seed=True)

    def test_rejects_malformed_responses(self):
        key = plan([pair(1)], seed=1)
        response = {"version": 1, "token": key["token"], "answers": [{"choice": "left"}]}
        for changes in (
            {"version": True},
            {"version": 2},
            {"answers": []},
            {"answers": {"choice": "left"}},
            {"answers": [None]},
            {"answers": [{"choice": "a"}]},
            {"answers": [{"choice": "skip", "note": 3}]},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                tally(key, {**response, **changes})

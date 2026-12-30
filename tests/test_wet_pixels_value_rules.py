"""Validate authored value rules against logical stage surfaces."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import values


class ValueRuleTests(unittest.TestCase):
    def setUp(self):
        self.scene = {
            "surfaces": [
                {"name": "backdrop", "kind": "wall"},
                {"name": "ground", "kind": "floor"},
                {"name": "courier", "kind": "actor"},
                {"name": "float", "kind": "actor"},
            ],
        }
        self.rule = {"name": "courier over ground", "over": "courier", "under": "ground", "min_stops": 0.6}

    def test_returns_rules_in_order_and_leaves_inputs_intact(self):
        data = {
            "schema": 1,
            "rules": [
                self.rule,
                {"name": "bite marker", "over": "float", "under": "courier", "min_stops": 1},
                {"name": "zero margin", "over": "courier", "under": "backdrop", "min_stops": 0},
            ],
        }
        original_data, original_scene = deepcopy(data), deepcopy(self.scene)

        self.assertEqual(values.rules(data, self.scene), original_data["rules"])
        self.assertEqual(data, original_data)
        self.assertEqual(self.scene, original_scene)

    def test_resolves_rank_members_by_their_logical_names(self):
        self.scene["faces"] = [
            {"source": 0},
            {"source": 1},
            {"name": "@rank-2", "kind": "actor", "members": [2, 3]},
        ]
        member_rule = {**self.rule, "under": "float"}
        self.assertEqual(values.rules({"schema": 1, "rules": [member_rule]}, self.scene), [member_rule])

        for field in ("over", "under"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                values.rules({"schema": 1, "rules": [{**member_rule, field: "@rank-2"}]}, self.scene)

    def test_rejects_malformed_rule_files(self):
        cases = (
            None,
            {"rules": [self.rule]},
            {"schema": 1},
            {"schema": 1, "rules": []},
            {"schema": 1, "rules": self.rule},
            {"schema": 1, "rules": (self.rule,)},
            {"schema": 1, "rules": [self.rule], "extra": True},
        )
        for data in cases:
            with self.subTest(data=data), self.assertRaises(ValueError):
                values.rules(data, self.scene)

        for schema in (True, 1.0, "1", 2):
            with self.subTest(schema=schema), self.assertRaises(ValueError):
                values.rules({"schema": schema, "rules": [self.rule]}, self.scene)

    def test_requires_all_rule_fields_and_rejects_unknown_fields(self):
        for field in self.rule:
            incomplete = self.rule.copy()
            del incomplete[field]
            with self.subTest(missing=field), self.assertRaises(ValueError):
                values.rules({"schema": 1, "rules": [incomplete]}, self.scene)

        for entry in (None, {**self.rule, "extra": True}):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                values.rules({"schema": 1, "rules": [entry]}, self.scene)

    def test_requires_named_rules_and_string_surface_references(self):
        for field, value in (("name", ""), ("name", 17), ("over", ["courier"]), ("under", 1)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                values.rules({"schema": 1, "rules": [{**self.rule, field: value}]}, self.scene)

        duplicate = {**self.rule, "under": "float"}
        with self.assertRaises(ValueError):
            values.rules({"schema": 1, "rules": [self.rule, duplicate]}, self.scene)

    def test_requires_an_actor_over_a_distinct_known_surface(self):
        for over, under in (
            ("absent", "ground"),
            ("courier", "absent"),
            ("ground", "backdrop"),
            ("courier", "courier"),
        ):
            with self.subTest(over=over, under=under), self.assertRaises(ValueError):
                rule = {**self.rule, "over": over, "under": under}
                values.rules({"schema": 1, "rules": [rule]}, self.scene)

    def test_requires_finite_nonnegative_numeric_thresholds(self):
        for threshold in (True, "0.6", None, -0.01, float("nan"), float("inf"), -float("inf")):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                rule = {**self.rule, "min_stops": threshold}
                values.rules({"schema": 1, "rules": [rule]}, self.scene)

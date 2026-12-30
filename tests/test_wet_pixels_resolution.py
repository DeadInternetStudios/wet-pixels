"""Exact per-cell decisions for disputed retouches."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))

from wet_pixels import retouch
from wet_pixels.drawing import Drawing
from wet_pixels.resolution import resolve


class ResolutionTests(unittest.TestCase):
    def setUp(self):
        self.source = Drawing(3, 2, count=2)
        self.source.add_layer("paper", before="ink")
        self.source.cel().dot("#112233", (0, 0), (1, 0))
        self.source.cel("paper", 1).dot("#445566", (0, 0))
        self.edited = deepcopy(self.source)
        self.edited.cel().dot("#102030", (0, 0))
        self.edited.cel().dot(None, (1, 0))
        self.edited.cel().dot("#b85c73", (2, 1))
        self.edited.cel("paper", 1).dot("#aa0011", (0, 0))
        self.record = retouch.make(self.source, self.edited)

        self.base = deepcopy(self.source)
        self.base.cel().dot("#aabbcc00", (0, 0))
        self.base.cel().dot("#aabbcc", (1, 0))
        self.base.cel("paper", 1).dot("#ddeeff", (0, 0), (2, 1))
        _, conflicts = retouch.apply(self.base, self.record)
        by_cell = {(c["layer"], c["frame"], tuple(c["at"])): c for c in conflicts}
        self.choices = [
            {"take": "#A0B1C200", **by_cell["paper", 1, (0, 0)]},
            {"take": "new", **by_cell["ink", 0, (0, 0)]},
            {"take": "artist", **by_cell["ink", 0, (1, 0)]},
        ]

    def test_decisions_preserve_undisputed_edits_and_exact_rgba(self):
        before = self.base.fingerprint()
        record = deepcopy(self.record)
        choices = deepcopy(self.choices)
        result = resolve(self.base, self.record, list(reversed(self.choices)))

        expected = deepcopy(self.base)
        expected.cel().dot(None, (1, 0))
        expected.cel().dot("#b85c73", (2, 1))
        expected.cel("paper", 1).dot("#a0b1c200", (0, 0))
        self.assertEqual(result.fingerprint(), expected.fingerprint())
        self.assertEqual(result.cel().at(0, 0), (170, 187, 204, 0))
        self.assertEqual(result.cel().at(1, 0), (0, 0, 0, 0))
        self.assertEqual(result.cel("paper", 1).at(0, 0), (160, 177, 194, 0))
        result.cel().dot("#ffffff", (0, 0))
        self.assertEqual(self.base.fingerprint(), before)
        self.assertEqual(self.record, record)
        self.assertEqual(self.choices, choices)

    def test_no_decisions_needed_for_an_undisputed_retouch(self):
        self.assertEqual(resolve(self.source, self.record, []).fingerprint(), self.edited.fingerprint())

    def test_missing_duplicate_and_extra_decisions_are_rejected(self):
        first, second, third = self.choices
        for choices in (
            [first, second],
            [first, first, third],
            [first, second, third, {**third, "at": [2, 1]}],
        ):
            with self.subTest(choices=choices), self.assertRaises(ValueError):
                resolve(self.base, self.record, choices)

    def test_changed_basis_invalidates_old_decisions(self):
        self.base.cel().dot("#f1e2d3", (0, 0))
        with self.assertRaises(ValueError):
            resolve(self.base, self.record, self.choices)

    def test_every_field_must_match_the_conflict(self):
        first, second, third = self.choices
        for change in (
            {"frame": True},
            {"frame": 1.0},
            {"layer": "ink"},
            {"at": [False, 0]},
            {"at": (0, 0)},
            {"under": "#445566ff"},
            {"new": "#DDEEFF"},
            {"artist": "#aa001100"},
            {"extra": False},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                resolve(self.base, self.record, [{**first, **change}, second, third])

    def test_rejects_malformed_decisions_and_take_values(self):
        first, second, third = self.choices
        for choices in (first, tuple(self.choices), [None, second, third]):
            with self.subTest(choices=choices), self.assertRaises(ValueError):
                resolve(self.base, self.record, choices)
        for field in ("take", "under"):
            incomplete = {key: value for key, value in first.items() if key != field}
            with self.subTest(missing=field), self.assertRaises(ValueError):
                resolve(self.base, self.record, [incomplete, second, third])
        for take in (None, True, [0, 0, 0, 0], "black", "#fff", "123456", "#112233gg"):
            with self.subTest(take=take), self.assertRaises(ValueError):
                resolve(self.base, self.record, [{**first, "take": take}, second, third])

    def test_accepts_explicit_hex_without_alpha(self):
        first, second, third = self.choices
        result = resolve(self.base, self.record, [{**first, "take": "#DEADBE"}, second, third])
        self.assertEqual(result.cel("paper", 1).at(0, 0), (222, 173, 190, 255))

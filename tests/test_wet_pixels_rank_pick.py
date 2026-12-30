"""Trace ranked stage pixels back to their logical actors and source drawings."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, explain


class RankPickTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def save_still(self, source, color, *pixels):
        drawing = Drawing(5, 4)
        drawing.cel().dot(color, *pixels)
        drawing.save(self.root / source)

    def plan(self, actors, **settings):
        path = self.root / "stage.json"
        plan = {"size": [40, 40], "horizon": 10, "ranks": True, "actors": actors, **settings}
        path.write_text(json.dumps(plan), encoding="utf-8")
        return path

    def test_flattened_still_resolves_the_visible_original_layer(self):
        drawing = Drawing(5, 4)
        drawing.cel().dot("#526d4a", (1, 1), (2, 1))
        drawing.add_layer("detail")
        drawing.cel("detail").dot("#cc823e", (1, 1), (3, 1))
        drawing.save(self.root / "layered")
        plan = self.plan(
            [
                {"name": "left", "source": "layered", "at": [12, 30]},
                {"name": "right", "source": "layered", "at": [24, 30]},
            ]
        )

        for x, part, color in ((11, "detail", "#cc823e"), (12, "ink", "#526d4a")):
            with self.subTest(part=part):
                info = explain.trace(plan, x, 27, light=False)
                self.assertEqual(info["actor"], "left")
                self.assertEqual(info["file"], f"layered/layers/{part}/0000.png")
                self.assertEqual(info["part"], part)
                self.assertEqual(info["source"], [x - 10, 1])
                self.assertEqual(info["ink"], color)

    def test_mirrored_rank_member_resolves_the_unmirrored_source_coordinate(self):
        self.save_still("motif", "#526d4a", (0, 2))
        plan = self.plan(
            [
                {"name": "normal", "source": "motif", "at": [24, 30]},
                {"name": "mirrored", "source": "motif", "at": [14, 30], "flip": True},
            ]
        )

        info = explain.trace(plan, 15, 28, light=False)
        self.assertEqual((info["actor"], info["source"]), ("mirrored", [0, 2]))
        self.assertEqual(info["file"], "motif/layers/ink/0000.png")
        self.assertTrue(info["flipped"])

    def test_snapped_overlap_follows_plan_order_at_the_same_screen_position(self):
        self.save_still("near", "#526d4a", (2, 1))
        self.save_still("far", "#cc823e", (1, 1))
        actors = [
            {"name": "near", "source": "near", "at": [12, 32], "lift": 2},
            {"name": "far", "source": "far", "at": [13, 30]},
        ]

        separate = explain.trace(self.plan(actors), 12, 27, light=False)
        self.assertEqual(separate["actor"], "near")
        snapped = explain.trace(self.plan(actors, rank_snap=1), 12, 27, light=False)
        self.assertEqual(
            (snapped["actor"], snapped["source"], snapped["paint"]), ("far", [1, 1], "#cc823e")
        )

    def test_rank_opt_out_keeps_the_actor_individually_addressable(self):
        self.save_still("fern", "#526d4a", (1, 1))
        self.save_still("pot", "#cc823e", (1, 1))
        plan = self.plan(
            [
                {"name": "left", "source": "fern", "at": [12, 30]},
                {"name": "right", "source": "fern", "at": [24, 30]},
                {"name": "movable", "source": "pot", "at": [12, 30], "rank": False},
            ]
        )

        info = explain.trace(plan, 11, 27, light=False)
        self.assertEqual((info["actor"], info["face"]), ("movable", 4))
        self.assertEqual((info["file"], info["source"]), ("pot/layers/ink/0000.png", [1, 1]))

"""Depth ranks preserve paint order and placement while sharing a page."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import stage_ranks


def plant(left, *, depth=65, lift=0, scale=1, **settings):
    return {
        "name": f"plant-{left}-{depth}",
        "kind": "actor",
        "left": left,
        "depth": depth,
        "lift": lift,
        "cell": [10, 8],
        "span": [10 * scale, 8 * scale],
        "scale": scale,
        "flip": False,
        "casts": True,
        "score": {"schema": 1},
        **settings,
    }


class RankGroups(unittest.TestCase):
    def test_unsigned_bank_keeps_room_for_both_pivot_positions(self):
        faces = [plant(20, pivot=[2, 8], wind={"signed": False})]
        rank = stage_ranks.group(faces)[0]
        self.assertEqual((rank["left"], rank["cell"][0]), (14, 16))
        self.assertEqual(rank["origins"], [[6, 0]])
        faces[0].update(flip=True)
        rank = stage_ranks.group(faces)[0]
        self.assertEqual((rank["left"], rank["cell"][0]), (20, 16))
        self.assertEqual(rank["origins"], [[0, 0]])

    def assert_members(self, ranks, expected):
        self.assertCountEqual([rank["members"] for rank in ranks], expected)

    def assert_screen_positions(self, faces, ranks, snap):
        for rank in ranks:
            scale = rank["scale"]
            rank_top = rank["depth"] - rank["lift"] - rank["span"][1]
            for index, (x, y) in zip(rank["members"], rank["origins"], strict=True):
                actor = faces[index]
                actor_top = actor["depth"] - actor["lift"] - actor["span"][1]
                origin = (rank["left"] + scale * x, rank_top + scale * y)
                self.assertEqual(origin, (actor["left"], actor_top))
                self.assertEqual(scale, actor["scale"])
                self.assertLessEqual(abs(rank["depth"] - actor["depth"]), snap)

    def test_native_origins_follow_plan_paint_order(self):
        faces = [plant(20, lift=4, scale=2), plant(-4, scale=2, flip=True), plant(8, lift=2, scale=2)]
        ranks = stage_ranks.group(faces)
        self.assert_members(ranks, [[0, 1, 2]])
        rank = ranks[0]
        self.assertEqual([rank[key] for key in ("left", "depth", "lift", "scale")], [-4, 65, 0, 2])
        self.assertEqual(rank["span"], [44, 20])
        self.assertEqual(rank["cell"], [22, 10])
        self.assertEqual(rank["origins"], [[12, 0], [0, 2], [6, 1]])

    def test_a_gap_over_64_stage_pixels_splits_the_rank(self):
        faces = [plant(170, scale=2), plant(0, scale=2), plant(84, scale=2)]
        self.assert_members(stage_ranks.group(faces), [[1, 2], [0]])

    def test_horizontal_gaps_follow_stage_positions_even_out_of_plan_order(self):
        faces = [plant(0), plant(148), plant(74)]
        self.assert_members(stage_ranks.group(faces), [[0, 1, 2]])

    def test_page_width_is_measured_in_native_texels(self):
        for left, expected in ((16, [[0, 1]]), (18, [[0], [1]])):
            with self.subTest(left=left):
                ranks = stage_ranks.group([plant(0, scale=2), plant(left, scale=2)], width=18)
                self.assert_members(ranks, expected)
                self.assertTrue(all(rank["cell"][0] <= 18 for rank in ranks))

    def test_members_must_share_scale_casts_and_snow_catch(self):
        for settings in ({"scale": 2}, {"casts": False}, {"snow_catch": 0.3}):
            with self.subTest(settings=settings):
                faces = [plant(0), plant(8, **settings)]
                self.assert_members(stage_ranks.group(faces), [[0], [1]])

    def test_scaled_positions_must_share_both_grid_offsets(self):
        for left, lift in ((9, 0), (8, 1)):
            with self.subTest(left=left, lift=lift):
                faces = [plant(0, scale=2), plant(left, lift=lift, scale=2)]
                self.assert_members(stage_ranks.group(faces), [[0], [1]])

    def test_only_eligible_actors_join(self):
        baked = plant(8)
        del baked["score"]
        disqualified = (
            plant(8, kind="floor"),
            baked,
            plant(8, rank=False),
            plant(8, attach={"actor": "plant-0-65", "socket": "tip", "depth": -1}),
            plant(8, drift={"rest_frame": 0, "fall_speed": 20, "wind_gain": 1}),
            plant(8, footsteps=["sole"]),
            plant(8, fabric={"strength": 1}),
            plant(8, drape={"pin": 1}),
        )
        for actor in disqualified:
            with self.subTest(actor=actor):
                self.assert_members(stage_ranks.group([plant(0), actor]), [[0]])

    def test_only_overlapping_same_depth_nonmembers_interrupt_paint_order(self):
        for left, depth, expected in ((14, 65, [[0], [2]]), (100, 65, [[0, 2]]), (14, 66, [[0, 2]])):
            with self.subTest(left=left, depth=depth):
                faces = [plant(10), plant(left, depth=depth, rank=False), plant(12)]
                self.assert_members(stage_ranks.group(faces), expected)

    def test_snap_limits_depth_shift_and_preserves_screen_positions(self):
        cases = (
            (0, 1, [[0], [1]]),
            (1, 1, [[0, 1]]),
            (1, 3, [[0], [1]]),
            (2, 3, [[0, 1]]),
            (2, 5, [[0], [1]]),
        )
        for snap, spread, expected in cases:
            with self.subTest(snap=snap, spread=spread):
                faces = [plant(0, lift=2, scale=2), plant(8, depth=65 + spread, lift=4 + spread, scale=2)]
                ranks = stage_ranks.group(faces, snap=snap)
                self.assert_members(ranks, expected)
                self.assert_screen_positions(faces, ranks, snap)

    def test_snap_does_not_chain_rows_beyond_the_displacement_limit(self):
        faces = [plant(8 * index, depth=depth) for index, depth in enumerate((65, 67, 69, 71))]
        ranks = stage_ranks.group(faces, snap=2)
        self.assertCountEqual([index for rank in ranks for index in rank["members"]], [0, 1, 2, 3])
        self.assertGreater(len(ranks), 1)
        self.assert_screen_positions(faces, ranks, 2)

"""Compile opt-in depth ranks through the stage builder."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage, stage_preview
from wet_pixels.vault import read_json


def solid(name, x, depth, **settings):
    return {"name": name, "at": [x, depth], "color": "#52734b", **settings}


def field(count, depths):
    return [
        solid(f"plant-{i + 1}", 8 + 2 * (i // len(depths)), depths[i % len(depths)]) for i in range(count)
    ]


class RankPlanTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def build(self, actors, folder="stage", **settings):
        dest = self.root / folder
        plan = {"size": [272, 96], "horizon": 24, "actors": actors, **settings}
        report = stage.build(plan, dest, root=self.root, godot=False)
        return read_json(dest / "stage.json"), report

    def test_four_rows_keep_original_actor_indices(self):
        actors = field(120, (36, 44, 52, 60))
        scene, report = self.build(actors, ranks=True)
        self.assertEqual(len(scene["surfaces"]), 122)
        self.assertEqual([face["name"] for face in scene["surfaces"][:2]], ["backdrop", "ground"])
        names = [actor["name"] for actor in actors]
        self.assertEqual([face["name"] for face in scene["surfaces"][2:]], names)
        self.assertEqual([actor["name"] for actor in report["actors"]], names)
        self.assertEqual(len(scene["faces"]), 6)
        self.assertCountEqual(
            [face["members"] for face in scene["faces"] if "members" in face],
            [list(range(2 + row, 122, 4)) for row in range(4)],
        )
        self.assertEqual(len(scene["spares"]), 2)
        score = scene["surfaces"][2]["score"]
        self.assertEqual(len(score["parts"]), 1)
        self.assertEqual(score["pose"], [0])
        summary = report["ranks"]
        self.assertEqual((summary["count"], summary["actors"], summary["surfaces"]), (4, 120, 6))
        self.assertGreaterEqual(summary["estimated_ms"], 0)
        self.assertEqual(summary["adjustments"], [])

    def test_instances_share_the_same_ink_but_keep_their_own_materials_and_colors(self):
        drawing = Drawing(5, 6)
        drawing.cel().dot("#52734b", (2, 4), (3, 4))
        drawing.save(self.root / "sprout")
        actors = [{"name": f"plant-{i}", "at": [20 + i, 48], "source": "sprout"} for i in range(5)]
        actors[1]["flip"] = True
        actors[2]["material"] = "wood"
        actors[3]["swap"] = {"#52734b": "#334455"}
        actors[4]["rank"] = False
        scene, _ = self.build(actors, ranks=True)
        parts = [a["score"]["parts"][0] for a in scene["surfaces"][2:6]]
        for field in ("uv", "ident"):
            self.assertEqual(parts[0][field], parts[1][field])
            self.assertNotEqual(parts[0][field], parts[2][field])
            self.assertNotEqual(parts[0][field], parts[3][field])
        self.assertNotIn("score", scene["surfaces"][6])

    def test_loose_png_keeps_inferred_or_explicit_contact_in_a_rank(self):
        image = Image.new("RGBA", (7, 11))
        image.putpixel((5, 6), (83, 91, 137, 255))
        image.save(self.root / "padded.png")
        actors = [
            {"source": "padded.png", "at": [36, 44], "scale": 2, "flip": True},
            {"source": "padded.png", "at": [60, 44], "pivot": [4, 9]},
        ]
        baked, _ = self.build(actors)
        ranked, _ = self.build(actors, "ranks", ranks=True)
        for i, pivot in enumerate(([3, 7], [4, 9]), 2):
            with self.subTest(pivot=pivot):
                self.assertEqual(ranked["surfaces"][i]["pivot"], pivot)
                for key in ("cell", "left", "depth", "lift", "span"):
                    self.assertEqual(ranked["surfaces"][i][key], baked["surfaces"][i][key])

    def test_dense_hold_boundaries_allow_a_ten_second_native_review(self):
        from tools.bench_stage import rank_fixture

        plan = rank_fixture(self.root, 120)
        atlas = stage.Atlas()
        scene = stage.prepare(plan, self.root, atlas)
        self.assertEqual(len(atlas.parts), 2)
        times, holds = stage_preview.exposures(scene, 15, 10000, 60)
        self.assertEqual(times, [15 + round(i * 1000 / 60) for i in range(600)])
        self.assertEqual(sum(holds), 10000)
        self.assertTrue(all(h in (16, 17) for h in holds))
        with self.assertRaisesRegex(ValueError, "8192"):
            stage_preview.exposures(scene, 15, 200000, 60)

    def test_ranked_actor_limit_is_independent_of_lighting_limit(self):
        actors = field(513, (36, 44, 52, 60))
        scene, _ = self.build(actors[:512], ranks=True)
        self.assertEqual(len(scene["surfaces"]), 514)
        self.assertEqual(len(scene["faces"]), 6)
        with self.assertRaisesRegex(ValueError, r"512.*actors?|actors?.*512"):
            self.build(actors, "too-many-actors", ranks=True)

    def test_reserved_spares_count_toward_the_lighting_limit(self):
        actors = field(60, range(36, 66))
        scene, _ = self.build([actor for actor in actors if actor["at"][1] < 64], ranks=True)
        self.assertEqual(len(scene["faces"]) + len(scene["spares"]), 32)
        with self.assertRaisesRegex(ValueError, r"32"):
            self.build([actor for actor in actors if actor["at"][1] < 65], "too-many-surfaces", ranks=True)
        scene, _ = self.build(actors, "no-spares", ranks=True, spare_surfaces=0)
        self.assertEqual(len(scene["faces"]), 32)
        self.assertFalse(scene.get("spares"))

    def test_distinct_depth_failure_suggests_rank_snap(self):
        actors = field(120, range(36, 73))
        with self.assertRaises(ValueError) as error:
            self.build(actors, ranks=True)
        self.assertRegex(str(error.exception), r"\b37\b")
        self.assertIn("rank_snap", str(error.exception))
        scene, _ = self.build(actors, "snapped", ranks=True, rank_snap=2)
        self.assertLessEqual(len(scene["faces"]) + len(scene["spares"]), 32)
        self.assertEqual(len(scene["surfaces"]), 122)

    def test_ranks_are_opt_in_and_respect_actor_exclusions(self):
        actors = [solid("left", 8, 48), solid("right", 12, 48)]
        default, _ = self.build(actors)
        disabled, _ = self.build(actors, "disabled", ranks=False)
        self.assertEqual(default, disabled)
        self.assertNotIn("faces", disabled)

        actors += [solid("movable", 16, 48, rank=False), solid("baked", 20, 48, compose="never")]
        scene, report = self.build(actors, "enabled", ranks=True)
        self.assertEqual([face["members"] for face in scene["faces"] if "members" in face], [[2, 3]])
        self.assertEqual(len(scene["faces"]), 5)
        self.assertEqual(report["ranks"]["actors"], 2)
        self.assertNotIn("score", scene["surfaces"][5])

    def test_rank_planning_preserves_named_clip_counts(self):
        action = Drawing(4, 4)
        action.cel().image.putpixel((1, 3), (82, 115, 75, 255))
        action.insert(1, copy_from=0)
        action.cel(i=1).image.putpixel((2, 3), (97, 130, 81, 255))
        action.save(self.root / "action")
        actors = field(2, (48,))
        actors.append(
            {
                "name": "clip-actor",
                "at": [16, 48],
                "clips": {"idle": {"color": "#52734b"}, "action": {"source": "action"}},
                "initial": "action",
            }
        )
        scene, report = self.build(actors, ranks=True)
        clip = scene["surfaces"][4]
        self.assertEqual([face["members"] for face in scene["faces"] if "members" in face], [[2, 3]])
        self.assertEqual(clip["initial"], "action")
        self.assertEqual(len(clip["frames"]), 3)
        self.assertEqual(clip["clips"]["idle"]["first"], 0)
        self.assertEqual(clip["clips"]["action"]["first"], 1)
        self.assertEqual(clip["clips"]["idle"]["count"], 1)
        self.assertEqual(clip["clips"]["action"]["count"], 2)
        self.assertEqual(report["actors"][2]["clips"], clip["clips"])

    def test_compose_budget_doubles_the_back_rank_hold_at_build_time(self):
        drawing = Drawing(8, 8, pivot=(4, 8))
        drawing.cel().image.putpixel((4, 7), (82, 115, 75, 255))
        tip = drawing.add_layer("tip", "paint")
        tip.images[0].putpixel((4, 6), (97, 130, 81, 255))
        drawing.frames[0].sockets = {"tip": (4, 6)}
        drawing.save(self.root / "cel")
        tracks = {"tracks": {"tip": [[0, 0], [1, 0]]}, "levels": 1, "sockets": {"tip": "tip"}}
        (self.root / "tracks.json").write_text(json.dumps(tracks), encoding="utf-8")
        actors = [
            {"name": name, "at": at, "source": "cel", "motion": "tracks.json", "ms": 20}
            for name, at in (
                ("near-right", [40, 60]),
                ("far-right", [40, 40]),
                ("near-left", [16, 60]),
                ("far-left", [16, 40]),
            )
        ]
        baseline, original = self.build(actors, ranks=True)
        scene, report = self.build(actors, "budget", ranks=True, compose_budget_ms=0.05)
        again, repeated = self.build(actors, "repeat", ranks=True, compose_budget_ms=0.05)
        self.assertEqual(again, scene)
        self.assertEqual(repeated["ranks"], report["ranks"])
        self.assertGreater(original["ranks"]["estimated_ms"], 0.05)
        self.assertLessEqual(report["ranks"]["estimated_ms"], 0.05)
        self.assertEqual(len(report["ranks"]["adjustments"]), 1)
        self.assertCountEqual(
            [face["members"] for face in scene["faces"] if "members" in face], [[2, 4], [3, 5]]
        )
        for before, after, actor in zip(baseline["surfaces"][2:], scene["surfaces"][2:], report["actors"]):
            with self.subTest(actor=before["name"]):
                self.assertEqual(after["name"], before["name"])
                factor = 2 if before["depth"] == 40 else 1
                self.assertEqual(after["score"]["hold_ms"], factor * before["score"]["hold_ms"])
                self.assertEqual(after["score"]["pose"], before["score"]["pose"])
                self.assertEqual(after["score"]["offsets"], before["score"]["offsets"])
                self.assertEqual(after["frames"], [{**f, "ms": factor * f["ms"]} for f in before["frames"]])
                self.assertEqual(after["wind"]["period_ms"], factor * before["wind"]["period_ms"])
                self.assertEqual(actor["duration_ms"], after["wind"]["period_ms"])

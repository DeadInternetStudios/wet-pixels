"""Use one reviewed correction across an exact crop, preserving the original drawing."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, explain, fixes, ledger, stage, stage_preview
from wet_pixels.vault import read_json, write_json


class SharedCorrections(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.source = self.root / "walk"
        self.edits = self.root / "walk.fixes.json"
        doc = Drawing(9, 8, count=4, pivot=(4, 8))
        layer = doc.add_layer("head")
        for i, x in enumerate([2, 4, 1, 2]):
            layer.images[i].paste((104, 51, 26, 255), (x, 1, x + 3, 4))
            doc.frames[i].ms = 80 + i * 10
        layer.images[2].putpixel((3, 3), (170, 140, 27, 255))
        doc.save(self.source)
        self.original = doc.fingerprint()
        self.actor = {"name": "a", "source": "walk", "at": [15, 30], "fixes": self.edits.name}

    def correct(self):
        image = Drawing.load(self.source).flatten(1)
        image.putpixel((5, 2), (10, 227, 94, 255))
        image.save(self.root / "edited.png")
        folder = self.root / "changes"
        proposal = fixes.propose(self.source, None, 1, self.root / "edited.png", folder)
        self.assertEqual(proposal["groups"][0]["reach"], {"ink": 3})
        self.assertFalse(self.edits.exists())
        fixes.accept(folder, self.edits, [], "tested change")

    def build(self, mode, name, *, allow_stale=False):
        target = self.root / name
        actor = {**self.actor, "compose": mode}
        plan = {"size": [40, 40], "horizon": 12, "actors": [actor]}
        write_json(self.root / (name + ".json"), plan)
        report = stage.build(plan, target, root=self.root, godot=False, allow_stale=allow_stale)
        face = read_json(target / "stage.json")["surfaces"][2]
        with Image.open(target / "paint.png") as atlas:
            pictures = [stage_preview.texture(face, f, atlas) for f in face["frames"]]
        return pictures, report

    def test_exact_crop_ink_reaches_matches_and_reverts_on_both_paths(self):
        self.correct()
        composed, report = self.build("require", "composed")
        baked, _ = self.build("never", "baked")
        self.assertEqual(report["actors"][0]["fixes"], ["fix-0001"])
        for i, x in enumerate((3, 5, 2, 3)):
            self.assertEqual(composed[i].tobytes(), baked[i].tobytes())
            expected = (104, 51, 26, 255) if i == 2 else (10, 227, 94, 255)
            self.assertEqual(composed[i].getpixel((x, 2)), expected)
        info = explain.trace(self.root / "composed.json", 16, 24, ms=80, light=False)
        self.assertEqual((info["part"], info["source"], info["fixes"]), ("head", [5, 2], ["fix-0001"]))
        self.assertTrue(info["file"].endswith("head/0001.png"))
        self.assertEqual(info["uses"], 3)
        ledger.revert(self.edits, "fix-0001")
        reverted, _ = self.build("require", "reverted")
        original = Drawing.load(self.source)
        self.assertEqual(original.fingerprint(), self.original)
        self.assertEqual(
            [im.tobytes() for im in reverted], [original.flatten(i).tobytes() for i in range(4)]
        )

    def test_reverting_a_replaced_edit_preserves_the_newer_ink_and_guard(self):
        self.correct()
        _, score = fixes.load(self.source, None, self.edits)
        image = fixes.picture(score, 0)[0]
        blue = (15, 75, 190, 255)
        image.putpixel((3, 2), blue)
        path = self.root / "again.png"
        image.save(path)
        folder = self.root / "again"
        fixes.propose(self.source, None, 0, path, folder, fixes=self.edits)
        report = fixes.accept(folder, self.edits, [], "")
        self.assertIn("fix-0001", report["warnings"][0])
        earlier = ledger.load(self.edits)["entries"]
        record = ledger.revert(self.edits, batch="b-01")
        self.assertEqual(record["entries"][:2], earlier)
        images, result = self.build("require", "updated")
        self.assertEqual(result["actors"][0]["fixes"], ["fix-0002"])
        self.assertEqual(images[0].getpixel((3, 2)), blue)
        self.assertEqual(images[1].getpixel((5, 2)), blue)

    def test_reach_is_limited_to_the_reviewed_drawing_across_named_clips(self):
        self.correct()
        Drawing.load(self.source).save(self.root / "other")
        del self.actor["source"]
        self.actor["clips"] = {
            "first": {"source": "other"},
            "second": {"source": "walk"},
            "third": {"source": "walk"},
        }
        for mode in ("require", "never"):
            images, _ = self.build(mode, mode)
            self.assertEqual(images[1].getpixel((5, 2)), (104, 51, 26, 255))
            for i in [5, 9]:
                self.assertEqual(images[i].getpixel((5, 2)), (10, 227, 94, 255))
        info = explain.trace(self.root / "require.json", 16, 24, ms=80, light=False)
        self.assertEqual(info["fixes"], [])

    def test_reject_ambiguous_source_basenames(self):
        self.correct()
        Drawing.load(self.source).save(self.root / "other/walk")
        del self.actor["source"]
        self.actor["clips"] = {"first": {"source": "walk"}, "second": {"source": "other/walk"}}
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.build("require", "double")

    def test_repainted_crop_is_never_guessed(self):
        self.correct()
        for item in (self.source / "layers/head").glob("*.png"):
            with Image.open(item) as image:
                updated = image.copy()
            updated.putpixel((0, 0), (200, 30, 60, 255))
            updated.save(item)
        with self.assertRaisesRegex(ValueError, "fix-0001"):
            self.build("auto", "strict")
        self.assertFalse((self.root / "strict").exists())
        pictures, report = self.build("auto", "inspect", allow_stale=True)
        self.assertEqual(report["skipped"][0]["id"], "fix-0001")
        self.assertEqual(pictures[1].getpixel((5, 2)), (104, 51, 26, 255))

    def test_rank_with_authored_clip_keeps_the_timing_and_counts_active_parts(self):
        actor = {"name": "a", "source": "walk", "at": [15, 30], "compose": "require"}
        plan = {"size": [40, 40], "horizon": 12, "actors": [actor], "ranks": True}
        report = stage.build(plan, self.root / "ranked", root=self.root, godot=False)
        scene = read_json(self.root / "ranked/stage.json")
        self.assertEqual(report["ranks"]["actors"], 1)
        self.assertGreater(report["ranks"]["estimated_ms"], 0)
        self.assertEqual([frame["ms"] for frame in scene["surfaces"][2]["frames"]], [80, 90, 100, 110])
        self.assertEqual(report["actors"][0]["reused"], 2)
        with self.assertRaisesRegex(ValueError, "compose_budget_ms"):
            stage.build(
                {**plan, "compose_budget_ms": 0.000001}, self.root / "low", root=self.root, godot=False
            )

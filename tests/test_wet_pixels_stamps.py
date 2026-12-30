"""A stamp belongs to an overlap, an arrangement or one logical exposure."""

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing, fixes, ledger, stage, stage_preview, wind
from wet_pixels.vault import read_json

RED = (180, 39, 49, 255)
TEAL = (35, 162, 162, 255)
EMPTY = (0, 0, 0, 0)


class Stamps(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.doc = Drawing(12, 10)
        self.doc.layer("ink").images[0].paste((20, 42, 75, 255), (4, 4, 6, 6))
        self.doc.add_layer("arm").images[0].putpixel((3, 4), RED)
        self.doc.add_layer("tip").images[0].putpixel((7, 2), TEAL)
        self.source = self.root / "source"
        self.doc.save(self.source)
        self.motion = self.root / "motion.json"
        self.fixes = self.root / "ink.json"
        self.tracks = {
            "arm": [[1, 0], [1, 0], [1, 0], [0, 0]],
            "tip": [[1, 0], [1, 0], [0, 0], [0, 0]],
        }
        self.levels(1)

    def levels(self, n):
        self.motion.write_text(json.dumps({"tracks": self.tracks, "levels": n}), encoding="utf-8")

    def propose(self, color, *, name="p"):
        image = wind.clusters(self.doc, self.tracks, levels=1).flatten(8)
        image.putpixel((4, 4), color)
        path = self.root / f"{name}.png"
        image.save(path)
        return fixes.propose(self.source, self.motion, 8, path, self.root / name)

    def compile(self, label, mode="require"):
        output = self.root / label
        actor = {
            "source": "source",
            "motion": "motion.json",
            "compose": mode,
            "fixes": "ink.json",
            "inks": {"#23a2a2": "light"},
        }
        stage.build({"actors": [actor], "lights": []}, output, root=self.root, godot=False)
        face = read_json(output / "stage.json")["surfaces"][-1]
        with Image.open(output / "paint.png") as atlas:
            if "score" in face:
                with Image.open(output / "ident.png") as ident:
                    frames = [face["frames"][i] for i in face["score"]["pose"]]
                    images = [stage_preview.texture(face, f, atlas, ident) for f in frames]
            else:
                frames = face["frames"]
                images = [stage_preview.texture(face, f, atlas) for f in frames]
        return images, [f["patches"] for f in frames], face

    def assert_changes(self, label, changes, color):
        images, patches, face = self.compile(label)
        baked, baked_patches, _ = self.compile(label + "-bank", "never")
        self.assertEqual(patches, baked_patches)
        bank = wind.clusters(self.doc, **read_json(self.motion))
        self.assertEqual(len(images), bank.count)
        for i, (actual, alternate) in enumerate(zip(images, baked, strict=True)):
            expected = bank.flatten(i)
            if i in changes:
                expected.putpixel((4, 4), color)
            self.assertEqual(actual.tobytes(), expected.tobytes(), i)
            self.assertEqual(actual.tobytes(), alternate.tobytes(), i)
        return face

    def test_overlap_follows_its_relation_across_level_counts(self):
        report = self.propose(TEAL)
        group = report["groups"][0]
        self.assertEqual(group["proposed"], "overlap")
        self.assertEqual(group["reach"], {"overlap": 3, "arrangement": 2, "pose": 1, "ink": 12})
        fixes.accept(self.root / "p", self.fixes, [], "")
        entry = ledger.active(ledger.load(self.fixes))[0]
        self.assertEqual((entry["over"], entry["under"], entry["delta"]), ("arm", "ink", [1, 0]))
        self.assertEqual(entry["at"], [3, 4])
        self.assert_changes("one", [8, 9, 10], TEAL)
        for n in (3, 5):
            self.levels(n)
            matches = [
                4 * row + t for row in range(n * 2 + 1) if round((row - n) / n) == 1 for t in range(3)
            ]
            self.assert_changes(f"levels-{n}", matches, TEAL)

    def test_arrangement_uses_all_offsets_and_erases_through_the_anchor(self):
        self.propose(EMPTY)
        fixes.accept(self.root / "p", self.fixes, ["1=arrangement"], "")
        self.assert_changes("erased", {8, 9}, EMPTY)

    def test_one_pose_gets_a_private_arrangement(self):
        self.propose(TEAL)
        fixes.accept(self.root / "p", self.fixes, ["1=pose"], "")
        face = self.assert_changes("accent", {8}, TEAL)
        self.assertNotEqual(face["score"]["pose"][8], face["score"]["pose"][9])
        self.assertEqual(ledger.active(ledger.load(self.fixes))[0]["proposed"], "overlap")

    def revise(self, color, label="next"):
        _, score = fixes.load(self.source, self.motion, self.fixes)
        painted = fixes.picture(score, score.pose[8])[0]
        painted.putpixel((4, 4), color)
        path = self.root / (label + ".png")
        painted.save(path)
        return fixes.propose(self.source, self.motion, 8, path, self.root / label, fixes=self.fixes)

    def test_painting_over_an_eraser_replaces_the_visible_stamp(self):
        self.propose(EMPTY)
        fixes.accept(self.root / "p", self.fixes, ["1=arrangement"], "")
        edit = self.revise(TEAL)["groups"][0]
        self.assertEqual(edit["proposed"], "arrangement")
        self.assertEqual(edit["reach"], {"arrangement": 2, "pose": 1})
        result = fixes.accept(self.root / "next", self.fixes, [], "")
        self.assertIn("fix-0001", result["warnings"][0])
        self.assert_changes("new", {8, 9}, TEAL)
        ledger.revert(self.fixes, "fix-0001")
        self.assert_changes("reverted", {8, 9}, TEAL)

    def test_subsequent_ink_stroke_excludes_poses_covered_by_a_stamp(self):
        self.propose(TEAL)
        fixes.accept(self.root / "p", self.fixes, ["1=arrangement"], "")
        _, score = fixes.load(self.source, self.motion, self.fixes)
        image = fixes.picture(score, score.pose[10])[0]
        image.putpixel((4, 4), (220, 90, 30, 255))
        path = self.root / "a.png"
        image.save(path)
        edit = fixes.propose(self.source, self.motion, 10, path, self.root / "a", fixes=self.fixes)
        self.assertEqual(edit["groups"][0]["reach"]["ink"], 10)
        self.assertEqual(edit["groups"][0]["reach"]["overlap"], 1)

    def test_changed_ledger_invalidates_a_reviewed_proposal(self):
        self.propose(TEAL)
        fixes.accept(self.root / "p", self.fixes, [], "")
        self.revise(RED)
        ledger.revert(self.fixes, "fix-0001")
        original = self.fixes.read_bytes()
        with self.assertRaisesRegex(ValueError, "ledger changed"):
            fixes.accept(self.root / "next", self.fixes, [], "")
        self.assertEqual(self.fixes.read_bytes(), original)

    def test_a_dense_stroke_survives_earlier_neighbors_in_its_batch(self):
        source = self.root / "block"
        doc = Drawing(12, 10)
        doc.layer("ink").images[0].paste(RED, (1, 1, 11, 9))
        doc.save(source)
        motion = self.root / "block.json"
        motion.write_text(json.dumps({"tracks": {"ink": [[0, 0]]}}), encoding="utf-8")
        image = doc.flatten()
        image.paste(TEAL, (2, 2, 10, 8))
        path = self.root / "edit.png"
        image.save(path)
        proposal = self.root / "dense"
        report = fixes.propose(source, motion, 0, path, proposal)
        self.assertEqual(len(report["groups"]), 1)
        fixes.accept(proposal, self.fixes, [], "")
        _, score = fixes.load(source, motion, self.fixes)
        self.assertEqual(fixes.picture(score, 0)[0].tobytes(), image.tobytes())

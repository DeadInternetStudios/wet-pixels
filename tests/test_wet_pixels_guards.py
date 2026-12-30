"""Check correction guards against changed source art and real maple retiming."""

import json
import random
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]

from examples.wharf import maple
from wet_pixels import Drawing, cli, fixes, ledger, stage, stage_preview, wind


MOTION = {"levels": 1, "tracks": {"ink": [[1, 0]]}}
RECORDED = (10, 10)
MOVED = (15, 10)
LIVE = (24, 16)
AFTER = "#012345"
AFTER_PIXEL = (1, 35, 69, 255)
OTHER = (47, 105, 163, 255)


def entry(image, at, **fields):
    return {
        "scope": "ink",
        "proposed": "ink",
        "part": "ink",
        "at": list(at),
        "before": fixes.pixel(image, *at),
        "after": AFTER,
        "ring": fixes.ring(image, *at),
        **fields,
    }


def cluster():
    doc = Drawing(28, 20)
    image = doc.layer("ink").images[0]
    for i, (dx, dy) in enumerate(((0, 0), *fixes.RING)):
        image.putpixel((RECORDED[0] + dx, RECORDED[1] + dy), (51, 36 + i * 19, 84, 255))
    return doc, image


class CorrectionGuards(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "stem-source"
        self.ledger = self.root / "stem.fixes.json"

    def save_entries(self, *entries):
        ledger.append(self.ledger, self.source.name, list(entries), expected=None)

    def moved_source(self):
        doc, image = cluster()
        image.putpixel(LIVE, OTHER)
        self.save_entries(entry(image, RECORDED), entry(image, LIVE))
        patch = image.crop((9, 9, 12, 12))
        image.paste((0, 0, 0, 0), (9, 9, 12, 12))
        image.paste(patch, (MOVED[0] - 1, MOVED[1] - 1))
        doc.save(self.source)
        motion = self.root / "motion.json"
        motion.write_text(json.dumps(MOTION), encoding="utf-8")
        return motion

    def test_recorded_cell_accepts_three_changed_neighbours(self):
        doc, image = cluster()
        self.save_entries(entry(image, RECORDED))
        x, y = RECORDED
        for dx, dy in fixes.RING[:3]:
            image.putpixel((x + dx, y + dy), OTHER)
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(skipped, [])
        self.assertEqual([fix["id"] for fix in applied], ["fix-0001"])
        self.assertEqual(doc.layer("ink").images[0].getpixel(RECORDED), AFTER_PIXEL)

    def test_recorded_cell_wins_ties_with_the_after_colour(self):
        doc, image = cluster()
        image.paste(OTHER, (2, 2, 19, 19))
        self.save_entries(entry(image, RECORDED))
        image.putpixel(RECORDED, AFTER_PIXEL)
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(skipped, [])
        self.assertEqual([fix["id"] for fix in applied], ["fix-0001"])

    def test_unique_score_of_eleven_beats_recorded_score_of_nine(self):
        doc, image = cluster()
        self.save_entries(entry(image, RECORDED))
        image.paste(image.crop((9, 9, 12, 12)), (MOVED[0] - 1, MOVED[1] - 1))
        x, y = RECORDED
        for dx, dy in fixes.RING[:3]:
            image.putpixel((x + dx, y + dy), OTHER)
        image.putpixel((MOVED[0], MOVED[1] - 1), OTHER)
        original = image.tobytes()
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(applied, [])
        (diagnostic,) = skipped
        self.assertEqual(diagnostic["status"], "moved")
        self.assertEqual(diagnostic["suggested"], list(MOVED))
        self.assertEqual(doc.layer("ink").images[0].tobytes(), original)

    def test_equal_best_candidates_are_a_conflict(self):
        doc, image = cluster()
        self.save_entries(entry(image, RECORDED))
        patch = image.crop((9, 9, 12, 12))
        image.paste((0, 0, 0, 0), (9, 9, 12, 12))
        image.paste(patch, (4, 9))
        image.paste(patch, (14, 9))
        original = image.tobytes()
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(applied, [])
        self.assertEqual([fix["status"] for fix in skipped], ["conflict"])
        self.assertEqual(doc.layer("ink").images[0].tobytes(), original)

    def test_a_matching_color_on_a_newly_covering_layer_cannot_validate_a_stamp(self):
        doc, image = cluster()
        cover = doc.add_layer("cover").images[0]
        cover.paste(image.crop((9, 9, 12, 12)), (9, 9))
        self.save_entries(entry(image, RECORDED, scope="pose", row=1, phase=0))
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(applied, [])
        self.assertEqual([fix["status"] for fix in skipped], ["conflict"])

    def test_one_ledger_cannot_reach_two_unrelated_sources_with_the_same_basename(self):
        doc, image = cluster()
        doc.save(self.source)
        self.save_entries(entry(image, RECORDED))
        image.putpixel(LIVE, OTHER)
        doc.save(self.root / "other" / self.source.name)
        (self.root / "motion.json").write_text(json.dumps(MOTION), encoding="utf-8")
        base = {"source": self.source.name, "motion": "motion.json", "fixes": self.ledger.name}
        plan = {"actors": [base, {**base, "source": "other/" + self.source.name}]}
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            stage.prepare(plan, self.root, stage.Atlas())
        plan["actors"][1]["source"] = "./" + self.source.name
        atlas = stage.Atlas()
        stage.prepare(plan, self.root, atlas)
        self.assertEqual(atlas.corrections, {"actor-1": ["fix-0001"], "actor-2": ["fix-0001"]})

    def test_changed_travel_can_skip_an_unsafe_ink_extension(self):
        doc = Drawing(10, 10)
        layer = doc.layer("ink").images[0]
        layer.putpixel((7, 5), OTHER)
        self.save_entries(entry(layer, (8, 5)))
        motion = {"levels": 1, "tracks": {"ink": [[2, 0]]}}
        score, applied, skipped = fixes.apply(doc, self.source, self.ledger, motion, allow_stale=True)
        self.assertEqual(applied, [])
        self.assertEqual([f["id"] for f in skipped], ["fix-0001"])
        self.assertIsNone(fixes.pixel(layer, 8, 5))
        self.assertEqual(score.parts[0].paint.size, (1, 1))

    def test_missing_ink_and_overlap_anchors_are_conflicts(self):
        doc, image = cluster()
        self.save_entries(
            entry(image, RECORDED, part="gone"),
            entry(image, RECORDED, scope="overlap", over="ink", under="gone", delta=[0, 0]),
        )
        _, applied, skipped = fixes.apply(doc, self.source, self.ledger, MOTION, allow_stale=True)
        self.assertEqual(applied, [])
        self.assertCountEqual(
            [(fix["id"], fix["status"]) for fix in skipped],
            [("fix-0001", "conflict"), ("fix-0002", "conflict")],
        )

    def test_stage_refuses_stale_fixes_by_default_and_skips_them_when_allowed(self):
        motion = self.moved_source()
        actor = {"source": self.source.name, "motion": motion.name, "fixes": self.ledger.name}
        plan = {"size": [160, 96], "lights": [], "actors": [actor]}
        output = self.root / "stage"
        source_before = Drawing.load(self.source).flatten()
        ledger_before = self.ledger.read_bytes()
        with self.assertRaisesRegex(ValueError, "moved"):
            stage.build(plan, output, root=self.root, godot=False)
        self.assertFalse(output.exists())

        result = stage.build(plan, output, root=self.root, godot=False, allow_stale=True)
        self.assertEqual([(fix["id"], fix["status"]) for fix in result["skipped"]], [("fix-0001", "moved")])
        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        face = next(face for face in scene["surfaces"] if face["kind"] == "actor")
        calm = face["score"]["pose"][1]
        with Image.open(output / "paint.png") as paint, Image.open(output / "ident.png") as ident:
            actual = stage_preview.texture(face, face["frames"][calm], paint, ident)
        self.assertEqual(Drawing.load(self.source).flatten().tobytes(), source_before.tobytes())
        self.assertEqual(self.ledger.read_bytes(), ledger_before)
        source_before.putpixel(LIVE, AFTER_PIXEL)
        self.assertEqual(actual.tobytes(), source_before.tobytes())

    def test_fix_review_writes_a_png_for_a_moved_correction(self):
        motion = self.moved_source()
        output = self.root / "review.png"
        args = ("review", self.source, "--clusters", motion, "--fixes", self.ledger, "-o", output)
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            status = cli.main(["fix", *map(str, args)])
        self.assertEqual(status, 0, out.getvalue() + err.getvalue())
        with Image.open(output) as sheet:
            self.assertEqual(sheet.format, "PNG")
            self.assertGreater(sheet.width, 3 * Drawing.load(self.source).width)
            sheet.verify()

    def test_maple_retiming_and_unrelated_edit_meet_the_guard_targets(self):
        maple(self.root)
        source = self.root / "maple-source"
        motion = wind.read_motion(self.root / "maple-motion.json")
        original = Drawing.load(source).layer("tips").images[0]
        pixels = original.load()
        sites = [(x, y) for y in range(original.height) for x in range(original.width) if pixels[x, y][3]]
        unrelated_at = (original.width // 2, original.height - 2)

        for seed in range(1, 11):
            with self.subTest(seed=seed):
                targets = random.Random(seed).sample(sites, 20)
                path = self.root / f"maple-{seed}.fixes.json"
                ledger.append(
                    path, source.name, [entry(original, at, part="tips") for at in targets], expected=None
                )

                shifted = Drawing.load(source)
                translated = Image.new("RGBA", original.size)
                translated.paste(original, (3, 0))
                shifted.layer("tips").images[0] = translated
                _, applied, skipped = fixes.apply(shifted, source, path, motion, allow_stale=True)
                self.assertEqual(len(applied) + len(skipped), 20)
                self.assertLessEqual(len(applied), 1, f"seed {seed}: {len(applied)} wrong silent accepts")

                control = Drawing.load(source)
                control.layer("tips").images[0].putpixel(unrelated_at, OTHER)
                _, applied, skipped = fixes.apply(control, source, path, motion, allow_stale=True)
                self.assertEqual(len(applied) + len(skipped), 20)
                changed = sum(control.layer("tips").images[0].getpixel(at) == AFTER_PIXEL for at in targets)
                self.assertEqual(changed, len(applied))
                self.assertGreaterEqual(changed, 15, f"seed {seed}: {changed} correct applications")

"""Exercise ink fixes through the CLI and the stage compiler."""

import json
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
from wet_pixels import Drawing, cli, stage, stage_preview, wind


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def file_contents(directory):
    paths = (path for path in directory.rglob("*") if path.is_file())
    return {path.relative_to(directory): path.read_bytes() for path in paths}


def native_frames(face, output):
    records = [face["frames"][index] for index in face["score"]["pose"]]
    with Image.open(output / "paint.png") as atlas, Image.open(output / "ident.png") as ident:
        return [(record, stage_preview.texture(face, record, atlas, ident)) for record in records]


class FixCLI(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def fix(self, *args, status=0):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            result = cli.main(["fix", *map(str, args)])
        self.assertEqual(result, status, out.getvalue() + err.getvalue())
        return out.getvalue() + err.getvalue()

    def pose(self, source, motion, pose):
        path = self.root / f"pose{pose}.png"
        self.fix("pose", source, "--clusters", motion, "--pose", pose, "-o", path)
        return path

    def edited_pose(self, original, name, changes):
        output = self.root / f"{name}.png"
        with Image.open(original) as image:
            for position, ink in changes.items():
                image.putpixel(position, ink)
            image.save(output)
        return output

    def propose(self, source, motion, pose, edited, proposal, *, status=0):
        args = ("propose", source, "--clusters", motion, "--pose", pose, "--edited", edited, "-o", proposal)
        return self.fix(*args, status=status)

    def build(self, name, actor):
        plan = self.root / f"{name}.json"
        plan.write_text(json.dumps({"size": [160, 96], "lights": [], "actors": [actor]}), encoding="utf-8")
        output = self.root / name
        stage.build(plan, output)
        scene = read_json(output / "stage.json")
        face = next(face for face in scene["surfaces"] if face["kind"] == "actor")
        return face, output

    def stem(self):
        doc = Drawing(9, 8, pivot=(4, 8))
        doc.layer("ink").images[0].paste((64, 92, 128, 255), (3, 3, 5, 5))
        source = self.root / "stem-source"
        doc.save(source)
        motion = self.root / "stem-motion.json"
        motion.write_text(json.dumps({"levels": 1, "tracks": {"ink": [[1, -1]]}}), encoding="utf-8")
        return source, motion

    def test_maple_ink_fix_follows_all_84_poses_and_can_be_reverted(self):
        maple(self.root)
        source = self.root / "maple-source"
        motion = self.root / "maple-motion.json"
        source_files = file_contents(source)
        motion_bytes = motion.read_bytes()
        actor = {
            "name": "maple",
            "source": source.name,
            "motion": motion.name,
            "ms": 110,
            "at": [150, 65],
            "material": "wood",
            "wind": {"signed": True, "response_ms": 300},
        }
        before, before_output = self.build("before", actor)
        exported = self.pose(source, motion, 74)
        new_ink = (141, 40, 52, 255)
        with Image.open(exported) as image:
            self.assertEqual(image.tobytes(), Drawing.load(self.root / "maple").flatten(74).tobytes())
            self.assertEqual(image.getpixel((18, 27)), (191, 71, 48, 255))
        edited = self.edited_pose(exported, "edited", {(18, 27): new_ink})
        pose_files = {path: path.read_bytes() for path in (exported, edited)}

        proposal = self.root / "proposal"
        ledger = self.root / "maple.fixes.json"
        self.propose(source, motion, 74, edited, proposal)
        self.assertTrue((proposal / "proposal.json").is_file())
        with Image.open(proposal / "affected.png") as affected:
            self.assertEqual(affected.format, "PNG")
            affected.verify()
        self.assertFalse(ledger.exists())
        note = "stray highlight"
        self.fix("accept", proposal, "--into", ledger, "--note", note)
        (entry,) = read_json(ledger)["entries"]
        self.assertEqual((entry["scope"], entry["proposed"], entry["note"]), ("ink", "ink", note))
        self.assertEqual((entry["part"], entry["at"]), ("tips", [16, 27]))
        self.assertIn(entry["id"], self.fix("list", ledger))

        actor["fixes"] = ledger.name
        after, after_output = self.build("after", actor)
        motion_spec = read_json(motion)
        doc = Drawing.load(source)
        doc.layer("tips").images[0].putpixel((16, 27), new_ink)
        bank = wind.clusters(doc, ms=110, **motion_spec)
        bank.save(self.root / "oracle-bank")
        baked_actor = {k: v for k, v in actor.items() if k not in ("motion", "fixes")}
        tips_track = motion_spec["tracks"]["tips"]
        phases = len(tips_track)
        baked_actor.update(source="oracle-bank", wind={**actor["wind"], "phases": phases})
        baked, _ = self.build("oracle", baked_actor)

        before_frames = native_frames(before, before_output)
        after_frames = native_frames(after, after_output)
        self.assertEqual(len(baked["frames"]), 84)
        saw_patch_change = False
        frames = zip(before_frames, after_frames, baked["frames"], strict=True)
        for pose, ((old_frame, old), (new_frame, actual), oracle_frame) in enumerate(frames):
            with self.subTest(pose=pose):
                row, phase = divmod(pose, phases)
                force = (row - 3) / 3
                dx, dy = tips_track[phase]
                position = 16 + round(dx * force), 27 + round(dy * abs(force))
                self.assertEqual(old.getpixel(position), (191, 71, 48, 255))
                old.putpixel(position, new_ink)
                self.assertEqual(actual.tobytes(), old.tobytes())
                self.assertEqual(actual.tobytes(), bank.flatten(pose).tobytes())
                self.assertEqual(new_frame["patches"], oracle_frame["patches"])
                saw_patch_change |= new_frame["patches"] != old_frame["patches"]
        self.assertTrue(saw_patch_change)

        self.fix("revert", ledger, entry["id"])
        _, reverted = self.build("reverted", actor)
        self.assertEqual(file_contents(reverted), file_contents(before_output))
        self.assertEqual(file_contents(source), source_files)
        self.assertEqual(motion.read_bytes(), motion_bytes)
        for path, original in pose_files.items():
            self.assertEqual(path.read_bytes(), original, path.name)

    def test_adjacent_addition_extends_part_bounds_and_erase_removes_ink(self):
        source, motion = self.stem()
        doc = Drawing.load(source)
        source_files = file_contents(source)
        motion_bytes = motion.read_bytes()
        pose = self.pose(source, motion, 2)
        new_ink, empty = (29, 155, 73, 255), (0, 0, 0, 0)
        edited = self.edited_pose(pose, "edited", {(3, 2): new_ink, (5, 3): empty})
        proposal = self.root / "proposal"
        ledger = self.root / "stem.fixes.json"
        self.propose(source, motion, 2, edited, proposal)
        self.fix("accept", proposal, "--into", ledger)
        actor = {"source": source.name, "motion": motion.name, "fixes": ledger.name}
        face, output = self.build("fixed-stem", actor)

        (part,) = face["score"]["parts"]
        self.assertEqual((part["at"], part["ident"][2:]), ([2, 3], [3, 2]))
        ink = doc.layer("ink").images[0]
        ink.putpixel((2, 3), new_ink)
        ink.putpixel((4, 4), empty)
        bank = wind.clusters(doc, **read_json(motion))
        frames = native_frames(face, output)
        self.assertEqual(len(frames), bank.count)
        for index, (_, actual) in enumerate(frames):
            with self.subTest(pose=index):
                self.assertEqual(actual.tobytes(), bank.flatten(index).tobytes())
        self.assertEqual(file_contents(source), source_files)
        self.assertEqual(motion.read_bytes(), motion_bytes)

    def test_propose_refuses_an_isolated_addition_or_soft_alpha(self):
        source, motion = self.stem()
        pose = self.pose(source, motion, 2)
        source_files = file_contents(source)
        motion_bytes = motion.read_bytes()
        for label, change, reason in (
            ("isolated", {(0, 0): (29, 155, 73, 255)}, r"(?i)attach"),
            ("soft", {(4, 2): (29, 155, 73, 128)}, r"(?i)alpha"),
        ):
            with self.subTest(edit=label):
                edited = self.edited_pose(pose, label, change)
                proposal = self.root / f"{label}-proposal"
                error = self.propose(source, motion, 2, edited, proposal, status=2)
                self.assertRegex(error, reason)
                self.assertFalse(proposal.exists())
        self.assertEqual(file_contents(source), source_files)
        self.assertEqual(motion.read_bytes(), motion_bytes)

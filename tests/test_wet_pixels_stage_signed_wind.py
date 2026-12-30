"""Exercise signed wind pose banks through Stage compilation and the unlit preview."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import stage, stage_preview


ROOT_INK = (241, 196, 74, 255)
BADGE_INK = (25, 167, 146, 255)
TIP_INK = (215, 72, 81, 255)


class StageSignedWind(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()

    def bank(self, *, groups=5, phases=2, **settings):
        sheet = Image.new("RGBA", (7 * groups * phases, 5))
        for group in range(groups):
            for phase in range(phases):
                left = 7 * (group * phases + phase)
                for x in (1, 2):
                    sheet.putpixel((left + x, 3), ROOT_INK)
                sheet.putpixel((left + 5, 2), BADGE_INK)
                sheet.putpixel((left + group, phase), TIP_INK)
        name = f"sheet-{groups}-{phases}.png"
        sheet.save(self.root / name)
        return {
            "source": name,
            "at": [30, 36],
            "lift": 3,
            "cell": [7, 5],
            "pivot": [2, 4],
            "scale": 2,
            "ms": [30, 50][:phases] * groups,
            "wind": {"phases": phases, "response_ms": 0, **settings},
        }

    def compile(self, label, actor, **climate):
        plan = {"size": [64, 52], "horizon": 24, "lights": [], "actors": [actor], **climate}
        out = self.root / label
        stage.build(plan, out, root=self.root, godot=False)
        scene = json.loads((out / "stage.json").read_text(encoding="utf-8"))
        with Image.open(out / "paint.png") as atlas:
            return scene, atlas.copy()

    def assert_rejected(self, label, actor):
        with self.assertRaises(ValueError):
            self.compile(label, actor)
        self.assertFalse((self.root / label).exists())

    def assert_paint(self, scene, atlas, ms, group, *, phase=0, flipped=False):
        image = stage_preview.layout(scene, atlas, ms)
        pixels = image.load()
        actual = {ink: set() for ink in (ROOT_INK, BADGE_INK, TIP_INK)}
        for y in range(image.height):
            for x in range(image.width):
                color = pixels[x, y]
                if color in actual:
                    actual[color].add((x, y))
        # The root stripe straddles the pivot at x=30 in both facings.
        tip_x = 32 - 2 * group if flipped else 26 + 2 * group
        for color, left, top, width in (
            (ROOT_INK, 28, 31, 4),
            (BADGE_INK, 22 if flipped else 36, 29, 2),
            (TIP_INK, tip_x, 25 + 2 * phase, 2),
        ):
            self.assertEqual(
                actual[color],
                {(x, y) for y in range(top, top + 2) for x in range(left, left + width)},
                f"paint color {color}",
            )

    def test_signed_gusts_select_authored_groups_and_keep_the_root_registered(self):
        actor = self.bank(signed=True)
        gusts = (-1, -0.5, 0, 0.5, 1)
        keys = [
            {"ms": 80 * slot + offset, "wind": gust}
            for slot, gust in enumerate(gusts)
            for offset in (0, 60)
        ]
        for flipped in (False, True):
            with self.subTest(flipped=flipped):
                scene, atlas = self.compile(
                    f"facing-{flipped}", {**actor, "flip": flipped}, keys=keys, cycle_ms=400
                )
                bank = scene["surfaces"][-1]["wind"]
                self.assertIs(bank["signed"], True)
                self.assertEqual((bank["groups"], bank["phases"], bank["period_ms"]), (5, 2, 80))
                for i, gust in enumerate(gusts):
                    group = 4 - i if flipped else i
                    for offset, phase in ((29, 0), (30, 1)):
                        with self.subTest(gust=gust, phase=phase):
                            self.assert_paint(
                                scene, atlas, 80 * i + offset, group, phase=phase, flipped=flipped
                            )

    def test_gain_and_wet_weight_adjust_the_signed_strength(self):
        actor = self.bank(signed=True, gain=2, wet_weight=0.5)
        actor["fabric"] = {"soak_ms": 1, "strength": 1}
        scene, atlas = self.compile("wet", actor, wind=-0.5, rain=1)

        self.assert_paint(scene, atlas, 0, 0)
        self.assert_paint(scene, atlas, 80, 1)

    def test_signed_requires_an_odd_group_count_of_at_least_three(self):
        for groups in (1, 2, 4):
            with self.subTest(groups=groups):
                self.assert_rejected(f"groups-{groups}", self.bank(groups=groups, signed=True))

        scene, atlas = self.compile("three", self.bank(groups=3, signed=True), wind=0)
        self.assert_paint(scene, atlas, 0, 1)

    def test_signed_is_a_strict_boolean(self):
        actor = self.bank()
        for index, value in enumerate((0, 1, None, "true", [])):
            with self.subTest(value=value):
                config = {**actor, "wind": {**actor["wind"], "signed": value}}
                self.assert_rejected(f"type-{index}", config)

    def test_signed_rejects_any_explicit_direction(self):
        actor = self.bank(signed=True)
        for direction in (-1, 0, 1):
            with self.subTest(direction=direction):
                config = {**actor, "wind": {**actor["wind"], "direction": direction}}
                self.assert_rejected(f"direction-{direction}", config)

    def test_unsigned_banks_keep_their_group_selection_and_direction(self):
        for label, settings in (("omitted", {}), ("false", {"signed": False})):
            with self.subTest(signed=label):
                actor = self.bank(groups=4, phases=1, direction=-1, **settings)
                scene, atlas = self.compile(label, actor, wind=0)
                self.assert_paint(scene, atlas, 0, 0)
                self.assert_paint({**scene, "wind": -1}, atlas, 0, 3)
                self.assert_paint({**scene, "wind": 1}, atlas, 0, 3, flipped=True)

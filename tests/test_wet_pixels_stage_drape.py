"""A pinned seam, its ink and an attached point share the same row offsets."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage, stage_motion, stage_preview


class DrapeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cloth = Drawing(3, 10, pivot=(1, 1))
        cloth.frames[0].sockets["tip"] = (2, 10)
        for y in range(10):
            cloth.layers[0].images[0].putpixel((2, y), (255, 0, 0, 255))
        cloth.save(self.root / "panel")
        self.actor = {
            "name": "tail",
            "source": "panel",
            "at": [24, 35],
            "scale": 2,
            "lift": 18,
            "drape": {"pin": 2, "reach": 5},
            "fabric": True,
        }
        self.plan = {"size": [52, 48], "horizon": 12, "wind": 1.0, "actors": [self.actor]}

    def compile(self, name="room"):
        path = self.root / name
        stage.build(self.plan, path, root=self.root, godot=False)
        return json.loads((path / "stage.json").read_text(encoding="utf-8"))

    def test_padding_and_thread_connectivity(self):
        scene = self.compile()
        panel = scene["surfaces"][2]
        self.assertEqual(panel["cell"], [15, 10])
        self.assertEqual(panel["pivot"], [7, 1])
        self.assertEqual(panel["frames"][0]["sockets"]["tip"], [8, 10])
        with Image.open(self.root / "room/paint.png") as atlas:
            for ms in (0, 300, 959, 3400):
                rows = stage_motion.drape_rows(scene, panel, ms)
                self.assertEqual(rows[:2], [0, 0])
                self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(rows, rows[1:])))
                self.assertGreaterEqual(rows[-1], 3)
                paint = stage_preview.layout(scene, atlas, ms)
                for y, dx in enumerate(rows):
                    ink = [i for i in range(52) if paint.getpixel((i, 15 + y * 2))[:3] == (255, 0, 0)]
                    self.assertEqual(ink, [26 + 2 * dx, 27 + 2 * dx])

    def test_world_wind_and_socket_after_mirroring(self):
        self.actor["flip"] = True
        self.plan["actors"].append(
            {"name": "bell", "color": "#ffeeaa", "attach": {"actor": "tail", "socket": "tip"}}
        )
        for name, wind in (("left", -1), ("right", 1)):
            self.plan["wind"] = wind
            scene = self.compile(name)
            panel = scene["surfaces"][2]
            dx = stage_motion.drape_rows(scene, panel, 0)[-1]
            self.assertGreater(dx * wind, 0)
            _, _, (x, z, lift, _) = list(stage_preview.poses(scene, 0))[-1]
            self.assertEqual((x, z - lift), (22 + dx * 2, 35))

    def test_rain_reduces_the_reach_and_calm_removes_it(self):
        self.actor["drape"]["wet_weight"] = 1
        self.plan["rain"] = 1
        scene = self.compile("wet")
        panel = scene["surfaces"][2]
        self.assertGreater(stage_motion.drape_rows(scene, panel, 0)[-1], 0)
        self.assertEqual(stage_motion.drape_rows(scene, panel, 5000), [0] * 10)
        self.plan["wind"] = 0
        scene = self.compile("calm")
        self.assertEqual(stage_motion.drape_rows(scene, scene["surfaces"][2], 0), [0] * 10)

    def test_invalid_configuration(self):
        for config in (
            None,
            True,
            {"pin": 0},
            {"pin": 10},
            {"reach": 10},
            {"reach": True},
            {"response_ms": -1},
            {"wet_weight": 1.1},
            {"typo": 0},
        ):
            with self.subTest(drape=config), self.assertRaises(ValueError):
                self.actor["drape"] = config
                self.compile()
        self.actor["drape"] = {}
        # A drawing supplies its own registration. Give it a real low pivot.
        bad = Drawing.load(self.root / "panel")
        bad.pivot = (1, 8)
        bad.save(self.root / "low")
        for arg in ({"wind": {}}, {"drift": {}}, {"source": "low"}):
            self.plan["actors"] = [{**self.actor, **arg}]
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                self.compile()

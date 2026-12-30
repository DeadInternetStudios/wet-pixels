"""Timer trial. Release follows a registered socket, then gravity alone determines the row."""

import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.wharf import maple
from wet_pixels import explain, stage, stage_field, stage_preview
from wet_pixels.vault import read_json

TIMER = {"socket": "spray", "start_ms": 99, "interval_ms": 1485, "drop": 1.5}


def plan():
    return {
        "size": [160, 96],
        "horizon": 58,
        "cycle_ms": 11880,
        "keys": [{"ms": 0}, {"ms": 3010}],
        "wind": 0.05,
        "gusts": [
            {
                "at_ms": 2000,
                "from_x": 0,
                "speed": 60,
                "gain": 0.8,
                "rise_ms": 500,
                "hold_ms": 600,
                "fall_ms": 1400,
            }
        ],
        "lights": [],
        "actors": [
            {
                "source": "maple-source",
                "motion": "maple-motion.json",
                "name": "tree",
                "at": [150, 65],
                "ms": 110,
                "wind": {"bend": {"hz": 0.9, "damping": 0.35}},
                "drip": TIMER.copy(),
            }
        ],
    }


class DropTimer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        maple(cls.root)

    def setUp(self):
        self.plan = plan()
        self.actor = self.plan["actors"][0]

    def scene(self):
        scene = stage.prepare(self.plan, self.root, stage.Atlas())
        return scene, scene["surfaces"][-1]

    def test_release_stamp_tracks_the_original_socket_and_lands_between_frames(self):
        scene, face = self.scene()
        self.assertEqual(face["drip"]["release_ms"], list(range(99, 11880, 1485)))
        self.assertEqual(stage_field.drops(scene, face, 6038), [])
        self.assertEqual(stage_field.drops(scene, face, 6039), [(15, 27)])
        self.assertEqual(stage_field.drops(scene, face, 6339), [(15, 40)])
        self.assertEqual(stage_field.drops(scene, face, 6535), [(15, 63)])
        self.assertEqual(stage_field.drops(scene, face, 6536), [])
        self.assertEqual(stage_field.rings(scene, 6535), [])
        x, z, age, size = stage_field.rings(scene, 6536)[0]
        self.assertEqual((x, z, size), (111, 65, 1.5))
        self.assertAlmostEqual(age, 497 - math.sqrt(37 / 150) * 1000)
        self.assertEqual(stage_field.rings(scene, 7336), [])

    def test_ranked_lift_expands_the_page_without_moving_the_canopy(self):
        self.actor["lift"] = 11
        self.plan["ranks"] = True
        scene, face = self.scene()
        self.assertEqual(face["cell"], [84, 75])
        self.assertEqual(face["span"], [84, 75])
        self.assertEqual(face["lift"], 0)
        self.assertEqual(face["pivot"], [54, 64])
        self.assertEqual(scene["faces"][-1]["cell"], [84, 75])
        self.assertEqual(stage_field.drops(scene, face, 6604), [(15, 74)])
        self.assertEqual(stage_field.rings(scene, 6605)[0][:2], (111, 65))

    def test_overlap_across_the_seam_and_only_eight_latest_rings(self):
        self.actor["drip"].update(start_ms=14, interval_ms=83)
        scene, face = self.scene()
        self.assertGreater(len(stage_field.drops(scene, face, 0)), 4)
        for t in (0, 27, 1190, 2803, 9211, 11879):
            self.assertEqual(stage_field.drops(scene, face, t), stage_field.drops(scene, face, t + 11880))
            rings = stage_field.rings(scene, t)
            self.assertEqual(len(rings), 8)
            self.assertEqual([r[2] for r in rings], sorted(r[2] for r in rings))
            for a, b in zip(rings, stage_field.rings(scene, t + 11880), strict=True):
                for v, w in zip(a, b, strict=True):
                    self.assertAlmostEqual(v, w, places=8)

    def test_no_cycle_has_no_prehistory_and_the_timer_keeps_running(self):
        for key in ["keys", "cycle_ms", "gusts"]:
            del self.plan[key]
        self.actor["drip"].update(start_ms=6800, interval_ms=150)
        scene, face = self.scene()
        self.assertFalse(stage_field.rings(scene, 6799))
        self.assertFalse(stage_field.drops(scene, face, 6799))
        self.assertEqual(len(stage_field.drops(scene, face, 6800)), 1)
        self.assertGreater(len(stage_field.drops(scene, face, 208000)), 2)

    def test_paint_layout_and_picking_include_the_stamp_in_both_directions(self):
        for flip in (False, True):
            with self.subTest(flip=flip):
                self.actor.update(at=[70, 65], flip=flip)
                self.plan["ranks"] = flip
                folder = self.root / str(flip)
                stage.build(self.plan, folder, root=self.root, godot=False)
                scene = read_json(folder / "stage.json")
                face = scene["surfaces"][-1]
                u, v = stage_field.drops(scene, face, 6339)[0]
                x = face["left"] + (83 - u if flip else u)
                y = 1 + v
                uv = tuple(face["drip"]["stamp"]["uv"])
                with Image.open(folder / "paint.png") as atlas, Image.open(folder / "ident.png") as ident:
                    layout = stage_preview.layout(scene, atlas, 6339, ident=ident)
                    self.assertEqual(layout.getpixel((x, y)), atlas.getpixel(uv))
                    self.assertEqual(stage_preview.layout(scene, atlas, 6339).tobytes(), layout.tobytes())
                hit = explain._pick(scene, folder, x, y, 6339)
                self.assertEqual(hit["part"], "@drop")
                self.assertEqual(hit["address"], list(uv))
                self.assertEqual(hit["actor"], "tree")

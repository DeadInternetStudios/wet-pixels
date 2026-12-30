"""Hand-computed reflections, independent contacts and ripple offsets."""

from pathlib import Path
import sys
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.pavement import Pavement, baseline


class PavementTest(unittest.TestCase):
    def setUp(self):
        self.size = (5, 9)
        self.wet = Image.new("RGBA", self.size, (255, 128, 128, 255))
        self.road = Image.new("RGBA", self.size, (8, 24, 40, 255))
        self.far = Image.new("RGBA", self.size)
        self.car = self.far.copy()
        self.orange = (120, 71, 13, 255)
        self.green = (17, 138, 72, 255)

    def test_interpolate_extend_and_pack_exact_half_up(self):
        line = {"west": [1, -3], "axle": [3, 0], "east": [5, 3]}
        self.assertEqual(baseline(7, line), (-3, -3, -1, 0, 2, 3, 3))
        self.assertEqual(baseline(5, [[-2, 12], [8, 2]]), (10, 9, 8, 7, 6))
        scene = Pavement(self.wet, [line, [[1, 301]]])
        rows = scene.contacts()
        self.assertEqual(rows.size, (5, 2))
        self.assertEqual(rows.getpixel((1, 0)), (253, 127, 0, 255))
        self.assertEqual(rows.getpixel((2, 1)), (45, 129, 0, 255))
        scene.replace(1, {"kickstand": [1, 4]})
        self.assertEqual(scene.contacts().getpixel((2, 1))[:2], (4, 128))
        self.assertEqual(rows.getpixel((2, 1))[:2], (45, 129))

    def test_hidden_light_still_appears_farther_up_the_road(self):
        self.far.putpixel((3, 1), self.orange)
        self.car.putpixel((3, 1), self.green)
        scene = Pavement(self.wet, [[(0, 3)], [(0, 5)]])
        wet = scene.draw(self.road, [self.far, self.car])
        self.assertEqual(wet.getpixel((3, 1)), self.green)
        self.assertEqual(wet.getpixel((3, 4)), self.orange)
        self.assertEqual(wet.getpixel((3, 8)), self.green)
        scene.replace(1, [(0, 3)])
        self.assertEqual(scene.draw(self.road, [self.far, self.car]).getpixel((3, 4)), self.green)

    def test_foot_touches_its_own_image_and_masks_a_rear_light(self):
        self.far.putpixel((1, 1), self.orange)
        self.car.putpixel((1, 3), self.green)
        scene = Pavement(self.wet, [[(0, 3)], [(1, 4), (3, 6)]])
        wet = scene.draw(self.road, [self.far, self.car])
        self.assertEqual(wet.getpixel((1, 3)), wet.getpixel((1, 4)))
        self.assertEqual(wet.getpixel((1, 4)), self.green)
        dry = scene.draw(self.road, [self.far, self.car], wet=0)
        self.assertEqual(dry.getpixel((1, 3)), self.green)
        self.assertEqual(dry.getpixel((1, 4)), self.road.getpixel((1, 4)))

    def test_ripple_uses_displaced_column_and_preserves_other_pixels(self):
        self.car.putpixel((3, 2), self.green)
        self.wet.putpixel((0, 6), (64, 130, 129, 255))
        scene = Pavement(self.wet, [[(1, 2), (3, 5)]], sky="#081828")
        wave = self.far.copy()
        wave.putpixel((0, 6), (192, 129, 128, 255))
        before = scene.draw(self.road, [self.car])
        after = scene.draw(self.road, [self.car], ripples=wave)
        self.assertEqual(before.getpixel((0, 6)), (8, 24, 40, 255))
        self.assertEqual(after.getpixel((0, 6)), (13, 81, 56, 255))
        after.putpixel((0, 6), (8, 24, 40, 255))
        self.assertEqual(after.tobytes(), before.tobytes())

    def test_tide_mix_sky_and_screen_edges(self):
        self.car.putpixel((0, 0), (255, 1, 2, 255))
        self.wet.putpixel((2, 8), (255, 0, 255, 255))
        scene = Pavement(self.wet, [[(0, 3)]], sky="#284868")
        out = scene.draw(self.road, [self.car], wet=128)
        self.assertEqual(out.getpixel((2, 8)), (132, 13, 21, 255))
        self.assertEqual(out.getpixel((4, 4)), (24, 48, 72, 255))
        self.assertEqual(out.getpixel((0, 0)), (255, 1, 2, 255))

    def test_registration_and_coverage_errors(self):
        for pins in ([], [[]], [[(0, 3), (0, 1)]], [[(0, 3)]] * 4):
            with self.assertRaises(ValueError):
                Pavement(self.wet, pins)
        with self.assertRaises(ValueError):
            Pavement(self.car, [[(0, 3)]])
        scene = Pavement(self.wet, [[(0, 3)]])
        self.car.putpixel((1, 1), (12, 12, 12, 3))
        for plates in ([self.car], [Image.new("RGBA", (4, 9))], []):
            with self.assertRaises(ValueError):
                scene.draw(self.road, plates)
        with self.assertRaises(ValueError):
            scene.draw(self.road, [self.far], wet=True)
        with self.assertRaises(ValueError):
            scene.draw(self.far, [self.far])
        with self.assertRaises(ValueError):
            scene.draw(self.road, [self.far], ripples=self.car)


if __name__ == "__main__":
    unittest.main()

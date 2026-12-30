"""Compare every projected strike with a brute-force walk on the actual mask."""

import random
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.eaves import Eaves, drift


class EavesTest(unittest.TestCase):
    def assert_rays(self, mask):
        w, h = mask.size
        table = Eaves(mask)
        texture = table.texture(limit=32)
        pad = (texture.width - w) // 2
        for wind in range(-32, 33):
            rays = table.rays(wind)
            nearest = {}
            for y in range(h):
                for x in range(w):
                    if mask.getpixel((x, y)):
                        ray = x - ((wind * y + 16) // 32)
                        nearest.setdefault(ray, y)
            for ray in range(-pad - 1, w + pad + 1):
                expected = nearest.get(ray, 65535)
                self.assertEqual(expected, rays.ceiling(ray), (wind, ray))
                if 0 <= ray + pad < texture.width:
                    r, g, _, a = texture.getpixel((ray + pad, wind + 32))
                    self.assertEqual((r + 256 * g, a), (expected, 255))
                for y in (0, h // 2, h - 1, h + 5):
                    row = min(y, expected)
                    self.assertEqual(rays.strike((ray + drift(wind, y), y)), (ray + drift(wind, row), row))

    def test_slit_open_sides_and_two_overhangs(self):
        mask = Image.new("L", (23, 41))
        pen = ImageDraw.Draw(mask)
        pen.polygon([(0, 3), (6, 2), (20, 12), (8, 8), (0, 7)], fill=255)
        pen.line((3, 0, 3, 12), fill=0)
        pen.ellipse((6, 12, 21, 33), fill=255)
        pen.ellipse((7, 13, 20, 32), fill=0)
        pen.rectangle((0, 21, 23, 24), fill=255)
        self.assert_rays(mask)

    def test_adversarial_staircases(self):
        r = random.Random(73881)
        for size in ((1, 1), (12, 5), (9, 33), (17, 18)):
            mask = Image.new("L", size)
            mask.putdata(r.choices([0, 255], k=mask.width * mask.height))
            self.assert_rays(mask)

    def test_no_blocker_and_large_height(self):
        mask = Image.new("RGBA", (7, 302))
        mask.putpixel((6, 300), (1, 2, 3, 255))
        eaves = Eaves(mask)
        self.assertEqual(eaves.rays().ceiling(5), 65535)
        self.assertEqual(eaves.rays().strike((6, 301)), (6, 300))
        self.assertEqual(eaves.rays().strike((6, 295)), (6, 295))
        self.assertEqual(eaves.texture(limit=0).getpixel((6, 0)), (44, 1, 0, 255))
        self.assertEqual(drift(-1, 16), 0)
        self.assertEqual(drift(1, 16), 1)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            Eaves(Image.new("L", (1, 1), 128))
        with self.assertRaises(ValueError):
            Eaves(Image.new("RGB", (2, 1)))
        eaves = Eaves(Image.new("L", (1, 1)))
        for wind in (33, -40, 4.5, True):
            with self.assertRaises(ValueError):
                eaves.rays(wind)
            with self.assertRaises(ValueError):
                eaves.texture(wind)


if __name__ == "__main__":
    unittest.main()

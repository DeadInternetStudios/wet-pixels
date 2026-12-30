"""Measure both sides of visible boundaries, with the exact owners from the stage layout."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage, stage_preview, values
from wet_pixels.vault import read_json


class Values(unittest.TestCase):
    def test_owner_map_sees_through_holes_and_excludes_an_occluder(self):
        with TemporaryDirectory() as work:
            folder = Path(work)
            for name in ("part", "front"):
                doc = Drawing(8, 8, pivot=(0, 8))
                doc.layers[0].images[0].paste((128, 128, 128, 255), (0, 0, 8, 8))
                if name == "front":
                    doc.layers[0].images[0].putpixel((3, 2), (0, 0, 0, 0))
                doc.save(folder / name)
            actors = [
                {"name": name, "source": name, "at": [x, 24], "compose": "require"}
                for name, x in [("part", 8), ("front", 12)]
            ]
            spec = {"actors": actors, "size": [32, 32], "horizon": 8, "ranks": True}
            stage.build(spec, folder / "test", root=folder, godot=False)
            scene = read_json(folder / "test/stage.json")
            with Image.open(folder / "test/paint.png") as atlas:
                ids = stage_preview.layout(scene, atlas, ownership=True)
            self.assertEqual(ids.getpixel((14, 18)), 3)
            self.assertEqual(ids.getpixel((15, 18)), 2)
            self.assertEqual(ids.getpixel((7, 18)), 1)
            inner, outer = values.bands(ids, 2, 1)
            self.assertEqual(inner.getpixel((15, 18)), 0)
            self.assertEqual(inner.getpixel((9, 18)), 255)
            self.assertEqual(inner.getpixel((10, 18)), 0)
            self.assertEqual(outer.getpixel((7, 18)), 255)
            self.assertEqual(outer.getpixel((13, 18)), 0)

    def test_two_pixel_band_uses_medians_and_squared_display_values(self):
        ids = Image.new("I", (12, 12), 1)
        ids.paste(2, (3, 3, 9, 9))
        pixels = Image.new("RGB", ids.size, "#404040")
        pixels.paste("#808080", (3, 3, 9, 9))
        pixels.paste("#ffffff", (5, 5, 7, 7))
        pixels.putpixel((3, 3), (0, 0, 0))
        pair = values.bands(ids, 2, 1)
        self.assertEqual([mask.histogram()[255] for mask in pair], [32, 64])
        result = values.measure(pixels, pair)
        self.assertAlmostEqual(result["stops"], 2, places=5)
        self.assertEqual(pixels.getpixel(tuple(result["pixel"])), (128, 128, 128))
        pixels.paste("#202020", (3, 3, 9, 9))
        result = values.measure(pixels, pair)
        self.assertAlmostEqual(result["stops"], 2, places=5)
        self.assertAlmostEqual(result["delta"], -2, places=5)

    def test_a_missing_boundary_cannot_be_a_pass(self):
        ids = Image.new("I", (20, 20), 0)
        ids.paste(2, (0, 0, 6, 6))
        ids.paste(1, (7, 0, 20, 6))
        self.assertIsNone(values.measure(Image.new("RGB", ids.size), values.bands(ids, 2, 1)))

    def test_mandatory_stress_cases_once_even_without_clear(self):
        frames = values.cases([12, 12, 18.5], ["snow", "rain", "snow"])
        self.assertEqual(len(frames), 6)
        self.assertIn({"weather": "clear", "hour": 0, "test": "lamps-off"}, frames)
        self.assertIn({"weather": "clear", "hour": 12, "test": "eclipse"}, frames)
        with self.assertRaises(ValueError):
            values.cases([-1], ["rain"])
        with self.assertRaises(ValueError):
            values.cases([14], ["invalid"])

    def test_conditions_update_climate_keys_without_changing_the_plan(self):
        plan = {"keys": [{"ms": 0, "rain": 0.1}], "lights": [{"power": 2}]}
        normal = values.condition(plan, "snow")
        self.assertEqual(normal["keys"][0]["cover"], 1)
        self.assertEqual(normal["keys"][0]["rain"], 0)
        self.assertEqual(normal["snow"], 1)
        self.assertEqual(values.condition(plan, "clear", "lamps-off")["lights"], [])
        self.assertEqual(values.condition(plan, "clear", "eclipse")["environment"]["sun_energy"], 0.05)
        self.assertEqual(plan, {"keys": [{"ms": 0, "rain": 0.1}], "lights": [{"power": 2}]})

"""Translation is free. Newly filled, lost and recoloured pixels are measured separately."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.steady import steady


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        doc = self.doc = Drawing(14, 8, count=4, palette={"a": "#56789a", "b": "#fff7cd"})
        doc.add_layer("hair")
        for i, key in enumerate(doc.frames):
            key.sockets["brow"] = (4 + i, 3)
            key.contacts["contact"] = (4 + i, 3)
            doc.cel(i=i).rows(3 + i, 2, [".aaa.", "aabbb", ".aaa."])
            doc.cel("hair", i).dot("#100b14", (5 + i, 2))
        doc.frames[1].ms = 1
        self.crop = dict(region=(-2, -2, 7, 5), pin="brow")

    def test_equal_counts_but_sliding_highlight_under_another_layer(self):
        _, data = steady(self.doc, **self.crop)
        self.assertTrue(data["ok"])
        self.assertEqual(data["model_pixels"], 11)
        self.doc.cel(i=1).dot("b", (6, 2))
        self.assertTrue(steady(self.doc, **self.crop)[1]["ok"])
        proof, data = steady(self.doc, **self.crop, layers=["ink"])
        self.assertEqual(proof.size, (23, 5))
        self.assertEqual(proof.getpixel((19, 1)), (255, 181, 70))
        self.assertEqual(data["failed"], [1])
        self.assertEqual(data["comparisons"][0]["canvas_bounds"], [6, 2, 1, 1])
        self.assertEqual(data["comparisons"][0]["local_bounds"], [1, -1, 1, 1])
        self.assertTrue(steady(self.doc, **self.crop, layers=["ink"], shape=True)[1]["ok"])

    def test_threshold_uses_the_worst_exposure_and_the_original_model(self):
        self.doc.cel(i=1).dot(None, (6, 3))
        self.doc.cel(i=2).dot(None, (7, 3), (8, 3))
        self.doc.cel(i=2).dot("b", (5, 1))
        self.doc.cel(i=2).dot("a", (9, 3))
        _, data = steady(self.doc, **self.crop, budget=2)
        self.assertFalse(data["ok"])
        self.assertEqual(data["worst"], 2)
        self.assertEqual(data["peak"], 4)
        sample = data["comparisons"][1]
        self.assertEqual([sample[k] for k in ("at_ms", "gained", "lost", "recolored")], [101, 1, 2, 1])
        self.assertEqual(sample["local_bounds"], [-1, -2, 5, 3])
        self.assertEqual(data["comparisons"][2]["changed"], 0)

    def test_shape_empty_pixels_and_alpha(self):
        self.doc.cel(i=2).image.putpixel((4, 1), (255, 255, 255, 0))
        self.assertTrue(steady(self.doc, **self.crop)[1]["ok"])
        self.doc.cel(i=2).image.putpixel((4, 1), (255, 255, 255, 1))
        image, data = steady(self.doc, region=(-2, -2, 7, 5), pin="contact:contact", shape=True, scale=3)
        self.assertEqual(data["peak"], 1)
        self.assertEqual(image.getpixel((16 * 3, 0)), (102, 234, 216))

    def test_reject_vacuous_checks_and_oversize_input(self):
        for kwargs in (
            {"frames": [0]},
            {"frames": []},
            {"frames": [0, 1, 0]},
            {"region": (0, 0, 1, 1), "pin": None},
            {"region": (0, 0, 1, -1)},
            {"region": (0, 0, 8000, 8000)},
            {"scale": True},
            {"layers": []},
            {"pin": "missing"},
            {"budget": -1},
            {"budget": 99},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                steady(self.doc, **{**self.crop, **kwargs})

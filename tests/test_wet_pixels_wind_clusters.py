"""Check that signed wind banks translate independently painted clusters."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, wind


PAINT = {
    "ink": {(6, 9): (66, 81, 93, 255)},
    "fringe": {(7, 6): (197, 57, 78, 255), (8, 6): (224, 172, 92, 161), (9, 7): (55, 96, 188, 255)},
    "bevel": {(8, 7): (184, 142, 223, 173), (8, 8): (102, 195, 234, 255)},
}


def visible_pixels(image):
    pixels = image.load()
    return {
        (x, y): pixels[x, y] for y in range(image.height) for x in range(image.width) if pixels[x, y][3]
    }


class WindClustersTests(unittest.TestCase):
    def setUp(self):
        self.source = Drawing(19, 15, ms=137, pivot=(6, 10), palette={"red": "#c5394e"})
        self.source.add_layer("fringe")
        self.source.add_layer("bevel", "normal")
        for name, pixels in PAINT.items():
            image = self.source.layer(name).images[0]
            for point, rgba in pixels.items():
                image.putpixel(point, rgba)
        self.source.layer("fringe").images[0].putpixel((0, 0), (71, 33, 99, 0))
        frame = self.source.frames[0]
        frame.sockets = {"root": (6, 9), "tip": (9, 7), "fastener": (8, 7)}
        frame.contacts = {"foot": (6, 10)}
        frame.boxes = {"body": (5, 8, 2, 3)}

    def test_group_order_translates_each_layer_and_its_mapped_socket(self):
        tracks = {"fringe": [[5, -4], [-2, 2]], "bevel": [[2, 5], [4, -5]]}
        before = self.source.fingerprint()
        result = wind.clusters(self.source, tracks, ms=85, sockets={"tip": "fringe", "fastener": "bevel"})

        self.assertIsInstance(result, Drawing)
        self.assertEqual(result.count, 14)
        for field in ("size", "pivot", "palette"):
            self.assertEqual(getattr(result, field), getattr(self.source, field))
        self.assertEqual(
            [(a.name, a.role) for a in result.layers], [(a.name, a.role) for a in self.source.layers]
        )
        expected = {
            "fringe": [[(0, 0), (0, 0)], [(2, -1), (-1, 1)], [(3, -3), (-1, 1)], [(5, -4), (-2, 2)]],
            "bevel": [[(0, 0), (0, 0)], [(1, 2), (1, -2)], [(1, 3), (3, -3)], [(2, 5), (4, -5)]],
        }
        for group, strength in enumerate(range(-3, 4)):
            for phase in range(2):
                with self.subTest(strength=strength, phase=phase):
                    i = group * 2 + phase
                    frame = result.frames[i]
                    self.assertEqual(frame.ms, 85)
                    self.assertEqual(frame.contacts, self.source.frames[0].contacts)
                    self.assertEqual(frame.boxes, self.source.frames[0].boxes)
                    marks = {"root": (6, 9)}
                    self.assertEqual(visible_pixels(result.layer("ink").images[i]), PAINT["ink"])
                    for layer, socket in (("fringe", "tip"), ("bevel", "fastener")):
                        dx, dy = expected[layer][abs(strength)][phase]
                        if strength < 0:
                            dx = -dx
                        self.assertEqual(
                            visible_pixels(result.layer(layer).images[i]),
                            {(x + dx, y + dy): rgba for (x, y), rgba in PAINT[layer].items()},
                            layer,
                        )
                        x, y = self.source.frames[0].sockets[socket]
                        marks[socket] = (x + dx, y + dy)
                    self.assertEqual({name: tuple(point) for name, point in frame.sockets.items()}, marks)
        self.assertEqual(self.source.fingerprint(), before)

    def test_half_pixels_round_to_nearest_with_symmetric_signs(self):
        result = wind.clusters(self.source, {"fringe": [[3, -3], [-3, 3]]}, levels=2)
        images = result.layer("fringe").images
        offsets = []
        for i in (2, 3, 6, 7):
            left, top, _, _ = images[i].getchannel("A").getbbox()
            offsets.append((left - 7, top - 6))
        left_first, left_second, right_first, right_second = offsets
        dx, dy = right_first
        self.assertIn(dx, (1, 2))
        self.assertIn(dy, (-2, -1))
        self.assertEqual(right_second, (-dx, -dy))
        self.assertEqual(left_first, (-dx, dy))
        self.assertEqual(left_second, (dx, -dy))

    def test_unmapped_sockets_stay_fixed_and_cels_are_editable(self):
        before = self.source.fingerprint()
        result = wind.clusters(self.source, {"fringe": [[2, 1]]}, levels=1)
        self.assertEqual(result.count, 3)
        for frame in result.frames:
            self.assertEqual(frame.ms, 100)
            self.assertEqual(frame.sockets, self.source.frames[0].sockets)

        result.frames[0].sockets["tip"] = (0, 0)
        result.layer("ink").images[0].putpixel((6, 9), (0, 0, 0, 0))
        self.assertEqual(result.frames[1].sockets["tip"], (9, 7))
        self.assertEqual(visible_pixels(result.layer("ink").images[1]), PAINT["ink"])
        self.assertEqual(self.source.fingerprint(), before)

    def test_upper_level_and_hold_limits_are_inclusive(self):
        result = wind.clusters(self.source, {"fringe": [[0, 0]]}, levels=31, ms=600000)
        self.assertEqual(result.count, 63)
        self.assertEqual(result.duration, 63 * 600000)

    def test_rejects_malformed_tracks(self):
        for tracks in (None, [], {}, {"fringe": []}, {"fringe": "00"}, {"missing": [[0, 0]]}):
            with self.subTest(tracks=tracks), self.assertRaises(ValueError):
                wind.clusters(self.source, tracks)
        with self.assertRaises(ValueError):
            wind.clusters(self.source, {"fringe": [[1, 0]], "bevel": [[1, 0], [1, 1]]})
        for offset in (None, [1], [1, 2, 3], "12", [1, 0.5], [True, 1], [1, "2"]):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                wind.clusters(self.source, {"fringe": [offset]})

    def test_rejects_invalid_sockets(self):
        for sockets in ([], {"missing": "fringe"}, {"tip": "missing"}, {"tip": "ink"}, {"tip": []}):
            with self.subTest(sockets=sockets), self.assertRaises(ValueError):
                wind.clusters(self.source, {"fringe": [[1, 0]]}, sockets=sockets)

    def test_rejects_multiple_source_cels(self):
        self.source.insert(1, copy_from=0)
        with self.assertRaises(ValueError):
            wind.clusters(self.source, {"fringe": [[1, 0]]})

    def test_rejects_invalid_levels_and_hold_times(self):
        for option, values in (
            ("levels", (0, 32, False, 2.5, "3")),
            ("ms", (0, -1, 600001, True, 1.5, "85")),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    wind.clusters(self.source, {"fringe": [[1, 0]]}, **{option: value})

    def test_rejects_ink_that_would_leave_any_edge(self):
        fringe = self.source.layer("fringe")
        for point, offset in (((1, 6), [2, 0]), ((17, 6), [2, 0]), ((7, 1), [0, -2]), ((7, 13), [0, 2])):
            with self.subTest(point=point, offset=offset):
                fringe.images[0].putpixel(point, (197, 57, 78, 161))
                before = self.source.fingerprint()
                with self.assertRaises(ValueError):
                    wind.clusters(self.source, {"fringe": [[0, 0], offset]})
                self.assertEqual(self.source.fingerprint(), before)
                fringe.images[0].putpixel(point, (0, 0, 0, 0))

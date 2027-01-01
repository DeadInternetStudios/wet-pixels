"""Check floating tool registration and brush delegation with synthetic cels."""

import sys
import unittest
from math import hypot, pi, sqrt
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.brush import Brush
from wet_pixels.stock import Mounted, Stock

BACKGROUND = (27, 49, 71, 255)
INK = (37, 75, 181, 128)


class StockTests(unittest.TestCase):
    def make_brush(self):
        return Brush(Image.new("RGBA", (40, 30), BACKGROUND), {"ink": INK})

    def assert_point(self, actual, expected):
        self.assertAlmostEqual(actual[0], expected[0])
        self.assertAlmostEqual(actual[1], expected[1])

    def test_half_pixel_contact_survives_projection(self):
        frame = Stock.between((0, 2.75), (7.5, 13.5), 11)
        self.assertEqual(frame.local(11, 0), (7.5, 13.5))
        self.assertEqual(frame.xy(11, 0), (8, 14))
        self.assertEqual(frame.child(11, 0).grip, (7.5, 13.5))

    def test_between_registers_fractional_contacts_before_rounding(self):
        grip, socket = (5.125, 7.75), (12.625, 4.25)
        frame = Stock.between(grip, socket, 4, span=0.5)
        self.assertEqual(frame.local(0, 0), grip)
        self.assertEqual(frame.local(4, 0), socket)
        self.assertEqual(frame.local(2, 0), (8.875, 6.0))
        self.assertEqual(frame.xy(4, 0), (13, 4))
        self.assertEqual(frame.xy(2, 0), (9, 6))
        self.assertAlmostEqual(hypot(*frame.across), 0.5)
        self.assertAlmostEqual(sum(u * v for u, v in zip(frame.along, frame.across)), 0)
        self.assertGreater(frame.across[0], 0)
        self.assertGreater(frame.across[1], 0)

    def test_turn_applies_projection_and_handedness_in_tool_coordinates(self):
        grip = (10.25, 12.75)
        diagonal = sqrt(2) / 2
        cases = (
            (-pi / 2, {}, (11.5, 9.25)),
            (-pi / 2, {"length": 0.5, "span": 0.25}, (10.5625, 11)),
            (-pi / 2, {"span": -1}, (9, 9.25)),
            (-pi / 2, {"length": -1, "span": 0}, (10.25, 16.25)),
            (3 * pi / 4, {}, (10.25 - 4.75 * diagonal, 12.75 + 2.25 * diagonal)),
        )
        for radians, options, expected in cases:
            with self.subTest(radians=radians, options=options):
                frame = Stock.turn(grip, radians, **options)
                self.assertEqual(frame.local(0, 0), grip)
                self.assert_point(frame.local(3.5, 1.25), expected)

    def test_nested_frames_compose_fractional_origins_and_bases(self):
        brush = self.make_brush()
        parent = Stock((20.25, 18.75), (2, 0.5), (-0.5, 1.5)).ink(brush)
        child = parent.child(2.5, -1, radians=pi / 2, length=0.5, span=-2)
        grandchild = child.child(3, -2, radians=-pi / 2, length=2, span=0.5)
        self.assertIs(child.brush, brush)
        self.assertIs(grandchild.brush, brush)
        self.assertEqual(child.frame.grip, (25.75, 18.5))
        self.assert_point(child.frame.local(2, 3), (37.25, 23))
        self.assert_point(grandchild.frame.grip, (17, 18.75))
        self.assert_point(grandchild.frame.local(1.5, -2), (5.25, 15))
        self.assertEqual(grandchild.xy(1.5, -2), (5, 15))
        grandchild.dot("ink", (1.5, -2))
        expected = self.make_brush()
        expected.dot("ink", (5, 15))
        self.assertEqual(brush.image.tobytes(), expected.image.tobytes())

    def test_mounted_shapes_paint_the_same_pixels_as_brush_primitives(self):
        frame = Stock((12.25, 10.75), (1.5, 0.75), (-0.5, 1.25))
        cases = (
            ("dot", ((1, 2), (-2, -1)), {}, "dot", ((13, 14), (10, 8)), {}),
            (
                "line",
                ((0, 0), (4, -2), (-3, 3)),
                {"width": 3},
                "line",
                ((12, 11), (19, 11), (6, 12)),
                {"width": 3},
            ),
            ("poly", ((-1, -1), (2, -1), (3, 3)), {}, "poly", ((11, 9), (16, 11), (15, 17)), {}),
            ("rect", (-2, 2, 2, 4), {}, "poly", ((8, 12), (14, 15), (13, 17), (7, 14)), {}),
            ("oval", (0, 0, 4, 2), {"steps": 4}, "poly", ((18, 14), (11, 13), (6, 8), (13, 8)), {}),
        )
        for mounted_method, local, mounted_options, brush_method, world, brush_options in cases:
            with self.subTest(method=mounted_method):
                actual, expected = self.make_brush(), self.make_brush()
                getattr(frame.ink(actual), mounted_method)("ink", *local, **mounted_options)
                getattr(expected, brush_method)("ink", *world, **brush_options)
                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_invalid_frame_inputs_raise(self):
        for grip in ((1,), (1, 2, 3), (True, 2), (1, float("nan")), (float("inf"), 2)):
            with self.subTest(grip=grip), self.assertRaises(ValueError):
                Stock(grip, (1, 0), (0, 1))
        for radians, options in ((float("inf"), {}), (0, {"length": "1"}), (0, {"span": False})):
            with self.subTest(radians=radians, options=options), self.assertRaises(ValueError):
                Stock.turn((0, 0), radians, **options)
        for socket, reach in (((0, 0), 1), ((1, 0), 0), ((1, 0), -1), ((1, 0), float("inf"))):
            with self.subTest(socket=socket, reach=reach), self.assertRaises(ValueError):
                Stock.between((0, 0), socket, reach)
        frame = Stock.turn((0, 0), 0)
        with self.assertRaises(ValueError):
            frame.child(0, float("nan"))
        with self.assertRaises(TypeError):
            frame.ink(None)
        with self.assertRaises(TypeError):
            Mounted(self.make_brush(), None)

    def test_invalid_strokes_leave_the_cel_intact(self):
        brush = self.make_brush()
        before = brush.image.tobytes()
        mounted = Stock.turn((10, 10), pi / 2).ink(brush)
        cases = (
            ("dot", ((0, 0), (float("nan"), 1)), {}),
            ("line", ((0, 0), (1, 1)), {"width": 0}),
            ("poly", ((0, 0), (1, 1)), {}),
            ("oval", (0, 0, -1, 2), {}),
            ("oval", (0, 0, 2, float("inf")), {}),
            ("oval", (0, 0, 2, 2), {"steps": 3}),
            ("oval", (0, 0, 2, 2), {"steps": 4097}),
            ("oval", (0, 0, 2, 2), {"steps": 4.0}),
        )
        for method, points, options in cases:
            with self.subTest(method=method, points=points, options=options):
                with self.assertRaises(ValueError):
                    getattr(mounted, method)("ink", *points, **options)
                self.assertEqual(brush.image.tobytes(), before)

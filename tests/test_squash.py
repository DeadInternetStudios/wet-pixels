"""Check squash geometry and contour painting with synthetic cels."""

import sys
import unittest
from math import pi
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.brush import Brush
from wet_pixels.squash import Contour, Squash
from wet_pixels.stock import Stock

BACKGROUND = (27, 49, 71, 255)
INK = (37, 75, 181, 128)
FRAME = Stock.turn((12.25, 12.75), 0)


class SquashTests(unittest.TestCase):
    def make_brush(self):
        return Brush(Image.new("RGBA", (30, 30), BACKGROUND), {"ink": INK})

    def assert_point(self, actual, expected):
        self.assertAlmostEqual(actual[0], expected[0])
        self.assertAlmostEqual(actual[1], expected[1])

    def test_jacobian_preserves_area_inside_either_taper(self):
        step = 1e-4
        for taper in (0.25, -0.25):
            shape = Squash(FRAME, 8, stretch=0.75, taper=taper, lean=4)
            for x, y in ((-3, -1), (0, -4), (2.5, -7)):
                with self.subTest(taper=taper, x=x, y=y):
                    left, right = shape.deform(x - step, y), shape.deform(x + step, y)
                    above, below = shape.deform(x, y - step), shape.deform(x, y + step)
                    dx = tuple((b - a) / (2 * step) for a, b in zip(left, right))
                    dy = tuple((b - a) / (2 * step) for a, b in zip(above, below))
                    self.assertAlmostEqual(dx[0] * dy[1] - dx[1] * dy[0], 1, places=7)

    def test_baseline_stays_registered_and_both_ends_continue_at_constant_stretch(self):
        shape = Squash(FRAME, 8, stretch=0.75, taper=0.25, lean=4)
        self.assertEqual(shape.local(0, 0), FRAME.grip)
        cases = (
            ((-2, 0), (-4, 0)),
            ((2, 0), (4, 0)),
            ((2, 2), (4, 1)),
            ((2, -8), (6, -6)),
            ((2, -10), (6, -8)),
        )
        for rest, posed in cases:
            with self.subTest(rest=rest):
                self.assert_point(shape.deform(*rest), posed)

    def test_smooth_bend_and_signed_camera_projection(self):
        shape = Squash(FRAME, 8, stretch=0.75, taper=0.25, lean=4)
        for y, posed in ((-2, (0.625, -1.125)), (-4, (2, -2.5)), (-6, (3.375, -4.125))):
            with self.subTest(y=y):
                self.assert_point(shape.deform(0, y), posed)

        for span, local, snapped in (
            (0.75, (21.09375, 20.0625), (21, 20)),
            (-0.75, (19.40625, 20.0625), (19, 20)),
        ):
            with self.subTest(span=span):
                frame = Stock.turn((20.25, 18.75), pi / 2, length=0.5, span=span)
                shape = Squash(frame, 8, stretch=0.75, taper=0.25, lean=4)
                self.assert_point(shape.local(1.25, -2), local)
                self.assertEqual(shape.xy(1.25, -2), snapped)
                self.assertEqual(shape.ink(self.make_brush()).xy(1.25, -2), snapped)

    def test_primitives_paint_the_expected_pixel_paths(self):
        shape = Squash(FRAME, 4, lean=4)
        cases = (
            ("dot", ((0, -1.5), (1.375, -4.25)), {}, "dot", ((14, 11), (18, 8))),
            (
                "line",
                ((-1, 0), (-1, -4), (1, -4)),
                {"width": 3},
                "line",
                ((11, 13), (12, 12), (13, 11), (15, 10), (15, 9), (17, 9)),
            ),
            (
                "poly",
                ((-2, 0), (2, 0), (1, -4)),
                {},
                "poly",
                ((10, 13), (14, 13), (15, 12), (16, 11), (17, 10), (17, 9), (16, 10), (14, 11), (12, 12)),
            ),
            (
                "rect",
                (-2, -3, 1, -1),
                {},
                "poly",
                ((14, 10), (17, 10), (15, 11), (14, 12), (11, 12), (12, 11)),
            ),
            (
                "oval",
                (0, -2, 2, 1.6),
                {"steps": 4},
                "poly",
                ((16, 11), (14, 12), (12, 12), (12, 11), (14, 10), (16, 9), (16, 10)),
            ),
        )
        for method, rest, options, brush_method, posed in cases:
            with self.subTest(method=method):
                actual, expected = self.make_brush(), self.make_brush()
                getattr(shape.ink(actual), method)("ink", *rest, **options)
                brush_options = options if method == "line" else {}
                getattr(expected, brush_method)("ink", *posed, **brush_options)
                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_short_edges_keep_their_distinct_snapped_endpoints(self):
        shape = Squash(FRAME, 4, lean=4)
        actual, expected = self.make_brush(), self.make_brush()
        contour = shape.ink(actual)
        points = ((0, 0), (0.05, -0.05), (0.625, -0.2))
        self.assertEqual(contour.trace(points), ((12, 13), (13, 13)))
        contour.line("ink", *points)
        expected.line("ink", (12, 13), (13, 13))
        self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_collapsed_contours_paint_the_one_snapped_pixel(self):
        shape = Squash(FRAME, 4, lean=4)
        expected = self.make_brush()
        expected.dot("ink", (12, 13))
        cases = (
            ("line", ((0, 0), (0.1, -0.2))),
            ("poly", ((0, 0), (0.1, -0.1), (0.1, -0.2))),
            ("rect", (0, -0.2, 0.1, 0)),
            ("oval", (0, 0, 0, 0)),
        )
        for method, rest in cases:
            with self.subTest(method=method):
                actual = self.make_brush()
                getattr(shape.ink(actual), method)("ink", *rest)
                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_invalid_rigs_and_coordinates_raise(self):
        cases = (
            (None, 4, {}),
            (FRAME, 0, {}),
            (FRAME, -1, {}),
            (FRAME, float("inf"), {}),
            (FRAME, 4, {"stretch": True}),
            (FRAME, 4, {"stretch": 0.25, "taper": 0.2}),
            (FRAME, 4, {"stretch": 7.5, "taper": -0.75}),
            (FRAME, 4, {"taper": float("nan")}),
            (FRAME, 4, {"lean": "1"}),
        )
        for frame, height, options in cases:
            with self.subTest(frame=frame, height=height, options=options), self.assertRaises(ValueError):
                Squash(frame, height, **options)

        shape = Squash(FRAME, 4)
        for rest in ((True, 0), (1, float("inf")), (float("nan"), 2)):
            with self.subTest(rest=rest), self.assertRaises(ValueError):
                shape.deform(*rest)
        with self.assertRaises(ValueError):
            shape.ink(None)
        with self.assertRaises(ValueError):
            Contour(self.make_brush(), None)

    def test_invalid_strokes_leave_the_cel_intact(self):
        brush = self.make_brush()
        before = brush.image.tobytes()
        contour = Squash(FRAME, 4, lean=4).ink(brush)
        cases = (
            ("dot", ((0, 0), (float("nan"), 1)), {}),
            ("line", ((0, 0),), {}),
            ("line", ((0, 0), (1, 1)), {"width": 0}),
            ("line", ((0, 0), (0, -1), (0, -8194)), {}),
            ("poly", ((0, 0), (1, 1)), {}),
            ("oval", (True, 0, 2, 2), {}),
            ("oval", (0, "1", 2, 2), {}),
            ("oval", (0, 0, -1, 2), {}),
            ("oval", (0, 0, 2, float("inf")), {}),
            ("oval", (0, 0, 2, 2), {"steps": 3}),
            ("oval", (0, 0, 2, 2), {"steps": 1025}),
            ("oval", (0, 0, 2, 2), {"steps": 4.0}),
        )
        for method, rest, options in cases:
            with self.subTest(method=method, rest=rest, options=options):
                with self.assertRaises(ValueError):
                    getattr(contour, method)("ink", *rest, **options)
                self.assertEqual(brush.image.tobytes(), before)

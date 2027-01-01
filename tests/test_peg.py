"""Check pixel registration and compositing with synthetic cels."""

import sys
import unittest
from dataclasses import FrozenInstanceError
from itertools import product
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.brush import CLEAR, Brush
from wet_pixels.peg import Peg

BACKGROUND = (27, 49, 71, 255)
A = (200, 39, 51, 255)
B = (37, 75, 181, 128)
AXES = {
    (0, False): ((1, 0), (0, 1)),
    (1, False): ((0, 1), (-1, 0)),
    (2, False): ((-1, 0), (0, -1)),
    (3, False): ((0, -1), (1, 0)),
    (0, True): ((-1, 0), (0, 1)),
    (1, True): ((0, -1), (-1, 0)),
    (2, True): ((1, 0), (0, -1)),
    (3, True): ((0, 1), (1, 0)),
}


def locate(origin, axes, position):
    x, y = position
    (ux, uy), (vx, vy) = axes
    return (origin[0] + x * ux + y * vx, origin[1] + x * uy + y * vy)


class PegTests(unittest.TestCase):
    def make_brush(self):
        return Brush(Image.new("RGBA", (13, 11), BACKGROUND), {"a": A, "b": B})

    def assert_cel(self, brush, changes):
        expected = Image.new("RGBA", brush.image.size, BACKGROUND)
        for position, color in changes.items():
            expected.putpixel(position, color)
        self.assertEqual(brush.image.tobytes(), expected.tobytes())

    def test_nested_frames_compose_all_pairs_of_orientations(self):
        brush = self.make_brush()
        origin, child_offset, grandchild_offset = (6, 5), (2, -3), (-1, 2)
        for outer, inner in product(AXES, repeat=2):
            with self.subTest(outer=outer, inner=inner):
                parent = Peg(brush, origin, turns=outer[0], mirror=outer[1])
                child = parent.child(*child_offset, turns=inner[0], mirror=inner[1])
                grandchild = child.child(*grandchild_offset, turns=3, mirror=True)
                self.assertIs(grandchild.brush, brush)
                for position in ((0, 0), (1, 0), (0, 1), (-3, 4)):
                    self.assertEqual(parent.xy(*position), locate(origin, AXES[outer], position))
                    in_parent = locate(child_offset, AXES[inner], position)
                    self.assertEqual(child.xy(*position), locate(origin, AXES[outer], in_parent))
                    in_child = locate(grandchild_offset, AXES[3, True], position)
                    in_parent = locate(child_offset, AXES[inner], in_child)
                    self.assertEqual(grandchild.xy(*position), locate(origin, AXES[outer], in_parent))

    def test_origin_is_immutable_and_turns_wrap(self):
        brush = self.make_brush()
        origin = [6, 5]
        parent = Peg(brush, origin, turns=-5)
        child = parent.child(2, 1, turns=9)
        origin[0] = 9
        self.assertEqual(parent.origin, (6, 5))
        self.assertEqual(parent.xy(2, 1), (7, 3))
        self.assertEqual(child.xy(2, 1), (9, 4))
        with self.assertRaises(FrozenInstanceError):
            parent.origin = (9, 5)

    def test_rectangular_text_stamp_in_every_orientation(self):
        origin = (6, 5)
        key = {"x": "#4bc34980", "~": "a", ".": "a", " ": "a"}
        local_changes = {(-2, 1): A, (-1, 1): B, (-2, 2): CLEAR, (0, 2): (75, 195, 73, 128)}
        for (turns, mirror), axes in AXES.items():
            with self.subTest(turns=turns, mirror=mirror):
                brush = self.make_brush()
                Peg(brush, origin, turns=turns, mirror=mirror).rows(-2, 1, "\nab.\n~ x\n", key=key)
                changes = {
                    locate(origin, axes, position): color for position, color in local_changes.items()
                }
                self.assert_cel(brush, changes)

    def test_ragged_rows_keep_their_local_left_edge_and_blank_rows(self):
        brush = self.make_brush()
        parent = Peg(brush, (6, 4), turns=3, mirror=True)
        child = parent.child(1, 2, turns=2)
        child.rows(-1, 1, ["a~.", "", " b", "a"])
        self.assert_cel(brush, {(7, 6): A, (7, 5): CLEAR, (5, 5): B, (4, 6): A})
        self.assertEqual(child.at(0, 3), B)

    def test_stamp_can_reach_the_bottom_and_right_edges(self):
        brush = self.make_brush()
        peg = Peg(brush, (10, 9), turns=3, mirror=True)
        peg.rows(0, 0, ("ab", "~a", "ba"))
        self.assert_cel(
            brush, {(10, 9): A, (10, 10): B, (11, 9): CLEAR, (11, 10): A, (12, 9): B, (12, 10): A}
        )

    def test_clipped_stamp_is_rejected_before_it_paints_or_erases(self):
        brush = self.make_brush()
        peg = Peg(brush, (6, 5), turns=3, mirror=True)
        for position in ((0, -7), (-6, 0), (0, 5), (5, 0)):
            with self.subTest(position=position):
                with self.assertRaisesRegex(ValueError, "stamp would clip"):
                    peg.rows(*position, ("a.", "~.", "  "))
                self.assert_cel(brush, {})

    def test_shapes_use_the_transformed_brush_coordinates(self):
        cases = (
            ("dot", ((1, 2), (-1, 3)), ((4, 5), (3, 7)), {}),
            ("line", ((0, 0), (3, -2), (-1, 1)), ((6, 6), (8, 3), (5, 7)), {"width": 2}),
            ("poly", ((-1, 1), (2, 1), (3, -2)), ((5, 7), (5, 4), (8, 3)), {}),
            ("rect", (-2, 1, 3, 4), (2, 3, 5, 8), {}),
            ("ellipse", (-2, 1, 3, 4), (2, 3, 5, 8), {}),
        )
        for method, local, world, options in cases:
            with self.subTest(method=method):
                actual, expected = self.make_brush(), self.make_brush()
                peg = Peg(actual, (6, 6), turns=1, mirror=True)
                getattr(peg, method)("b", *local, **options)
                getattr(expected, method)("b", *world, **options)
                self.assertEqual(actual.image.tobytes(), expected.image.tobytes())

    def test_shapes_clip_and_out_of_bounds_reads_raise(self):
        brush = self.make_brush()
        peg = Peg(brush, (1, 1), turns=1)
        peg.dot("a", (0, 0), (0, 2))
        peg.rect("b", 1, 0, 2, 2)
        self.assert_cel(brush, {(1, 1): A, (0, 2): B, (0, 3): B, (1, 2): B, (1, 3): B})
        self.assertEqual(peg.at(0, 0), A)
        with self.assertRaisesRegex(ValueError, "outside this cel"):
            peg.at(0, 2)

    def test_invalid_transforms_raise(self):
        brush = self.make_brush()
        peg = Peg(brush, (6, 5))
        with self.assertRaises(TypeError):
            Peg(None, (6, 5))
        for origin in ((1,), (1, 2, 3), (True, 2), (1.5, 2), (1, 32768)):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                Peg(brush, origin)
        for options in ({"turns": False}, {"turns": 1.0}, {"mirror": 1}, {"mirror": None}):
            with self.subTest(options=options):
                with self.assertRaises(ValueError):
                    Peg(brush, (6, 5), **options)
                with self.assertRaises(ValueError):
                    peg.child(0, 0, **options)
        with self.assertRaises(ValueError):
            peg.xy(False, 0)

    def test_invalid_stamps_leave_the_cel_intact(self):
        brush = self.make_brush()
        peg = Peg(brush, (6, 5), turns=1, mirror=True)
        for pattern in ("", [], ["", ""], ["a", 1], "a~\n.z"):
            with self.subTest(pattern=pattern):
                with self.assertRaises(ValueError):
                    peg.rows(0, 0, pattern)
                self.assert_cel(brush, {})

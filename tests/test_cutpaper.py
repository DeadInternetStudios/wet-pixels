"""Check cutpaper visibility and ink transfer on synthetic sheets."""

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.cutpaper import join_slivers, transfer

try:
    import numpy
except ImportError:
    numpy = None


def flat_chart(size, *, depth=0, offset=(0, 0)):
    dx, dy = offset
    return size, 1, 1, lambda x, y: (x + dx, y + dy, depth)


@unittest.skipIf(numpy is None, "Optional cutpaper requires NumPy")
class CutpaperTests(unittest.TestCase):
    def test_identity_keeps_rgba_bytes_and_interpolates_depth(self):
        pixels = numpy.array(
            [
                [(83, 2, 19, 255), (7, 9, 4, 1), (1, 10, 5, 127)],
                [(6, 8, 41, 65), (12, 3, 5, 255), (9, 40, 2, 17)],
            ],
            dtype=numpy.uint8,
        )
        page = Image.fromarray(pixels)
        plan = transfer(page.size, [(page.size, 2, 3, lambda x, y: (x, y, 5 + 2 * x - 3 * y))])

        ink, depth = plan.lay(page, floor=6)

        self.assertEqual((ink.mode, ink.size), ("RGBA", (3, 2)))
        numpy.testing.assert_array_equal(ink, pixels)
        numpy.testing.assert_allclose(depth, [[5, 7, 9], [2, 4, 6]])

    def test_nearer_sheet_wins_and_later_chart_breaks_equal_depth_ties(self):
        size = (2, 1)
        first = Image.new("RGBA", size, (9, 13, 61, 40))
        second = Image.new("RGBA", size, (31, 4, 124, 255))
        cases = ((3, 1, first), (-4, -2, second), (2, 2, second))
        for first_z, second_z, expected in cases:
            with self.subTest(first_z=first_z, second_z=second_z):
                plan = transfer(size, [flat_chart(size, depth=first_z), flat_chart(size, depth=second_z)])
                ink, depth = plan.lay(first, second)

                self.assertEqual(ink.tobytes(), expected.tobytes())
                numpy.testing.assert_array_equal(depth, [[max(first_z, second_z)] * 2])

    def test_reused_fold_exposes_ink_under_alpha_zero(self):
        plan = transfer((1, 1), [((2, 1), 2, 1, lambda x, y: (abs(x - 0.5) - 0.5, y, x))])
        back = (57, 13, 30, 255)
        front = (12, 71, 5, 1)
        hidden = (211, 199, 101, 0)
        cases = (
            ((back, front), front, 1),
            ((back, hidden), back, 0),
            ((hidden, hidden), (0, 0, 0, 0), -float("inf")),
            ((back, front), front, 1),
        )
        for index, (pixels, expected, expected_z) in enumerate(cases):
            with self.subTest(page=index):
                page = Image.new("RGBA", (2, 1))
                page.putdata(pixels)
                ink, depth = plan.lay(page)

                self.assertEqual(ink.getpixel((0, 0)), expected)
                numpy.testing.assert_array_equal(depth, [[expected_z]])

    def test_sheet_is_clipped_to_target_bounds(self):
        size = (3, 2)
        paper = (51, 74, 13, 255)
        mark = (18, 30, 91, 61)
        page = Image.new("RGBA", size, paper)
        page.putpixel((1, 0), mark)
        plan = transfer(size, [flat_chart(size, depth=4, offset=(-1, 1))])
        expected = Image.new("RGBA", size)
        expected.putpixel((0, 1), mark)
        expected.putpixel((1, 1), paper)

        ink, depth = plan.lay(page)

        self.assertEqual(ink.tobytes(), expected.tobytes())
        empty = -float("inf")
        numpy.testing.assert_array_equal(depth, [[empty, empty, empty], [4, 4, empty]])

    def test_off_canvas_and_edge_on_sheets_leave_no_coverage(self):
        size = (2, 2)
        page = Image.new("RGBA", size, (79, 14, 53, 255))
        for chart in (flat_chart(size, offset=(3, -3)), (size, 1, 1, lambda x, y: (0, y, x))):
            with self.subTest(chart=chart):
                ink, depth = transfer(size, [chart]).lay(page, floor=1)

                self.assertEqual(ink.tobytes(), bytes(16))
                numpy.testing.assert_array_equal(depth, numpy.full((2, 2), -numpy.inf))

    def test_coverage_floor_counts_the_center_twice(self):
        size = (1, 1)
        page = Image.new("RGBA", size, (19, 5, 132, 200))
        for offset, coverage in ((0.3, 1), (0.0, 2)):
            with self.subTest(offset=offset):
                plan = transfer(size, [(size, 1, 1, lambda x, y: (offset + x * 0.2, y * 0.2, 1))])

                kept, depth = plan.lay(page, floor=coverage)
                dropped, uncovered = plan.lay(page, floor=coverage + 1)

                self.assertEqual(kept.tobytes(), page.tobytes())
                numpy.testing.assert_array_equal(depth, [[1]])
                self.assertEqual(dropped.tobytes(), bytes(4))
                numpy.testing.assert_array_equal(uncovered, [[-numpy.inf]])

    def test_rejects_invalid_canvas_charts_and_projections(self):
        size = (2, 2)
        cases = (
            ("canvas", (0, 2), [flat_chart(size)]),
            ("no charts", size, []),
            ("chart extent", size, [flat_chart((2.0, 2))]),
            ("grid extent", size, [(size, 1, False, lambda x, y: (x, y, 0))]),
            ("missing Z", size, [(size, 1, 1, lambda x, y: (x, y))]),
            ("nonfinite projection", size, [(size, 1, 1, lambda x, y: (x, y, float("nan")))]),
        )
        for name, canvas, charts in cases:
            with self.subTest(case=name), self.assertRaises(ValueError):
                transfer(canvas, charts)

    def test_rejects_unregistered_pages_and_invalid_coverage_floors(self):
        size = (2, 2)
        page = Image.new("RGBA", size)
        plan = transfer(size, [flat_chart(size)])
        for pages in ((), (page, page), (Image.new("RGBA", (1, 2)),), (Image.new("RGB", size),)):
            with self.subTest(pages=pages), self.assertRaises(ValueError):
                plan.lay(*pages)
        for floor in (0, 7, True, 2.0):
            with self.subTest(floor=floor), self.assertRaises(ValueError):
                plan.lay(page, floor=floor)

    def test_sliver_join_leaves_a_hole_within_one_island(self):
        page = Image.new("RGBA", (3, 3), (25, 30, 78, 255))
        witness = page.copy()
        page.putpixel((1, 1), (21, 94, 2, 0))
        original = page.tobytes()

        joined = join_slivers(page, witness, bridge=True)

        self.assertEqual(joined.tobytes(), original)
        self.assertEqual(page.tobytes(), original)

    def test_sliver_join_adds_one_whole_witness_pixel_between_islands(self):
        page = Image.new("RGBA", (3, 3))
        page.paste((50, 8, 23, 255), (0, 0, 1, 3))
        page.paste((41, 63, 2, 231), (2, 0, 3, 3))
        witness = page.copy()
        marks = {(1, 0): (11, 42, 63, 1), (1, 1): (32, 54, 7, 127)}
        for position, mark in marks.items():
            witness.putpixel(position, mark)
        original = page.tobytes()

        joined = join_slivers(page, witness)

        changes = {
            (x, y): joined.getpixel((x, y))
            for y in range(page.height)
            for x in range(page.width)
            if joined.getpixel((x, y)) != page.getpixel((x, y))
        }
        self.assertIn(changes, [{position: mark} for position, mark in marks.items()])
        self.assertEqual(page.tobytes(), original)

    def test_sliver_join_borrows_a_neighbor_only_when_enabled(self):
        left = (41, 3, 71, 255)
        right = (63, 35, 18, 19)
        page = Image.new("RGBA", (3, 1))
        page.putdata((left, (0, 0, 0, 0), right))
        witness = Image.new("RGBA", page.size, (38, 21, 71, 0))

        self.assertEqual(join_slivers(page).tobytes(), page.tobytes())
        self.assertEqual(join_slivers(page, witness).tobytes(), page.tobytes())

        bridged = join_slivers(page, witness, bridge=True)

        self.assertEqual(bridged.getpixel((0, 0)), left)
        self.assertIn(bridged.getpixel((1, 0)), (left, right))
        self.assertEqual(bridged.getpixel((2, 0)), right)

    def test_sliver_join_leaves_wider_gaps(self):
        page = Image.new("RGBA", (4, 1))
        page.putpixel((0, 0), (15, 5, 68, 255))
        page.putpixel((3, 0), (71, 23, 41, 255))
        witness = Image.new("RGBA", page.size, (31, 51, 35, 127))

        joined = join_slivers(page, witness, bridge=True)

        self.assertEqual(joined.tobytes(), page.tobytes())

"""Check source matching and stamping on small, synthetic cels."""

import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.inlay import Inlay, apply

try:
    import numpy
except ImportError:
    numpy = None


INKS = {
    "a": (30, 40, 50, 255),
    "b": (120, 130, 140, 255),
    "c": (210, 220, 230, 255),
    "d": (50, 90, 120, 255),
    "v": (31, 40, 50, 255),
    "x": (80, 90, 100, 255),
    ".": (9, 8, 7, 0),
}
UNDER = (17, 23, 29, 127)
MARK = (240, 210, 180, 255)
PALETTE = {"m": MARK}


def cel(rows):
    image = Image.new("RGBA", (len(rows[0]), len(rows)))
    image.putdata([INKS[key] for row in rows for key in row])
    return image


class InlayDefinitionTests(unittest.TestCase):
    def test_rejects_empty_ragged_or_unconstrained_patterns(self):
        invalid = (
            ((), ("m",)),
            (("a",), ()),
            (("",), ("m",)),
            (("a", "aa"), ("m",)),
            (("a",), ("",)),
            (("a",), ("m", "mm")),
            (("..",), ("m",)),
        )
        for source, marks in invalid:
            with self.subTest(source=source, marks=marks), self.assertRaises(ValueError):
                Inlay.make(source, INKS, marks, PALETTE)

        with self.assertRaises(ValueError):
            Inlay.make(("a",), {"a": []}, ("m",), PALETTE)

    def test_rejects_invalid_offsets_and_reflection_scales(self):
        for offset in (None, 1, (), (1,), (1, 2, 3), (0, 0.5), (True, 0)):
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                Inlay.make(("a",), INKS, ("m",), PALETTE, offset=offset)

        stamp = Inlay.make(("a",), INKS, ("m",), PALETTE)
        for scale in (0, -1, 1.5, True):
            with self.subTest(scale=scale), self.assertRaises(ValueError):
                stamp.reflect(scale)


@unittest.skipIf(numpy is None, "Optional inlay stamping requires NumPy")
class InlayApplyTests(unittest.TestCase):
    def test_matches_colour_alternatives_and_wildcards_in_rgb_and_rgba(self):
        source = cel(("axb", "v.b", "axc", "xbx"))
        stamp = Inlay.make(
            ("A.B",), {"A": ["1e2832", INKS["v"], "#1e2832"], "B": INKS["b"][:3]}, ("m",), PALETTE
        )
        painted = Image.new("RGBA", (6, 8), UNDER)
        expected = painted.copy()
        expected.putpixel((0, 0), MARK)
        expected.putpixel((0, 2), MARK)

        for mode in ("RGB", "RGBA"):
            with self.subTest(mode=mode):
                report = []
                result = apply(source.convert(mode), painted, (stamp,), report=report)

                self.assertEqual((result.mode, result.size), ("RGBA", (6, 8)))
                self.assertEqual(result.tobytes(), expected.tobytes())
                self.assertCountEqual(report, [(0, 0, 0), (0, 0, 1)])
                self.assertTrue(all(type(value) is int for entry in report for value in entry))

    def test_reflection_mirrors_pattern_and_marks_at_the_scaled_offset(self):
        source = cel(("abxxbaxx", "xxxxxxxx"))
        stamp = Inlay.make(
            ("ab",), INKS, ("p.q", "r.."), {"p": MARK, "q": INKS["c"], "r": INKS["d"]}, offset=(2, 1)
        )
        reflected = stamp.reflect(3)
        painted = Image.new("RGBA", (24, 6), UNDER)
        expected = painted.copy()
        expected.putpixel((2, 1), MARK)
        expected.putpixel((4, 1), INKS["c"])
        expected.putpixel((2, 2), INKS["d"])
        expected.putpixel((13, 1), INKS["c"])
        expected.putpixel((15, 1), MARK)
        expected.putpixel((15, 2), INKS["d"])
        report = []

        result = apply(source, painted, (stamp, reflected), report=report)

        self.assertEqual(reflected.offset, (1, 1))
        self.assertEqual(result.tobytes(), expected.tobytes())
        self.assertEqual(report, [(0, 0, 0), (1, 4, 0)])

    def test_patterns_cannot_span_packed_cell_borders(self):
        source = cel(("xabx", "cxab", "dxxc", "xxxd"))
        painted = Image.new("RGBA", (8, 8), UNDER)
        horizontal = Inlay.make(("ab",), INKS, ("m",), PALETTE)
        vertical = Inlay.make(("c", "d"), INKS, ("m",), PALETTE)
        wider_than_cell = Inlay.make(("x..",), INKS, ("m",), PALETTE)
        expected = painted.copy()
        expected.putpixel((4, 2), MARK)
        expected.putpixel((6, 4), MARK)
        report = []

        result = apply(source, painted, (horizontal, vertical, wider_than_cell), cell=(2, 2), report=report)

        self.assertEqual(result.tobytes(), expected.tobytes())
        self.assertEqual(report, [(0, 2, 1), (1, 3, 2)])

    def test_overhanging_stamps_are_cropped_on_every_cell_edge(self):
        source = cel(("aa", "aa"))
        painted = Image.new("RGBA", (4, 4), UNDER)
        marks = ("dddd", "dabd", "dcad", "dddd")
        stamp = Inlay.make(("a",), INKS, marks, INKS, offset=(-1, -1))
        expected = cel(("abab", "caca", "abab", "caca"))

        result = apply(source, painted, (stamp,), cell=(1, 1))

        self.assertEqual(result.tobytes(), expected.tobytes())

    def test_zero_alpha_matches_ignore_hidden_rgb_and_stamp_alpha_is_exact(self):
        source = cel((".aa",))
        source.putpixel((1, 0), (*INKS["a"][:3], 1))
        painted = Image.new("RGBA", (6, 2), UNDER)
        painted.putpixel((1, 1), (14, 27, 41, 0))
        translucent = (228, 132, 44, 129)
        faint = (20, 33, 54, 1)
        on_clear = Inlay.make(
            ("t",), {"t": None}, ("ms", ".z"), {"m": translucent, "s": None, "z": (200, 100, 10, 0)}
        )
        on_faint = Inlay.make(("f",), {"f": "#1e283201"}, ("m",), {"m": faint}, offset=(1, 1))
        expected = painted.copy()
        expected.putpixel((0, 0), translucent)
        expected.putpixel((3, 1), faint)
        report = []

        result = apply(source, painted, (on_clear, on_faint), report=report)

        self.assertEqual(result.tobytes(), expected.tobytes())
        self.assertEqual(report, [(0, 0, 0), (1, 1, 0)])

    def test_overlapping_stamps_match_the_original_source_and_use_rule_order(self):
        source = cel(("ab",))
        painted = source.copy()
        before = source.tobytes()
        first = Inlay.make(("a",), INKS, ("ba",), INKS)
        second = Inlay.make(("b",), INKS, ("m",), PALETTE)
        report = []

        result = apply(source, painted, (first, second), report=report)

        self.assertEqual(result.tobytes(), bytes((*INKS["b"], *MARK)))
        self.assertEqual(report, [(0, 0, 0), (1, 1, 0)])
        self.assertEqual(source.tobytes(), before)
        self.assertEqual(painted.tobytes(), before)

    def test_rejects_invalid_cell_grids_and_painted_sheets(self):
        source = cel(("aaaa",) * 4)
        painted = Image.new("RGBA", (8, 8), UNDER)
        for cell in (
            (),
            False,
            0,
            2,
            (0, 2),
            (2, -1),
            (3, 2),
            (2, 3),
            (True, 2),
            (2, 2.0),
            (4,),
            (2, 2, 2),
        ):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                apply(source, painted, (), cell=cell)

        for mode, size in (("RGBA", (2, 2)), ("RGBA", (8, 4)), ("RGBA", (9, 8)), ("RGB", (8, 8))):
            with self.subTest(mode=mode, size=size), self.assertRaises(ValueError):
                apply(source, Image.new(mode, size), ())


if __name__ == "__main__":
    unittest.main()

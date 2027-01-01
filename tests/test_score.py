from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.score import Cue, cut


class ScoreTests(unittest.TestCase):
    def test_compacts_only_consecutive_exposures_with_the_same_snapped_values(self):
        first = Cue(1, (4.1, 7.2))
        matching = Cue(1, (4.4, 6.8))
        shifted = Cue(1, (4.6, 6.8))
        rows = cut(iter([17, 21, 6, 43, 9]), iter([first, matching, shifted, first, first]), frames=2)

        self.assertEqual(rows, [[38, 1, 4, 7, 0, False], [44, 1, 5, 7, 0, False], [96, 1, 4, 7, 0, False]])
        for end, *_ in rows:
            self.assertIs(type(end), int)

    def test_snaps_foot_and_origin_in_world_space_before_subtraction(self):
        rows = cut([11], [Cue(0, (11.6, -2.4))], origin=(10.4, -3.6), frames=1)

        self.assertEqual(rows, [[11, 0, 2, 2, 0, False]])

    def test_retains_changes_to_lamp_coordinates_orientation_lift_and_drawing(self):
        foot = (8, 21)
        cues = [
            Cue(2, foot, lift=2.6, mirror=True, lamp=(-2.6, -6.4)),
            Cue(2, foot, lift=2.6, mirror=True, lamp=(0, 0)),
            Cue(2, foot, lift=2.6, mirror=True),
            Cue(2, foot, lift=2.6),
            Cue(2, foot, lift=1.4),
            Cue(0, foot, lift=1.4),
        ]
        rows = cut([7] * len(cues), cues, origin=(2, 9), frames=3)

        self.assertEqual(
            rows,
            [
                [7, 2, 6, 12, 3, True, -3, -6],
                [14, 2, 6, 12, 3, True, 0, 0],
                [21, 2, 6, 12, 3, True],
                [28, 2, 6, 12, 3, False],
                [35, 2, 6, 12, 1, False],
                [42, 0, 6, 12, 1, False],
            ],
        )
        self.assertIs(rows[2][5], True)
        self.assertIs(rows[3][5], False)

    def test_requires_at_least_one_exposure_and_equal_iterable_lengths(self):
        cue = Cue(0, (0, 0))
        for holds, cues in (([], []), ([5], [cue, cue]), ([5, 7], [cue])):
            with self.subTest(holds=holds, cue_count=len(cues)), self.assertRaises(ValueError):
                cut(iter(holds), iter(cues), frames=1)

    def test_requires_positive_integer_drawings_and_holds(self):
        cue = Cue(0, (0, 0))
        for invalid in (0, -1, 1.0, True):
            with self.subTest(frames=invalid), self.assertRaises(ValueError):
                cut([5], [cue], frames=invalid)
            with self.subTest(hold=invalid), self.assertRaises(ValueError):
                cut([invalid], [cue], frames=1)

    def test_rejects_invalid_drawing_indices_and_exposure_attributes(self):
        for frame in (-1, 2, 0.0, True):
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                cut([5], [Cue(frame, (0, 0))], frames=2)
        for lift in (-0.1, float("nan"), float("inf")):
            with self.subTest(lift=lift), self.assertRaises(ValueError):
                cut([5], [Cue(0, (0, 0), lift=lift)], frames=1)
        with self.assertRaises(ValueError):
            cut([5], [Cue(0, (0, 0), mirror=1)], frames=1)

    def test_rejects_nonfinite_origin_foot_and_lamp_coordinates(self):
        for point in ((float("nan"), 0), (0, float("inf"))):
            with self.subTest(origin=point), self.assertRaises(ValueError):
                cut([5], [Cue(0, (0, 0))], origin=point, frames=1)
            with self.subTest(foot=point), self.assertRaises(ValueError):
                cut([5], [Cue(0, point)], frames=1)
            with self.subTest(lamp=point), self.assertRaises(ValueError):
                cut([5], [Cue(0, (0, 0), lamp=point)], frames=1)

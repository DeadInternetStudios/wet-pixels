"""Exercise the group solver with small, synthetic world-space tracks."""

from itertools import combinations
from math import dist, inf, nan
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.flock import arrange

try:
    import numpy as np
except ImportError:
    np = None


def closest_distance(paths):
    return min(dist(a, b) for beat in paths for a, b in combinations(beat, 2))


@unittest.skipIf(np is None, "Optional flock tests require NumPy")
class FlockTests(unittest.TestCase):
    def test_closest_pair_can_have_an_intervening_member(self):
        beat = ((0, 0, 0), (0.25, 8, 2), (0.5, 0, 0.25), (20, 1, -1))
        paths = np.tile(beat, (4, 1, 1))
        course = arrange(paths, 2, 0.25)

        self.assertAlmostEqual(course.closest, dist(beat[0], beat[2]), places=12)
        np.testing.assert_array_equal(course.tracks, paths)

    def test_crowding_preserves_each_barycentre_and_reports_remaining_gap(self):
        beat = ((-0.4, 0.05, 0.25), (0.2, 0.4, 0.15), (0.6, -0.05, 0.2), (12, 2, -3))
        paths = np.tile(beat, (8, 1, 1))
        paths[1:, 1, 1] = 4
        paths[1:, 2, 1] = -4
        paths += np.arange(8)[:, None, None] * np.array([0.75, -0.5, 0.25])
        original = paths.copy()
        course = arrange(paths, 1, 2, shoulder=0.125, steps=1)

        np.testing.assert_array_equal(paths, original)
        self.assertFalse(np.shares_memory(paths, course.tracks))
        np.testing.assert_allclose(course.tracks.mean(axis=1), original.mean(axis=1), rtol=0, atol=1e-12)
        self.assertGreater(course.closest, closest_distance(original))
        self.assertLess(course.closest, 2)
        self.assertAlmostEqual(course.closest, closest_distance(course.tracks), places=12)

    def test_contact_response_reaches_adjacent_beats_across_the_seam(self):
        paths = np.tile(((0, 0, 0), (4, 0, 0)), (8, 1, 1)).astype(float)
        paths[0, 1] = (0.5, -0.5, 0.5)
        instant = arrange(paths, 1, 2, shoulder=0)
        distributed = arrange(paths, 1, 2, shoulder=0.125)

        np.testing.assert_array_equal(instant.tracks[1:], paths[1:])
        for beat in (1, -1):
            with self.subTest(beat=beat):
                self.assertGreater(dist(distributed.tracks[beat, 0], paths[beat, 0]), 0.01)
        np.testing.assert_array_equal(distributed.tracks[2:-1], paths[2:-1])

    def test_separates_two_members_even_when_their_positions_coincide(self):
        for second in ((0.5, -0.5, 0.5), (0, 0, 0)):
            with self.subTest(second=second):
                paths = np.tile(((0, 0, 0), second), (4, 1, 1))
                course = arrange(paths, 2, 2)
                repeat = arrange(paths, 2, 2)

                self.assertGreaterEqual(course.closest, 2 - 1e-6)
                self.assertAlmostEqual(course.closest, closest_distance(course.tracks), places=12)
                self.assertEqual(course.closest, repeat.closest)
                np.testing.assert_array_equal(course.tracks, repeat.tracks)

    def test_clock_repeats_positions_and_velocities_and_can_seek_backwards(self):
        period = 2.0
        line = np.array(((0.0, 1.0, -0.5), (1.5, 2.0, 0.75), (5.0, 2.5, 0.5), (8.0, -1.0, 1.0)))
        paths = np.stack((line, line + (0, 0, 5)), axis=1)
        times = (0.0, 0.125, 0.5, 1.375, 1.875)
        for advance in ((0.0, 0.0, 0.0), (12.0, -6.0, 2.0)):
            course = arrange(paths, period, 2, advance=advance)
            samples = [course.at(time) for time in times]
            for beat, expected in enumerate(paths):
                position, _ = course.at(beat * period / len(paths))
                np.testing.assert_array_equal(position, expected)
            for time, (position, velocity) in reversed(list(zip(times, samples, strict=True))):
                with self.subTest(advance=advance, time=time):
                    again_position, again_velocity = course.at(time)
                    np.testing.assert_array_equal(again_position, position)
                    np.testing.assert_array_equal(again_velocity, velocity)
                    for cycles in (-4, -1, 1, 3):
                        moved, speed = course.at(time + cycles * period)
                        shift = cycles * np.asarray(advance)
                        np.testing.assert_allclose(moved, position + shift, rtol=0, atol=1e-12)
                        np.testing.assert_allclose(speed, velocity, rtol=0, atol=1e-12)

    def test_velocity_matches_position_derivative_at_the_seam_and_between_beats(self):
        line = np.array(((0, 0, 0), (2, 0, 1), (2, -1, 0), (4, 0, 1)))
        paths = np.stack((line, line + (0, 0, 4)), axis=1)
        course = arrange(paths, 2, 2, advance=(6, 0, 2))
        delta = 1e-6
        for time in (-2.0, -0.17, 0.31, 2.0):
            with self.subTest(time=time):
                _, velocity = course.at(time)
                before, _ = course.at(time - delta)
                after, _ = course.at(time + delta)
                np.testing.assert_allclose(velocity, (after - before) / (2 * delta), rtol=0, atol=1e-5)

    def test_rejects_invalid_paths_solver_settings_and_clock(self):
        paths = np.tile(((0, 0, 0), (4, 0, 0)), (4, 1, 1)).astype(float)
        for shape in ((4, 2), (3, 2, 3), (4, 1, 3), (4, 2, 2), (4, 1025, 3)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                arrange(np.zeros(shape), 2, 2)
        invalid = paths.copy()
        invalid[0, 0, 0] = nan
        with self.assertRaises(ValueError):
            arrange(invalid, 2, 2)
        defaults = {"period": 2, "spacing": 2}
        for options in (
            {"period": 0},
            {"period": inf},
            {"spacing": -1},
            {"spacing": nan},
            {"advance": (1, 0)},
            {"advance": (1, 0, inf)},
            {"shoulder": -0.1},
            {"shoulder": 1},
            {"steps": True},
            {"steps": 1.0},
            {"steps": 0},
            {"steps": 257},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                arrange(paths, **(defaults | options))
        course = arrange(paths, **defaults)
        for time in (nan, inf, -inf):
            with self.subTest(time=time), self.assertRaises(ValueError):
                course.at(time)

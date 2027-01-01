from math import cos, dist, inf, nan, pi, sin
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.footsteps import Sole, Step, Walk


MARKS = (
    (0.25, 2.5, -4.0),
    (0.50, 10.0, -7.0),
    (1.50, 16.0, -2.0),
    (1.75, 16.0, -2.0),
    (2.625, 7.0, 1.0),
)
TRACKS = (1.25, -0.75)
PLANTS = (
    ((-0.5, -2.75), (5.5, -4.75)),
    ((13.0, -5.75), (5.5, -4.75)),
    ((13.0, -5.75), (19.0, -2.75)),
    ((19.0, -0.75), (19.0, -2.75)),
    ((19.0, -0.75), (10.0, 0.25)),
)


class FootstepTests(unittest.TestCase):
    def setUp(self):
        self.walk = Walk(MARKS, stride=3.0, tracks=TRACKS)

    def test_support_foot_is_fixed_through_slopes_pause_and_turn(self):
        for beat, (a, b) in enumerate(zip(MARKS, MARKS[1:])):
            swing = beat % 2
            support = 1 - swing
            for fraction in (0.02, 0.16, 0.29, 0.50, 0.72, 0.86, 0.98):
                with self.subTest(beat=beat, fraction=fraction):
                    pose = self.walk.at(a[0] + fraction * (b[0] - a[0]))
                    self.assertEqual(pose.step, beat)
                    self.assertAlmostEqual(pose.progress, fraction)
                    self.assertEqual(pose.feet[support], Sole(PLANTS[beat][support]))
                    for position, start, end in zip(pose.root, a[1:], b[1:]):
                        self.assertGreaterEqual(position, min(start, end) - 1e-10)
                        self.assertLessEqual(position, max(start, end) + 1e-10)

                    moving = pose.feet[swing]
                    if fraction == 0.02:
                        self.assertEqual(moving, Sole(PLANTS[beat][swing]))
                    elif fraction == 0.98:
                        self.assertEqual(moving, Sole(PLANTS[beat + 1][swing]))
                    else:
                        self.assertFalse(moving.down)
                        if fraction == 0.50:
                            self.assertLess(
                                moving.point[1], min(PLANTS[beat][swing][1], PLANTS[beat + 1][swing][1])
                            )

    def test_marks_are_continuous_double_support(self):
        delta = 1e-6
        for beat, ((time, x, y), contacts) in enumerate(zip(MARKS, PLANTS)):
            with self.subTest(time=time):
                mark = self.walk.at(time)
                before, after = self.walk.at(time - delta), self.walk.at(time + delta)
                self.assertEqual(mark.root, (x, y))
                self.assertEqual(mark.step, beat)
                self.assertEqual(mark.progress, 0.0)
                self.assertAlmostEqual(mark.rise, 0.0)
                self.assertEqual(mark.feet, tuple(Sole(point) for point in contacts))
                for side in (before, after):
                    self.assertEqual(side.feet, mark.feet)
                    self.assertAlmostEqual(side.rise, mark.rise, places=8)
                    self.assertAlmostEqual(side.opposition, mark.opposition, places=8)
                for left, center, right in zip(before.root, mark.root, after.root):
                    incoming = (center - left) / delta
                    outgoing = (right - center) / delta
                    self.assertAlmostEqual(incoming, outgoing, delta=0.005)

    def test_endpoints_clamp_and_even_walk_can_restore_local_stance(self):
        walk = Walk(
            ((-1.0, 2.0, -3.0), (0.25, 8.0, -3.0), (1.20, 14.0, -3.0)), stride=3, tracks=TRACKS, first=1
        )
        start = Step((2.0, -3.0), (Sole((5.0, -1.75)), Sole((-1.0, -3.75))), 0, 0.0, 0.0, 0.0)
        end = Step((14.0, -3.0), (Sole((17.0, -1.75)), Sole((11.0, -3.75))), 2, 0.0, 0.0, 0.0)
        self.assertEqual(walk.at(-2.0), start)
        self.assertEqual(walk.at(-1.0), start)
        self.assertEqual(walk.at(1.20), end)
        self.assertEqual(walk.at(5.0), end)
        self.assertEqual(
            walk.at(2.0).feet, tuple(Sole((foot.point[0] + 12.0, foot.point[1])) for foot in start.feet)
        )
        self.assertEqual(walk.at(-0.4).feet[0], start.feet[0])
        self.assertFalse(walk.at(-0.4).feet[1].down)

    def test_reverse_and_discontinuous_seek_reproduce_the_same_poses(self):
        times = (-1.0, 0.25, 0.31, 0.47, 0.5, 0.96, 1.5, 1.56, 1.75, 2.30, 2.625, 4.0)
        expected = {time: self.walk.at(time) for time in times}
        for time in (*reversed(times), 1.56, 0.31, 2.30, 0.31):
            with self.subTest(time=time):
                self.assertEqual(self.walk.at(time), expected[time])

    def test_cadence_changes_preserve_contacts_and_normalized_swing(self):
        times = (-0.5, 1.0, 1.25, 2.25, 3.75)
        retimed_marks = tuple((time, x, y) for time, (_, x, y) in zip(times, MARKS))
        retimed_walk = Walk(retimed_marks, stride=3.0, tracks=TRACKS)
        for time, contacts in zip(times, PLANTS):
            self.assertEqual(retimed_walk.at(time).feet, tuple(Sole(point) for point in contacts))
        for beat, (a, b) in enumerate(zip(MARKS, MARKS[1:])):
            with self.subTest(beat=beat):
                phase = 0.41
                original = self.walk.at(a[0] + phase * (b[0] - a[0]))
                adjusted = retimed_walk.at(times[beat] + phase * (times[beat + 1] - times[beat]))
                self.assertAlmostEqual(original.progress, adjusted.progress)
                self.assertAlmostEqual(original.rise, adjusted.rise)
                self.assertAlmostEqual(original.opposition, adjusted.opposition)
                for original_foot, adjusted_foot in zip(original.feet, adjusted.feet):
                    self.assertEqual(original_foot.down, adjusted_foot.down)
                    self.assertAlmostEqual(dist(original_foot.point, adjusted_foot.point), 0.0)
                    self.assertAlmostEqual(original_foot.angle, adjusted_foot.angle)
        self.assertNotAlmostEqual(self.walk.at(0.43).progress, retimed_walk.at(0.43).progress)

    def test_ankle_follows_sole_rotation_and_snapped_root_coordinates(self):
        for angle, expected in ((0.0, (3.0, -9.0)), (pi / 2, (8.0, -4.0)), (-pi / 2, (-2.0, -4.0))):
            with self.subTest(angle=angle):
                self.assertAlmostEqual(dist(Sole((3.0, -4.0), angle).ankle(5.0), expected), 0.0)

        local_positions = set()
        for time in (0.26, 0.31, 0.39, 0.47):
            pose = self.walk.at(time)
            root_x, root_y = map(round, pose.root)
            ankle_x, ankle_y = pose.feet[1].ankle(3.0)
            local = (ankle_x - root_x, ankle_y - root_y)
            local_positions.add(local)
            self.assertEqual((local[0] + root_x, local[1] + root_y), (5.5, -7.75))
        self.assertGreater(len(local_positions), 1)

    def test_rock_keeps_toe_and_heel_pivots_fixed_in_world_space(self):
        flat = Sole((3.0, -4.0))
        self.assertEqual(flat.rock(4.0, 0.0), flat)
        for pivot, angle, world_pivot in ((4.0, pi / 2, (7.0, -4.0)), (-2.0, -pi / 2, (1.0, -4.0))):
            with self.subTest(pivot=pivot):
                sole = flat.rock(pivot, angle)
                self.assertFalse(sole.down)
                self.assertEqual(sole.angle, angle)
                x, y = sole.point
                self.assertAlmostEqual(
                    dist((x + pivot * cos(angle), y + pivot * sin(angle)), world_pivot), 0.0
                )
                settled = sole.rock(pivot, 0.0)
                self.assertAlmostEqual(dist(settled.point, flat.point), 0.0)

    def test_rock_rejects_nonfinite_pivot_and_angle(self):
        sole = Sole((3.0, -4.0))
        for pivot, angle in ((nan, 0.0), (0.0, inf)):
            with (
                self.subTest(pivot=pivot, angle=angle),
                self.assertRaisesRegex(ValueError, "pivot and angle"),
            ):
                sole.rock(pivot, angle)

    def test_rejects_bad_marks_settings_and_seek_times(self):
        for marks in ((), MARKS[:1], ((0, 1), MARKS[1]), ((0, nan, 0), MARKS[1]), ((0, 0, inf), MARKS[1])):
            with self.subTest(marks=marks), self.assertRaisesRegex(ValueError, "finite walk marks"):
                Walk(marks)
        for marks in ((MARKS[1], MARKS[0]), (MARKS[0], MARKS[0])):
            with self.subTest(marks=marks), self.assertRaisesRegex(ValueError, "times must increase"):
                Walk(marks)
        for options in (
            {"tracks": (0.0,)},
            {"tracks": (0.0, inf)},
            {"stride": -1.0},
            {"lift": -1.0},
            {"roll": -0.1},
            {"push": -0.1},
            {"push": 1.1},
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, "foot lanes"):
                Walk(MARKS, **options)
        for lead in (-1, 2, 0.0, 1.0, False, True):
            with self.subTest(lead=lead), self.assertRaisesRegex(ValueError, "lead"):
                Walk(MARKS, first=lead)
        for time in (nan, inf, -inf):
            with self.subTest(time=time), self.assertRaisesRegex(ValueError, "finite time"):
                self.walk.at(time)

"""Synthetic flight and handoff checks for the prop relay."""

import sys
import unittest
from math import inf, log, nan
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.relay import Lob, Moment


def ballistic_lob(drag=0.0):
    # A two-second flight with initial velocity (3, 1, 7) and constant
    # acceleration (2, -4, -6) when drag is zero.
    return Lob(0.25, 2.25, (2, -3, 4), (12, -9, 6), gravity=6, drag=drag, current=(2, -4))


def hand_track(time):
    return 2 - time + 2 * time**2, -4 + 3 * time - time**2


def stage_track(time):
    return *hand_track(time), 7 - 2 * time + 3 * time**2


class PropRelayTests(unittest.TestCase):
    def assert_coordinates_close(self, actual, expected, *, delta):
        for value, reference in zip(actual, expected, strict=True):
            self.assertAlmostEqual(value, reference, delta=delta)

    def test_constant_acceleration_and_negligible_drag(self):
        for drag in (0.0, 1e-12):
            flight = ballistic_lob(drag)
            self.assertEqual(flight.at(0.25).spot, (2, -3, 4))
            self.assertEqual(flight.at(2.25).spot, (12, -9, 6))
            for time, spot, speed in (
                (0.25, (2, -3, 4), (3, 1, 7)),
                (1.25, (6, -4, 8), (5, -3, 1)),
                (2.25, (12, -9, 6), (7, -7, -5)),
            ):
                with self.subTest(drag=drag, time=time):
                    moment = flight.at(time)
                    self.assert_coordinates_close(moment.spot, spot, delta=1e-10)
                    self.assert_coordinates_close(moment.speed, speed, delta=1e-10)
                    self.assert_coordinates_close(moment.change, (2, -4, -6), delta=1e-10)

    def test_linear_drag_halves_excess_velocity_each_second(self):
        drag = log(2)
        # A terminal velocity of (4, -2, -6) plus an initial excess of
        # (4, 8, 16) with a one-second half-life gives these known samples.
        source = (3, -4, 5)
        target = (11 + 3 / drag, -8 + 6 / drag, -7 + 12 / drag)
        flight = Lob(-2, 0, source, target, gravity=6 * drag, drag=drag, current=(4 * drag, -2 * drag))
        self.assertEqual(flight.at(-2).spot, source)
        self.assertEqual(flight.at(0).spot, target)
        for time, spot, speed, acceleration in (
            (-2, source, (8, 6, 10), (-4 * drag, -8 * drag, -16 * drag)),
            (
                -1,
                (7 + 2 / drag, -6 + 4 / drag, -1 + 8 / drag),
                (6, 2, 2),
                (-2 * drag, -4 * drag, -8 * drag),
            ),
            (0, target, (5, 0, -2), (-drag, -2 * drag, -4 * drag)),
        ):
            with self.subTest(time=time):
                moment = flight.at(time)
                self.assert_coordinates_close(moment.spot, spot, delta=1e-10)
                self.assert_coordinates_close(moment.speed, speed, delta=1e-10)
                self.assert_coordinates_close(moment.change, acceleration, delta=1e-10)

    def test_snapping_keeps_the_rounded_projection(self):
        for spot, screen_y, ground, lift in (
            ((4.51, 7.49, 0.51), 6.98, (5, 7), 0),
            ((-2.51, -7.51, 1.98), -9.49, (-3, -8), 1),
        ):
            with self.subTest(spot=spot):
                moment = Moment(spot, (0, 0, 0), (0, 0, 0))
                self.assert_coordinates_close(moment.screen, (spot[0], screen_y), delta=1e-12)
                (x, y), snapped_lift = moment.snapped()
                self.assertEqual(((x, y), snapped_lift), (ground, lift))
                self.assertEqual((x, y - snapped_lift), tuple(round(axis) for axis in moment.screen))

    def test_rejects_projection_overflow(self):
        finite_vector = (0, 0, 0)
        overflowing_vector = (0, 1e308, -1e308)
        for field in ("spot", "speed", "change"):
            fields = dict(spot=finite_vector, speed=finite_vector, change=finite_vector)
            with self.subTest(field=field), self.assertRaises(ValueError):
                Moment(**{**fields, field: overflowing_vector})

        with self.assertRaises(ValueError):
            Lob(0, 1, overflowing_vector, overflowing_vector, gravity=0)

    def assert_one_sided_derivatives(self, sample, time, step, velocity, acceleration):
        samples = [sample(time + index * step) for index in range(5)]
        for positions, speed, change in zip(
            zip(*samples, strict=True), velocity, acceleration, strict=True
        ):
            origin, *neighbors = positions
            a, b, c, d = (point - origin for point in neighbors)
            # One-sided differences keep every sample on the same side of the join.
            self.assertAlmostEqual((48 * a - 36 * b + 16 * c - 3 * d) / (12 * step), speed, delta=1e-7)
            self.assertAlmostEqual(
                (-104 * a + 114 * b - 56 * c + 11 * d) / (12 * step**2), change, delta=2e-5
            )

    def test_grips_meet_at_exact_projected_position_with_continuous_derivatives(self):
        flight = ballistic_lob()
        lead, follow = 0.375, 0.625
        for arrival, contact_time, wrist, velocity in (
            (False, 0.25, (0, -4), (3, -6)),
            (True, 2.25, (10, -12), (7, -2)),
        ):
            grip = flight.grip(
                hand_track, arrival=arrival, lead=lead, follow=follow, offset=(-2, 3), step=1 / 4096
            )
            left, right = contact_time - lead, contact_time + follow
            with self.subTest(arrival=arrival):
                self.assertEqual(grip.at(contact_time), wrist)
                for time in (left - 3.0, left - 0.01, left, right, right + 0.01, right + 3.0):
                    self.assertEqual(grip.at(time), hand_track(time))

            for side in (-1, 1):
                step = side / 8192
                with self.subTest(arrival=arrival, join=contact_time, side=side):
                    self.assert_one_sided_derivatives(grip.at, contact_time, step, velocity, (2, 2))
                for time in (left, right):
                    with self.subTest(arrival=arrival, join=time, side=side):
                        self.assert_one_sided_derivatives(
                            grip.at, time, step, (-1 + 4 * time, 3 - 2 * time), (4, -2)
                        )

    def test_spatial_grasps_match_flight_and_track_derivatives(self):
        flight = ballistic_lob(drag=log(2))
        lead, follow = 0.375, 0.625
        offset = (-2, 3, 1.5)
        for arrival, contact_time in ((False, flight.start), (True, flight.end)):
            contact = flight.at(contact_time)
            grasp = flight.grasp(
                stage_track, arrival=arrival, lead=lead, follow=follow, offset=offset, step=1 / 4096
            )
            left, right = contact_time - lead, contact_time + follow
            with self.subTest(arrival=arrival):
                wrist = tuple(
                    position + delta for position, delta in zip(contact.spot, offset, strict=True)
                )
                self.assertEqual(grasp.at(contact_time), wrist)
                for time in (left - 0.25, left, right, right + 0.25):
                    self.assertEqual(grasp.at(time), stage_track(time))

            for side in (-1, 1):
                step = side / 8192
                with self.subTest(arrival=arrival, join=contact_time, side=side):
                    self.assert_one_sided_derivatives(
                        grasp.at, contact_time, step, contact.speed, contact.change
                    )
                for time in (left, right):
                    with self.subTest(arrival=arrival, join=time, side=side):
                        self.assert_one_sided_derivatives(
                            grasp.at, time, step, (-1 + 4 * time, 3 - 2 * time, -2 + 6 * time), (4, -2, 6)
                        )

    def test_spatial_grasp_agrees_with_projected_grip(self):
        def screen_track(time):
            x, ground, lift = stage_track(time)
            return x, ground - lift

        flight = ballistic_lob(drag=log(2))
        lead, follow = 0.375, 0.625
        for arrival, contact_time in ((False, flight.start), (True, flight.end)):
            params = dict(arrival=arrival, lead=lead, follow=follow, step=1 / 4096)
            grasp = flight.grasp(stage_track, offset=(-2, 3, 1.5), **params)
            grip = flight.grip(screen_track, offset=(-2, 1.5), **params)
            for relative_time in (-2 * lead, -lead, -lead / 2, 0, follow / 2, follow, 2 * follow):
                time = contact_time + relative_time
                with self.subTest(arrival=arrival, time=time):
                    x, ground, lift = grasp.at(time)
                    self.assert_coordinates_close((x, ground - lift), grip.at(time), delta=1e-10)

    def test_rejects_invalid_flight_parameters_and_samples(self):
        params = dict(start=0.25, end=2.25, source=(2, -3, 4), target=(12, -9, 6), gravity=6)
        for invalid in (
            {"start": nan},
            {"end": inf},
            {"end": 0.25},
            {"gravity": -1},
            {"gravity": True},
            {"drag": -0.5},
            {"drag": nan},
            {"source": (2, -3)},
            {"source": (2, -3, inf)},
            {"source": (2, -3, 10**400)},
            {"target": None},
            {"current": (0, nan)},
            {"start": -1e308, "end": 1e308},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Lob(**{**params, **invalid})

        flight = ballistic_lob()
        for time in (0, 2.5, inf, nan, True):
            with self.subTest(time=time), self.assertRaises(ValueError):
                flight.at(time)

    def test_rejects_invalid_grip_parameters_and_track_samples(self):
        flight = ballistic_lob()
        params = dict(arrival=True, lead=0.375, follow=0.625)
        for invalid in (
            {"arrival": 1},
            {"lead": 0},
            {"follow": -1},
            {"follow": inf},
            {"offset": (0, nan)},
            {"offset": (0, 1, 2)},
            {"step": 0},
            {"step": 1e-300},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                flight.grip(hand_track, **{**params, **invalid})

        def malformed_track(time):
            return (nan, 0) if time < 2 else hand_track(time)

        with self.assertRaises(ValueError):
            flight.grip(malformed_track, **params)

        def partly_finite_track(time):
            return (inf, 0) if time > 4 else hand_track(time)

        grip = flight.grip(partly_finite_track, **params)
        for time in (5, nan, inf, True):
            with self.subTest(time=time), self.assertRaises(ValueError):
                grip.at(time)

    def test_rejects_invalid_grasp_parameters_and_track_samples(self):
        flight = ballistic_lob()
        params = dict(arrival=True, lead=0.375, follow=0.625, step=1 / 4096)
        for invalid in (
            {"arrival": 1},
            {"lead": 0},
            {"step": 1e-300},
            {"offset": (0, 1)},
            {"offset": (0, 1, 2, 3)},
            {"offset": (0, 1, nan)},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                flight.grasp(stage_track, **{**params, **invalid})

        with self.assertRaises(ValueError):
            flight.grasp(hand_track, **params)

        def malformed_track(time):
            key_neighbor = flight.end - params["lead"] - params["step"]
            return (*hand_track(time), nan) if time == key_neighbor else stage_track(time)

        with self.assertRaises(ValueError):
            flight.grasp(malformed_track, **params)

        def partly_finite_track(time):
            return (*hand_track(time), inf) if time > 4 else stage_track(time)

        grasp = flight.grasp(partly_finite_track, **params)
        self.assertEqual(grasp.at(flight.end), flight.at(flight.end).spot)
        for time in (5, nan, inf, True):
            with self.subTest(time=time), self.assertRaises(ValueError):
                grasp.at(time)

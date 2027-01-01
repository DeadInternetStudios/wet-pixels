"""Check scalar light gathering and coverage on small numeric planes."""

import sys
import unittest
from math import hypot, pi, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.rimlight import Field, gather

try:
    import numpy as np
except ImportError:
    np = None


def direct_moments(source, row, col, *, height, radius):
    east = south = face = 0.0
    for (source_row, source_col), intensity in np.ndenumerate(source):
        dx = source_col - col
        dy = source_row - row
        distance = hypot(dx, dy)
        if distance >= radius:
            continue
        taper = 1 - (distance / radius) ** 2
        weight = intensity * taper**2 / (2 * pi * hypot(distance, height) ** 3)
        east += dx * weight
        south += dy * weight
        face += height * weight
    return east, south, face


@unittest.skipIf(np is None, "Optional rim light calculations require NumPy")
class RimlightTests(unittest.TestCase):
    def test_all_moments_match_direct_sums_on_odd_and_even_axes(self):
        source = np.array([[0, 0.5, 0, 1], [0, 0, 0.75, 0], [2, 0, 0.25, 0]])
        for plane, height, radius in ((source, 1.25, 3), (source.T, 2, 2), (source[:1], 0.5, 1)):
            with self.subTest(shape=plane.shape, height=height, radius=radius):
                field = gather(plane, height=height, radius=radius)
                expected = np.array(
                    [
                        direct_moments(plane, row, col, height=height, radius=radius)
                        for row, col in np.ndindex(plane.shape)
                    ]
                ).reshape(*plane.shape, 3)
                actual = np.stack((field.east, field.south, field.face), axis=-1)
                np.testing.assert_allclose(actual, expected, rtol=1e-12, atol=1e-14)

    def test_corner_emitter_stops_at_cutoff_and_does_not_wrap(self):
        source = np.zeros((5, 6))
        source[0, 0] = 2
        field = gather(source, height=2, radius=3)
        self.assertAlmostEqual(field.face[0, 0], 2 / (2 * pi * 2**2))
        self.assertLess(field.east[0, 2], 0)
        self.assertLess(field.south[2, 0], 0)
        for moment in (field.east, field.south, field.face):
            np.testing.assert_allclose(moment[3:, :], 0, atol=1e-14)
            np.testing.assert_allclose(moment[:, 3:], 0, atol=1e-14)

    def test_mirroring_source_reverses_the_corresponding_moment(self):
        source = np.array([[1, 0, 0, 0.25], [0, 0.5, 0, 0], [0, 0, 0, 2]])
        field = gather(source, radius=3)
        for axis, reversed_moment in ((0, "south"), (1, "east")):
            with self.subTest(axis=axis):
                reflected = gather(np.flip(source, axis), radius=3)
                for name in ("east", "south", "face"):
                    sign = -1 if name == reversed_moment else 1
                    expected = sign * np.flip(getattr(field, name), axis)
                    np.testing.assert_allclose(getattr(reflected, name), expected, atol=1e-14)

    def test_zero_and_dim_sources_preserve_linear_intensity(self):
        source = np.array([[0, 1], [2, 0]])
        reference = gather(source, radius=2)
        intensity = 1e-22
        dim = gather(source * intensity, radius=2)
        dark = gather(source * 0, radius=2)
        for name in ("east", "south", "face"):
            np.testing.assert_allclose(
                getattr(dim, name) / intensity, getattr(reference, name), rtol=1e-12, atol=1e-14
            )
            np.testing.assert_array_equal(getattr(dark, name), np.zeros_like(source))

    def test_on_projects_both_directions_at_registered_coverage_edges(self):
        field = Field(
            east=np.array([[1, 2, 0], [0, 3, -2]]),
            south=np.array([[0, -1, 0], [0, -1, 0]]),
            face=np.array([[4, 3, 6], [7, 2, 5]]),
        )
        mask = np.array([[0.25, 1, 0], [0, 0.5, 0.75]])
        # The top middle normal tilts east and north. The bottom middle dot product is negative.
        expected = [[0.5 / sqrt(5), 10 / 3, 0], [0, 0, 2.25 / sqrt(2)]]
        np.testing.assert_allclose(field.on(mask, slope=2), expected, rtol=1e-12, atol=1e-14)

    def test_on_uses_the_face_moment_for_flat_or_isolated_coverage(self):
        field = gather([[0, 1, 0], [0, 0, 2]], radius=3)
        mask = np.array([[0.25, 1, 0], [0, 0.5, 1]])
        np.testing.assert_allclose(field.on(mask, slope=0), field.face * mask)
        isolated = np.array([[False, False, False], [False, True, False]])
        np.testing.assert_allclose(field.on(isolated), field.face * isolated)

    def test_gather_rejects_invalid_source(self):
        for source in ([], [1], [[[1]]], [[-1]], [[np.inf]], [[np.nan]], [[1j]], [["1"]]):
            with self.subTest(source=source), self.assertRaises(ValueError):
                gather(source)

    def test_gather_rejects_invalid_height_and_radius(self):
        for option, values in (
            ("height", (True, 0, 0.03125, 4097, np.inf, np.nan)),
            ("radius", (True, 0, 1.5, 513)),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    gather([[1]], **{option: value})

    def test_on_rejects_invalid_coverage_and_slope(self):
        field = gather([[1, 0]], radius=2)
        for mask in ([[1], [0]], [[0, 1.01]], [[0, -0.01]], [[np.nan, 0]]):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                field.on(mask)
        for slope in (True, -1, np.inf, np.nan):
            with self.subTest(slope=slope), self.assertRaises(ValueError):
                field.on([[1, 0]], slope=slope)

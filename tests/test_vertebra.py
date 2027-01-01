"""Check rigid link lengths and transported frames on synthetic chains."""

import sys
import unittest
from math import pi, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.vertebra import Chain

try:
    import numpy as np
except ImportError:
    np = None


STATIONS = (-2.0, 1.0, 5.0, 7.0)
DIRECTIONS = ((3.0, 0.0, 0.0), (0.0, 4.0, 0.0), (0.0, 0.0, 5.0), (6.0, 0.0, 0.0))
BANK = (0.25, -0.75, 4.25, 1.1)
TOLERANCE = 1e-12


@unittest.skipIf(np is None, "Optional vertebra tools require NumPy")
class ChainTests(unittest.TestCase):
    def test_scalar_sampling_projects_and_banks_the_initial_side(self):
        chain = Chain(
            (2, 6),
            ((2, 0, 0), (7, 0, 0)),
            side=(2, 3, 0),
            origin=(10, -2, 4),
            bank=pi / 2,
        )

        frame = chain.frame(3.5)
        self.assertEqual(tuple(vector.shape for vector in frame), ((3,),) * 4)
        np.testing.assert_allclose(
            frame,
            ((11.5, -2, 4), (1, 0, 0), (0, 0, 1), (0, -1, 0)),
            atol=TOLERANCE,
        )
        np.testing.assert_allclose(chain.at(3.5), frame[0], atol=TOLERANCE)
        np.testing.assert_allclose(chain.at(3.5, side=2, up=-3), (11.5, 1, 6), atol=TOLERANCE)

    def test_broadcasts_distances_and_independent_offsets(self):
        chain = Chain(STATIONS, DIRECTIONS, bank=BANK)
        distances = np.array([7.0, -2.0, 0.25])[:, None, None]
        sides = np.array([-0.5, 1.25])[None, :, None]
        ups = np.array([3.0, 0.0, -2.0, 0.75])

        frame = chain.frame(distances)
        points = chain.at(distances, side=sides, up=ups)
        self.assertEqual(tuple(vector.shape for vector in frame), ((3, 1, 1, 3),) * 4)
        self.assertEqual(points.shape, (3, 2, 4, 3))
        for i, distance in enumerate(distances[:, 0, 0]):
            np.testing.assert_allclose(
                [vector[i, 0, 0] for vector in frame], chain.frame(distance), atol=TOLERANCE
            )
        for i, j, k in np.ndindex(points.shape[:-1]):
            np.testing.assert_allclose(
                points[i, j, k], chain.at(distances[i, 0, 0], sides[0, j, 0], ups[k]), atol=TOLERANCE
            )

    def test_link_lengths_and_parallel_transport_around_three_right_angles(self):
        origin = np.array([2.0, -3.0, 1.0])
        chain = Chain(STATIONS, DIRECTIONS, origin=origin)
        points, tangent, side, _ = chain.frame(STATIONS)
        displacements = np.array(((3, 3, 0), (0, 4, 4), (2, 0, 2))) / sqrt(2)

        np.testing.assert_allclose(points[0], origin, atol=TOLERANCE)
        np.testing.assert_allclose(np.diff(points, axis=0), displacements, atol=TOLERANCE)
        np.testing.assert_allclose(
            np.linalg.norm(np.diff(points, axis=0), axis=-1), (3, 4, 2), atol=TOLERANCE
        )
        np.testing.assert_allclose(tangent, ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0)), atol=TOLERANCE)
        np.testing.assert_allclose(side, ((0, 1, 0), (-1, 0, 0), (-1, 0, 0), (0, 0, 1)), atol=TOLERANCE)

        point, tangent, side, _ = chain.frame(-1.25)
        np.testing.assert_allclose(point, origin + displacements[0] / 4, atol=TOLERANCE)
        np.testing.assert_allclose(tangent, np.array([3, 1, 0]) / sqrt(10), atol=TOLERANCE)
        np.testing.assert_allclose(side, np.array([-1, 3, 0]) / sqrt(10), atol=TOLERANCE)

    def test_bank_interpolates_absolute_unwrapped_angles(self):
        chain = Chain((2, 6), ((1, 0, 0), (1, 0, 0)), bank=(pi / 2, 5 * pi / 2))
        _, _, side, up = chain.frame((2, 3, 4, 5, 6))

        np.testing.assert_allclose(
            side, ((0, 0, 1), (0, -1, 0), (0, 0, -1), (0, 1, 0), (0, 0, 1)), atol=TOLERANCE
        )
        np.testing.assert_allclose(
            up, ((0, -1, 0), (0, 0, -1), (0, 1, 0), (0, 0, 1), (0, -1, 0)), atol=TOLERANCE
        )

    def test_banked_frames_and_offset_points_are_continuous_at_stations(self):
        chain = Chain(STATIONS, DIRECTIONS, bank=BANK)
        for station in STATIONS[1:-1]:
            with self.subTest(station=station):
                distances = (np.nextafter(station, -np.inf), station, np.nextafter(station, np.inf))
                vectors = (*chain.frame(distances), chain.at(distances, side=-3, up=2))
                for values in vectors:
                    np.testing.assert_allclose(values[[0, 2]], values[[1, 1]], rtol=0, atol=TOLERANCE)

    def test_banked_basis_is_right_handed_and_preserves_offset_components(self):
        chain = Chain(STATIONS, DIRECTIONS, bank=BANK)
        distances = np.linspace(STATIONS[0], STATIONS[-1], 61)
        point, tangent, side, up = chain.frame(distances)
        basis = np.stack((tangent, side, up), axis=-1)
        transpose = basis.swapaxes(-1, -2)
        offset = chain.at(distances, side=3, up=-4) - point

        np.testing.assert_allclose(
            transpose @ basis, np.broadcast_to(np.eye(3), basis.shape), rtol=0, atol=TOLERANCE
        )
        np.testing.assert_allclose(np.linalg.det(basis), 1.0, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(np.linalg.norm(offset, axis=-1), 5.0, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(
            (transpose @ offset[..., None])[..., 0],
            np.broadcast_to((0, 3, -4), offset.shape),
            rtol=0,
            atol=TOLERANCE,
        )

    def test_rejects_bad_stations_directions_and_frame_options(self):
        options = dict(stations=(0, 1), directions=((1, 0, 0), (0, 1, 0)))
        invalid = (
            {"stations": (0,)},
            {"stations": ((0, 1),)},
            {"stations": (0, 0)},
            {"stations": (1, 0)},
            {"stations": (0, np.inf)},
            {"stations": (-1e308, 1e308)},
            {"directions": ((1, 0, 0),)},
            {"directions": ((1, 0), (1, 0))},
            {"directions": ((1, 0, 0), (0, 0, 0))},
            {"directions": ((1, 0, 0), (-1, 0, 0))},
            {"directions": ((1, 0, 0), (0, np.nan, 0))},
            {"origin": (2, 4)},
            {"origin": (2, 4, np.inf)},
            {"side": (0, 1)},
            {"side": (0, 0, 0)},
            {"side": (1, 0, 0)},
            {"side": (0, 1, np.inf)},
            {"bank": (0, 1, 2)},
            {"bank": (0, np.nan)},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                Chain(**(options | overrides))

    def test_rejects_out_of_range_distances_and_invalid_offsets(self):
        chain = Chain(STATIONS, DIRECTIONS)
        for distance in (np.nextafter(-2.0, -np.inf), np.nextafter(7.0, np.inf), np.nan, np.inf):
            with self.subTest(distance=distance), self.assertRaises(ValueError):
                chain.frame(distance)
            with self.subTest(distance=distance), self.assertRaises(ValueError):
                chain.at((0, distance))
        for offsets in ({"side": (0, np.nan)}, {"up": np.inf}, {"side": (0, 1, 2)}):
            with self.subTest(**offsets), self.assertRaises(ValueError):
                chain.at((0, 1), **offsets)

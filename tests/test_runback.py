"""Verify the public drainage results on small triangulated sheets."""

import unittest
from math import exp, sqrt

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.runback import drain


@unittest.skipIf(np is None, "Film drainage requires NumPy")
class DrainageTests(unittest.TestCase):
    def setUp(self):
        self.seconds = np.array([0.0, 0.25, 0.75])
        self.triangles = [[0, 1, 2]]
        self.points = np.repeat([[[0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0]]], 3, axis=0)

    def test_stationary_sheet_retains_coating_below_adhesion(self):
        result = drain(self.seconds, self.points, self.triangles, initial=0.0625, bath=None)

        np.testing.assert_allclose(result.area, np.full((3, 3), 1 / 6))
        np.testing.assert_allclose(result.volume, np.full((3, 3), 0.0625))
        np.testing.assert_allclose(result.thickness, np.full((3, 3), 0.375))
        np.testing.assert_array_equal(result.exchange, np.zeros((3, 3)))
        np.testing.assert_allclose(result.release, np.zeros((3, 3)), atol=1e-12)
        np.testing.assert_allclose(result.velocity, np.zeros((3, 3, 3)), atol=1e-12)

    def test_deforming_sheet_keeps_volume_when_acceleration_is_zero(self):
        self.points[:, 1, 0] += self.seconds
        initial = [0.1, 0.2, 0.3]
        result = drain(
            self.seconds, self.points, self.triangles, initial=initial, bath=None, gravity=(0, 0, 0)
        )

        areas = np.repeat((1 + self.seconds[:, None]) / 6, 3, axis=1)
        velocity = np.zeros_like(self.points)
        velocity[:, 1, 0] = 1.0
        np.testing.assert_allclose(result.area, areas)
        np.testing.assert_allclose(result.volume, np.tile(initial, (3, 1)))
        np.testing.assert_allclose(result.thickness, np.tile(initial, (3, 1)) / areas)
        np.testing.assert_allclose(result.velocity, velocity, atol=1e-12)

    def test_free_fall_cancels_gravity_in_the_sheet_frame(self):
        self.points[:, :, 2] -= 4 * self.seconds[:, None] ** 2
        result = drain(
            self.seconds,
            self.points,
            self.triangles,
            initial=1 / 6,
            bath=None,
            gravity=(0, 0, -8),
            adhesion=2,
        )

        velocity = np.zeros_like(self.points)
        velocity[:, :, 2] = -8 * self.seconds[:, None]
        np.testing.assert_allclose(result.velocity, velocity, atol=1e-12)
        np.testing.assert_allclose(result.volume, np.full((3, 3), 1 / 6))
        np.testing.assert_allclose(result.release, np.zeros((3, 3)), atol=1e-12)

    def test_bath_sets_thickness_and_signed_exchange_balances_release(self):
        self.points[:, :2, 2] = 0.0
        self.points[:, 1, 0] += self.seconds
        initial = [0.01, 0.8, 0.1]
        bath = [0, 0.5, -1]
        dip = 0.3
        result = drain(
            self.seconds,
            self.points,
            self.triangles,
            initial=initial,
            bath=bath,
            dip=dip,
            gravity=(0, 0, -8),
            adhesion=1,
        )

        immersed = self.points[:, :, 2] <= np.asarray(bath)[:, None]
        np.testing.assert_allclose(result.thickness[immersed], dip)
        np.testing.assert_array_equal(result.exchange[~immersed], 0)
        np.testing.assert_array_equal(result.release[immersed], 0)
        np.testing.assert_array_equal(result.release[0], 0)
        first_fill = dip * sqrt(2) / 6
        np.testing.assert_allclose(
            result.exchange[0], [first_fill - initial[0], first_fill - initial[1], 0]
        )
        self.assertGreater(result.release[1, 2], 0)
        self.assertGreaterEqual(result.release.min(), 0)
        self.assertGreaterEqual(result.volume.min(), 0)
        change = np.diff(np.r_[sum(initial), result.volume.sum(axis=1)])
        np.testing.assert_allclose(change, (result.exchange - result.release).sum(axis=1), atol=1e-12)

    def test_scalar_initial_and_bath_broadcast_to_vertices_and_times(self):
        self.points[:, 0, 2] = 0.0
        scalar = drain(self.seconds, self.points, self.triangles, initial=0.125, bath=0)
        expanded = drain(self.seconds, self.points, self.triangles, initial=[0.125] * 3, bath=[0] * 3)

        for field in ("volume", "area", "exchange", "release", "velocity"):
            with self.subTest(field=field):
                np.testing.assert_array_equal(getattr(scalar, field), getattr(expanded, field))

    def test_tangential_force_transfers_film_before_it_reaches_the_rim(self):
        result = drain(
            self.seconds,
            self.points,
            self.triangles,
            initial=[1 / 6, 0, 0],
            bath=None,
            gravity=(1, 0, 0),
            viscosity=1,
        )

        # Unit thickness and one unit of force give mobility 1/3 along a unit edge.
        transferred = 0.25 * (1 / 3) * (1 / 6)
        np.testing.assert_allclose(result.volume[1], [1 / 6 - transferred, transferred, 0], atol=1e-12)
        np.testing.assert_allclose(result.release[1], np.zeros(3), atol=1e-12)
        self.assertGreater(result.release[2, 1], 0)

    def test_limiter_shares_available_water_between_edges_and_rim(self):
        result = drain(
            self.seconds,
            self.points,
            self.triangles,
            initial=[0, 1 / 6, 0],
            bath=None,
            gravity=(-100, -50, 0),
            viscosity=1,
        )

        # From vertex 1 the two edges and the rim draw in the ratio 4 to 1 to 6.
        np.testing.assert_allclose(result.volume[1], np.array([4, 0, 1]) / 66, atol=1e-12)
        np.testing.assert_allclose(result.release[1], [0, 6 / 66, 0], atol=1e-12)
        np.testing.assert_allclose(
            (result.volume + result.release.cumsum(axis=0)).sum(axis=1), 1 / 6, atol=1e-12
        )

    def test_normal_loading_releases_above_adhesion_on_either_face(self):
        for normal_force in (-2, 2):
            with self.subTest(normal_force=normal_force):
                result = drain(
                    self.seconds,
                    self.points,
                    self.triangles,
                    initial=[1 / 6, 1 / 3, 0],
                    bath=None,
                    gravity=(0, 0, normal_force),
                    adhesion=2,
                    release_rate=4,
                )

                np.testing.assert_allclose(result.release[1], [0, (1 - exp(-1)) / 3, 0], atol=1e-12)
                np.testing.assert_allclose(result.release[2], np.zeros(3), atol=1e-12)

    def test_consistent_triangle_winding_does_not_change_results(self):
        vertices = [[0, 0, 0], [1, 0, 0], [1, 1, 1], [0, 1, 0.25]]
        points = np.repeat([vertices], 3, axis=0)
        faces = np.array([[0, 1, 2], [0, 2, 3]])
        options = dict(initial=[0.15, 0.2, 0.3, 0.4], bath=0, gravity=(2, -3, -9), adhesion=1)

        original = drain(self.seconds, points, faces, **options)
        self.assertGreater(original.release.sum(), 0)
        for reordered in (faces[:, ::-1], faces[::-1]):
            changed = drain(self.seconds, points, reordered, **options)
            for field in ("volume", "area", "exchange", "release", "velocity"):
                with self.subTest(faces=reordered.tolist(), field=field):
                    np.testing.assert_allclose(
                        getattr(changed, field), getattr(original, field), atol=1e-12
                    )

    def test_rejects_bad_clock_geometry_and_controls(self):
        arguments = dict(seconds=self.seconds, points=self.points, triangles=self.triangles)
        nonfinite = self.points.copy()
        nonfinite[0, 0, 0] = np.nan
        collapsed = self.points.copy()
        collapsed[-1, 2] = collapsed[-1, 1]

        invalid = (
            ("short clock", dict(seconds=[0, 1])),
            ("repeated time", dict(seconds=[0, 1, 1])),
            ("decreasing time", dict(seconds=[0, 2, 1])),
            ("nonfinite time", dict(seconds=[0, 1, np.inf])),
            ("wrong coordinate shape", dict(points=self.points[:, :, :2])),
            ("wrong sample count", dict(points=self.points[:2])),
            ("nonfinite coordinates", dict(points=nonfinite)),
            ("collapsed later face", dict(points=collapsed)),
            ("missing faces", dict(triangles=np.empty((0, 3), dtype=int))),
            ("noninteger faces", dict(triangles=[[0.0, 1.0, 2.0]])),
            ("negative vertex index", dict(triangles=[[-1, 0, 1]])),
            ("vertex index out of bounds", dict(triangles=[[0, 1, 3]])),
            ("repeated vertex", dict(triangles=[[0, 0, 1]])),
            ("negative initial volume", dict(initial=[0.1, -0.1, 0])),
            ("nonfinite initial volume", dict(initial=np.inf)),
            ("wrong initial length", dict(initial=[0.1, 0.2])),
            ("nonfinite bath level", dict(bath=[0, np.nan, 0])),
            ("wrong bath length", dict(bath=[0, 1])),
            ("nonfinite gravity", dict(gravity=[0, 0, np.inf])),
            ("wrong gravity shape", dict(gravity=[0, 0])),
            ("zero dip thickness", dict(dip=0)),
            ("negative viscosity", dict(viscosity=-1)),
            ("boolean adhesion", dict(adhesion=True)),
            ("nonfinite release rate", dict(release_rate=np.nan)),
        )
        for case, overrides in invalid:
            with self.subTest(case=case), self.assertRaises(ValueError):
                drain(**(arguments | overrides))

    def test_rejects_unreferenced_vertices_and_invalid_shared_edges(self):
        vertices = [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]]
        for count, triangles in (
            (4, [[0, 1, 2]]),
            (4, [[0, 1, 2], [0, 1, 3]]),
            (5, [[0, 1, 2], [1, 0, 3], [0, 1, 4]]),
        ):
            points = np.repeat([vertices[:count]], 3, axis=0)
            with self.subTest(count=count, triangles=triangles), self.assertRaises(ValueError):
                drain(self.seconds, points, triangles)

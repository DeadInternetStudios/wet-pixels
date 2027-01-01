"""Check flight, cohesion, and water volumes on small material meshes."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.filmtear import Sheet

try:
    import numpy as np
except ImportError:
    np = None


TRIANGLE = ((0, 1, 2),)
POINTS = ((0, 0, 5), (1, 0, 5), (0, 2, 5))
VOLUME = (1, 3, 2)


@unittest.skipIf(np is None, "Optional film tear calculations require NumPy")
class FilmTearTests(unittest.TestCase):
    def test_rejects_malformed_sheet_and_exposure_inputs(self):
        options = dict(
            triangles=TRIANGLE, birth=(0,) * 3, points=POINTS, velocity=((0, 0, 0),) * 3, volume=1
        )
        invalid = (
            {"birth": (0, 0, np.nan)},
            {"points": ((0, 0, -1), *POINTS[1:])},
            {"velocity": ((0, 0, 0),) * 2},
            {"volume": (1, 0, 1)},
            {"rupture": -1},
            {"triangles": ((0, 1, 3),)},
            {"triangles": ((0, 1, 0),)},
            {"triangles": TRIANGLE * 3},
            {"step": 0},
        )
        for overrides in invalid:
            with self.subTest(**overrides), self.assertRaises(ValueError):
                Sheet(**(options | overrides))

        sheet = Sheet(**options)
        sheet.expose(0.125)
        for time in (0, np.inf, np.nan):
            with self.subTest(time=time), self.assertRaises(ValueError):
                sheet.expose(time)

    def test_staggered_ballistic_flight_and_landing(self):
        sheet = Sheet(
            np.empty((0, 3), dtype=int),
            (0, 0.25),
            ((0, 0, 3), (5, 0, 3)),
            ((2, -1, 1),) * 2,
            (2, 1),
            gravity=8,
            tension=0,
            viscosity=0,
            drag=0,
            step=0.07,
        )
        waiting = sheet.expose(0.125)
        np.testing.assert_array_equal(waiting.airborne, (True, False))
        np.testing.assert_array_equal(waiting.points[1], (5, 0, 3))
        np.testing.assert_array_equal(waiting.parcels()[1], (2,))

        flight = sheet.expose(0.5)
        np.testing.assert_array_equal(flight.airborne, (True, True))
        np.testing.assert_allclose(flight.points, ((1, -0.5, 2.5), (5.5, -0.25, 3)), rtol=0, atol=1e-12)
        np.testing.assert_allclose(flight.velocity[:, 2], (-3, -1), rtol=0, atol=1e-12)

        first_landing = sheet.expose(1.125)
        np.testing.assert_array_equal(first_landing.airborne, (False, True))
        sites, weights = first_landing.parcels()
        np.testing.assert_array_equal(sites, first_landing.points[1:])
        np.testing.assert_array_equal(weights, (1,))

        settled = sheet.expose(1.5)
        np.testing.assert_array_equal(settled.airborne, (False, False))
        np.testing.assert_allclose(settled.landing, (1, 1.25), rtol=0, atol=1e-12)
        np.testing.assert_allclose(settled.points, ((2, -1, 0), (7, -1, 0)), rtol=0, atol=1e-12)
        np.testing.assert_allclose(settled.velocity[:, 2], (-7, -7), rtol=0, atol=1e-12)
        sites, weights = settled.parcels()
        self.assertEqual(sites.shape, (0, 3))
        self.assertEqual(weights.shape, (0,))

    def test_internal_forces_preserve_center_of_mass_motion(self):
        velocity = ((0.8, -1, 0.2), (1.2, 0.2, 0.2), (-0.2, 1.3, 0.2))
        center = np.average(POINTS, weights=VOLUME, axis=0)
        drift = np.average(velocity, weights=VOLUME, axis=0)
        for rupture, faces, threads in ((0, 1, 0), (7, 0, 3)):
            with self.subTest(rupture=rupture):
                sheet = Sheet(
                    TRIANGLE,
                    (0,) * 3,
                    POINTS,
                    velocity,
                    VOLUME,
                    gravity=0,
                    tension=1.5,
                    rupture=rupture,
                    viscosity=0.8,
                    drag=0,
                )
                for time in (0.1, 0.25):
                    frame = sheet.expose(time)
                    self.assertEqual((len(frame.triangles), len(frame.threads)), (faces, threads))
                    self.assertTrue(frame.airborne.all())
                    self.assertFalse(np.allclose(frame.velocity, velocity))
                    np.testing.assert_allclose(
                        np.average(frame.points, weights=frame.volume, axis=0),
                        center + time * drift,
                        rtol=0,
                        atol=1e-12,
                    )
                    np.testing.assert_allclose(
                        np.average(frame.velocity, weights=frame.volume, axis=0), drift, rtol=0, atol=1e-12
                    )

    def test_tear_and_breakup_are_permanent_and_preserve_parcel_volume(self):
        # Area first grows, then shrinks below its starting value. The
        # shortening edge also drops below the thread's breakup length.
        sheet = Sheet(
            TRIANGLE,
            (0,) * 3,
            POINTS,
            ((0, 0, 0), (2, 0, 0), (0, -1, 0)),
            VOLUME,
            gravity=0,
            tension=0,
            rupture=4.5,
            aspect=3,
            viscosity=0,
            drag=0,
        )
        for time, faces, edges in ((0, 1, ()), (0.3, 0, ((0, 1),)), (0.9, 0, ()), (1.8, 0, ())):
            with self.subTest(time=time):
                frame = sheet.expose(time)
                self.assertEqual(len(frame.triangles), faces)
                np.testing.assert_array_equal(
                    np.sort(frame.threads, axis=1), np.array(edges).reshape(-1, 2)
                )
                self.assertTrue(frame.airborne.all())
                np.testing.assert_array_equal(frame.volume, VOLUME)
                sites, weights = frame.parcels()
                self.assertEqual(sites.shape, (len(weights), 3))
                self.assertTrue((weights > 0).all())
                self.assertAlmostEqual(weights.sum(), sum(VOLUME))
                if faces or edges:
                    self.assertGreater(len(sites), len(POINTS))
                else:
                    np.testing.assert_array_equal(sites, frame.points)
                    np.testing.assert_array_equal(weights, VOLUME)

    def test_exposures_remain_detached_as_the_sheet_advances(self):
        sheet = Sheet(TRIANGLE, (0,) * 3, POINTS, ((0, 0, 0),) * 3, VOLUME)
        initial = sheet.expose(0)
        repeated = sheet.expose(0)
        later = sheet.expose(0.2)

        np.testing.assert_array_equal(initial.points, POINTS)
        self.assertFalse(np.array_equal(initial.points, later.points))
        for name in ("points", "velocity", "airborne", "triangles", "threads", "volume", "landing"):
            with self.subTest(name=name):
                original, duplicate = getattr(initial, name), getattr(repeated, name)
                np.testing.assert_array_equal(original, duplicate)
                self.assertFalse(np.shares_memory(original, duplicate))

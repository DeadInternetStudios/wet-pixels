"""Check parcel motion and outflow accounting in synthetic cups."""

import unittest

from wet_pixels.decant import Outflow, Vessel

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional vessel simulation requires NumPy")
class VesselTests(unittest.TestCase):
    def test_partial_fill_stays_level_under_gravity(self):
        cavity = np.ones((3, 2, 4), dtype=bool)
        cavity[0, :, 0] = False
        cavity[-1, 0, :2] = False
        fill = cavity.copy()
        fill[:, :, -1] = False
        spacing = 1.5
        vessel = Vessel(cavity, spacing, fill=fill, samples=2)
        wet_cells = np.count_nonzero(fill)
        self.assertEqual(len(vessel.tag), wet_cells * 8)
        self.assertEqual(vessel.parcel_volume, (spacing / 2) ** 3)
        self.assertEqual(vessel.volume, wet_cells * spacing**3)
        start = vessel.position
        labels = vessel.tag.copy()
        for _ in range(8):
            self.assertEqual(vessel.step(0.125, (0, 0, -9)).volume, 0.0)
        np.testing.assert_array_equal(vessel.tag, labels)
        np.testing.assert_allclose(vessel.position, start, rtol=0, atol=1e-5)
        np.testing.assert_allclose(vessel.velocity, 0, rtol=0, atol=1e-5)
        self.assertLess(vessel.residual, 1e-5)

    def test_two_cell_cup_has_predictable_first_step(self):
        cavity = np.ones((2, 1, 1), dtype=bool)
        dt, spacing, spin = 0.125, 2.0, 3.0
        # Pressure reduces horizontal translation to 1/3 at the shared face.
        # Downward preload keeps contacts closed during the Euler load. For
        # spin, centrifugal loading provides that preload. Once pressure
        # balances those loads, each parcel samples half the open face speed.
        cases = (
            ((6, 0, -9), {}, 6 * dt / 6),
            ((0, 0, -9), {"alpha": (0, 2, 0)}, 2 * spacing * dt / 4),
            ((0, 0, 0), {"omega": (0, spin, 0)}, spin**3 * spacing * dt**2 / (4 * (1 + (spin * dt) ** 2))),
        )
        for acceleration, rotation, speed in cases:
            with self.subTest(acceleration=acceleration, rotation=rotation):
                vessel = Vessel(cavity, spacing, samples=1)
                start = np.array([[-1.0, 0.0, -1.0], [1.0, 0.0, -1.0]])
                velocity = speed * np.array([[1.0, 0.0, -1.0], [1.0, 0.0, 1.0]])
                np.testing.assert_array_equal(vessel.position, start)
                out = vessel.step(dt, acceleration, **rotation)
                self.assertEqual(len(out.tag), 0)
                np.testing.assert_allclose(vessel.velocity, velocity, rtol=0, atol=1e-12)
                np.testing.assert_allclose(vessel.position, start + dt * velocity, rtol=0, atol=1e-12)

    def test_spill_partitions_labels_and_volume_reproducibly(self):
        cavity = np.ones((3, 2, 2), dtype=bool)
        vessel, replay = (Vessel(cavity, 1.5, samples=2, headroom=1) for _ in range(2))
        labels = vessel.tag.copy()
        volume = vessel.volume
        released = []
        released_volume = 0.0
        for _ in range(24):
            out, other = [
                cup.step(0.05, (30, 5, -4), omega=(0, 0.4, 0), alpha=(0, 0.3, 0))
                for cup in (vessel, replay)
            ]
            self.assertIsInstance(out, Outflow)
            self.assertEqual(out.parcel_volume, vessel.parcel_volume)
            for first, second in ((out, other), (vessel, replay)):
                np.testing.assert_array_equal(first.tag, second.tag)
                for field in ("position", "velocity"):
                    values = getattr(first, field)
                    self.assertEqual(values.shape, (len(first.tag), 3))
                    self.assertTrue(np.isfinite(values).all())
                    np.testing.assert_array_equal(values, getattr(second, field))
            self.assertTrue(np.isfinite(vessel.residual))
            self.assertTrue((out.position[:, 2] >= 0).all())
            released.extend(out.tag)
            released_volume += out.volume
            self.assertEqual(vessel.volume + released_volume, volume)
            self.assertCountEqual([*vessel.tag, *released], labels)
        self.assertGreater(len(released), 0)
        self.assertGreater(len(vessel.tag), 0)

    def test_inverted_cup_releases_liquid_without_lateral_loading(self):
        vessel = Vessel(np.ones((2, 2, 2), dtype=bool), 1.0, samples=2, headroom=1)
        labels = vessel.tag.copy()
        released = []
        for _ in range(60):
            out = vessel.step(0.025, (0, 0, 9))
            released.extend(out.tag)
            self.assertTrue((out.position[:, 2] >= 1.0).all())
            self.assertTrue((out.velocity[:, 2] > 0.0).all())
        self.assertEqual(vessel.volume, 0.0)
        self.assertCountEqual(released, labels)

    def test_dry_cup_returns_empty_outflow(self):
        cavity = np.ones((1, 1, 1), dtype=bool)
        vessel = Vessel(cavity, 1.0, fill=np.zeros_like(cavity))
        out = vessel.step(0.125, (0, 0, -9))
        self.assertIsInstance(out, Outflow)
        self.assertEqual((vessel.volume, out.volume, vessel.residual), (0.0, 0.0, 0.0))
        self.assertEqual((out.tag.shape, out.position.shape, out.velocity.shape), ((0,), (0, 3), (0, 3)))

    def test_rejects_invalid_cavity_and_fill_geometry(self):
        cavity = np.array([[[False, True]]])
        cases = (
            (np.ones((2, 2), dtype=bool), None),
            (np.ones((1, 1, 1), dtype=int), None),
            (np.zeros_like(cavity), None),
            (cavity[:, :, ::-1], None),
            (cavity, np.ones_like(cavity)),
            (cavity, cavity[:, :, :1]),
            (cavity, cavity.astype(int)),
        )
        for invalid_cavity, invalid_fill in cases:
            with self.subTest(cavity=invalid_cavity, fill=invalid_fill), self.assertRaises(ValueError):
                Vessel(invalid_cavity, 1.0, fill=invalid_fill)

    def test_rejected_step_leaves_state_unchanged_for_retry(self):
        cavity = np.ones((3, 2, 2), dtype=bool)
        vessel, control = [Vessel(cavity, 1.5, accuracy=0.05) for _ in range(2)]
        for cup in (vessel, control):
            cup.step(0.125, (8, 4, -1))
        labels, position, velocity, residual = (
            vessel.tag.copy(),
            vessel.position,
            vessel.velocity,
            vessel.residual,
        )
        for dt in (0, -1, float("nan"), float("inf")):
            with self.subTest(dt=dt), self.assertRaises(ValueError):
                vessel.step(dt, (8, 4, -1))
        with self.assertRaisesRegex(ValueError, "smaller time step"):
            vessel.step(1.0, (48, 0, 0))
        np.testing.assert_array_equal(vessel.tag, labels)
        np.testing.assert_array_equal(vessel.position, position)
        np.testing.assert_array_equal(vessel.velocity, velocity)
        self.assertEqual(vessel.residual, residual)

        for cup in (vessel, control):
            cup.step(0.05, (48, 0, 0))
        np.testing.assert_array_equal(vessel.tag, control.tag)
        np.testing.assert_array_equal(vessel.position, control.position)
        np.testing.assert_array_equal(vessel.velocity, control.velocity)
        self.assertEqual(vessel.residual, control.residual)

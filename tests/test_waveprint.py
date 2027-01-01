"""Check localized water impulses on small periodic grids."""

import sys
import unittest
from cmath import exp as phase_exp
from dataclasses import FrozenInstanceError, replace
from math import exp, hypot, inf, nan, sin, sqrt, tanh, tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.waveprint import Basin, Drop

try:
    import numpy as np
except ImportError:
    np = None


class DropTests(unittest.TestCase):
    def test_drop_copies_the_center_and_is_frozen(self):
        center = [1.25, -2.0]
        drop = Drop(-0.25, center, -2.5, sigma=0.5)
        center[0] = 3.0

        self.assertEqual(drop.center, (1.25, -2.0))
        with self.assertRaises(FrozenInstanceError):
            drop.time = 0.0

    def test_rejects_invalid_drop_fields(self):
        valid = {"time": 0.0, "center": (1.25, 2.5), "velocity": 2.0, "sigma": 1.0}
        invalid = {
            "time": (inf, nan, True, "0"),
            "center": (None, (1,), (1, 2, 3), (0, nan), (True, 1)),
            "velocity": (inf, nan, False),
            "sigma": (0.499, inf, nan, True),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    Drop(**(valid | {field: value}))


@unittest.skipIf(np is None, "Optional wave calculations require NumPy")
class BasinTests(unittest.TestCase):
    def test_rejects_invalid_patch_sizes(self):
        for size in (None, (8,), (8, 8, 8), (3, 8), (8, 2049), (8.0, 8), (True, 8)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                Basin(size)

    def test_rejects_invalid_medium_parameters(self):
        invalid = {
            "gravity": (0.0, -1.0, inf, True),
            "depth": (0.0, -1.0, nan),
            "capillary": (-1.0, inf, False),
            "viscosity": (-1.0, nan, False),
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    Basin((8, 9), **{field: value})

    def test_rejects_invalid_events_and_exposure_times(self):
        basin = Basin((8, 9))
        with self.assertRaises(ValueError):
            list(basin.frames([Drop(0, (1, 2), 3), (0, (1, 2), 3)], [0.0]))
        for times in ((0.0, -0.5), (inf,), (0.0, nan), (True,)):
            with self.subTest(times=times), self.assertRaises(ValueError):
                list(basin.frames([], times))

    def test_rectangular_patches_have_zero_mean_and_suppress_even_nyquist_bins(self):
        drop = Drop(0.0, (3.25, 2.75), 2.0, sigma=0.65)
        for width, height in ((11, 9), (12, 9), (11, 10), (12, 10)):
            with self.subTest(width=width, height=height):
                basin = Basin((width, height), viscosity=0.15)
                field = next(basin.frames([drop], [0.17]))

                self.assertEqual(field.shape, (height, width))
                self.assertTrue(np.isrealobj(field))
                self.assertTrue(np.isfinite(field).all())
                self.assertAlmostEqual(field.mean(), 0.0, delta=1e-12)

                spectrum = np.fft.fft2(field)
                for length, bins in ((width, spectrum[:, width // 2]), (height, spectrum[height // 2, :])):
                    if length % 2 == 0:
                        np.testing.assert_allclose(bins, 0.0, rtol=0, atol=1e-12)
                    else:
                        self.assertGreater(np.abs(bins).max(), 1e-8)

    def test_chronological_exposures_match_direct_evaluation(self):
        basin = Basin((13, 10))
        drops = (
            Drop(-0.25, (1.25, 2.5), 3.0),
            Drop(0.3125, (-1.5, 6.25), 5.0, sigma=0.75),
            Drop(0.3125, (8.5, 5.75), -1.5),
            Drop(1.0, (4.25, 1.5), 2.0),
        )
        times = (-0.5, -0.25, -0.125, 0.0, 0.125, 0.125, 0.375, 0.6875, 0.8125, 1.0, 1.125)
        frames = list(basin.frames(reversed(drops), iter(times)))

        np.testing.assert_array_equal(frames[0], np.zeros((10, 13)))
        np.testing.assert_allclose(frames[1], 0.0, rtol=0, atol=1e-12)
        for time, frame in zip(times, frames, strict=True):
            with self.subTest(time=time):
                direct = next(basin.frames(drops, [time]))
                np.testing.assert_allclose(frame, direct, rtol=1e-12, atol=1e-12)

    def test_impacts_superpose_and_scale_with_velocity(self):
        basin = Basin((15, 11))
        left = Drop(0.0, (1.25, 2.5), 3.0)
        right = Drop(0.1, (8.5, 6.25), 1.25, sigma=0.85)
        weight = -1.75
        time = 0.36
        left_field = next(basin.frames([left], [time]))
        right_field = next(basin.frames([right], [time]))
        combined = next(basin.frames([left, replace(right, velocity=weight * right.velocity)], [time]))

        np.testing.assert_allclose(combined, left_field + weight * right_field, rtol=1e-12, atol=1e-12)

    def test_integer_translation_rolls_the_periodic_field(self):
        basin = Basin((13, 10))
        drop = Drop(0.15, (12.75, 0.25), 2.5, sigma=0.85)
        dx, dy = 3, -4
        x, y = drop.center
        moved = replace(drop, center=(x + dx, y + dy))
        field = next(basin.frames([drop], [0.37]))
        shifted = next(basin.frames([moved], [0.37]))

        np.testing.assert_allclose(shifted, np.roll(field, (dy, dx), axis=(0, 1)), rtol=1e-12, atol=1e-12)

    def test_off_axis_bin_matches_damped_gaussian_impulse(self):
        width, height = 13, 10
        gravity, depth, capillary, viscosity = 17.0, 0.63, 0.42, 0.35
        basin = Basin(
            (width, height), gravity=gravity, depth=depth, capillary=capillary, viscosity=viscosity
        )
        drop = Drop(0.25, (2.375, 3.125), -2.25, sigma=0.9)
        mode_x, mode_y = 2, -1
        kx, ky = tau * mode_x / width, tau * mode_y / height
        wavenumber = hypot(kx, ky)
        omega = sqrt(gravity * wavenumber * (1 + (capillary * wavenumber) ** 2) * tanh(wavenumber * depth))
        x, y = drop.center
        phase = phase_exp(-1j * (kx * x + ky * y))
        kick = tau * drop.sigma**2 * drop.velocity * exp(-0.5 * (wavenumber * drop.sigma) ** 2)

        for age in (tau / (6 * omega), 2 * tau / (3 * omega)):
            with self.subTest(age=age):
                frame = next(basin.frames([drop], [drop.time + age]))
                damping = exp(-2 * viscosity * wavenumber**2 * age)
                expected = phase * kick * damping * sin(omega * age) / omega
                np.testing.assert_allclose(
                    np.fft.fft2(frame)[mode_y, mode_x], expected, rtol=1e-12, atol=1e-12
                )


@unittest.skipIf(np is None, "optional NumPy not installed")
class DisplacementTests(unittest.TestCase):
    def test_flux_conservation_with_reused_array(self):
        basin = Basin((14, 17))
        a = np.zeros((17, 14), dtype=np.int16)

        def series():
            for value in (8, 21, 0, -6, 32, 8):
                a[6, 5] = 4 * value
                yield a

        batch = list(basin.displaced(series(), 0.03, blur=1.5, submergence=2.0))
        np.testing.assert_allclose([h.sum() for h in batch], [0, 52, -32, -56, 96, 0], atol=2e-13)
        self.assertGreater(abs(batch[-1]).max(), 0.03)
        self.assertFalse(batch[0].any())
        # Check the residual when the driver has returned to its initial
        # volume. A damped travelling wave must survive in the first harmonic.
        k = tau / 14
        r = -1.6 * k * k - 1j * sqrt(740 * k * (1 + 0.45**2 * k * k) * tanh(40 * k))
        avg = (phase_exp(r * 0.03) - 1.0) / (r * 0.03)
        field = sum(4.0 * dv * phase_exp(i * 0.03 * r) for i, dv in enumerate([-24, 38, -6, -21, 13]))
        expected = phase_exp(-5j * k) * exp(-2 * k - 0.5 * (1.5 * k) ** 2) * (field * avg).real
        np.testing.assert_allclose(np.fft.fft2(batch[-1])[0, 1], expected, atol=1e-13)

    def test_force_response_for_one_mode(self):
        size = 17
        basin = Basin((size, 10), gravity=611.0, depth=12.0, capillary=0.85, viscosity=0.73)
        k = tau * 2 / size
        z = np.broadcast_to(np.cos(np.arange(size) * k), (10, size))
        r = -2.0 * 0.73 * k * k - 1j * sqrt(611.0 * k * (1.0 + 0.85**2 * k**2) * tanh(12 * k))
        dt = 0.27
        avg = (phase_exp(r * dt) - 1.0) / (r * dt)
        gain = exp(-0.5 * 0.82**2 * k * k - 1.6 * k)
        _, here, after = basin.displaced([0 * z, z, z], dt, blur=0.82, submergence=1.6)
        np.testing.assert_allclose(here, z * gain * avg.real, atol=1.0e-14)
        np.testing.assert_allclose(after, z * gain * (phase_exp(r * dt) * avg).real, atol=1.0e-14)

    def test_same_ramp_independent_of_exposure(self):
        basin = Basin((17, 18))
        a = np.random.default_rng(108).normal(size=(18, 17))
        one = list(basin.displaced([0 * a, a, 0.85 * a], 0.7))
        many = list(basin.displaced((a * x for x in [0, 0.5, 1, 0.925, 0.85]), 0.35))
        np.testing.assert_allclose(one, many[::2], atol=1.0e-14)

    def test_reject_bad_inputs(self):
        basin = Basin((5, 6))
        slot = np.zeros((6, 5))
        for bad in (slot.T, slot[:5], slot + nan, slot.astype(complex)):
            with self.assertRaises(ValueError):
                list(basin.displaced([slot, bad], 0.5))
        for args in (dict(dt=0.0), dict(dt=0.5, blur=inf), dict(dt=0.5, submergence=-1.0)):
            with self.assertRaises(ValueError):
                list(basin.displaced([slot], **args))

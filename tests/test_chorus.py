"""Check pulse train geometry, phase, and locking on synthetic voices."""

import sys
import unittest
from dataclasses import replace
from math import tau
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.chorus import Voice, chorus

try:
    import numpy
except ImportError:
    numpy = None


VOICES = (
    Voice(2, 1, detune=0.07, gain=0.85, lag=0.12),
    Voice(9, -3, detune=-0.08, gain=1.15, lag=-0.1),
    Voice(-4, 6, detune=0.03, gain=0.7, lag=0.22),
)


class VoiceTests(unittest.TestCase):
    def test_requires_finite_values_and_nonnegative_gain(self):
        voice = Voice(0, 0)
        for field in ("x", "y", "detune", "gain", "lag"):
            for value in (float("nan"), float("inf")):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    replace(voice, **{field: value})

        with self.assertRaises(ValueError):
            replace(voice, gain=-0.01)


@unittest.skipIf(numpy is None, "Optional chorus calculation requires NumPy")
class ChorusTests(unittest.TestCase):
    def test_is_deterministic_and_phase_offsets_each_sample_in_radians(self):
        angles = chorus(VOICES, 48, 3, seconds=8.0)
        repeated = chorus(iter(VOICES), 48, 3, seconds=8.0)
        shifted = chorus(VOICES, 48, 3, seconds=8.0, phase=0.125)

        self.assertEqual(angles.shape, (48, 3))
        self.assertTrue(numpy.isfinite(angles).all())
        numpy.testing.assert_array_equal(repeated, angles)
        numpy.testing.assert_allclose(shifted, angles + tau * 0.125, rtol=0, atol=1e-12)

    def test_identical_voices_at_symmetric_positions_stay_in_phase(self):
        voice = Voice(-8, 2, detune=0.04, gain=0.9, lag=0.12)

        angles = chorus((voice, replace(voice, x=8)), 48, 3, seconds=8.0)

        numpy.testing.assert_allclose(angles[:, 0], angles[:, 1], rtol=0, atol=1e-12)

    def test_translating_voice_positions_preserves_angles(self):
        translated = tuple(replace(voice, x=voice.x - 25, y=voice.y + 13) for voice in VOICES)

        angles = chorus(VOICES, 48, 3, seconds=8.0)
        moved = chorus(translated, 48, 3, seconds=8.0)

        numpy.testing.assert_allclose(moved, angles, rtol=0, atol=1e-12)

    def test_undriven_solo_voice_has_uniform_pulses_at_both_timesteps(self):
        voices = (Voice(0, 0, gain=0.0),)

        coarse = chorus(voices, 16, 4, seconds=8.0)
        fine = chorus(voices, 64, 4, seconds=8.0)

        numpy.testing.assert_allclose(coarse[:, 0], numpy.arange(16) * tau / 4, rtol=0, atol=1e-12)
        numpy.testing.assert_allclose(fine[::4], coarse, rtol=0, atol=1e-12)

    def test_rejects_invalid_voices_and_sample_counts(self):
        for voices in ((), (Voice(0, 0), (1, 2))):
            with self.subTest(voices=voices), self.assertRaises(ValueError):
                chorus(voices, 16, 2)

        for samples, pulses in ((16.0, 2), (16, 2.0), (16, True), (16, 0), (7, 2)):
            with self.subTest(samples=samples, pulses=pulses), self.assertRaises(ValueError):
                chorus(VOICES, samples, pulses)

    def test_rejects_invalid_parameters(self):
        invalid = (
            ("reach", 0.0),
            ("seconds", 0.0),
            ("seconds", float("inf")),
            ("response", -0.1),
            ("tension", -0.1),
            ("phase", float("nan")),
            ("tolerance", 0.0),
        )
        for parameter, value in invalid:
            with self.subTest(parameter=parameter, value=value), self.assertRaises(ValueError):
                chorus(VOICES, 16, 2, **{parameter: value})

    def test_undriven_detuned_solo_voice_cannot_lock(self):
        with self.assertRaisesRegex(ValueError, "cannot lock"):
            chorus((Voice(0, 0, detune=0.25, gain=0.0),), 16, 2, seconds=4.0)

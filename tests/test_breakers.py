"""Check front arrival times and the packed chart with small synthetic grids."""

import sys
import unittest
from math import inf, nan
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.breakers import arrival, chart

try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "Optional breaker calculations require NumPy")
class ArrivalTests(unittest.TestCase):
    def test_competing_releases_follow_local_speed_and_axis_pitch(self):
        speeds = np.array([[1.0, 2.0, 4.0, 0.5, 2.0, 1.0]])
        starts = np.array([[1.25, inf, 20.0, inf, inf, 2.0]])
        original_speeds = speeds.copy()
        original_starts = starts.copy()
        speeds.flags.writeable = False
        starts.flags.writeable = False
        expected = np.array([[1.25, 2.25, 2.75, 6.75, 3.0, 2.0]])

        horizontal = arrival(speeds, starts, pitch=(2.0, 9.0))
        vertical = arrival(speeds.T, starts.T, pitch=(9.0, 2.0))

        np.testing.assert_allclose(horizontal, expected, rtol=0, atol=1e-12)
        np.testing.assert_allclose(vertical, expected.T, rtol=0, atol=1e-12)
        np.testing.assert_array_equal(speeds, original_speeds)
        np.testing.assert_array_equal(starts, original_starts)
        self.assertFalse(np.shares_memory(horizontal, speeds))
        self.assertFalse(np.shares_memory(horizontal, starts))

    def test_anisotropic_grid_uses_both_upwind_neighbors(self):
        speeds = np.ones((2, 3))
        starts = np.array([[inf, 0.75, inf], [inf, inf, inf]])
        # Each far corner satisfies ((3.35 - 1.75) / 2) ** 2 + (3.35 - 2.75) ** 2 = 1.
        expected = np.array([[2.75, 0.75, 2.75], [3.35, 1.75, 3.35]])

        result = arrival(speeds, starts, pitch=(2.0, 1.0))
        reflected = arrival(speeds, starts[::-1], pitch=(2.0, 1.0))

        np.testing.assert_allclose(result, expected, rtol=0, atol=1e-12)
        np.testing.assert_allclose(reflected, expected[::-1], rtol=0, atol=1e-12)

    def test_arrival_stays_finite_at_extreme_axis_pitches(self):
        for dx in (1e-200, 1e200):
            with self.subTest(dx=dx):
                result = arrival([[1.0, 1.0]], [[0.0, inf]], pitch=(dx, 1.0), tolerance=0.0)
                np.testing.assert_allclose(result, [[0.0, dx]], rtol=1e-12, atol=0.0)

    def test_requires_equal_nonempty_two_dimensional_grids(self):
        for speeds, starts in (
            ([1.0], [0.0]),
            ([[]], [[]]),
            (np.empty((0, 2)), np.empty((0, 2))),
            ([[1.0, 1.0]], [[0.0], [inf]]),
        ):
            with self.subTest(speeds=speeds, starts=starts):
                with self.assertRaisesRegex(ValueError, "equal, nonempty grids"):
                    arrival(speeds, starts)

    def test_rejects_nonpositive_or_nonfinite_speed(self):
        for speed in (0.0, -1.0, inf, -inf, nan):
            with self.subTest(speed=speed), self.assertRaisesRegex(ValueError, "positive and finite"):
                arrival([[1.0, speed]], [[0.0, inf]])

    def test_requires_a_release_and_rejects_invalid_times(self):
        for starts in ([[inf, inf]], [[0.0, -1.0]], [[0.0, -inf]], [[0.0, nan]]):
            with self.subTest(starts=starts), self.assertRaisesRegex(ValueError, "release times"):
                arrival([[1.0, 1.0]], starts)

    def test_rejects_invalid_pitch_and_tolerance(self):
        for settings in (
            {"pitch": (0.0, 1.0)},
            {"pitch": (1.0, -1.0)},
            {"pitch": (inf, 1.0)},
            {"pitch": (1.0, nan)},
            {"tolerance": -0.01},
            {"tolerance": inf},
            {"tolerance": nan},
        ):
            with self.subTest(settings=settings):
                with self.assertRaisesRegex(ValueError, "spatial pitch and time tolerance"):
                    arrival([[1.0]], [[0.0]], **settings)

    def test_checks_sweep_limit_and_reports_nonconvergence(self):
        speeds = [[1.0, 1.0]]
        starts = [[0.0, inf]]
        for sweeps in (0, -1, True, 1.0):
            with self.subTest(sweeps=sweeps), self.assertRaisesRegex(ValueError, "integer sweep count"):
                arrival(speeds, starts, sweeps=sweeps)

        with self.assertRaisesRegex(RuntimeError, "Front still changing"):
            arrival(speeds, starts, tolerance=0.0, sweeps=1)
        np.testing.assert_array_equal(arrival(speeds, starts, tolerance=0.0, sweeps=2), [[0.0, 1.0]])

    def test_rejects_travel_time_beyond_float_range(self):
        with np.errstate(over="ignore"), self.assertRaisesRegex(ValueError, "Travel interval"):
            arrival([[1.0, 1e-200]], [[0.0, inf]], pitch=(1e150, 1.0))


@unittest.skipIf(np is None, "Optional breaker charts require NumPy")
class ChartTests(unittest.TestCase):
    def setUp(self):
        self.valid = {field: [[0.0, 0.0]] for field in ("primary", "secondary", "level", "energy", "mask")}
        self.valid.update(bed=Image.new("RGBA", (2, 1)), grain=Image.new("RGBA", (2, 1)))

    def test_places_and_quantizes_each_tile_as_raw_rgba(self):
        primary = np.array([[0, 254.5, 255.5], [0x1234 + 0.25, 0x8001 + 0.75, 0xFFFF]]) / 512
        secondary = np.array([[256, 511.5, 0.75], [0xFFFF, 0xABCD + 0.25, 0x1200]]) / 512
        level = np.array([[-512.0, -496.03125, -0.03125], [0.125, 0.96875, 3583.9375]])
        energy = np.array([[0.0, 0.5, 1.0], [0.25, 10.49 / 255, 10.51 / 255]])
        mask = np.array([[1.0, 0.0, 0.5], [0.75, 0.25, 1 / 255]])
        fields = (primary, secondary, level, energy, mask)
        originals = [field.copy() for field in fields]
        bed = Image.new("RGBA", (3, 2), (25, 90, 170, 0))
        bed.putpixel((2, 0), (215, 8, 92, 1))
        bed.putpixel((0, 1), (10, 52, 200, 190))
        grain = Image.new("RGBA", (3, 2), (170, 25, 90, 128))
        grain.putpixel((0, 0), (71, 50, 205, 0))
        grain.putpixel((1, 1), (29, 86, 255, 4))
        originals_by_tile = (bed.tobytes(), grain.tobytes())

        sheet = chart(*fields, bed, grain)

        self.assertEqual((sheet.mode, sheet.size), ("RGBA", (6, 4)))
        clocks = np.asarray(sheet.crop((0, 0, 3, 2))).reshape(-1, 4)
        np.testing.assert_array_equal(
            clocks,
            [
                (0x00, 0x00, 0x01, 0x00),
                (0x00, 0xFE, 0x02, 0x00),
                (0x01, 0x00, 0x00, 0x01),
                (0x12, 0x34, 0xFF, 0xFF),
                (0x80, 0x02, 0xAB, 0xCD),
                (0xFF, 0xFF, 0x12, 0x00),
            ],
        )
        reach = np.asarray(sheet.crop((3, 0, 6, 2))).reshape(-1, 4)
        np.testing.assert_array_equal(
            reach,
            [
                (0x00, 0x00, 0, 255),
                (0x01, 0x00, 128, 0),
                (0x20, 0x00, 255, 128),
                (0x20, 0x02, 64, 191),
                (0x20, 0x10, 10, 64),
                (0xFF, 0xFF, 11, 1),
            ],
        )
        self.assertEqual(sheet.crop((0, 2, 3, 4)).tobytes(), originals_by_tile[0])
        self.assertEqual(sheet.crop((3, 2, 6, 4)).tobytes(), originals_by_tile[1])
        self.assertEqual((bed.tobytes(), grain.tobytes()), originals_by_tile)
        for field, original in zip(fields, originals, strict=True):
            np.testing.assert_array_equal(field, original)

    def test_requires_finite_nonempty_fields_with_matching_shape(self):
        for field in ("primary", "secondary", "level", "energy", "mask"):
            for grid in ([[]], [0.0, 0.0], [[0.0], [0.0]], [[0.0, inf]], [[0.0, -inf]], [[0.0, nan]]):
                with self.subTest(field=field, grid=grid):
                    with self.assertRaisesRegex(ValueError, "common grid"):
                        chart(**(self.valid | {field: grid}))

    def test_checks_unit_and_packed_ranges_before_rounding(self):
        for fields, invalid, error in (
            (("primary", "secondary"), (-0.25 / 512, 65535.25 / 512), "packed range"),
            (("level",), (-512 - 0.25 / 16, 65535.25 / 16 - 512), "packed range"),
            (("energy", "mask"), (-0.001, 1.001), "unit coverage and focusing"),
        ):
            for field in fields:
                for value in invalid:
                    with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, error):
                        chart(**(self.valid | {field: [[0.0, value]]}))

    def test_requires_rgba_plates_at_field_resolution(self):
        for name in ("bed", "grain"):
            for plate in (Image.new("RGB", (2, 1)), Image.new("RGBA", (1, 2))):
                with self.subTest(plate=name, mode=plate.mode, size=plate.size):
                    with self.assertRaisesRegex(ValueError, "RGBA plates at grid resolution"):
                        chart(**(self.valid | {name: plate}))

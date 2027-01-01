"""Check the signed velocity byte codec with synthetic channels."""

import unittest
import warnings

try:
    import numpy as np
except ImportError:
    np = None

from wet_pixels.headrace import velocity_bytes, velocity_from_bytes


@unittest.skipIf(np is None, "Velocity byte encoding requires NumPy")
class VelocityBytesTests(unittest.TestCase):
    def test_encodes_each_channel_and_preserves_leading_dimensions(self):
        velocity = np.array([[[0.0, -0.0], [1.0, -9.0]], [[0.01, -0.01], [16.0, -0.04]]])
        expected = np.array([[[128, 128], [138, 96]], [[129, 127], [170, 126]]])

        encoded = velocity_bytes(velocity[:, ::-1])

        self.assertEqual(encoded.dtype, np.dtype(np.uint8))
        np.testing.assert_array_equal(encoded, expected[:, ::-1])
        np.testing.assert_array_equal(velocity_bytes([144, -146]), [254, 1])

    def test_rounds_ties_to_even_and_resolves_nearby_float32_values(self):
        just_above_one = np.nextafter(np.float32(1.0), np.float32(2.0))
        velocity = np.array([[1.0, -1.0], [9.0, -9.0], [just_above_one, -just_above_one]], dtype=np.float32)

        np.testing.assert_array_equal(velocity_bytes(velocity), [[138, 118], [160, 96], [139, 117]])

    def test_saturates_finite_numeric_extremes_without_warnings(self):
        with warnings.catch_warnings(), np.errstate(all="raise"):
            warnings.simplefilter("error")
            for dtype in (np.float32, np.float64, np.longdouble):
                with self.subTest(dtype=dtype):
                    largest = np.finfo(dtype).max
                    np.testing.assert_array_equal(velocity_bytes(np.array([largest, -largest])), [255, 1])

            signed = np.iinfo(np.int64)
            np.testing.assert_array_equal(velocity_bytes(np.array([signed.min, signed.max])), [1, 255])
            unsigned = np.array([np.iinfo(np.uint64).max, 0], dtype=np.uint64)
            np.testing.assert_array_equal(velocity_bytes(unsigned), [255, 128])

    def test_decodes_and_round_trips_every_valid_byte(self):
        channel = np.arange(1, 256, dtype=np.uint8)
        codes = np.column_stack((channel, channel[::-1]))
        offsets = codes.astype(np.int16) - 128
        expected = offsets * np.abs(offsets) / 110.25

        decoded = velocity_from_bytes(codes)

        self.assertTrue(np.issubdtype(decoded.dtype, np.floating))
        np.testing.assert_allclose(decoded, expected, rtol=1e-14, atol=0)
        np.testing.assert_array_equal(velocity_bytes(decoded), codes)

    def test_decodes_whole_float_array_likes(self):
        decoded = velocity_from_bytes([[[127.0, 129.0], [128.0, 126.0]]])

        np.testing.assert_allclose(decoded, [[[-4 / 441, 4 / 441], [0, -16 / 441]]], rtol=1e-14, atol=0)

    def test_rejects_bad_shapes_or_dtypes_in_either_direction(self):
        invalid = {
            "scalar": 128,
            "three channels": [[128, 128, 128]],
            "empty": np.empty((1, 0, 2)),
            "ragged": [[128, 128], [128]],
            "bool": [True, False],
            "complex": [128 + 0j, 128 + 1j],
            "string": ["128", "128"],
            "object": np.array([128, 128], dtype=object),
            "timedelta": np.array([128, 128], dtype="timedelta64[s]"),
        }
        for operation in (velocity_bytes, velocity_from_bytes):
            for case, values in invalid.items():
                with self.subTest(operation=operation.__name__, case=case), self.assertRaises(ValueError):
                    operation(values)

    def test_rejects_nonfinite_values_in_either_direction(self):
        for operation in (velocity_bytes, velocity_from_bytes):
            for value in (np.nan, np.inf, -np.inf):
                with self.subTest(operation=operation.__name__, value=value), self.assertRaises(ValueError):
                    operation([128.0, value])

    def test_decoder_rejects_out_of_range_or_fractional_channels(self):
        for code in (-1, 0, 256, 127.5, np.nextafter(128.0, 129.0), np.iinfo(np.uint64).max):
            with self.subTest(code=code), self.assertRaises(ValueError):
                velocity_from_bytes([128, code])

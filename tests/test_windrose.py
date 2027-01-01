"""Check signed wind exposures using synthetic displacement responses."""

from math import cos, inf, nan, sin, sqrt, tau
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.windrose import rose

try:
    import numpy as np
except ImportError:
    np = None


def positive_samples(angles, levels, limit):
    samples = []
    for step in range(angles):
        a = tau * step / angles
        b = tau * step * (sqrt(5) - 1) / 2
        for level in range(1, levels + 1):
            strength = limit * level / levels
            samples.append([strength * component for component in (1, sin(a), cos(a), sin(b), cos(b))])
    return np.asarray(samples)


@unittest.skipIf(np is None, "Optional windrose authoring requires NumPy")
class WindroseTests(unittest.TestCase):
    def test_nearest_and_serialized_scores_match_direct_displacement_distances(self):
        response = np.array(
            [
                [2, 0.5, -1, 0, 0],
                [0, 1.25, 0, -0.5, 0.75],
                [0, 0, 0.5, 1.25, -0.25],
                [0, 0.25, 0, 0.25, 1.5],
            ]
        )
        bank = rose(response, spacing=0.02, relative=0, gust=0, angles=7, levels=3, budget=13)
        queries = np.array(
            [
                [[0, 0, 0, 0, 0], [0.5, 0.5, -0.5, 0.8, 0], [-1, 0.1, 0.3, -1, 0]],
                [[1, 0, 1, 0, 1], [0.3, 0.2, 0, 0.4, -0.9], [-0.2, 1, 0.4, 0.7, -0.6]],
            ]
        )
        displacement = (queries[..., None, :] - bank.drives) @ response.T
        distance2 = np.sum(displacement**2, axis=-1)
        expected = np.argmin(distance2, axis=-1)

        np.testing.assert_array_equal(bank.nearest(queries), expected)
        self.assertEqual(bank.nearest(queries[0, 1]), expected[0, 1])
        scores = np.asarray(json.loads(json.dumps(bank.record())))
        self.assertEqual(scores.shape, (len(bank.drives), 6))
        query_norm2 = np.sum((queries @ response.T) ** 2, axis=-1)
        score = queries @ scores[:, 1:].T + scores[:, 0]
        np.testing.assert_allclose(query_norm2[..., None] - score, distance2, rtol=0, atol=1e-12)

    def test_rank_deficient_metric_picks_the_earliest_tied_pose(self):
        response = [[2, 0, 0, 0, 0], [1, 0, 0, 0, 0]]
        bank = rose(response, angles=3, levels=1, limit=1, budget=7)

        np.testing.assert_array_equal(bank.drives, [[0, 0, 0, 0, 0], [1, 0, 1, 0, 1], [-1, 0, -1, 0, -1]])
        queries = [[0.5, 6, 2, 1, -1], [-0.5, -1, 2, 7, -4], [0.75, 4, 1, 0, 3], [-0.75, 4, 1, 0, 3]]
        np.testing.assert_array_equal(bank.nearest(queries), [0, 0, 1, 2])

    def test_rest_and_both_phases_of_each_signed_pair_are_exact_drives(self):
        angles, levels, limit = 8, 3, 1.5
        bank = rose(
            np.eye(5),
            spacing=0.01,
            relative=0,
            gust=0,
            angles=angles,
            levels=levels,
            limit=limit,
            budget=51,
        )
        samples = positive_samples(angles, levels, limit)
        positive = bank.drives[1::2]

        self.assertEqual(len(bank.drives), 1 + 2 * len(samples))
        np.testing.assert_array_equal(bank.drives[0], np.zeros(5))
        np.testing.assert_array_equal(bank.record()[0], np.zeros(6))
        np.testing.assert_array_equal(bank.drives[2::2], -positive)
        error = np.linalg.norm(positive[:, None, :] - samples, axis=-1)
        np.testing.assert_allclose(error.min(axis=0), 0, rtol=0, atol=1e-12)

    def test_budget_counts_rest_and_only_complete_signed_pairs(self):
        for budget, count in ((1, 1), (2, 1), (3, 3), (4, 3), (5, 5), (6, 5)):
            with self.subTest(budget=budget):
                bank = rose(np.eye(5), spacing=0.01, relative=0, gust=0, angles=4, levels=2, budget=budget)
                self.assertEqual(len(bank.drives), count)
                self.assertEqual(len(bank.record()), count)

    def test_sampled_tolerance_covers_both_wind_signs_before_budget(self):
        response = np.array([[2, 0, -0.5, 0.1, 0.6], [0.25, 1.5, 0, 0, -0.75], [0, 0.5, 0.75, -1, 1]])
        angles, levels, limit = 11, 3, 1.5
        spacing, relative, gust = 0.6, 0.1, 0.15
        budget = 67
        bank = rose(
            response,
            spacing=spacing,
            relative=relative,
            gust=gust,
            angles=angles,
            levels=levels,
            limit=limit,
            budget=budget,
        )
        positive = positive_samples(angles, levels, limit)
        samples = np.concatenate((positive, -positive))
        distance = np.linalg.norm((samples - bank.drives[bank.nearest(samples)]) @ response.T, axis=1)
        tolerance = spacing + relative * np.linalg.norm(samples @ response.T, axis=1)
        tolerance += gust * np.abs(samples[:, 0]) / limit

        self.assertGreater(len(bank.drives), 1)
        self.assertLess(len(bank.drives), budget)
        np.testing.assert_array_less(distance, tolerance + 1e-12)

    def test_relative_and_gust_allowances_both_help_cover_the_midpoint(self):
        response = [[1, 0, 0, 0, 0]]
        options = dict(angles=1, levels=2, limit=1, budget=5, spacing=0.16, relative=0.38, gust=0.38)
        bank = rose(response, **options)
        np.testing.assert_array_equal(bank.drives[:, 0], [0, 1, -1])

        for term in ("relative", "gust"):
            with self.subTest(term=term):
                bank = rose(response, **{**options, term: 0})
                np.testing.assert_array_equal(bank.drives[:, 0], [0, 1, -1, 0.5, -0.5])

    def test_tiny_spacing_keeps_only_rest_for_zero_response_and_never_repeats_a_pose(self):
        options = dict(spacing=1e-200, relative=0, gust=0, angles=4, levels=1, budget=13)
        with np.errstate(divide="raise", invalid="raise"):
            still = rose(np.zeros((2, 5)), **options)
            moving = rose(np.eye(5), **options)

        self.assertEqual(still.record(), [[0.0] * 6])
        np.testing.assert_array_equal(still.nearest([[0, 0, 0, 0, 0], [1, 2, 3, 4, 5]]), [0, 0])
        self.assertEqual(len(moving.drives), 9)
        self.assertEqual(len(np.unique(moving.drives, axis=0)), 9)

    def test_rejects_malformed_and_nonfinite_responses(self):
        for response in ([0] * 5, np.empty((0, 5)), [[0] * 4], [[0, 0, 0, 0, nan]], [[0, 0, 0, 0, inf]]):
            with self.subTest(response=response), self.assertRaises(ValueError):
                rose(response)

    def test_rejects_invalid_bounds_and_sample_counts(self):
        for option, values in (
            ("spacing", (0, inf)),
            ("relative", (-0.1, nan)),
            ("gust", (-0.1, inf)),
            ("limit", (0, nan)),
            ("angles", (0, True, 2**20 + 1)),
            ("levels", (-1, 2.5)),
            ("budget", (0, 4097)),
        ):
            for value in values:
                with self.subTest(option=option, value=value), self.assertRaises(ValueError):
                    rose(np.eye(5), **{option: value})

    def test_rejects_queries_without_five_finite_coefficients(self):
        bank = rose(np.eye(5), angles=3, levels=1, budget=3)
        for query in (0, [0] * 4, [[0] * 6], [0, 0, 0, 0, nan], [[0, 0, 0, 0, inf]]):
            with self.subTest(query=query), self.assertRaises(ValueError):
                bank.nearest(query)


if __name__ == "__main__":
    unittest.main()

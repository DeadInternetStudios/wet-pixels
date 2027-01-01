from math import inf, nan
from pathlib import Path
import sys
import unittest

try:
    import numpy as np
except ImportError:
    np = None

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.cordage import Cordage


TOLERANCE = 1e-8


@unittest.skipIf(np is None, "Optional cordage calculations require NumPy")
class CordageTests(unittest.TestCase):
    def test_feasible_layout_stays_exactly_where_predicted(self):
        predicted = ((0, 0), (3, 4), (0, 0), (0, 2))
        net = Cordage((1, 2, 1, 1), ((0, 1), (0, 2), (0, 3)), pins=(0,))

        fit = net.fit(predicted, (5, 0, 3))

        np.testing.assert_array_equal(fit.points, predicted)
        np.testing.assert_array_equal(fit.load, (0, 0, 0))
        np.testing.assert_array_equal(fit.overrun, (0, 0, 0))
        self.assertEqual(fit.residual, 0)

    def test_weighted_link_moves_in_inverse_proportion_to_mass(self):
        predicted = ((1, -2), (7, 6))
        expected = ((3.25, 1), (6.25, 5))
        # A length-10 link shortens by 5. The masses of 1 and 3
        # move by 3.75 and 1.25, giving a load of 3.75 at either end.
        for penalty in (0.75, 4):
            with self.subTest(penalty=penalty):
                net = Cordage((1, 3), ((0, 1),), penalty=penalty)
                fit = net.fit(predicted, 5, passes=128, tolerance=TOLERANCE)

                np.testing.assert_allclose(fit.points, expected, rtol=0, atol=TOLERANCE)
                self.assertAlmostEqual(fit.load[0], 3.75, delta=TOLERANCE)
                self.assertLessEqual(fit.overrun[0], TOLERANCE)
                self.assertLessEqual(fit.residual, TOLERANCE)

    def test_pinned_3d_link_moves_only_the_free_knot(self):
        predicted = ((2, -1, 4), (4, 2, 10))
        net = Cordage((9, 2.5), ((0, 1),), pins=(0,))

        for span, expected in ((3.5, (3, 0.5, 7)), (0, predicted[0])):
            with self.subTest(span=span):
                fit = net.fit(predicted, (span,), tolerance=TOLERANCE)

                np.testing.assert_array_equal(fit.points[0], predicted[0])
                np.testing.assert_allclose(fit.points[1], expected, rtol=0, atol=TOLERANCE)
                self.assertAlmostEqual(fit.load[0], 2.5 * (7 - span), delta=2.5 * TOLERANCE)
                self.assertLessEqual(fit.overrun[0], TOLERANCE)
                self.assertLessEqual(fit.residual, TOLERANCE)

    def test_coupled_fit_respects_geometry_and_graph_order(self):
        predicted = np.array(((0, 0), (4, 0), (5, 3), (5, -1)))
        masses = np.array((1, 2, 3, 1.5))
        links = np.array(((0, 1), (1, 2), (1, 3), (0, 1), (2, 3)))
        spans = np.array((2.5, 2, 2.75, 8, 4))
        options = {"passes": 256, "tolerance": TOLERANCE}
        net = Cordage(masses, links, pins=(0,))

        fit = net.fit(predicted, spans, **options)

        np.testing.assert_array_equal(fit.points[0], predicted[0])
        lengths = np.linalg.norm(fit.points[links[:, 0]] - fit.points[links[:, 1]], axis=1)
        np.testing.assert_allclose(fit.overrun, np.maximum(lengths - spans, 0), rtol=0, atol=TOLERANCE)
        self.assertLessEqual(fit.residual, TOLERANCE)
        self.assertLessEqual(fit.overrun.max(), TOLERANCE)
        self.assertGreater(fit.load[0], 0)
        self.assertAlmostEqual(fit.load[3], 0, delta=TOLERANCE)

        rotation = np.array(((0.6, -0.8), (0.8, 0.6)))
        offset = (-2, 5)
        moved = net.fit(predicted @ rotation.T + offset, spans, **options)
        np.testing.assert_allclose(moved.points, fit.points @ rotation.T + offset, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(moved.load, fit.load, rtol=0, atol=3 * TOLERANCE)

        knot_order = np.array((3, 0, 2, 1))
        edge_order = np.array((4, 2, 0, 3, 1))
        knot_index = np.argsort(knot_order)
        reordered_links = knot_index[links[edge_order, ::-1]]
        reordered_net = Cordage(masses[knot_order], reordered_links, pins=(knot_index[0],))
        reordered = reordered_net.fit(predicted[knot_order], spans[edge_order], **options)
        np.testing.assert_allclose(reordered.points[knot_index], fit.points, rtol=0, atol=TOLERANCE)
        np.testing.assert_allclose(reordered.load, fit.load[edge_order], rtol=0, atol=3 * TOLERANCE)

    def test_infeasible_anchor_separation_reports_overrun(self):
        predicted = ((0, 0), (3, 0), (7, 0))
        net = Cordage((1, 1, 1), ((0, 1), (1, 2)), pins=(0, 2))

        fit = net.fit(predicted, (2, 3), passes=8, tolerance=TOLERANCE)

        np.testing.assert_array_equal(fit.points[[0, 2]], (predicted[0], predicted[2]))
        np.testing.assert_allclose(fit.overrun, (1, 1), rtol=0, atol=TOLERANCE)
        self.assertGreater(fit.residual, TOLERANCE)
        self.assertEqual(fit.iterations, 8)

    def test_rejects_invalid_graph_inputs(self):
        valid = {"masses": (1, 2), "links": ((0, 1),), "pins": (), "penalty": 3}
        invalid = {
            "masses": ((), (0, 1), (-1, 2), (nan, 2), (1, inf), ((1, 2),)),
            "links": ((), ((0, 0),), ((-1, 1),), ((0, 2),), ((0.0, 1.0),), ((0, 1, 1),)),
            "pins": ((0, 0), (-1,), (2,), (0.0,), ((0,),)),
            "penalty": (0, -1, inf, nan, True, 1e300, 1e-310),
        }
        for name, values in invalid.items():
            for value in values:
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    Cordage(**(valid | {name: value}))

    def test_abundant_slack_does_not_overflow_the_norm(self):
        net = Cordage((1, 1), ((0, 1),))
        p = ((0.0, 0.0), (1.0e160, 0.0))
        fit = net.fit(p, 2.0e160)
        self.assertEqual(fit.iterations, 0)
        self.assertEqual(fit.points[1, 0], 1.0e160)
        self.assertEqual(fit.load[0], 0.0)

    def test_rejects_invalid_fit_inputs(self):
        net = Cordage((1, 2), ((0, 1),))
        valid = {"predicted": ((0, 0), (3, 4)), "span": 4, "passes": 32, "tolerance": TOLERANCE}
        invalid = {
            "predicted": (((0, 0),), ((0,), (3,)), ((0, 0), (nan, 4)), ((0, 0), (3, inf))),
            "span": (-1, nan, inf, (1, 2), ((1,),)),
            "passes": (0, 10001, 1.0, True),
            "tolerance": (0, -1, inf, nan, True),
        }
        for name, values in invalid.items():
            for value in values:
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    net.fit(**(valid | {name: value}))

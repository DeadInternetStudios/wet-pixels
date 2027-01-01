"""Check rain collection and routing on synthetic height fields."""

import sys
import unittest
from graphlib import TopologicalSorter
from math import inf, nan, sqrt
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.catchment import collect

try:
    import numpy as np
except ImportError:
    np = None


def grid(elevation):
    elevation = np.asarray(elevation, dtype=float)
    row, column = np.indices(elevation.shape)
    return np.stack((column, row, elevation), axis=-1)


@unittest.skipIf(np is None, "Optional catchment routing requires NumPy")
class CatchmentTests(unittest.TestCase):
    def test_horizontal_rain_weights_on_uneven_and_sheared_grids(self):
        row, column = np.meshgrid([0, 2, 5], [0, 1, 3, 7], indexing="ij")
        elevation = 13 * row - 19 * column
        expected = np.outer([1.0, 2.5, 1.5], [0.5, 1.5, 3.0, 2.0])
        footprints = (
            ("rectangular", column, row, 1),
            ("sheared", 2 * column + row, column + 3 * row, 5),
            ("reflected", 2 * column + row, -column - 3 * row, 5),
        )
        for name, x, y, area_scale in footprints:
            with self.subTest(footprint=name):
                basin = collect(np.stack((x, y, elevation), axis=-1), [(0, 3)])
                np.testing.assert_array_equal(basin.source, expected * area_scale)
                self.assertEqual(basin.source.sum(), 35 * area_scale)

    def test_random_slopes_conserve_supply_across_acyclic_routes(self):
        rng = np.random.default_rng(59)
        height, width = 8, 11
        elevation = rng.integers(-4, 12, size=(height, width))
        supply = rng.integers(0, 8, size=elevation.shape) / 8
        mouths = tuple(divmod(int(index), width) for index in rng.choice(elevation.size, 17, replace=False))
        basin = collect(grid(elevation), mouths, supply=supply)

        active = basin.routes >= 0
        upstream, _ = np.nonzero(active)
        downstream = basin.routes[active]
        terminal = np.flatnonzero(~active.any(axis=1))
        level = basin.level.ravel()
        self.assertCountEqual([divmod(index, width) for index in terminal], mouths)
        self.assertTrue(np.all(basin.level >= elevation))
        self.assertTrue(np.all(level[downstream] <= level[upstream]))
        row_step = np.abs(upstream // width - downstream // width)
        column_step = np.abs(upstream % width - downstream % width)
        self.assertTrue(np.all(np.maximum(row_step, column_step) == 1))
        graph = {cell: edges[edges >= 0] for cell, edges in enumerate(basin.routes)}
        self.assertEqual(len(tuple(TopologicalSorter(graph).static_order())), elevation.size)

        np.testing.assert_array_equal(basin.source, supply)
        np.testing.assert_array_equal(basin.shares > 0, active)
        np.testing.assert_allclose(basin.shares.sum(axis=1), active.any(axis=1), rtol=0, atol=1e-12)
        discharge = basin.discharge.ravel()
        expected = supply.ravel().copy()
        np.add.at(expected, downstream, discharge[upstream] * basin.shares[active])
        np.testing.assert_allclose(discharge, expected, rtol=0, atol=1e-12)
        self.assertAlmostEqual(discharge[terminal].sum(), supply.sum(), delta=1e-12)

    def test_pond_parcels_follow_the_flat_water_to_either_spill(self):
        elevation = np.full((3, 7), 8.0)
        elevation[1] = [0, 2, -2, 0, 1, 2, 0]
        mouths = [(1, 0), (1, 6)]
        basin = collect(grid(elevation), mouths, speed=4.0, drag=0.25)

        np.testing.assert_array_equal(basin.level[1], [0, 2, 2, 2, 2, 2, 0])
        paths = [basin.trace((1, 3), lambda: 0.25), basin.trace((1, 3), lambda: 0.75)]
        self.assertCountEqual([tuple(path.cells[-1]) for path in paths], mouths)
        for path in paths:
            end_column = path.cells[-1, 1]
            with self.subTest(end_column=end_column):
                step = 1 if end_column > 3 else -1
                columns = np.arange(3, end_column + step, step)
                np.testing.assert_array_equal(path.cells, np.column_stack((np.ones(4), columns)))
                np.testing.assert_array_equal(
                    path.points, np.column_stack((columns, np.ones(4), [2, 2, 2, 0]))
                )
                np.testing.assert_allclose(path.seconds, [0, 0.5, 1, 1 + sqrt(5) / 6], rtol=0, atol=1e-12)

    def test_dry_fork_favors_the_steeper_physical_grade(self):
        points = grid([[10, 10, 10], [2, 8, 5], [10, 10, 10]])
        points[:, :, 0] = [0, 1, 3]
        supply = [[0, 0, 0], [0, 17, 0], [0, 0, 0]]
        basin = collect(points, [(1, 0), (1, 2)], supply=supply, power=2)

        np.testing.assert_array_equal(basin.level[1], [2, 8, 5])
        # The grades are 6/1 and 3/2, so the water splits in a 16:1 ratio.
        np.testing.assert_allclose(basin.discharge[1], [16, 17, 1], rtol=0, atol=1e-12)

    def test_collect_rejects_invalid_or_folded_footprints(self):
        valid = grid([[0, 1, 2], [3, 4, 5]])
        nonfinite = valid.copy()
        nonfinite[0, 0, 2] = nan
        collapsed = valid.copy()
        collapsed[:, :, 1] = 0
        folded = valid.copy()
        folded[:, -1, 0] = 0.5

        for name, points in (
            ("missing XYZ channel", valid[:, :, :2]),
            ("one row", valid[:1]),
            ("nonfinite", nonfinite),
            ("collapsed", collapsed),
            ("folded", folded),
        ):
            with self.subTest(footprint=name), self.assertRaises(ValueError):
                collect(points, [(0, 0)])

    def test_collect_rejects_invalid_mouths_and_supply(self):
        points = grid([[0, 1], [2, 3]])
        for mouths in ([], [(0, 0), (0, 0)], [(-1, 0)], [(1, 2)], [(0, 1.0)]):
            with self.subTest(mouths=mouths), self.assertRaises(ValueError):
                collect(points, mouths)
        for supply in ([[1, 0]], [[0, -1], [0, 1]], [[0, inf], [0, 1]], [[0, nan], [0, 1]]):
            with self.subTest(supply=supply), self.assertRaises(ValueError):
                collect(points, [(0, 0)], supply=supply)

    def test_collect_rejects_invalid_routing_controls(self):
        points = grid([[0, 1], [2, 3]])
        for control in ("speed", "drag", "power"):
            for value in (0, -1, inf, nan):
                with self.subTest(control=control, value=value), self.assertRaises(ValueError):
                    collect(points, [(0, 0)], **{control: value})

    def test_trace_rejects_invalid_start_cells_and_chooser_values(self):
        basin = collect(grid([[0, 1], [2, 3]]), [(0, 0)])
        for start in ((-1, 0), (0, 2), (0, 0.5)):
            with self.subTest(start=start), self.assertRaises(ValueError):
                basin.trace(start, lambda: 0.0)
        for choice in (-0.1, 1.0, inf, nan):
            with self.subTest(choice=choice), self.assertRaises(ValueError):
                basin.trace((1, 1), lambda: choice)


if __name__ == "__main__":
    unittest.main()

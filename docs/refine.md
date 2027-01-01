# Re-ink at double resolution

Use `pixel refine` with a static PNG, a tightly packed PNG sheet, or an editable drawing directory. The command writes a new PNG for a PNG input or a new drawing directory for a drawing input. Editable drawings keep their cel timing, events and layers. The pivot, sockets, contacts and boxes scale with the new grid.

Install NumPy in the Python environment that runs `pixel` to use this command.

```sh
python -m pip install numpy
```

Write a JSON object mapping each source RGB color to its three new inks. Each entry takes `shade`, `paint` and `light` as `#RRGGBB` strings. Set `contour` to mark an outline ink, or set `fixed` to fill its original 2×2 block with the `paint` color. Both flags default to `false`.

```json
{
  "#203040": {
    "shade": "#101820",
    "paint": "#405060",
    "light": "#90a0b0"
  },
  "#a0b0c0": {
    "shade": "#607080",
    "paint": "#90a0b0",
    "light": "#c0d0e0",
    "fixed": true
  }
}
```

Use `--cell WIDTH HEIGHT` to give the original cel size in a PNG sheet. The sheet dimensions must divide evenly into those cels.

```sh
pixel refine poses.png --ramps inks.json --cell 32 48 -o poses-double.png
pixel refine idle-drawing --ramps inks.json -o idle-double
```

The table must cover every visible source RGB color that will be re-inked and every named drawing swatch. Select `--allow-unlisted` to keep unlisted colors as fixed blocks in their original RGB. Use `--no-detail`, `--no-thin` and `--no-diagonals` together for exact 2×2 coverage with only the `paint` colors applied.

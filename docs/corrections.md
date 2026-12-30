# Layered motion and corrections

This guide uses the generated first room. Run commands from the repository root with `pixel`
installed. Choose fresh output paths for each run.

```sh
room=build/first-room-composed
python examples/first_room.py --composed -o "$room"
pixel stage $room/room.json -o build/first-room-view
```

The generator writes `maple-source`, `maple-motion.json`, and `room.json` in that folder.
The maple actor in the plan points to the drawing and motion file, sets `ms` to the pose hold,
and uses `"compose": "require"`. Paths in the plan are relative to the plan file.

The drawing has one cel with paint layers ordered from back to front. The motion JSON has a
`tracks` object mapping moving layer names to lists of integer `[x, y]` offsets. Each track has
the same number of phases. Unlisted layers stay fixed. The optional `levels` controls wind
strengths on each side of rest and defaults to 3. Optional `sockets` maps a socket name to the
layer it follows. Leave room in the cell for travel in both directions. Inspect the generated
motion file before changing its offsets.

A pose selects a set of layer offsets called an arrangement. Multiple poses can share an
arrangement. Composing keeps the layers as separate pieces of ink and assembles their visible
addresses as the pose changes. The stage report identifies each actor's storage mode.

Choose the actor's `compose` setting in the plan.

- `auto` tries composition and reports the reason if it falls back to a baked bank.
- `require` stops the build if composition is unavailable.
- `never` builds the baked bank.

Tracked motion needs a single cel, opaque or transparent paint, a cell no larger than 510 by 510,
and no relief, fabric, drape or separate maps. Per-ink materials and swaps are supported.

## Reuse ink in existing cels

For a hand-drawn sheet or a set of named clips, add `"compose": "auto"` to the actor. Omitting
the setting keeps the original baked storage. Drawn cels retain their timing, paint order, events,
contacts and sockets. Clips of different sizes are padded to the same pivot. The report counts
distinct parts, total part uses and reused parts.

The compiler shares only exact matches. Each paint layer is cropped to its opaque bounds, with the
layer name, dimensions, pixels and material settings all taken into account. A shifted hat can keep
its identity. A redrawn one gets its own. Separate maps, soft edges, fabric and drapes use the baked
path. For a strict check use `"compose": "require"`.

To edit a shared part, use an editable drawing and omit `--clusters`. The pose number is the
zero-based cel index. Here `walk` is a drawing directory in your workspace.

```sh
pixel fix pose walk --pose 1 -o build/cel.png
# Edit build/cel.png at its native size and save it.
pixel fix propose walk --pose 1 --edited build/cel.png -o build/clip-change
```

Inspect `build/clip-change/affected.png`. A drawn clip uses the ink scope within the original crop.
If the reach looks right, run `pixel fix accept build/clip-change --into walk.fixes.json` and set
`"fixes": "walk.fixes.json"` on the actor. Every clip that uses this drawing gets the same change.
Clips from other drawings keep their original ink, even when their pixels match. Give each source
drawing a unique directory name so the ledger can identify it. To expand the crop, edit the source
drawing. Use `pixel fix review walk --fixes walk.fixes.json -o build/review.png` when a repaint
invalidates a correction.

## Find gaps in motion

```sh
pixel reveal $room/maple-source --clusters $room/maple-motion.json -o build/reveal.png \
  --json build/reveal.json
```

Open the sheet and read the report together. The sheet marks candidate enclosed gaps that do
not overlap or touch a resting gap. Look at the surrounding layers and decide whether each gap
belongs in the drawing. The report ranks suggested layer coordinates by the poses they could
help. It does not paint them. By default the audit considers regions of up to two pixels. Use
`--size` to change that limit. `--budget 0` returns a failing status if any candidate remains,
while still writing the requested outputs.

## Edit a pose

Export a zero-based pose, edit the PNG at its original size in a pixel editor, and save it with
opaque or transparent pixels. This example uses pose 0. Pick another pose when it shows the
problem more clearly.

```sh
pixel fix pose $room/maple-source --clusters $room/maple-motion.json --pose 0 -o build/maple-pose.png
pixel fix propose $room/maple-source --clusters $room/maple-motion.json --pose 0 \
  --edited build/maple-pose.png -o build/maple-proposal
```

The proposal reports numbered groups, a suggested scope, and visible pose counts for available
scopes. Open `build/maple-proposal/affected.png` to inspect the proposed scope across affected
arrangements. A count describes reach, so check the marked pixels and their surroundings before
choosing a scope. The sheet previews the suggested scopes. If you choose another scope, rebuild
and inspect the result at representative poses.

- `ink` changes a source texel wherever that layer shows it.
- `overlap` follows a relation between two layers at a particular relative offset.
- `arrangement` applies to one complete set of layer offsets.
- `pose` applies to one wind row and phase.

An erasure deserves the same inspection as a color change. An `ink` erasure can expose paint
underneath the moving layer. Conditional erasures clear the composed pixel where they apply.
Check the affected sheet for holes and exposed colors, then run `reveal` against the source and
tracks when assessing the underlying motion. Review the rebuilt stage as well.

Accept the proposal into a ledger after reviewing it. The default uses each suggested scope.
A scope override addresses a numbered proposal line and must be available for that line.

```sh
pixel fix accept build/maple-proposal --into $room/maple.fixes.json --note "maple cleanup"
pixel fix list $room/maple.fixes.json
```

For example, add `--scope 1=arrangement` to `accept` if line 1 offers that scope. Add
`"fixes": "maple.fixes.json"` to the maple actor in `room.json`, then build to a fresh output
folder. When exporting and proposing a later edit, pass the same `--fixes` ledger to both
commands so the edited pose includes active corrections. A proposal made with `--fixes`
records the version you reviewed. If the ledger changes, export and review again.

Repainting a conditional correction keeps its scope, including a pose scope you chose
explicitly. A broader correction would be hidden underneath it. Accepting a replacement
names the earlier ID in a warning. Reverting the earlier ID leaves the replacement in place
and keeps its guard against the underlying drawing. To recover the original, revert both.

The ledger names a drawing by its file or folder name so a project can move. Give different
drawings distinct names. A stage rejects using one ledger with two different sources of the
same name. When moving a ledger between projects, check that it belongs to that drawing.

Use the ID printed by `list` to undo a correction while retaining its history. A batch can be
reverted with `--batch` and the batch ID shown in the ledger.

```sh
pixel fix revert $room/maple.fixes.json FIX_ID
```

## Review changed source

Corrections record the original pixel and its neighbors. After a drawing or its motion changes,
a guard may report a correction as `moved` with a suggested location, or as `conflict`. The
normal stage build stops before publishing when a correction is in doubt.

```sh
pixel fix review $room/maple-source --clusters $room/maple-motion.json \
  --fixes $room/maple.fixes.json -o build/maple-review.png
pixel stage $room/room.json --allow-stale -o build/first-room-stale-view
```

When there are disputed entries, the review sheet shows the current source, suggested site and
recorded site. Compare the image with the ledger and the drawing, then revert and make a fresh
proposal where needed. If nothing is skipped, review reports that result without writing a sheet.
`--allow-stale` builds with disputed corrections skipped and reports them. Inspect that report
and the resulting image. A guard compares local colors, so a repeated flat area can still make
a misplaced edit look valid. Check important corrections after substantial redraws.

To migrate an existing retouch record, supply the matching baked bank, original drawing and
motion. The generated `maple` directory is the bank for this example. Replace the record path
with your own and review the reported pixel scopes and new ledger.

```sh
pixel fix migrate path/to/old-retouch.json --bank $room/maple \
  --source $room/maple-source --clusters $room/maple-motion.json -o $room/migrated.fixes.json
```

Migration leaves the old record in place. It tests the new history in memory, including full
travel, and checks each edited site before writing. Erasing a layer preserves the color visible
underneath it in each pose. If a conditional erasure cannot represent the old change, migration
stops for review. Resolve any reported mismatches or ambiguous edits before trying again.

## Trace a screen pixel

Use native screen coordinates and a time in milliseconds. Choose a visible pixel from the stage
view. These coordinates are a starting point for the first room and may identify different ink
as the scene changes.

```sh
pixel why $room/room.json 114 28 --ms 5600 --no-light
pixel why $room/room.json 114 28 --ms 5600 --hour 18
```

The unlit trace identifies the visible actor and, for composed ink, its source layer, source
coordinate, arrangement, offsets, covered layers and nearby corrections when available. It runs
without Godot. The lit trace also samples the stage lighting through Godot 4.8. Use `--bin` to
select its executable and `--json` for a machine-readable report. If the selected pixel is empty,
choose another screen coordinate or time.

With [ramp light](light.md), the trace also identifies the ramp position and any step the light takes.

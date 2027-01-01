# From an asset pack to a game

Use fresh output names for drafts, builds and captures. The sync commands update owned files in an existing project. Run `pixel COMMAND --help` for flags.

## Export a sprite for any engine

The [source install](install.md#from-the-source-folder) includes a small ghost. Run these commands from the source folder. The import, proof and sheet export work with Python and Pillow alone.

```sh
pixel import skills/pixel/scripts/wet_pixels/screen/ghost.png --clip ghost -o build/ghost
pixel proof build/ghost --scale 3 -o build/proof.png
pixel export build/ghost --no-godot -o build/sheets
```

Open `build/proof.png` to inspect the enlarged sprite. To draw it in a game, open `build/sheets/actor.json`. Read `initial`, look up that clip in `clips` and open the file named in `sheets.paint`. Each frame has a `rect` in sheet pixels and a hold time in `ms`. Draw the rectangle with its top left at the world position minus the pivot. This ghost is 17 × 16 pixels with a pivot at (8, 16). The sheet stays at native resolution.

To read the original layered drawing in Python, load the editable folder. Frame numbers start at zero.

```python
from wet_pixels import Drawing

ghost = Drawing.load("build/ghost")
print(ghost.size, ghost.pivot)
ghost.flatten(0).save("build/frame.png")
```

## Add an effect

Run `pixel vfx list` to see the catalog. For a first take, try `pixel vfx shield --on build/ghost --padding 48 --scale 0.6 -o build/protected.apng`. Omit the extension to get a new editable drawing. The [effects guide](vfx.md) covers layered art, registered sockets, game triggers and the wharf example.

## Inspect the source

```sh
pixel catalog packs -o inventory.json
pixel plan packs --member 'actors.zip!Knight/Run.png' --cycle --name knight -o knight.json
pixel stage knight.json --no-godot -o layout.png
```

The inventory uses IDs relative to the selected folder. Selecting `actors.zip` itself shortens the member ID to `Knight/Run.png`. A single quote keeps the exclamation mark literal in a shell. The program reads member bytes without unpacking the archive into the game. It records duplicates and possible license files. Check terms from the author before sharing any source or derived asset.

`plan` looks for an exact matching basename in the same folder. It can read durations and cell sizes from `.ase` or `.aseprite` headers. Pixel colors still come from the PNG. An exported Aseprite JSON atlas can also restore trimmed offsets. If two files match, use `--timing`. Direct `stage` and `import` commands use only the timing you specify.

For a regular grid, use `--cell W H --ms N`. Add `--count N` when the last row has empty cells. Without a layout or timing file, a PNG is one frame. A wrong cell size can still divide evenly, so look at the layout. Use a single pivot throughout a jump. The lowest painted pixel across the action is a starting point, especially when no effect extends below the feet.

When the input is a single archive, start with `pixel catalog pack.zip -o build/inventory.json`. If the inventory shows a sheet named `Knight/Run.png` with 48-pixel cells and no timing file, try an 80 ms hold and inspect the layout before compiling.

```sh
pixel plan pack.zip --member "Knight/Run.png" --cell 48 48 --ms 80 -o build/run.json
pixel stage build/run.json --no-godot -o build/layout.png
```

## Direct a take

```sh
pixel stage knight.json -o room
pixel stage knight.json --at-ms 250 --view paint --zoom 3 -o source.png
pixel stage knight.json --at-ms 250 --view shadow --zoom 3 -o shadow.png
pixel stage knight.json --at-ms 250 --zoom 3 -o lit.png
pixel stage knight.json --duration-ms 6000 --fps 30 --zoom 3 -o take.webp
```

Compare the same instant across the three passes. For unlit inspection without the engine, use `--no-godot`. Lit takes run the actual Godot project in a temporary folder. GIF uses a stable scene palette and reserves colors for each held pose. Use APNG or lossless WebP when preserving more colors and millisecond timing matters.

The [stage guide](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md) covers the JSON fields, materials, multiple clips, placement and GDScript methods. The editable input is `knight.json`. The generated `room/stage.json` contains compiled data. Keep the two separate.

## Inspect a live plan

Continue with `build/ghost` and [Godot 4.8](install.md#check-the-engine). This plan places two movable lamps on a 160 × 96 stage. The live viewer starts paused at 5.6 seconds in the weather cycle.

```sh
pixel plan build/ghost --cycle --interaction --size 160 96 -o build/lights.json
pixel live build/lights.json --at 5600 --view lit
```

Click a painted pixel to print its source in the terminal. Drag a light across the ghost to watch the shadow move. Save a change to the plan to see it reload. A failed rebuild leaves the previous scene running. Close the viewer when you finish. With the [Web export templates](install.md#offline-chrome-export) installed, `pixel stage build/lights.json -o build/lights.html` creates an offline copy for Chrome.

## Make a playable stage

Add `--interaction` to `pixel plan` to enable physical steps and sweeps on the floor. If the floor exceeds 32,768 pixels the draft selects an area around the actor. Adjust `interaction.area` in the plan to move it. Without this option, existing plans keep their previous behavior.

```sh
pixel plan actor.png --interaction --cycle -o lights.json
pixel stage lights.json -o lights.html
```

The [HTML export](install.md#offline-chrome-export) needs the engine and its Web templates. Open the file offline in Chrome. `--bin` and `--view` work for HTML. Use `--at-ms`, `--duration-ms`, `--fps` and `--zoom` with still or movie output. A project folder remains the editable Godot target.

In the viewer, try **Shift-click** for a step and **Shift-drag** for a low stroke. In a game, use drawn contacts or call the stage from the controller. [Build a first room](game.md) with a moving character, a lamp and a loose leaf.

## Let clothing respond to weather

For a flat sheet, add `"fabric": {"colors": ["#206060", "#398778"]}` on the actor, replacing these samples with its original cloth colors. For a layered drawing, try `"fabric": {"layers": ["coat", "sleeve"]}`. Build the plan and press **R** to start rain, **C** to let the cloth dry and **W** to compare with the dry drawing. Press **B** for calm and opposite winds.

The [clothing guide](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md#clothing-in-rain-and-wind) covers masks, shelter, timing and a scarf attached to a moving shoulder. Use your own poses or run `pixel wind sash.png -o breeze` on a horizontal strip tied on the left. The result is a layered drawing in `breeze/strip` and a portable `breeze/plan.json`. The stage can choose a lower pose when the cloth gets heavy.

For a coat tail or sleeve, make the hanging part a separate actor with a pivot on the seam. Use [`drape`](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md#pinned-cloth) to hold the top rows in place and let the hem move in the wind.

## Move leaves without stretching the drawing

Put each spray of leaves on a separate layer over a complete branch. `pixel wind tree --clusters sway.json -o grove` makes editable left, calm and right poses from the whole-layer offsets in [the motion file](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md#rooted-foliage). The [first room](game.md#wind-through-a-tree) includes a ready-to-run drawing and motion file. Paint gaps between clusters and test both directions at native resolution.

## Hand off to a game

```sh
pixel godot sync-stage gate knight.json --project ../MyGame --dry-run
pixel godot sync-stage gate knight.json --project ../MyGame
pixel doctor --project ../MyGame
```

Instance `res://wet_pixels/stages/gate/stage.tscn` under a parent that owns the game logic. The compiler keeps source paths, credits and timing notes out of the game resources. The playable textures necessarily contain the selected pixels. Store the plan and the source files separately. Keep the small hidden ownership manifests alongside the managed assets so later builds can check for local changes.

To test a **trusted** game's stage at exact times, specify its native viewport. Use `--import` for new textures. Godot can create import metadata in that project.

```sh
pixel godot capture --project ../MyGame --scene wet_pixels/stages/gate/stage.tscn \
  --size 240 144 --times 0 250 1300 --import -o frames
```

## Keep the originals editable

```sh
pixel import actors.zip --member 'Knight/Run.png' --timing 'Knight/Run.aseprite' --clip run -o run
pixel info run
pixel proof run --scale 3 -o review.png
pixel export run -o actor
pixel godot check run -o actor-check
```

Use `pixel export` for a standalone 2D actor and sheets. Use `pixel stage` for the lighting setup. The program also supports these local workflows.

| Goal | Commands |
| --- | --- |
| Inspect or edit a patch in a drawing | `new`, `read`, `write`, `cel` |
| Keep manual fixes across revisions | `retouch`, `reapply` |
| Check scale, shapes and alignment | `style`, `components`, `proof`, `steady`, `paths` |
| Compare takes locally | `reel`, `ballot`, `tally`, `agree` |
| Install the add-on or update a 2D actor | `godot install`, `godot sync` |

## What touches disk

The program reads local artwork and writes the outputs you specify. `plan` can inspect sibling file names to select timing. `catalog` scans the supplied directory or archive. `doctor` checks bundled files and optionally your installed add-on. `sync-stage` compiles into temporary storage and checks both target directories before updating the game. A conflict with an unrelated or modified target stops the update. A later sync can resume an interrupted write using the ownership manifest.

There is no Wet Pixels service, account or telemetry. Package installation can contact a package index. The agent application and Godot run under their own settings. The program does not enforce an asset creator's terms. Keep library folders, receipts, and drafts out of public release directories.

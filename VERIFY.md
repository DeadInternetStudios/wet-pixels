# Verify the core

Run these commands from the source folder. The core suite has no dependency on customer artwork. Work in a new directory. The shell examples use `uv` to select Python and Pillow versions.

## Source and release files

```sh
set -eu
unset PYTHONPATH
export PYTHONDONTWRITEBYTECODE=1
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
printf '%s\n' "$work"
python3 tools/package_core.py -o "$work/release"
cd "$work/release/wet-pixels"
uvx ruff format --check pixel.py skills/pixel/scripts tools tests examples
uvx ruff check pixel.py skills/pixel/scripts tools tests examples
uv run --no-project --python 3.10 --with 'pillow==10.0.1' python -m unittest discover -s tests -v
uv run --no-project --python 3.13 --with 'pillow==13.0.0' python -m unittest discover -s tests -v
python3 tools/package_core.py -o "$work/rebuilt"
for file in wet-pixels-source.zip wet-pixels.zip wet-pixels-godot.zip pixel.zip SHA256SUMS; do
  cmp "$work/release/$file" "$work/rebuilt/$file"
done
```

The release contains the clean `wet-pixels/` source directory and a ZIP of that same tree. The program, add-on and agent skill are separate archives. The packaging tests check retained paths, repeatable bytes, refusal to follow links and refusal to overwrite existing output. Review every proposed addition to [the file list](tools/core-files.txt).

## Pixel effects

```sh
python tools/verify_vfx.py --graphics -o "$work/vfx"
python tools/verify_vfx.py --program "$work/release/wet-pixels.zip" -o "$work/vfx-zip"
```

Run the engine checks sequentially in Godot 4.8 stable. The control probe checks the first and last cel of each of the 25 effects, moving and flipped sockets, invalid inputs, pinned restarts, saved state and live replay. With a graphics device, inspect `frames/` and `changes.json`. Every cue must change its paint comparison. A flame must change both reflected light and the energy view while leaving normals intact.

## Installation

```sh
uv build --wheel --python 3.13 --out-dir "$work/wheels"
uv venv --python 3.13 --seed "$work/venv"
. "$work/venv/bin/activate"
python -m pip install "$work"/wheels/wet_pixels-*.whl
python -m zipfile -e "$work/release/wet-pixels.zip" "$work/program"
mkdir "$work/my game"
python tools/install_skill.py --project "$work/my game" --dry-run
python tools/install_skill.py --project "$work/my game"
python tools/install_skill.py --project "$work/my game" --agent claude --dry-run
python tools/install_skill.py --project "$work/my game" --agent claude
(
  cd "$work/my game"
  for S in .agents/skills/pixel .claude/skills/pixel; do
    PYTHONPATH="$S/scripts" python -B -m wet_pixels doctor
  done
)
(
  cd "$work"
  pixel --version
  wet-pixels doctor
  python "$work/program/pixel.py" doctor --json
)
```

With the Codex CLI installed, `python tools/check_install.py --zip "$work/release/pixel.zip"` checks discovery in an isolated project and temporary Codex home. It lists skills without asking a model to run a task.

## Fabric and wind without a window

Use Godot 4.8 stable and a new output directory. Set `WET_PIXELS_GODOT` to the executable if needed. Run engine checks sequentially.

```sh
python tools/verify_fabric.py -o "$work/fabric"
python tools/verify_fabric.py --program "$work/release/wet-pixels.zip" -o "$work/fabric-zip"
```

The check generates a small coat, a two-phase scarf and a roof with an opening. It reads the stage data in headless Godot, including wetting, drying, wind reversal, shelter, socket positions, light returned by the dye and the response to live edits. It compares repeated and reordered seeks, the loop seam, a gust sampled in one step and many steps, and the portable layout. Inspect `states.json` and `result.json` in the output.

## Game and ground

These headless checks build the [first room](docs/game.md), start its main scene and drive the controller. Use the same shell and work directory as above.

```sh
python tools/verify_interaction.py -o "$work/interaction"
python tools/verify_interaction.py --program "$work/release/wet-pixels.zip" -o "$work/interaction-zip"
cmp "$work/interaction/states.json" "$work/interaction-zip/states.json"
python tools/verify_interaction.py --composed -o "$work/composed"
cmp "$work/interaction/states.json" "$work/composed/states.json"
```

Inspect `states.json` for the controller checks, displaced volume and the row offsets sampled by the renderer. The probe compares a single long update with twelve ticks. It also checks the wick on a turn, the tree root and moving tip through a reversal, a held foot, a high miss, a fast cut, fixed shelter, impressions across a weather change, a leaf that settles and lifts again, and the difference between dry and wet cloth.

The composed run compares every byte in the maple's address pages, including the border, with
Python in two orders. It checks picking, batched uploads and repeated poses. The verification
tools install the current add-on into disposable projects even for baked inputs. The compiler
tests separately check all files in the original standalone project against the release hash.

## Drawn clips

```sh
python tools/verify_clips.py --graphics -o "$work/clips"
```

The test splits the example walk into layers in a temporary drawing. It compares nine decoded cels
and their diffuse samples against the baked bank, checks actions, registration and picking, then
captures both facings and the ranked variant in paint, normals, shadow and lit views.

## Ramp light and value checks

```sh
python tools/verify_tone.py --ballot -o "$work/tone"
```

The verifier compares open light and actual energy at 24 hours, then checks the lamp trace,
reflections, physical bounce, the eclipse sweep and the runtime off switch. It reports the mean
number of isolated maple pixel changes per one-pixel lamp step and whether the 1.5× target holds.
Review the metric even when the script succeeds. The moving-light target is still open.

Omit `--ballot` for the numeric checks alone. With the option, give reviewers only
`$work/tone/ballot/index.html`. Keep the key and input files private. The comparison uses ten
matched pairs in the example room. Inspect at native size. Record independent judgments from
at least two people before considering a default change. See [the light guide](docs/light.md)
for the contrast audit and its exit codes.

## Tracing a pixel

```sh
python tools/verify_why.py -o "$work/why"
```

The probe plants a changed ink, an extra pixel of travel and a platform blocking one of two lamps.
Check `trace.json` for the layer, source coordinates, offset and the two shadow results. The light
values come from the rendered shader views and have 8-bit readback precision.

## Live editing

```sh
python tools/verify_live.py -o "$work/live"
python tools/verify_live.py --composed -o "$work/live-tracks"
```

The check reloads one stage 100 times, keeps the existing meshes and water, and tests a new bed.
It measures 20 saves through both polling loops and a native viewport readback. Inspect the machine,
driver and median in `result.json`. Frame 22 shows a broken edit and frames 23 and 24 must match
the last good picture. The harness forces a draw for hidden macOS windows when necessary.

## Offline Web player

This optional check requires current desktop Chrome, the Godot 4.8 stable Web templates and Node with `playwright-core` available. Set `CHROME` to an explicit Chrome binary if needed. You can install the test dependency in the scratch folder. It is not a dependency of the exported HTML.

```sh
pixel doctor --require-web
python examples/first_room.py -o "$work/first"
pixel stage "$work/first/room.json" -o "$work/wharf.html"
npm install --prefix "$work/web-test" playwright-core
NODE_PATH="$work/web-test/node_modules" node tools/verify_web.cjs "$work/wharf.html" "$work/browser"
python examples/first_room.py --composed -o "$work/tracks"
pixel stage "$work/tracks/room.json" -o "$work/composed.html"
NODE_PATH="$work/web-test/node_modules" node tools/verify_web.cjs "$work/composed.html" "$work/browser-tracks"
```

The test opens the file with the network disabled. It checks for unexpected requests and engine errors, a stable pause, attempts to drag both mounted lamps and empty space, snow prints on the street and a dry doorstep under the roof. It also checks a wake, daylight changes, playback, embedded notices and integer scaling. Inspect the small captures and `result.json` in the output.

## Reflection benchmark

Use the same machine and an idle graphics device for both runs. Set `previous` to a trusted
standalone program ZIP from the previous release. Run the commands one at a time.

```sh
python tools/bench_stage.py --program "$previous" -o "$work/before"
python tools/bench_stage.py --before "$work/before" -o "$work/after"
```

The default scene places 30 copies of the example maple in three rows, with four lamps,
two diffuse bounces and wet ground at 480 × 270. Use `--plants N` for a smaller load or
`--plan path/to/room.json` for another local stage. The image is in `shots/0000.png`.

The meter renders 2, 4, 6, 8, 10 and 12 independent worlds. Each draw ends with a readback.
After three warm-ups per count it fits a line to the median elapsed milliseconds per count.
The slope estimates the render cost of one additional copy. It includes submission overhead.
Inspect the raw samples, GPU, driver and engine in `result.json`. Repeat noisy runs.
The image comparison uses the greatest absolute RGB channel error at each pixel.
It averages only pixels that changed. Check for at least 25% lower cost on the standard
load, a maximum error of 4 and a mean no higher than 1.5. Run the lighting check too.

## Depth ranks

```sh
python tools/verify_ranks.py --graphics -o "$work/ranks"
python tools/bench_stage.py --ranks 120 -o "$work/moving"
```

Compare 1,000 seeded changes with full redraws, including the empty borders and mixed facings.
Check the movement and lighting API, spare exhaustion and reload. One warning about exhausted
spares is expected. On the graphics device, compare 30 separate actors with four ranks. Expect
identical paint, no more than 0.02% of pixels changed under direct light, mean peak-channel error
at most 1 and a 99th percentile at most 4 with bounce. Inspect the snow, rain, reflections and shadows.

The moving benchmark records 600 updates at 60 Hz after 30 warm-ups. It times the complete stage
advance, including upload submission, with a draw and readback between updates outside the timer.
The draw estimate fits a line to the synchronized medians over different copy counts, with updated
poses before every draw. Keep the samples, device and driver with the report. Check the target
laptop separately and review ten seconds of motion at native size for unwanted synchronization.

## Travelling wind

```sh
python tools/verify_field.py -o "$work/field"
python tools/verify_field.py --ballot -o "$work/field-pairs"
```

The first run compares Godot playback and 500 shuffled seeks with Python. It checks signed banks,
unequal holds, responses to live gusts, the base wind on a scarf, and pose registration. The second
also renders three matched pairs. Only share `ballot/index.html`. The middle tree must follow the
same poses on both sides. A renderer check cannot establish which motion people prefer.

## Timed drops

```sh
python tools/verify_drips.py --graphics -o "$work/drops"
python tools/verify_drips.py --ballot -o "$work/drop-pairs"
```

Check the socket at release, the stamp during the fall, its reflection and a ring on wet ground
after rain stops. The probe compares 500 shuffled seeks per fixture, including overlapping drops
on a raised, mirrored tree and a timer without a loop. The basic case should land eight drops per
cycle at 30, 60 and 144 Hz. Replaying a journal must reproduce the water without repeating events.
The ballot compares the timer with no drops at three hours. Share only `ballot/index.html`.

## Live saves and replay

```sh
python tools/verify_journal.py --graphics -o "$work/saves"
```

Omit `--graphics` for headless checks. Compare water arrays and the full room after saving,
running 300 ticks, loading and running the same ticks again. The volume tolerance is 0.00001.
Check the empty stage, rejected data, independent copies, periodic checkpoints, a long advance,
irregular frame times and edits after a rewind. With graphics, compare the eight native views
during playback, after replay and after loading a serialized save.

## Graphics check

Use Godot 4.8 stable in a local graphical session. The standalone command below needs Python and Pillow. It writes its own calibration patterns to a new directory. No art pack is needed.

When launched through a macOS app bundle, capture runs in the background. The driver
turns off automatic rendering and requests each draw explicitly, even when the window is
fully hidden. It runs from a temporary directory and inherits the project's capture script.
Keep the window hidden during the graphics checks and the long Mac playback test.

```sh
python tools/verify_stage.py -o meter-check
python tools/verify_light.py -o light-check
python tools/verify_fabric.py --graphics -o fabric-graphics
python tools/verify_interaction.py --graphics -o room-graphics
python tools/verify_interaction.py --composed --graphics -o composed-graphics
```

The room check compares the rendered canopy with all 84 painted poses at native resolution, including sky holes between branches. A second pair of samples switches a nearby lamp on and off and verifies that the floor changes while the distant skyline stays identical.

The composed graphics run compares the entire frame with the original baked viewer. It exercises
all 84 poses in both directions in paint, normals and shadow, then all eight standard views at
four hours in both directions. Only the lit view permits a one-level difference. It then
compares 200 shuffled seeks with playback in time order. See `comparison.json` and both image folders.

The optional fabric graphics check captures 16 small views of a fixed pose. It measures the coat, the protected guard, indirect light and the floor reflection before and after saturation. It also checks that paint, normals and shadow shape stay intact.

The lighting check captures the same synthetic room with one and two diffuse bounces. It measures the light returned to a lantern, the color on a neighboring tile, the shadow under an overhang and the result of switching off every source. It also checks repeated seeks and restoring a light override. See `light-check/result.json` for the samples.

Inspect `meter-check/result.json` and `meter-check/shots/`. The 101 snapshots exercise native pixels at 16, 32 and 64 px, frame boundaries, off-center pivots, switching actions, a hole in a cast shadow, changes to a reflection, one diffuse bounce, lamp color and extinction, shelter from wind and weather, and repeatable seeks. Pixels with alpha 127 and 128 test the cutout boundary. A red and green wall test distinguishes indirect transfer from a fixed ambient tint.

The last fixtures put a wall on the nearest row and a light half a pixel above the floor. Rain must move in front of the wall and on the last row. The glow must cross the contact row and vanish when the lamp is hidden. Inspect the motion at native scale as well.

For the extracted program use the shell from the previous sections. Add `--mac` to the meter command on a Mac with 4.8 stable export templates to launch an exported test app and check its first twelve frames. Set `WET_PIXELS_GODOT` if needed. Run engine calls sequentially.

```sh
pixel doctor --require-godot
python tools/verify_stage.py --program "$work/program" -o "$work/meter"
python tools/verify_light.py --program "$work/program" -o "$work/lighting-meter"
pixel plan "$work/meter/shutter.png" --cell 32 24 --ms 80 --cycle -o "$work/lighting.json"
pixel stage "$work/lighting.json" -o "$work/room"
pixel stage "$work/lighting.json" --duration-ms 1200 --zoom 2 -o "$work/take.gif"
pixel godot sync-stage dock "$work/lighting.json" --project "$work/room" --dry-run
pixel godot sync-stage dock "$work/lighting.json" --project "$work/room"
pixel doctor --project "$work/room"
pixel godot capture --project "$work/room" --scene stage.tscn --import --times 0 4500 9300 17600 0 -o "$work/root"
pixel godot capture --project "$work/room" --scene wet_pixels/stages/dock/stage.tscn --times 0 4500 9300 17600 0 -o "$work/nested"
for n in 0000 0001 0002 0003 0004; do
  cmp "$work/root/$n.png" "$work/nested/$n.png"
done
cmp "$work/nested/0000.png" "$work/nested/0004.png"
```

The nested scene is built into a project that already has a main scene. The capture checks both resource paths. A moved standalone main scene must also be updated in `project.godot`.

## Mac playback

On macOS with export templates installed, use a fresh, trusted, standalone project generated by `pixel stage`. The app is for local testing. It is signed ad hoc and has no notarization.

```sh
pixel stage "$work/lighting.json" -o "$work/standalone"
python tools/mac_stage.py "$work/standalone" --frames 601 -o "$work/mac"
```

The helper imports an isolated copy, exports the app, verifies its signature and launches it in the background. The first recorded frame follows the first 40 ms process step. Godot records native viewport pixels before integer scaling. Every frame is compared with an independent seek using the same clock, including the end of the weather cycle. The standalone viewer disables physics clock correction. The installed add-on leaves the host game's physics settings alone.

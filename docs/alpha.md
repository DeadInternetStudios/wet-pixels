# Wet Pixels 0.3.0 alpha.1

[Install](install.md) · [Check a download](../SECURITY.md#check-a-release) · [Published releases](https://github.com/DeadInternetStudios/wet-pixels/releases)

Watch [Tidekeeper](https://deadinternetstudios.github.io/wet-pixels/launch/tidekeeper.mp4) for a one-minute tour of the new [pixel effects](vfx.md). The [visual index](../launch/tidekeeper-index.png) lists all 43 styles by their first featured shot. Follow the [shot guide](vfx.md#tidekeeper) for the action or [read the sound descriptions](vfx.md#sound-and-music).

## What’s new

- **25 effect families and 43 styles.** Wet Pixels adapts [Hugo Duprez’s Sprite Fusion library](https://www.spritefusion.com/pixel-art-vfx). Draw a transparent animation, wrap a shield around an existing sprite or attach a flash to a moving hand. Seeded timing keeps each replay consistent.
- **Light and reflections in Godot.** Stage effects can pass behind an actor, light nearby surfaces and appear in water. Start and stop cues from game code, move them to an impact point and restore them with the [stage journal](state.md).
- **[Re-ink at 2×](refine.md).** Give each ink a shade, paint and light color. `pixel refine` doubles a PNG, sheet or editable drawing and scales its registration points. Install the optional dependency with `python -m pip install ".[refine]"` in the source folder.
- **Experimental tools.** The source also includes layered Aseprite exchange, atlas and folio tools, landscape rendering and water simulation. These library interfaces can change. The optional flume solver needs NumPy and a C++17 compiler on a POSIX host.

## Try it

In the [installed source folder](install.md#from-the-source-folder), list the effects, render a slash and build the [wharf example](../examples/spells.py).

```sh
pixel vfx list
pixel vfx slash --seed 19 -o build/slash.apng
python examples/spells.py -o build/spells
```

Open `build/spells/game/project.godot` in Godot 4.8 stable and press **F5**. The project plays all 25 families using the bundled art. For sprite sheets and transparent animations, Python 3.10+ and Pillow 10+ are enough.

## Upgrading from 0.2.0

Install into a fresh folder and check that `pixel --version` reports `Wet Pixels 0.3.0`. The [previous alpha](https://github.com/DeadInternetStudios/wet-pixels/releases/tag/v0.2.0-alpha.1) remains available.

Plans using the original viewer keep it. A regression test compares every byte of the original first-room build on the two [tested Python and Pillow pairs](../VERIFY.md). A plan with `vfx` uses the current viewer. To use the save API alone, add `"state": true` to the plan.

[Syncing a managed stage](program.md#hand-off-to-a-game) installs the current add-on. Preview the changes with `pixel godot sync-stage NAME PLAN --project GAME --dry-run` before applying them. Check existing saves in a copy of the game. A seek samples the authored timeline. To reproduce player contacts and the ripples they caused, replay the journal.

## Things to check in your scene

- Effects have four temporary light slots alongside eight stage lamps. Use [weather controls](weather.md) for physical wetness and snow accumulation. See [effect settings and limits](vfx.md) before baking a large atlas.
- [Depth ranks](ranks.md) let actors on the same row share a lighting surface. Ranks can
  change bounce light and the timing of background wind. The 120-actor scene still needs a
  performance check on a 2020-class laptop with integrated graphics. Profile your own scenes.
- [Ramp light](light.md) can keep selected inks on a palette as lighting changes. A moving
  lamp can make isolated pixels change more often than under ordinary light. Compare both
  versions in motion. Ordinary lighting remains the default.
- [Travelling wind](weather.md) and [timed drops](weather.md#timed-drops) need visual review
  at native scale. Drops use a timer. Rainfall and wind do not control the amount of water
  held by a plant. Impacts can disturb the surface without adding volume.
- Corrections compare the pixel and its neighbors. Check the proposed reach before accepting
  an edit. Repeated flat colors can make two locations look identical to this check.

## Distribution

The [installation guide](install.md) covers the source, Python program, Godot add-on and agent skill for Claude Code and Codex. The source archive includes three films, the [screenshots](../README.md#screenshots), the visual index, examples and tests. The Godot game runs without Python. Use the Compatibility renderer in Godot 4.8 stable. Lit captures require a graphics device.

The software and documentation use the [MIT license](../LICENSE). The [Sprite Fusion MIT notice](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/SPRITE_FUSION_LICENSE.txt) travels with all four ZIPs. See [credits and artwork terms](../NOTICE.md) for the films and the ZeggyGames character pack. The release contains no character sheets from that pack.

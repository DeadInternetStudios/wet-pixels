# Wet Pixels 0.2.0 alpha.1

[Download the alpha](https://github.com/DeadInternetStudios/wet-pixels/releases/tag/v0.2.0-alpha.1) · [Install](install.md) · [Check a download](../SECURITY.md#check-a-release)

This update adds the MIT notice to all four ZIPs, the [Contributor Covenant](../CODE_OF_CONDUCT.md) and guides for [accessibility](../ACCESSIBILITY.md), [security](../SECURITY.md) and [contributing](../CONTRIBUTING.md). The compiler and Godot runtime are unchanged. `pixel --version` still reports `Wet Pixels 0.2.0`.

The alpha adds a way to reuse painted pixels across poses and trace a visible pixel back to
its drawing. It also includes a live viewer, corrections and a save API. [Export a sprite sheet](program.md#export-a-sprite-for-any-engine) with Python and Pillow
or build a [first room](game.md) for the Godot runtime.

## What to try

| Goal | Start here |
| --- | --- |
| Reuse painted layers or repeated cels | [Compose an actor](corrections.md) |
| Inspect gaps between moving layers | [Run a reveal audit](game.md#check-what-the-motion-uncovers) |
| Review and undo a correction | [Edit a pose](corrections.md#edit-a-pose) |
| Find the drawing and light behind a pixel | [Trace a screen pixel](corrections.md#trace-a-screen-pixel) |
| See each save in the viewer | [Run a live scene](../README.md#work-on-a-running-scene) |
| Restore tracks and water after a save | [Save a live stage](state.md) |

## Compatibility

Existing plans keep their baked poses and original standalone viewer. A regression test compiles
the original first-room plan and compares the complete output against the baseline for each
supported Python and Pillow pair. The playable example now uses a shorter awning to expose
the street to rain. New options select the current viewer. To use the save API alone, add `"state": true` to the plan.
Syncing into a game installs the current add-on for either kind of stage.

The first-room maple has 84 original cels of 84 × 64 pixels. Its five cropped paint layers occupy
7,575 texels per map, compared with 451,584 for the original cels. These counts exclude padding,
identity maps, runtime pages and the rest of the scene. The baked bank remains available for
comparison and for drawings with separate maps, fabric or soft edges.

## Experimental options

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

[Installation](install.md) covers the source, Python program, Godot add-on and agent skill for Claude Code and Codex.
The source archive includes both videos, the three stills, editable examples and tests.
The Python program needs Pillow. The game runs in Godot without Python. Use the Compatibility
renderer in Godot 4.8 stable. Lit captures require a graphics device.

The software and its documentation use the [MIT license](../LICENSE). See [credits and artwork terms](../NOTICE.md) and the [verification guide](../VERIFY.md).

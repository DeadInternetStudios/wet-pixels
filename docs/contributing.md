# Inside Wet Pixels

[Contributing](../CONTRIBUTING.md) covers reports and pull requests. This guide helps you follow a change from the artist’s drawing to the game and choose the checks that can catch a regression.

## Follow one pixel

Start in [the Python package](../skills/pixel/scripts/wet_pixels/). The [agent skill](../skills/pixel/SKILL.md) and [command line](program.md) use the same local program.

| If the problem appears in… | Start with… | Check… |
| --- | --- | --- |
| The prompt or command | [Skill instructions](../skills/pixel/SKILL.md) and [CLI](../skills/pixel/scripts/wet_pixels/cli.py) | Run the equivalent command outside the agent. |
| An imported clip | [Plan builder](../skills/pixel/scripts/wet_pixels/stage_plan.py) | Compare the cell rectangle, pivot and hold time with the original. |
| A moving layer | [Stage parts](../skills/pixel/scripts/wet_pixels/stage_parts.py) and [compiler](../skills/pixel/scripts/wet_pixels/stage.py) | Find the first pose where the source ink or position differs from the baked pose. |
| A lit surface | [Material maps](../skills/pixel/scripts/wet_pixels/stage_paint.py) and [light transfer](../skills/pixel/scripts/wet_pixels/stage_transfer.py) | Hold the pose and camera fixed. Compare paint, shadow and bounce at the same instant. |
| Playback in a game | [Godot runtime](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/) | Compare the standalone viewer with the game’s inputs and clock. |

A small investigation often starts with [the sample ghost](program.md#export-a-sprite-for-any-engine). Check the proof before opening a game. If the proof is right and the game is wrong, compare [the live plan](program.md#inspect-a-live-plan) with the exported stage.

## Pick the checks that matter

| Change | Evidence to bring to review |
| --- | --- |
| Import or export | A minimal input and the resulting sheet, pivot and frame data. Compare native pixels before zooming. |
| Drawing identity or corrections | [Trace a pixel](../VERIFY.md#tracing-a-pixel) in two poses. [Undo the correction](corrections.md) and check the unaffected poses too. |
| Movement or rain | Check the [ground](../VERIFY.md#game-and-ground), [wind](../VERIFY.md#travelling-wind) or [drops](../VERIFY.md#timed-drops) at the point of contact and one frame to either side. |
| Rendering | Run the [graphics check](../VERIFY.md#graphics-check). Keep the original and changed frames at the same scale, camera position and time. |
| State | [Save and replay](../VERIFY.md#live-saves-and-replay) across a disturbance. Compare the next tick as well as the restored frame. |
| Packaging or installation | [Rebuild the archives](../VERIFY.md#source-and-release-files) and [install them](../VERIFY.md#installation) outside the checkout. |
| Documentation | Check links, keyboard instructions and copyable commands. For the main page, [regenerate the README](../CONTRIBUTING.md#update-the-readme) and try both motion settings. |

## Keep older plans working

The original pose bank is the reference for a drawing that uses no new features. Keep new features opt-in. Preserve pixel pitch, transparent holes, pivots, timing and layer registration. When a plan takes the existing path, compare its compiled bytes with the original output. Keep game rules in a parent node, outside the drawing and stage.

## Run the suite

With Python and Pillow installed, use the standard library from the repository root.

```sh
python -m unittest discover -s tests -v
```

A passing suite can tell you that a foot reached the expected pixel. Watch the loop at game speed as well. A foot can land in the right place and still slide before it lifts.

## Check what ships

[The release manifest](../tools/core-files.txt) lists the files that ship in the source ZIP. Add new public files there. Keep local builds, third-party packs, payment records and private scene files out of it.

The [packager](../tools/package_core.py) creates a fresh source tree and four archives. The [MIT license](../LICENSE) also travels inside the [add-on](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/LICENSE), which is bundled with the program and the skill. The packaging tests check that those notices agree. Use an unused output path for each build.

For a performance claim, include the machine, renderer, scene dimensions, method and what the measurement covers. Keep test results separate from visual judgments and hardware you haven’t tried.

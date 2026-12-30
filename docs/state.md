# Saving a live stage

The stage has two clocks. `wet_pixels_seek(ms)` samples the artist's timeline. It can show
the same poses and lighting at any time. It does not walk the courier back through the water.
Save the simulation to resume footprints, displaced water, drifting objects and host edits.

Use `"state": true` at the top of a plan to include the current viewer in a standalone project.
An existing project with the current Wet Pixels add-on already has this API. A plain standalone
plan without any new options keeps the original viewer and its original files.

## Save and resume

```gdscript
@onready var stage = $Stage

func checkpoint() -> PackedByteArray:
    return var_to_bytes(stage.save_state())

func resume_from_checkpoint(bytes: PackedByteArray) -> bool:
    var snapshot = bytes_to_var(bytes)
    return snapshot is Dictionary and stage.load_state(snapshot)
```

You can also keep the dictionary in memory. The stage takes its own copies of mutable data.
For a local save file, use Godot's binary variant format so vectors, packed float arrays,
ordered tiles and sub-tick time round-trip. Keep your game's own state alongside the snapshot.

The stage checks the schema, stage dimensions and interaction bed, including the patch bounds
and height, before applying a save. Repainting a leaf keeps the same fingerprint. A changed
bed, invalid array, missing live body or incompatible action can make `load_state` return
`false`. A rejected load leaves the current stage intact. Loading ends pointer drags.

## Rewind while developing

Disable automatic processing if your game calls `advance` itself. Start a recording after
instancing the stage and before the events you want to inspect.

```gdscript
stage.set_process(false)
stage.journal = true
stage.advance(0.5)
stage.footstep(Vector2(63, 79))
stage.advance(2.0)
var found = stage.seek_live(750.0)
```

Here, the last call returns to a quarter second after the impact in a stage that started
at zero. Pass absolute stage milliseconds, including fractional milliseconds when needed.
The journal records the stage's live method calls, their arguments and elapsed time. It
keeps a full checkpoint every 120 simulation ticks. Calls at the requested instant are
included. A request outside the recording returns `false`.

You can seek repeatedly. The first new input or advance after a rewind starts a new branch
and discards the old future. Pause your game's update loop while inspecting a recording.
Loading a save, reloading the recipe or jumping to another time with `wet_pixels_seek`
starts a new recording. Set `stage.journal = false` to free it. Recording is off by default.
History stays in memory and is separate from the save file. It covers the stage, so record
the rest of the game separately if you need to rewind that too.

## Budget

The build report estimates the fully awake cost from the interaction rectangle, using
0.64 microseconds per cell per tick. A CPU check on an Apple M1 Max with Godot 4.8 headless
timed the GDScript integration call with all tiles active. It used no graphics driver.
Measure on your own hardware.
There is a warning above 8,192 cells and a hard limit of 32,768. A smaller rectangle can keep a
frequently disturbed patch inexpensive. There is no runtime limit on how many tiles can wake.

See [verification](../VERIFY.md#live-saves-and-replay) for the deterministic replay checks.

# A first room in Godot

Make a courier cross a wet wharf. One drawing defines the hand, the feet and the body box. A small controller moves the courier. The stage takes care of the light, reflection, clothes and ground.

From the [installed source checkout](install.md), run

```sh
python examples/first_room.py -o build/first-room
```

Open `build/first-room/game/project.godot` in Godot 4.8 stable and press **F5**. The [courier](../examples/first_room.py) and [wharf](../examples/wharf.py) are drawn locally. Keep the generated folder separate from any existing game.

| Try this | Look for |
| --- | --- |
| Walk with **Left** and **Right** | The lamp changes hands on screen as the courier turns. Its glow stays with the glass. |
| Press **R** and walk toward the fallen leaf | A planted boot pushes the reflection apart. A nearby landing can lift the leaf. |
| Press **S**, wait for the ground to whiten, then walk | The soles leave separate prints. Holding a foot down leaves one impression. |
| Walk under the awning at the left. Press **B** twice | The scarf and coat tail change direction. The dry strip stays under the roof. |
| Press **V** once for paint, then cycle **B** | The canopy shifts. The fork at the trunk stays put. The leaf tips settle in calm air. |
| Press **Space**, then **Shift-click** or **Shift-drag** on the ground | Inspect one impact with the clock stopped. Press **Space** again to let the water move. |
| Press **0** | Clear the live history and return to the start. |

## From a drawn foot to a print

Open the generated `room.json` beside the editable drawings. The walk uses eight 80 ms cels. For half the cycle one foot supports the body. The other foot swings forward. During support, the foot moves two source pixels backward per drawing. The [controller](../examples/controller.gd) moves the body forward at 25 pixels per second to match.

The following assignment illustrates one exposure. Coordinates are boundaries in the original cel. The real walk drawing has a pivot at `(10, 21)`.

```python
from wet_pixels import Drawing, Exposure

walk = Drawing(20, 21, count=8, pivot=(10, 21))
walk.frames[0] = Exposure(
    ms=80,
    contacts={"near": (13, 21)},
    sockets={"hand": (16, 14), "knot": (7, 11), "hem": (7, 13)},
    boxes={"body": (5, 2, 10, 19)},
    events=["plant"],
)
```

Keep a contact on every cel where that foot bears weight. Omit it while the foot is up. Add `"footsteps": ["near", "far"]` to the actor and `"interaction": {"surface": "ground"}` at the top of the plan. The transition into contact causes the impact. A sheet with no marks can still use explicit calls from game physics.

Wet Pixels aligns the different idle and walk cells around the same pivot. The stage transforms the marks with the displayed frame. A right-facing hand six pixels ahead of the pivot becomes a left-facing hand six pixels behind it. The lantern's `attach.follow_flip` mirrors its own drawing too. Its depth offset keeps the lantern in front of the coat while its handle still touches the hand.

## Give each light a home

The hand holds the lantern. A second socket called `wick` sits in the lantern's painted glass. This entry in `lights` makes the stage resolve both connections before it draws the frame.

```json
{"name":"flame","attach":{"actor":"lantern","socket":"wick"},"color":"#ffac54","range":36,"power":2.4,"glow":0.27}
```

The blue light uses the same rule with the shed's `bulb` socket. Turn, walk, pause and drag across the glass. Both lights should stay where they belong. Set `backdrop.distant` for the painted skyline so the lamp lights the wharf without lighting the sky.

The camera needs room below the boots. The courier stands on row 69 of 96. This leaves 27 rows for its reflection and the disturbed water. In a dry run, check the tallest cel, the lowest tool stroke and the reflected silhouette. In rain, watch droplets cross the wall while the boards under the eave stay dry. In the playable room the awning shelters four rows of boards from the wall through the doorstep. The first row in front of the boots can get wet and take a footprint.

## Wind through a tree

Pick a small gap in the foliage and follow the pixels on both sides. A sine wave applied to individual texture coordinates can duplicate one column and skip its neighbor. Rounding the result still changes the drawing. Move the whole cluster by the same integer offset instead.

The [maple](../examples/wharf.py) has a complete trunk underneath four overlapping groups of leaves. `maple-source` contains one layered drawing. `maple-motion.json` supplies twelve offsets per moving layer. To isolate the motion, build a second study from those files.

```sh
pixel wind build/first-room/maple-source --clusters build/first-room/maple-motion.json --ms 110 -o build/maple-study
pixel stage build/maple-study/plan.json -o build/maple-view
```

Open `build/maple-view/project.godot` and press **F5**. Check the fork, a small opening and the outermost tip through left wind, calm and right wind. The fork stays fixed. Overlaps uncover painted branches. A gap inside a single cluster keeps its shape. Seven strengths and twelve phases give you 84 wind poses. Find the editable cels in `build/maple-study/clusters`. Change the offsets and try a fresh output directory to adjust the timing or reach.

### Compile a drawing and tracks directly

For a smaller runtime atlas, replace only the maple entry in a copy of `room.json` in the same folder, or generate that plan with `--composed`.

```json
{
  "name": "maple", "at": [150, 65], "material": "wood", "snow_catch": 0.55,
  "source": "maple-source", "motion": "maple-motion.json", "ms": 110,
  "wind": {"signed": true, "response_ms": 300}
}
```

With `--composed`, the generator writes this maple entry into its own `room.json`. It needs a fresh
folder, so keep it apart from the first room:

```sh
python examples/first_room.py --composed -o build/first-room-composed
pixel stage build/first-room-composed/room.json -o build/composed-room
```

For a hand-edited copy, pass that file to `pixel stage` instead. The report lists each actor's storage mode. The 5 painted layers of this tree occupy 7,575 texels per map after cropping.
The same 84 pose numbers select 39 distinct arrangements. A pose page stores a paint address
for each visible texel. The page changes only when the arrangement changes. A moving socket
follows its assigned layer, including when another layer covers it.

The motion file supplies the phase count through the length of each track. `ms` defaults to 100.
Signed wind is the default for motion tracks. An explicit `wind.phases` must match the tracks.
Keep the cell within 510 × 510, use one cel with opaque or transparent paint, and omit relief,
fabric, drapes and separate maps. Per-ink materials and swaps work on the individual parts.

With `"compose": "auto"`, the compiler can build a baked bank in memory and give the reason
in the actor report. Set `"compose": "require"` to make that an error, or `"compose": "never"`
to force the full bank for a comparison. Keep using `pixel wind --clusters` to edit individual poses.

Unchanged standalone plans retain the original baked viewer for reproducible builds. The
new plan above uses the current add-on. Game sync installs the current add-on for either plan.

### Check what the motion uncovers

Run this in the first room's folder to inspect the tracks before packing the stage.

```sh
pixel reveal maple-source --clusters maple-motion.json -o reveal.png --json reveal.json
```

The sheet shows each candidate gap at 3×. By default a gap is an enclosed group of one or
two transparent pixels connected along their edges. Use `--size` to change the limit. The
green marks exclude regions that overlap or share an edge with a gap in the resting drawing.
The signed count compares all small holes with the resting count. A gap can move without
changing that count. The maple has 17 arrangements with a net increase and 34 with candidate
locations. The report lists both, then ranks suggested layer coordinates by the number of
poses in which they could help. The command leaves the drawing alone.

Use `--budget 0` to fail on any candidate region, or choose another limit. The command
still writes the report and proof when it returns 1 for an exceeded budget.

## Choose one clock

The stage normally advances itself. In the example the controller switches that off, batches movement and facing edits, then advances the stage once per physics tick. Here is the pattern for a generated child named `Stage`.

```gdscript
@onready var stage = $Stage

func _ready() -> void:
    stage.set_process(false)
    stage.defer_updates = true

func show_walker(x: int, facing_left: bool, delta: float) -> void:
    stage.place_actor("courier", Vector2i(x, 69))
    stage.flip_actor("courier", facing_left)
    stage.play_actor("courier", "walk")
    stage.advance(delta)
```

After `advance`, `stage.actor_pose("courier")` gives a snapshot. `events` describes the current cel throughout its hold. For gameplay that must fire exactly once, own the transition in the controller. A short cel can pass between two visual samples.

For a low tool stroke, put a `tip` socket on the tool and keep its last world position during the same action. Call `stage.sweep_surface(previous_tip, current_tip, strength)` while the stroke is active. Clear the saved point when the action ends, the actor teleports or the tool changes hands. An overhead stroke misses the floor. Keep hit testing and damage in the game.

## Bring it to your project

1. Keep the plan and drawings outside the game's resource directory. Save the game first. Use the Compatibility renderer and a 160 × 96 viewport for this example. A dedicated SubViewport also works.
2. Run the dry run below and review the destinations. Sync installs the add-on and updates the stage's managed files.
3. Instance `res://wet_pixels/stages/wharf/stage.tscn` as `Stage` below a game-owned parent. Adapt the [controller](../examples/controller.gd) to your input and collision system. The synced child defaults to game input. Set `stage.interactive = true` only if you want the viewer controls.
4. Redraw a cel or change the weather in the source plan. Sync again. The parent stays yours.

```sh
pixel godot sync-stage wharf build/first-room/room.json --project ../MyGame --dry-run
pixel godot sync-stage wharf build/first-room/room.json --project ../MyGame
pixel doctor --project ../MyGame
```

Use [the stage reference](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md#interactive-ground) for exact units, limits and methods. [The headless check](../VERIFY.md#game-and-ground) exercises the example's actual controller.

## Share a stage preview

With [Web templates](install.md#offline-chrome-export) installed, run `pixel stage build/first-room/room.json -o build/wharf.html`. Open the file directly in Chrome. It contains the stage viewer with weather controls, Shift-click and Shift-drag. The arrow-key controller belongs to the Godot parent and stays in the game project. Use Godot's own export workflow for a complete game.

# Pixel effects

Wet Pixels adapts all 25 families from [Sprite Fusion’s Pixel Art VFX library](https://www.spritefusion.com/pixel-art-vfx) by Hugo Duprez. The [MIT notice](../skills/pixel/scripts/wet_pixels/addons/wet_pixels/SPRITE_FUSION_LICENSE.txt) travels with the add-on. Python draws the cels locally. Playback works offline.

Watch all 43 built-in styles in [Tidekeeper](https://deadinternetstudios.github.io/wet-pixels/launch/tidekeeper.mp4). The [visual index](../launch/tidekeeper-index.png) pairs each style with its command name and a time in the film. The [shot guide](#tidekeeper) groups them by scene.

## Try a single effect

From the [source checkout](install.md), make a transparent slash, take a still of a detonation, then give the sample ghost a shield.

```sh
pixel vfx list
pixel vfx slash --seed 19 -o build/slash.apng
pixel vfx explosion --at-ms 320 -o build/burst.png
pixel vfx shield --on skills/pixel/scripts/wet_pixels/screen/ghost.png --padding 48 --scale 0.6 -o build/protected
pixel export build/protected --no-godot -o build/shield-sheet
```

A directory keeps the back and front layers editable. A PNG captures one instant, APNG and WebP keep animation and transparency, and GIF uses a dark matte. Supply a new destination each time. Use `--size W H` for a standalone effect or `--padding N` around an existing drawing. `--socket hand` follows a named socket on every cel of `--on`.

## Choose a family

`pixel vfx list --json` returns the default duration, sample rate, loop setting and variants. Use `--variant` to choose a mode. The first mode listed for each family is its default.

| Family | Available effects and modes |
| --- | --- |
| Combat | `explosion`, `impact` (hit, ricochet), `slash`, `muzzle-flash`, `blood`, `movement` (dash, blink) |
| Elements | `fire`, `lightning` (strike, impact, arc, crackle), `ice` (spikes, nova, crystals, shatter, freeze), `poison` (cloud, puddle, aura) |
| Magic | `energy` (charge, beam, orb, bolt), `shield`, `black-hole`, `holy-light` (pillar, smite) |
| Feedback | `heal` (heal, mana), `power-up`, `pickup` (gem, orb, coin), `sparkle` |
| Environment | `rain`, `snow`, `fog`, `embers`, `fireflies`, `falling-leaves`, `bubbles` |

For a custom pickup, pass `--sprite key.png` in place of a variant. Use a static PNG up to 64 × 64 pixels. In a plan the path is relative to that plan. Python also accepts a Pillow image.

## Combine effects on an existing drawing

The following example uses the editable ghost from the [import walkthrough](program.md#export-a-sprite-for-any-engine).

```python
from wet_pixels import Drawing, vfx

ghost = Drawing.load("build/ghost")
protect = vfx.compose(ghost, [
    {"kind": "shield", "name": "shell", "scale": 0.6},
    {"kind": "heal", "variant": "mana", "start_ms": 340, "scale": 0.5},
], padding=48, duration_ms=2500)
protect.save("build/magic")
```

Each cue adds two layers around the original paint. A new cel starts when either clock changes. The original drawing stays untouched. The result retains contact points, sockets, boxes and auxiliary maps. Events fire once at the start of their original exposure. To time a flash to a swing, set `start_ms` to `hero.event_ms("swing")` and `socket` to the weapon socket. A single pose lasts until the last cue finishes. A longer source keeps its own duration unless you set `duration_ms` for the whole take.

For lower-level compositing, `vfx.layers("shield", 610, size=canvas.size, actor=canvas)` accepts a registered RGBA actor or an L mask. Put `back.image` behind the actor and `front.image` over it. The actor supplies the silhouette for afterimages, fire and status effects. The optional `light` is a tuple of x, y, radius, power and RGB. `vfx.frame` returns just the combined RGBA effect and `vfx.drawing` returns its editable timeline. A time past the end of a one-shot gives a transparent frame.

## Put effects in a stage

Run the [wharf example](../examples/spells.py) to make all 25 effects, a plan and a Godot project from bundled art.

```sh
python examples/spells.py -o build/spells
pixel stage build/spells/spells.json --at-ms 7650 --zoom 4 -o build/storm.png
pixel live build/spells/spells.json --at 7650
```

Open `build/spells/game/project.godot` in Godot 4.8 stable and press **F5** for the sequence. `--no-godot` gives a portable paint preview. For a smaller test, save this complete plan as `fire.json` and run `pixel stage fire.json -o build/fire-room`.

```json
{
  "size": [160, 96],
  "wet": 1,
  "hour": 20,
  "vfx": [
    {"name": "hearth", "kind": "fire", "at": [86, 70], "scale": 0.8},
    {"name": "sparks", "kind": "embers", "seed": 7, "intensity": 0.6},
    {"name": "bolt", "kind": "lightning", "at": [42, 75], "autoplay": false}
  ]
}
```

A stage cue can also use `"attach": {"actor": "courier", "socket": "hand", "depth": 2}`. Leave out `socket` to follow the pivot. Give every action the socket if you use one. Depth offsets change occlusion while keeping the pixel registered. By default the attachment tracks the current facing. Set `follow_flip` to false for an upright mark that should stay oriented in the world.

| Cue setting | Meaning |
| --- | --- |
| `name`, `kind`, `variant` | Give a cue a unique name for game calls. Unnamed cues get their kind and one-based position, such as `fire-1`. |
| `at`, `lift`, `offset` | A fixed [x, depth] and height above the ground place the effect at [x, depth − lift]. Use `offset` [dx, dy] to nudge a fixed or attached cue. Positive dy moves down. |
| `to` | Relative [dx, dy] to the end of a beam, bolt or arc. For a pickup this is where the item starts before it flies to the anchor. |
| `angle`, `flip`, `scale` | Rotate clockwise in degrees, mirror around the anchor, and scale from 0.125 to 4. Target offsets are in native pixels. |
| `start_ms`, `duration_ms`, `fps` | Absolute start and local duration in milliseconds. One cycle occupies 20–60,000 ms at 1–60 samples per second. Holds add up exactly to the duration. |
| `loop`, `autoplay`, `seed` | Fire and the environment loop by default. Use `autoplay: false` for a game trigger. A fixed integer seed makes seeks repeatable. |
| `palette`, `intensity`, `light` | Five `#RRGGBB` colors from shadow to highlight, overall strength from 0 to 2, and light multiplier from 0 to 4. Set `light` to zero to keep the picture without a transient lamp. |
| `wind` | Signed strength from −1 to 1. Omit it to follow the stage wind and gusts. An explicit value holds that breeze. |

### Trigger from game code

```gdscript
@onready var stage = $Stage

func strike(where: Vector2i) -> void:
    stage.play_vfx("bolt", Vector3(where.x, where.y, 0))

func silence() -> void:
    stage.stop_vfx("sparks")
    stage.restore_vfx("bolt")
```

`play_vfx(name)` restarts at the authored mount. Passing a Vector3 pins this play to (x, depth, lift). `stop_vfx` silences a cue until it is restarted or restored. `restore_vfx` resumes the original schedule. Each method returns false for an unknown cue. `vfx_pose(name)` returns a copy of the active pose with `at`, `frame` and `flipped`, or an empty dictionary when inactive. [Saves and live replay](state.md) retain these controls.

The stage packs trimmed cels into `vfx.png`. Identical clips share space across placements and flips. Each stage permits up to 128 cues, 1,024 cels per cue and 8,192 total. The atlas must fit within 8,192 × 8,192. Large looping fields use the most space. Lower their fps first if a bake exceeds its budget.

The renderer sorts near and far layers around actors, tests rain and snow against shelter and traces reflections through the wet surface. Four transient light slots go to the strongest effects, in addition to the eight authored lamps. The VFX rain and snow are visible particle fields. Use stage `rain`, `snow`, `cover` and `wet` for the physical response of cloth, tracks and ground. The paint preview omits lighting, shelter and reflections. Picking and normal maps still refer to the underlying artwork.

## Tidekeeper

[Watch the short](https://deadinternetstudios.github.io/wet-pixels/launch/tidekeeper.mp4) · [Browse the visual index](../launch/tidekeeper-index.png) · [Open the still](../launch/tidekeeper.png) · [Sound and music](#sound-and-music)

The film runs for 60 seconds at 30 fps. It contains combat, lightning and camera shake. The opening reads “Based on VFX from our friends at SpriteFusion.com”. The table below lists the effects in each shot.

| Time | What happens | Effects to try |
| --- | --- | --- |
| 0:00 | The keeper walks down the old crossing. | `fog`, `fireflies`, `falling-leaves` |
| 0:04 | A pearl sinks. The keeper dives after it. | `sparkle` |
| 0:08 | The keeper swims toward the gate as a gem and a coin spiral into the pearl. | `bubbles`, `pickup` (gem, coin, orb) |
| 0:11.77 | The keeper cups the pearl and turns toward the surface. | `heal` (mana) |
| 0:13.33 | The keeper bursts from the lake and lands in a storm. | `rain`, `movement` (blink), `impact` (hit) |
| 0:15.73 | The guardian rises and strikes the shield. | `lightning` (crackle, strike, arc, impact), `shield` |
| 0:19.67 | A shot glances off the guardian. | `muzzle-flash`, `impact` (ricochet) |
| 0:21.03 | The bridge catches fire. | `explosion`, `fire`, `embers` |
| 0:22.27 | The keeper passes through the flames. | `movement` (dash, blink) |
| 0:23.47 | Three sword strokes land. | `slash`, `blood` |
| 0:25.60 | Venom knocks the keeper back. | `poison` (cloud, puddle, aura) |
| 0:28.47 | A line of ice races across the bridge. | `ice` (nova, spikes, crystals, freeze), `energy` (orb, bolt), `snow` |
| 0:32 | A little fish moves inside the frozen brow stone. | `snow`, `sparkle` |
| 0:34.87 | The pearl restores the keeper. | `heal` (heal), `power-up` |
| 0:39.47 | The guardian breaks free and draws debris into its jaws. | `ice` (shatter), `black-hole` |
| 0:42.43 | The keeper fires a beam through the vortex. | `energy` (charge, beam) |
| 0:45.47 | A shaft of light breaks the curse. | `holy-light` (smite, pillar) |
| 0:48 | The golden guardian soars above the lake. | `falling-leaves`, `fireflies` |
| 0:52.47 | The fish leaps from the keeper’s hand into the water. | `sparkle` |
| 0:55.93 | The keeper watches the lake as birds pass in front of the sun. | `fog`, `fireflies`, `falling-leaves` |

The film uses `vfx.layers` with a custom camera, water and character animation. The [wharf example](#put-effects-in-a-stage) uses the same effects with bundled art, so you can edit and replay them without the separately licensed character pack.

## Sound and music

| Time | What you hear |
| --- | --- |
| 0:00.17 | Plucked strings and quiet footsteps |
| 0:03.43 | A chime rings out over a flute |
| 0:05.47 | Water plops. Footsteps quicken |
| 0:07.43 | A splash gives way to bubbling water |
| 0:09.47 | Two small chimes over low strings |
| 0:11.67 | A rising hum and a bright shimmer |
| 0:13.33 | Water surges. Rain begins |
| 0:14.87 | Low growl |
| 0:16.07 | Drums pound. A creature roars |
| 0:18.07 | Thunder and sharp electric cracks |
| 0:20.07 | Click, gunshot, ricochet |
| 0:21.07 | A blast gives way to crackling flames |
| 0:22.40 | Air rushes past |
| 0:23.67 | Blades whip and ring against scales |
| 0:25.63 | Wet hiss and bubbling |
| 0:27.00 | A heavy thump. Footsteps stumble |
| 0:28.87 | A low hum rises |
| 0:30.07 | Ice cracks and rings out as the drums stop |
| 0:32.67 | A lone chime. A flute answers |
| 0:35.53 | Soft chimes swell over the flute |
| 0:39.43 | Drums return. Ice shatters |
| 0:40.73 | A growl deepens into a rushing roar |
| 0:42.60 | A high whine builds |
| 0:44.07 | A blast of energy rattles the air |
| 0:46.43 | Water crashes as the orchestra swells |
| 0:48.23 | A long, gentle call hangs over the lake |
| 0:51.50 | Chimes and plucked strings return |
| 0:54.20 | A soft flutter, then a small splash |
| 0:57.13 | Strings fade into quiet water |

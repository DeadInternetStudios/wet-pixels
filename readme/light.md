<a id="pixel-effects"></a>

## Thank you, Sprite Fusion

The effects in *Tidekeeper* are based on the [Pixel Art VFX library](https://www.spritefusion.com/pixel-art-vfx) from our friends at [Sprite Fusion](https://www.spritefusion.com/). We adapted all 25 effects into 43 styles for Wet Pixels and used every one in this film.

<p align="center">
  <a href="https://deadinternetstudios.github.io/wet-pixels/launch/tidekeeper.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="launch/tidekeeper.png">
      <img src="launch/tidekeeper.webp" width="768" alt="SpriteFusion.com VFX + Wet Pixels. The keeper raises a turquoise shield as lightning leaps from the jaws of a great antlered fish.">
    </picture>
    <br>
    <strong>▶ Tidekeeper</strong> · 60 seconds · 1080p&nbsp;with&nbsp;sound
  </a><br>
  <a href="docs/vfx.md#tidekeeper">Shot guide</a>
  · <a href="launch/tidekeeper-index.png">All 43 styles</a>
  · <a href="docs/vfx.md#sound-and-music">Sound guide</a>
</p>

Watch the water when the lightning hits the shield. The same flash that lights the bridge sends a violet reflection rippling across the lake.

### Try the shield

```sh
pixel vfx list
pixel vfx shield --on build/ghost --scale 0.6 --padding 48 -o build/protected.apng
```

[Combine effects on a drawing](docs/vfx.md#combine-effects-on-an-existing-drawing) or [run the wharf example](docs/vfx.md#put-effects-in-a-stage) to try the whole catalog in Godot.

## Light at three sizes

<p align="center">
  <a href="https://deadinternetstudios.github.io/wet-pixels/launch/light-and-weather.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="launch/light-and-weather.png">
      <img src="launch/light-and-weather.webp" width="768" alt="Three drawings of the same mechanic at 16, 32 and 64 pixels under moving blue and amber lamps.">
    </picture>
    <br>
    <strong>▶ Light at three sizes</strong> · 24 seconds · Full video
  </a>
</p>

Watch the orange light travel from the mechanic’s helmet to the wrench. As snow covers the stones, the reflections disappear. They come back when the snow melts.

### Work on a running scene

The real-time lighting and weather renderer uses **Godot 4.8 stable**. Continue with the ghost from the first example.

```sh
pixel plan build/ghost --cycle --interaction --size 160 96 -o build/lights.json
pixel live build/lights.json --at 5600 --view lit
```

Drag the blue lamp past the ghost. Click a pixel and check the terminal to see where it came from. Save a new lamp color in the plan. If the edit fails, the viewer keeps the last good scene.

### Change the whole scene

Press **D** for noon or **N** for midnight. Watch the light change on the ghost, the ground and the backdrop. Press **S** for snow and **C** to clear the weather. In the [standalone viewer](docs/program.md#make-a-playable-stage), press **R** for rain and watch the wet ground pick up the lamps’ reflections. In the live editor, **R** rebuilds the scene.

| Take it further | What to use |
| --- | --- |
| Share a scene that opens offline in Chrome | `pixel stage build/lights.json -o build/lights.html` with the [matching Web export templates](docs/install.md#offline-chrome-export) |
| Capture a lit still, GIF, APNG or WebP | [Render a take](docs/program.md#direct-a-take) with Godot and a graphics device |
| Run inside a game | [Sync a stage](docs/program.md#hand-off-to-a-game) and control the lamps, weather and actors from GDScript |
| Keep footprints and water after loading a save | [Record and replay the stage](docs/state.md) |

See the [alpha notes](docs/alpha.md) for renderer limits and experimental features.

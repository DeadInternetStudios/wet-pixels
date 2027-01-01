# Accessibility

If a control, a moving preview or a line of text keeps you from using Wet Pixels, I want to hear about it. [Report an accessibility barrier](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=accessibility.yml).

## Ways to use Wet Pixels

- **Read the README without motion.** The [README](README.md) provides still versions of its moving cards and all three film previews for readers who prefer reduced motion. Open the stills for [Last Train](launch/last-train.png), [Tidekeeper](launch/tidekeeper.png) or [Light at three sizes](launch/light-and-weather.png) directly. The [screenshots](README.md#screenshots) are always still.
- **Follow Last Train.** This short includes gunfire, lightning, brief flashes, stylized blood and a beheading. The [shot guide](docs/last-train.md) describes the action and has a [still of the four lighting views](launch/last-train-light.png). Players that support embedded subtitles offer **Sound captions** and **Stage notes**.
- **Follow Tidekeeper.** The film contains lightning, brief flashes, camera shake and combat. The [shot guide](docs/vfx.md#tidekeeper) describes the action and names the effects. [Sound and music](docs/vfx.md#sound-and-music) gives a timed description of the soundtrack.
- **Inspect a single frame.** Use the [command line](docs/program.md#export-a-sprite-for-any-engine) to save an enlarged proof and inspect the sprite sheet and its JSON frame data. The [live editor](docs/program.md#inspect-a-live-plan) starts paused. You can inspect a chosen instant without playing a full take.
- **Step through a reel.** In a generated reel, press **Space** to play or pause and use the arrow keys to step. Press **?** for shortcuts. Reels and comparison pages start paused when the browser requests reduced motion.
- **Pause the standalone stage.** Press **Space** to pause motion, **D** for noon or **N** for midnight. See the [viewer controls](skills/pixel/scripts/wet_pixels/addons/wet_pixels/README.md#directing-a-take). Games that embed the stage can provide their own controls.

## Known limits

The interactive stage does not automatically pause for reduced motion. Moving a free lamp and sweeping across a surface use pointer gestures. Diagnostic views use color, and a text description of a picture may leave out individual details. **Light at three sizes** is silent and shows changes visually.

I haven’t completed a screen reader or WCAG audit. A host app, browser or game may handle input and motion differently.

## Report a barrier

Tell me what you were trying to do, where you got stuck and what would have helped. The browser, operating system, keyboard or assistive technology can help reproduce it. You don’t need to disclose a disability or share your artwork.

[Open the accessibility form](https://github.com/DeadInternetStudios/wet-pixels/issues/new?template=accessibility.yml) or [email me privately](mailto:numbers@deadinternet.com) with the subject “Wet Pixels accessibility”.

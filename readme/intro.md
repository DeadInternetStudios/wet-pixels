<p align="center">
  <a href="#agent-skill">Install</a> · <a href="docs/alpha.md">0.3.0&nbsp;alpha.1</a> · <a href="#thank-you-sprite-fusion">Sprite Fusion</a> · <a href="#light-at-three-sizes">Light</a> · <a href="#screenshots">Screenshots</a> · <a href="#docs">Docs</a> · <a href="LICENSE">MIT</a>
</p>

<p align="center">
  <strong>Real 2D pixel art on your canvas. The same pixels act as smart objects in your game engine.</strong><br>
  Make any kind of pixel art game in Godot or any other engine with the Wet Pixels AI skill.<br>
  In Godot, control real-time 3D lighting, weather and time of day across the entire scene.
</p>

<p align="center">
  <small>Gunfire, flashes and blood · <a href="launch/last-train.png">Still image</a></small><br>
  <a href="https://deadinternetstudios.github.io/wet-pixels/launch/last-train.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="launch/last-train.png">
      <img src="launch/last-train.webp" width="768" alt="A samurai ducks between two gunmen on a rain-soaked platform. Four views show how a moving lamp casts shadows, lights the fighters and glints in the puddles.">
    </picture>
    <br>
    <strong>▶ Last Train</strong> · 30 seconds · 1080p60&nbsp;with&nbsp;sound
  </a>
</p>

Watch the train windows in the puddles. Boots break up the reflection, dry pavement takes it away, then the same boots leave tracks in snow. [Shot guide](docs/last-train.md)

<p align="center">
  <a href="#agent-skill"><strong>To install, just point your agent to this page.</strong></a><br>
  Then type <code>/pixel XXX</code> in Claude Code or <code>$pixel XXX</code> in Codex.<br>
  For best results, I recommend <strong>Astra 6.3</strong>, <strong>Opus 5.6</strong> or <strong>Sonnet 5.6</strong>.
</p>

<p align="center">
  <strong>What I’m tackling</strong><br>
  Inconsistent art &nbsp;·&nbsp; Mixed pixel sizes<br>
  Inconsistent palettes &nbsp;·&nbsp; Flat lighting<br>
  Sliding feet &nbsp;·&nbsp; Jittery animation<br>
  Flickering outlines &nbsp;·&nbsp; Broken parallax<br>
  Static shadows &nbsp;·&nbsp; Rain through roofs
</p>

**Every scene makes the next one easier.** When I solve a problem in one scene, I turn the fix into a tool you can use in the next. The same [hand socket](docs/game.md#give-each-light-a-home) that keeps a lantern in place can hold a sword or a fishing rod through an entire walk cycle.

## Agent skill

Send your agent the link to this page with one request.

> Install the [Wet Pixels skill](skills/pixel/SKILL.md) in this project. Follow the [setup instructions](docs/install.md#skill-in-an-existing-game) and run the health check.

Replace `XXX` with what you want. Try the bundled ghost first, even in an empty project.

```text
/pixel Show the ghost at 3×.
Export its sprite sheet.
Include the frame data.
```

In Codex, start with `$pixel`. Here’s a request you can try with your own art pack.

```text
$pixel Find my run cycle.
Keep the original timing.
Show where the feet slide.
```

Your LLM uses the same local tools you can call from Python or the command line. Drawing, animation and [sprite sheet export](docs/program.md#export-a-sprite-for-any-engine) work without Godot. [See which commands write files](docs/program.md#what-touches-disk).

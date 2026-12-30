<p align="center">
  <a href="#agent-skill">Install</a> · <a href="#try-it">Try it</a> · <a href="docs/alpha.md">0.2.0&nbsp;alpha</a> · <a href="docs/program.md">CLI</a> · <a href="#light-at-three-sizes">Light</a>
</p>

<p align="center">
  <strong>Real 2D pixel art on your canvas. The same pixels act as smart objects in your game engine.</strong><br>
  Make any kind of pixel art game in Godot or any other engine with the Wet Pixels AI skill.<br>
  In Godot, control real-time 3D lighting, weather and time of day across the entire scene.
</p>

<p align="center">
  <a href="#agent-skill"><strong>To install, just point your agent to this page.</strong></a><br>
  Then type <code>/pixel XXX</code> in Claude Code or <code>$pixel XXX</code> in Codex.<br>
  For best results, we recommend <strong>Astra 6.3</strong>, <strong>Opus 5.6</strong> or <strong>Sonnet 5.6</strong>.
</p>

<p align="center">
  <strong>What we’re tackling</strong><br>
  Inconsistent art &nbsp;·&nbsp; Mixed pixel sizes<br>
  Sliding feet &nbsp;·&nbsp; Broken parallax<br>
  Flat lighting &nbsp;·&nbsp; Static shadows<br>
  Rain through roofs &nbsp;·&nbsp; Snow indoors
</p>

<p align="center">
  <a href="launch/moon-gate.mp4">
    <picture>
      <source media="(prefers-reduced-motion: reduce)" srcset="launch/moon-gate.png">
      <img src="launch/moon-gate.webp" width="768" alt="A fox parries a bolt in the rain. The view swings around the stage, then separates the paint, normals, shadows and reflections.">
    </picture>
    <br>
    <strong>▶ Moon Gate</strong> · 32 seconds · Full video
  </a>
</p>

At the parry, the fight freezes and the camera turns to show the stage in profile. Watch the red light cross the fox’s mask. The highlights and shadows move while the drawing stays still.

**Every scene makes the next one easier.** When we solve a problem in a scene, we turn the solution into a tool you can reuse. The same [hand socket](docs/game.md#give-each-light-a-home) that keeps a lantern in place can hold a sword or a fishing rod through an entire walk cycle.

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

# Last Train

[Watch the 30-second film](https://deadinternetstudios.github.io/wet-pixels/launch/last-train.mp4) · [Open the still](../launch/last-train.png) · [Credits](../NOTICE.md#readme-media)

The film contains gunfire, flashes, stylized blood and a beheading. The 1080p60 video has two optional tracks. Choose **Stage notes** for lighting cues or **Sound captions** for the score and effects.

## One lamp, four views

![A samurai crouches between two guards. Four views of the same instant isolate a moving lamp, bounced light, puddle reflections and the finished shot.](../launch/last-train-light.png)

At **9.8 seconds**, the blue lamp is almost directly over the samurai. Find the bright streak below his feet. As the lamp moves to the right, the streak follows it and the shadows slide the other way.

| View | What to look for |
| --- | --- |
| Top left · Light and shadow | The lamp shines across the platform. Each boot cuts a dark shape out of the pool of light. |
| Top right · Indirect light ×5 | Look for the cool blue edge of the coat and the warm patches around the guards. This view amplifies bounced light five times. |
| Bottom left · Reflections | The puddles catch the train windows and a narrow blue streak. Rougher stretches of paving break up the image. |
| Bottom right · Lit scene | The light travels across the painted figures. Watch the streak pass back through the falling water as the fight resumes. |

The full comparison stays open for 4.1 seconds. [Open the four views at full size](../launch/last-train-light.png) to study them without motion.

## Follow the fight

| Time | Action |
| --- | --- |
| 0–2 s | A commuter train crosses the high track. A closer train pulls in from the right, turning the blue puddles amber. Look for two red slits in the puddle on the left. |
| 2–5.4 s | Two guards jump out. The samurai bats a round up into the roof with a tantō, sidesteps and drops below the sights. The guards shoot each other. |
| 5.4–8.2 s | The action freezes and the camera turns. The train and fighters are upright drawings on a flat platform. The colors on the right show which way each surface faces. |
| 8.2–12.8 s | One lamp sweeps across the four views. The guards fall and a second pair emerge from the train. |
| 12.8–16.4 s | A shot glances off a polearm. The samurai returns fire to the left, strikes the incoming blade twice and slips underneath it. The train pulls away. |
| 16.4–18.5 s | Dawn breaks. The paving dries, the reflections fade and the blood stays on the stones. |
| 18.5–22.6 s | A horned swordsman lands in the snow. He deflects two shots and drives the samurai backward. Follow the skid marks to a vault over the blade and two upside-down shots. |
| 22.6–26.3 s | Rain fills the footprints. The samurai knocks the long sword loose, breaks a horn and gets hauled up by the scarf. Behind the cables, a giant machine stands still in the mist. |
| 26.3–30 s | The pistol fires against the mask. The swordsman’s head spins past the moon. The machine’s eyes glow red as the bass rises. A passing carriage hides the return to the opening pose. |

## How the shot was made

Wet Pixels lights the drawings on a Godot stage. The set uses a 384 × 216 design grid. The fighters have twice as many pixels along each axis so a turning wrist, a pistol slide and the edge of a short blade stay distinct. The film uses a local copy of the stage shader that samples those finer drawings at their own resolution.

The choreography, moving camera, split views, blood painted onto the platform and passing carriage are specific to this film. The public add-on keeps its standard pixel grid and camera.

To try the underlying effects in a game, start with [footprints](game.md#from-a-drawn-foot-to-a-print) and [lights attached to moving objects](game.md#give-each-light-a-home).

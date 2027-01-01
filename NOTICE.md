# Credits and scope

I’m **numbers**. I maintain Wet Pixels under Dead Internet Studios. Thank you to everyone who [contributes code and documentation](https://github.com/DeadInternetStudios/wet-pixels/graphs/contributors), reviews changes, reports a bug or shares a test scene.

## Software and documentation

Wet Pixels is available under the [MIT license](LICENSE). Keep the copyright and permission notice with copies or substantial portions of the software. The [code of conduct](CODE_OF_CONDUCT.md#attribution) has its own CC BY-SA 4.0 terms.

## Tools and third-party credits

Wet Pixels uses [Pillow](https://python-pillow.org/) for image files and [Godot](https://godotengine.org/) for the interactive runtime and lit captures. Install these dependencies separately. The program, skill and add-on archives contain no Godot executable.

The Compatibility color conversion in [stage.gdshader](skills/pixel/scripts/wet_pixels/addons/wet_pixels/stage.gdshader) uses coefficients from the [Godot tone mapping shader](https://github.com/godotengine/godot/blob/master/drivers/gles3/shaders/tonemap_inc.glsl). The WebP reader and exporter follow the [WebP container format](https://developers.google.com/speed/webp/docs/riff_container).

Wet Pixels includes procedural adaptations of Hugo Duprez’s Sprite Fusion effects. See the [Sprite Fusion effect library](https://www.spritefusion.com/pixel-art-vfx) and the [Sprite Fusion MIT notice](skills/pixel/scripts/wet_pixels/addons/wet_pixels/SPRITE_FUSION_LICENSE.txt).

## README media

* **[Last Train](https://deadinternetstudios.github.io/wet-pixels/launch/last-train.mp4)** (30 seconds) uses original artwork and choreography on the Wet Pixels stage in Godot. The film uses a studio camera and a local shader adjustment for the finer character drawings. The [shot guide](docs/last-train.md) explains the lighting passes and the fivefold gain in the indirect light panel. The StrawHat and ZeggyGames packs served as references for poses and timing. The film contains no sprite pixels from either pack. OpenAI Sound generated the score and sound effects.
* **[Tidekeeper](https://deadinternetstudios.github.io/wet-pixels/launch/tidekeeper.mp4)** (60 seconds) uses all 25 Sprite Fusion effect families. The keeper’s run and combat poses build on the [2D Pixel Art Character Template Asset Pack by ZeggyGames](https://zegley.itch.io/2d-platformermetroidvania-asset-pack). The dive, swim, mask, armor, scarf and lighting were drawn for this short. The original sprite sheets and modified character assets remain outside the release. The score and sound effects were made for the film with OpenAI Sound.
* **[Light at three sizes](https://deadinternetstudios.github.io/wet-pixels/launch/light-and-weather.mp4)** (24 seconds) shows the same mechanic drawn at 16, 32 and 64 pixels in the studio lighting test.
* The [screenshots](README.md#screenshots) come from **Moon Gate**, **Spin Cycle** and **Bigger Fish**. The films, looping previews and pictures are examples of finished work. The studio projects and their source artwork are outside this release.

The README uses the studio’s Deepblue design and the Wet Pixels mark. The [font notice](docs/img/readme/OFL.txt) accompanies the generated SVGs.

## Release contents

The core packages contain no purchased asset packs. Asset creators set the terms for their
files. Preserve the relevant credits and source records in your private working directory.

The first room example draws its own art from source. An HTML file created by the exporter embeds the local Godot Web runtime and its notices. Press **?** in the player to read them. Artwork credits stay with the author.

The MIT license covers the software and its documentation. The studio films, stills, preview animations and brand artwork remain separate. Please ask before reusing them in a game or another project. Using Wet Pixels does not give the project any rights to your own artwork.

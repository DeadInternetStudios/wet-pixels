# Credits and scope

Wet Pixels uses [Pillow](https://python-pillow.org/) for image files and [Godot](https://godotengine.org/) for the interactive runtime and lit captures. Install these dependencies separately. The program, skill and add-on archives contain no Godot executable.

The Compatibility color conversion in [stage.gdshader](skills/pixel/scripts/wet_pixels/addons/wet_pixels/stage.gdshader) uses coefficients from the [Godot tone mapping shader](https://github.com/godotengine/godot/blob/master/drivers/gles3/shaders/tonemap_inc.glsl). The WebP reader and exporter follow the [WebP container format](https://developers.google.com/speed/webp/docs/riff_container).

## README media

* **Moon Gate** (32 seconds) and the nine views of the parry come from the Wet Pixels studio. The film uses a scripted fight, slow motion and a camera made for the breakdown. It separates the surfaces to show depth. Diagnostic views use false color and the panel marked **Bounce ×3** amplifies indirect light for visibility. The standard stage camera stays fixed.
* **Light at three sizes** (24 seconds) shows the same mechanic drawn at 16, 32 and 64 pixels in the studio lighting test.
* The other two stills come from **Spin Cycle** and **Bigger Fish**. The films, looping previews and pictures are examples of finished work. The studio projects and their source artwork are outside this release.

The README uses the studio’s Deepblue design and the Wet Pixels mark. The [font notice](docs/img/readme/OFL.txt) accompanies the generated SVGs.

## Release contents

The core packages contain no purchased asset packs. Asset creators set the terms for their
files. Preserve the relevant credits and source records in your private working directory.

The first room example draws its own art from source. An HTML file created by the exporter embeds the local Godot Web runtime and its notices. Press **?** in the player to read them. Artwork credits stay with the author.

This source snapshot includes no project license. The code and the artwork have separate release decisions.

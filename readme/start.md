To export the ghost yourself, you only need Python and Pillow. On macOS or Linux, run these commands from the source folder.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
pixel doctor
```

[Windows and ZIP installs](docs/install.md)

```sh
pixel import skills/pixel/scripts/wet_pixels/screen/ghost.png --clip ghost -o build/ghost
pixel proof build/ghost --scale 3 -o build/proof.png
pixel export build/ghost --no-godot -o build/sheets
```

Open `build/proof.png` to check the drawing. In `build/sheets`, **ghost.png** holds the pixels and **actor.json** says where each frame starts, how long it lasts and where to put it. The editable layers stay in `build/ghost`.

<details>
<summary><strong>Use Python</strong><br>Read the pivot and save a frame</summary>

```python
from wet_pixels import Drawing

ghost = Drawing.load("build/ghost")
print(ghost.size, ghost.pivot)
ghost.flatten(0).save("build/frame.png")
```

</details>

<details>
<summary><strong>Use your own artwork</strong><br>Open a ZIP or Aseprite export</summary>

```sh
pixel catalog pack.zip -o build/inventory.json
pixel plan pack.zip --member "Knight/Run.png" --cell 48 48 --ms 80 -o build/run.json
pixel stage build/run.json --no-godot -o build/layout.png
```

Use the member name from your inventory. With a matching Aseprite file or exported JSON, leave out `--cell` and `--ms` to read the artist’s timing. [See how the importer matches files](docs/program.md#inspect-the-source).

</details>

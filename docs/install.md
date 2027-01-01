# Install Wet Pixels

Use Python 3.10 or later and Pillow 10 or later. Rendering a lit image requires Godot 4.8 stable and a graphics device. You can build a Godot project on a machine without the engine and then open it elsewhere.

## From the source folder

In a terminal at the folder containing `pixel.py` and `pyproject.toml`, create a local environment.

**macOS or Linux**

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
pixel doctor
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\pixel.exe doctor
```

The Python distribution is `wet-pixels`. Import it as `wet_pixels`. The commands `pixel` and `wet-pixels` run the same program. Keep using the chosen environment. If another program already owns `pixel`, use `wet-pixels`. After editing a checkout you can run `python pixel.py` to use that source immediately.

## From a ZIP

For [Wet Pixels 0.3.0 alpha.1](alpha.md), choose one of the four ZIPs below. Published builds are on the [releases page](https://github.com/DeadInternetStudios/wet-pixels/releases). Each ZIP includes the [MIT license](../LICENSE). Run `pixel --version` to check for `Wet Pixels 0.3.0`.

| File | How to use it |
| --- | --- |
| `wet-pixels-source.zip` | Extract, enter `wet-pixels` and follow the source installation above. |
| `wet-pixels.zip` | Extract to a fresh folder. Install `Pillow>=10` in your environment. Run `python pixel.py doctor` beside the extracted launcher. |
| `pixel.zip` | Extract into `.claude/skills/` (Claude Code) or `.agents/skills/` (Codex) if that folder has no `pixel` skill yet. The ZIP includes `pixel/SKILL.md`. |
| `wet-pixels-godot.zip` | Extract into the game only if `addons/wet_pixels` is free. The compiler can also manage this add-on with `godot sync-stage`. |

If you received checksums with the archives, compare them before extracting. For example, from the folder with all four ZIPs and `SHA256SUMS` on macOS, run `shasum -a 256 -c SHA256SUMS`. Use an independently trusted copy of the checksums when verifying origin.

## Skill in an existing game

Point your agent to the README and ask it to install the [pixel skill](../skills/pixel/SKILL.md) in the current project. The skill includes the Python program. It works in an empty folder too.

For best results, I recommend Astra 6.3, Opus 5.6 or Sonnet 5.6. Choose the install path by the app you use. The program itself runs locally with Python and Pillow.

### Setup for agents

1. Locate the user's project. Use a separate copy of this repository or extract `wet-pixels-source.zip` into a temporary directory. Run the installer from that source folder. Keep the source tree out of the game.
2. Use the preview command for your agent below. Replace `../MyGame` with the actual project path, quoting paths with spaces. Preview the destination with `--dry-run`, then run the same command without that flag.
3. Use a Python 3.10+ environment in the game project. If it has no environment, create one with `python -m venv .venv` or `py -3 -m venv .venv` on Windows. If Pillow 10+ is missing, use that environment’s interpreter to run `python -m pip install "Pillow>=10"`.
4. Check the installed copy from the game folder. Run the doctor command below and report the installed path, available features and command to use.

**Claude Code** loads `/pixel` from `.claude/skills/pixel`.

```sh
python tools/install_skill.py --project ../MyGame --agent claude --dry-run
python tools/install_skill.py --project ../MyGame --agent claude
```

**Codex** loads `$pixel` from `.agents/skills/pixel`.

```sh
python tools/install_skill.py --project ../MyGame --dry-run
python tools/install_skill.py --project ../MyGame
```

The default target is Codex. Both targets use the same files as `pixel.zip`. The installer leaves existing skills untouched. Keep customized copies and review changes separately. It never edits your shell profile, signs in or downloads dependencies.

Run the following check from the game folder. The examples use Claude Code. For Codex, substitute `.agents` for `.claude`.

**macOS or Linux** with the project environment active

```sh
S=".claude/skills/pixel"
PYTHONPATH="$S/scripts" python -B -m wet_pixels doctor
```

**Windows PowerShell** with the project’s virtual environment

```powershell
$env:PYTHONPATH = ".claude/skills/pixel/scripts"
.\.venv\Scripts\python.exe -B -m wet_pixels doctor
```

Open the game in the agent and start a fresh session if needed. Try `/pixel Show me the sample ghost at 3× and export its sprite sheet and frame data.` in Claude Code or start the same request with `$pixel` in Codex. The sample needs no Godot installation.

## Check the engine

```sh
pixel doctor --require-godot
pixel doctor --project ../MyGame --json
```

The engine check runs a version probe in a temporary profile. It does not open the game. A regular `doctor` passes if the authoring program is ready, even when Godot is missing. `--require-godot` or `--bin` also requires a working 4.8 stable binary. `--project` requires an existing project with a matching add-on. In the JSON report, `ok` describes the authoring program, `godot_ready` describes the version probe and `project.addon_matches` describes the project. The [graphics check](../VERIFY.md#graphics-check) exercises the actual renderer.

Set `WET_PIXELS_GODOT` to the executable if needed. The program checks this variable, the usual macOS app path, `godot4` and `godot`. An explicit `--bin` takes priority.

```sh
export WET_PIXELS_GODOT="/Applications/Godot 4.8.app/Contents/MacOS/Godot"
pixel doctor --require-godot
```

```powershell
$env:WET_PIXELS_GODOT = "C:\Tools\Godot\Godot.exe"
.\.venv\Scripts\pixel.exe doctor --require-godot
```

Only use binaries and projects you trust. A Godot import or capture can run project code. Isolated save folders do not sandbox scripts.

## Offline Chrome export

Install the export templates matching **Godot 4.8 stable**. The exporter uses the standard single-threaded Web release template. Run `pixel doctor --require-web` to check the engine and template files. If you use a custom template location, set `WET_PIXELS_GODOT_TEMPLATES` to the directory containing both `version.txt` and `web_nothreads_release.zip`.

```sh
pixel stage lights.json -o lights.html
```

Open the file directly in current desktop Chrome with WebGL 2 enabled. A single HTML file carries the stage, engine, compressed data and runtime notices. No web server or separate player is needed. The first load includes WebAssembly compilation. Press **?** for controls and notices.

This exports a generated stage from a plan or art source. It excludes custom game scripts, source receipts and editable drawings. The atlas pixels remain in the file. Keep a separate record of credits for any artwork you distribute.

[Back to the first run](../README.md#try-it) · [Command guide](program.md)

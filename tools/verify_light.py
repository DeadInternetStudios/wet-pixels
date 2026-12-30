#!/usr/bin/env python3
"""Measure Wet Pixels illumination in a synthetic room on a real graphics device."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from PIL import Image, ImageChops, ImageDraw, ImageStat

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path("skills/pixel/scripts")
SIZE = (144, 90)
BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
POINTS = {"tile": (29, 47), "lantern": (74, 40), "shaded": (112, 64), "clear": (65, 66)}
DEFAULT_SUN = 0.55
DEFAULT_SKY = (0.35, 0.58, 0.77)
CALIBRATION = (
    *range(33),
    40,
    41,
    50,
    51,
    60,
    61,
    1,
    2,
    0,
    4,
    1,
    6,
    0,
)
RESTORE_ENVIRONMENT = 71
RESTORE_SURFACE = 72
RESTORE_LAMP = 73
SHADOWS_OFF = 74
EMISSION_LOCAL = 75
BOUNCE_LOCAL = 76
TILE_ISOLATED = 77
BATCHED_LIGHTS = 78
ENVIRONMENT_REFERENCE = 70
STEPS = (
    *CALIBRATION,
    ENVIRONMENT_REFERENCE,
    RESTORE_ENVIRONMENT,
    RESTORE_SURFACE,
    RESTORE_LAMP,
    SHADOWS_OFF,
    EMISSION_LOCAL,
    BOUNCE_LOCAL,
    TILE_ISOLATED,
    BATCHED_LIGHTS,
    RESTORE_ENVIRONMENT,
    14,
    RESTORE_LAMP,
    0,
    RESTORE_SURFACE,
    7,
    EMISSION_LOCAL,
    4,
)

SCENE = """[gd_scene load_steps=3 format=3]

[ext_resource type="Script" path="res://meter.gd" id="1"]
[ext_resource type="PackedScene" path="res://stage.tscn" id="2"]

[node name="LightMeter" type="Node3D"]
script = ExtResource("1")
[node name="Stage" parent="." instance=ExtResource("2")]
interactive = false
"""

# The game's capture hook selects a state at arbitrary times. Every reference
# sets its controls explicitly so a broken restore cannot also affect its reference.
BRIDGE = f"""extends Node3D

const VIEWS = ["lit", "bounce", "reflection", "paint", "normals", "shadow", "weather"]
@onready var stage = $Stage

func _ready() -> void:
    stage.set_process(false)
    wet_pixels_seek(0)

func _set_surface(id: String, emission: float, lamps := 1., outgoing := 1.) -> void:
    if not stage.set_surface_light(id, emission, lamps, outgoing):
        push_error("Could not change light settings for " + id)

func _sample(ms: int) -> void:
    var k := posmod(ms, 10)
    stage.set_hour(0. if k in [1, 2, 3, 4, 5] else 12.)
    if not stage.set_light("lamp", Color("4ae8ff"), 2. if k in [2, 3, 6] else 0., 60., .03):
        push_error("Could not change the calibration lamp")
    stage.bounce = 0. if k in [3, 5, 7, 8] else 1.
    stage.shadows = k != 8
    @warning_ignore("integer_division")
    var view_index := ms / 10
    stage.view = VIEWS[view_index]
    var energy := 0. if k in [1, 2, 3, 4, 5] else 1.
    stage.set_environment_light(energy if k not in [7, 8] else 0., Vector3.ONE * energy)
    _set_surface("lantern", 1. if k in [0, 4, 6, 9] else 0.)
    _set_surface("backdrop", 1., 0. if k == 2 else 1.)

func wet_pixels_seek(ms: int) -> void:
    stage.defer_updates = ms == {BATCHED_LIGHTS}
    stage.restore_surface_light("tile")
    match ms:
        {BATCHED_LIGHTS}:
            _sample(6)
        {TILE_ISOLATED}:
            _sample(4)
            if not stage.set_surface_light("tile", 1., 1., 1., 0.):
                push_error("Could not isolate the tile")
        {ENVIRONMENT_REFERENCE}, {RESTORE_ENVIRONMENT}:
            _sample(0)
            _set_surface("lantern", 0.)
            if ms == {ENVIRONMENT_REFERENCE}:
                stage.set_environment_light({DEFAULT_SUN}, Vector3{DEFAULT_SKY})
            else:
                stage.set_environment_light(0., Vector3.ZERO)
                stage.restore_environment_light()
        {RESTORE_SURFACE}:
            _sample(4)
            _set_surface("lantern", 0., 0., 0.)
            stage.restore_surface_light("lantern")
        {RESTORE_LAMP}:
            _sample(3)
            stage.restore_light("lamp")
        {SHADOWS_OFF}:
            _sample(50)
            stage.shadows = false
        {EMISSION_LOCAL}, {BOUNCE_LOCAL}:
            _sample(4 if ms == {EMISSION_LOCAL} else 14)
            _set_surface("lantern", 1., 1., 0.)
        _:
            _sample(ms)
    stage.wet_pixels_seek(0)
"""


def plan(folder: Path, bounces: int) -> dict:
    actors = []
    for name, color, at in (
        ("tile", "#ecdcb1", [29, 59]),
        ("lantern", "#ff7928", [77, 52]),
        ("cutout", "#f7f7ff", [50, 70]),
    ):
        picture = Image.new("RGBA", (16, 22))
        pen = ImageDraw.Draw(picture)
        if name == "lantern":
            pen.rectangle((1, 3, 14, 16), color)
            pen.rectangle((7, 3, 8, 16), "#391c2e")
        else:
            pen.rectangle((2, 0, 13, 21), color)
            if name == "cutout":
                pen.rectangle((5, 4, 10, 14), (0, 0, 0, 0))
        source = f"{name}.png"
        picture.save(folder / source)
        actors.append(
            {
                "name": name,
                "at": at,
                "source": source,
                "pivot": [8, 22],
                "material": [0.05, 0.94 if name == "lantern" else 0, 0.03],
                "relief": 0.1,
            }
        )
    return {
        "size": list(SIZE),
        "horizon": 34,
        "actors": actors,
        "platforms": [
            {
                "name": "shelf",
                "at": [111, 72],
                "size": [50, 2, 32],
                "lift": 26,
                "top": {"color": "#a6bde1"},
                "front": {"color": "#d2daee"},
            }
        ],
        "ground": {"color": "#acb3bc", "material": [0.08, 0, 0.98]},
        "backdrop": {"color": "#c44c36", "material": "matte"},
        "lights": [
            {
                "name": "lamp",
                "at": [34, 76],
                "color": "#4ae8ff",
                "range": 60,
                "power": 0,
                "height": 33,
                "glow": 0.03,
            }
        ],
        "mist": 0,
        "wet": 0.77,
        "bounce": 1,
        "hour": 12,
        "environment": {
            "sun_energy": DEFAULT_SUN,
            "sky_energy": list(DEFAULT_SKY),
            "bounces": bounces,
            "sky_occlusion": 0.86,
            "occlusion_radius": 64,
        },
    }


def program_directory(program: Path, temporary: Path) -> Path:
    if program.is_file() and program.suffix.lower() == ".zip":
        extracted = temporary / "program"
        with ZipFile(program) as archive:
            names = set()
            for entry in archive.infolist():
                name = entry.orig_filename
                key = name.removesuffix("/")
                kind = stat.S_IFMT(entry.external_attr >> 16)
                if (
                    not (name == "pixel.py" or name.startswith("wet_pixels/"))
                    or any(part in {"", ".", ".."} for part in key.split("/"))
                    or any(char in name for char in "\\:\0")
                    or kind not in {0, stat.S_IFDIR if entry.is_dir() else stat.S_IFREG}
                    or key.casefold() in names
                ):
                    raise ValueError(f"Invalid member {name!r} in program ZIP {program}")
                names.add(key.casefold())
            archive.extractall(extracted)
        program = extracted

    for directory in (program, program / SCRIPTS, program / "scripts"):
        package = directory / "wet_pixels"
        if all((package / name).is_file() for name in ("__init__.py", "stage.py", "godot.py")):
            return directory
    raise ValueError(f"Expected a Wet Pixels source tree, program directory, or program ZIP at {program}")


def check(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def same(actual: Image.Image, expected: Image.Image, description: str) -> None:
    bounds = ImageChops.difference(actual, expected).getbbox()
    check(bounds is None, f"{description}. The decoded RGB differs in {bounds}.")


def read_frames(folder: Path, times: tuple[int, ...], *, size=SIZE) -> dict[int, Image.Image]:
    frames = {}
    for index, ms in enumerate(times):
        path = folder / f"{index:04d}.png"
        with Image.open(path, formats=["PNG"]) as image:
            check(image.size == size, f"{path.name} has size {image.size}. Expected {size}.")
            frame = image.convert("RGB")
        if ms in frames:
            same(frame, frames[ms], f"Seek to {ms} ms changed at frame {path.name}")
        else:
            frames[ms] = frame
    return frames


def measure(frames: dict[int, Image.Image]) -> dict:
    return {
        ms: {
            "channel_mean": ImageStat.Stat(frame).mean,
            "channel_max": tuple(high for _, high in frame.getextrema()),
            **{name: frame.getpixel(point) for name, point in POINTS.items()},
        }
        for ms, frame in frames.items()
    }


def verify_calibration(frames: dict[int, Image.Image], values: dict) -> None:
    for ms in (1, 5, 11, 13, 15, 17, 18, 21, 25):
        peak = values[ms]["channel_max"]
        check(peak == BLACK, f"Zero-light or disabled-bounce state {ms} ms has RGB maxima {peak}")
    tile = values[3]["tile"]
    check(tile[2] > 45 and tile[1] > 2 * tile[0], f"Lamp-only state did not light the tile in cyan: {tile}")
    relay = values[12]["tile"]
    check(relay[2] > 20 and relay[1] > 2 * relay[0], f"Lamp did not bounce cyan light to the tile: {relay}")
    emitter = values[4]["lantern"]
    tile = values[4]["tile"]
    check(
        emitter[0] > 170 and emitter[0] > 2 * emitter[1], f"The lantern did not emit warm light: {emitter}"
    )
    check(tile[0] > 10 and tile[0] > tile[1] * 1.5, f"The lantern did not light the separate tile: {tile}")

    under_shelf = values[7]["shaded"]
    open_floor = values[7]["clear"]
    unoccluded = values[8]["shaded"]
    shelf_gain = sum(unoccluded) - sum(under_shelf)
    floor_gain = sum(values[8]["clear"]) - sum(open_floor)
    check(
        sum(under_shelf) > 0 and shelf_gain > max(0, floor_gain) + 15,
        f"Disabling sky occlusion lifted the shelf from {under_shelf} to {unoccluded}, "
        f"a gain of {shelf_gain} under the shelf and {floor_gain} on open floor",
    )
    check(
        values[50]["shaded"] == BLACK and values[50]["clear"] == WHITE and values[51]["shaded"] == WHITE,
        f"Sun shadow or zero-sun control failed: {values[50]}, {values[51]}",
    )
    same(frames[30], frames[31], "Exposure settings changed the paint view")
    same(frames[31], frames[32], "Lamp settings changed the paint view")
    check(values[31]["tile"] == (236, 220, 177), f"Paint view lost the tile's ink: {values[31]['tile']}")


def verify_controls(frames: dict[int, Image.Image], values: dict) -> None:
    same(frames[BATCHED_LIGHTS], frames[6], "Batched light and sky edits changed the result")
    check(values[TILE_ISOLATED]["tile"] == BLACK, "The isolated tile still received indirect light")
    check(values[TILE_ISOLATED]["lantern"][0] > 170, "Isolating a receiver suppressed the source")
    same(
        frames[RESTORE_ENVIRONMENT],
        frames[ENVIRONMENT_REFERENCE],
        "Environment restore missed the plan defaults",
    )
    same(
        frames[RESTORE_SURFACE],
        frames[4],
        "Surface light restore failed to recover the lantern's emission and spill",
    )
    same(frames[RESTORE_LAMP], frames[1], "Lamp restore failed to extinguish the lamp")
    same(frames[SHADOWS_OFF], frames[51], "Shadow toggle failed to release the sun shadow")
    local = values[EMISSION_LOCAL]
    check(
        local["lantern"][0] > 170,
        f"Disabling outgoing light suppressed the emissive ink: {local['lantern']}",
    )
    check(
        local["tile"] == BLACK, f"The tile received light with outgoing transfer disabled: {local['tile']}"
    )
    peak = values[BOUNCE_LOCAL]["channel_max"]
    check(peak == BLACK, f"Outgoing transfer stayed visible in the bounce pass: {peak}")


def verify_bounces(one: dict, two: dict) -> dict:
    # With ambient, sun and lamps off, the lantern is the sole source. Its own
    # bounce-only sample can light up only after another surface returns its light.
    first, second = one[14]["lantern"], two[14]["lantern"]
    check(first == BLACK and second[0] >= 16, f"No second-bounce return at the lantern: {first} → {second}")
    first_tile, second_tile = one[14]["tile"], two[14]["tile"]
    check(
        first_tile[0] >= 10 and second_tile[0] >= first_tile[0] + 3,
        f"The second bounce did not add light at the tile: {first_tile} → {second_tile}",
    )
    return {"lantern_rgb": [first, second], "tile_rgb": [first_tile, second_tile]}


def run(program: Path, out: Path, executable: str | None, report: dict) -> None:
    with TemporaryDirectory(prefix="wet-pixels-light-") as temporary:
        scratch = Path(temporary).resolve()
        directory = program_directory(program, scratch)
        sys.path.insert(0, str(directory))
        from wet_pixels import godot, stage
        from wet_pixels.install import install

        for bounces in (1, 2):
            label = f"bounce-{bounces}"
            work = scratch / label
            work.mkdir()
            project = work / "room"
            shots = out / label
            try:
                stage.build(plan(work, bounces), project, root=work)
                install(project)
                (project / "meter.gd").write_text(BRIDGE, encoding="utf-8")
                (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
                capture = godot.capture(
                    project,
                    shots,
                    scene="meter.tscn",
                    times=STEPS,
                    import_first=True,
                    executable=executable,
                )
                frames = read_frames(shots, STEPS)
                values = measure(frames)
                report["captures"][label] = {
                    "capture": f"{label}/capture.json",
                    **{key: capture[key] for key in ("engine", "gpu", "renderer")},
                    "repeat_matches": len(STEPS) - len(frames),
                    "samples": values,
                }
                verify_calibration(frames, values)
                verify_controls(frames, values)
            except (OSError, ValueError, RuntimeError) as error:
                raise ValueError(f"{label} calibration failed\n{error}") from error

    report["bounce_comparison"] = verify_bounces(
        report["captures"]["bounce-1"]["samples"], report["captures"]["bounce-2"]["samples"]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--program",
        type=Path,
        default=ROOT / SCRIPTS,
        help="Trusted source tree, scripts directory, or program ZIP (default: local source)",
    )
    parser.add_argument("--bin", help="Godot 4.8 stable executable")
    parser.add_argument("-o", "--out", type=Path, required=True, help="New evidence directory")
    options = parser.parse_args()
    out = options.out.expanduser().resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as error:
        parser.error(str(error))

    report_path = out / "result.json"
    report = {"schema": 1, "size": SIZE, "points": POINTS, "seeks_ms": STEPS, "captures": {}}
    try:
        run(options.program.expanduser().resolve(), out, options.bin, report)
    except (OSError, ValueError, RuntimeError, BadZipFile, ImportError) as error:
        report.update(passed=False, error=str(error))
    else:
        report["passed"] = True

    try:
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except OSError as error:
        parser.error(str(error))
    if not report["passed"]:
        parser.exit(1, f"{report['error']}\nEvidence: {report_path}\n")
    print(f"Lighting calibration passed for one and two bounces. Evidence: {report_path}")


if __name__ == "__main__":
    main()

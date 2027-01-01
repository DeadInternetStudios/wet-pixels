#!/usr/bin/env python3
"""Check all cue clocks, game controls and real Godot lighting on the wharf."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

if __package__:
    from .verify_light import SCENE, check, program_directory
else:
    from verify_light import SCENE, check, program_directory

ROOT = Path(__file__).resolve().parents[1]
METER = """extends Node3D

func _ready() -> void:
    $Stage.set_process(false)

func wet_pixels_seek(i: int) -> void:
    var stage = $Stage
    stage.defer_updates = true
    # Compare one omission at a time. A stopped emitter stays stopped
    # through a seek, even if its authored interval becomes active again.
    for id in stage._vfx.changes.keys(): stage.restore_vfx(id)
    if i < 10:
        stage.view = ["paint","lit","reflection","energy","normals"][i>>1]
        if i%2: stage.stop_vfx("fire")
        else: stage.restore_vfx("fire")
        stage.wet_pixels_seek(11130)
    else:
        var index := (i-10)>>1
        var cue: Dictionary = stage.recipe.vfx[index]
        stage.view = "paint"
        if i%2: stage.stop_vfx(cue.name)
        else: stage.restore_vfx(cue.name)
        stage.wet_pixels_seek(int(cue.start_ms)+roundi(cue.duration_ms*.24))
"""


def graphics(args, project, out, cues):
    from wet_pixels import godot
    from wet_pixels.vault import write_json

    frames = out / "frames"
    (project / "meter.gd").write_text(METER, encoding="utf-8")
    (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
    labels = ["paint", "lit", "reflection", "energy-view", "normals", *(c["kind"] for c in cues)]
    times = list(range(2 * len(labels))) + [1, 0]
    godot.capture(project, frames, scene="meter.tscn", times=times, executable=args.bin)

    def pixels(i):
        with Image.open(frames / f"{i:04d}.png") as image:
            return image.convert("RGB")

    changes = {}
    for i, label in enumerate(labels):
        diff = ImageChops.difference(pixels(i * 2), pixels(i * 2 + 1))
        changes[label] = diff.width * diff.height - diff.convert("L").histogram()[0]
        check((changes[label] == 0) == (label == "normals"), f"Unexpected changes in {label}")
    write_json(out / "changes.json", changes)
    for i in [0, 1]:
        check(pixels(i).tobytes() == pixels(len(times) - 1 - i).tobytes(), "Seek order changed paint")
    print(f"Checked {len(cues)} paint pairs, reflections, light and normals")


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples import spells
        from wet_pixels import godot, vfx

        cues = spells.cues()
        check({c["kind"] for c in cues} == {c["kind"] for c in vfx.catalog()}, "Incomplete example")
        spells.build(root / "spells")
        project = root / "spells/game"
        env = godot._isolated(root / "profile")
        cmd = [godot._engine(args.bin, env), "--headless", "--path", project]
        probe = Path(__file__).with_name("probe_vfx.gd").resolve()
        for name, flags in (
            ("import", ["--import"]),
            ("controls", ["--quit-after", "20", "--script", probe]),
        ):
            log = godot._run([*cmd, *flags], env)
            (out / (name + ".log")).write_text(log, encoding="utf-8")
            godot._errors(log)
        check(f"Passed {len(cues)} VFX cues" in log, "The VFX probe did not finish")
        print(log.strip())
        if args.graphics:
            graphics(args, project, out, cues)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument("--graphics", action="store_true")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

#!/usr/bin/env python3
"""Check exact, independent live saves against the generated first room in headless Godot."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .verify_light import SCENE, check, program_directory
else:
    from verify_light import SCENE, check, program_directory

ROOT = Path(__file__).resolve().parents[1]
BRIDGE = """extends Node3D

const VIEWS = ["lit","paint","normals","shadow","bounce","reflection","weather","depth"]
var saved: PackedByteArray
@onready var stage = $Stage

func _ready() -> void:
    stage.set_process(false)
    stage.journal = true
    stage.play_actor("courier","walk")
    stage.set_weather({"rain":.75,"wind":.3},.4)
    stage.place_actor("courier", Vector2i(74,77))
    stage.add_gust(50,150.,-60.,.8)
    stage.advance(.6)
    stage.footstep(Vector2(102,83))
    stage.advance(.05)
    saved = var_to_bytes(stage.save_state())

func wet_pixels_seek(i: int) -> void:
    if i == 8 or i == 17:
        stage.advance(.1)
        stage.flip_actor("maple",true)
        stage.set_hour(2.)
        stage.place_actor("courier",Vector2i(126,81))
        stage.advance(.65)
        stage.view = "lit"
    else:
        if i == 9 and not stage.seek_live(650.): push_error("Could not replay")
        if i == 18 and not stage.load_state(bytes_to_var(saved)): push_error("Could not restore")
        stage.view = VIEWS[i%9]
    stage.wet_pixels_seek(roundi(stage._ms))
"""


def graphics(args, project, out):
    from PIL import Image
    from wet_pixels import godot

    shots = out / "shots"
    godot.capture(project, shots, scene="meter.tscn", times=list(range(26)), executable=args.bin)

    def frame(i):
        with Image.open(shots / f"{i:04d}.png") as image:
            return image.tobytes()

    for i in range(8):
        check(frame(i) == frame(i + 9) == frame(i + 18), f"Live, replay and restore differ in view {i}")
    check(frame(8) != frame(0) and frame(17) != frame(0), "Control edit did not change the picture")
    print("All 8 native views matched playback after rewind and load")


def fixtures(plan):
    yield "water", {**plan, "actors": [], "lights": [], "state": True}
    yield "empty", {"size": [32, 24], "state": True, "lights": []}
    world = {**plan, "gusts": [], "ranks": True}
    tree = next(a for a in world["actors"] if a["name"] == "maple")
    tree.update(source="maple-source", motion="maple-motion.json", ms=110)
    tree["wind"]["bend"] = {"hz": 0.9, "damping": 0.35}
    world["actors"].insert(2, {**tree, "name": "sibling", "at": [86, 65]})
    world["lights"].append({"name": "free", "at": [42, 80], "height": 26})
    yield "world", world


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples.first_room import make_plan
        from wet_pixels import godot, stage

        plan = make_plan(root)
        probe = Path(__file__).with_name("probe_journal.gd").resolve()
        for case, spec in fixtures(plan):
            env = godot._isolated(root / (case + "-profile"))
            project = root / case
            stage.build(spec, project, root=root)
            compare = case == "world" and args.graphics
            if compare:
                (project / "meter.gd").write_text(BRIDGE, encoding="utf-8")
                (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
            cmd = [godot._engine(args.bin, env), "--headless", "--path", project]
            for name, flags in (
                (case + "-import", ["--import"]),
                (case, ["--quit-after", "20", "--script", probe, "--", case, out]),
            ):
                log = godot._run([*cmd, *flags], env)
                (out / (name + ".log")).write_text(log, encoding="utf-8")
                godot._errors(log)
            check(f"Passed {case}" in log, "The save probe did not finish")
            print(log.strip())
            if compare:
                graphics(args, project, out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument(
        "--graphics", action="store_true", help="Compare native live, replay and load views"
    )
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

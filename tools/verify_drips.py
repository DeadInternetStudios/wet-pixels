#!/usr/bin/env python3
"""Check timer drops against the released socket pose, with real landings and arbitrary seeks."""

import argparse
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .verify_field import GUST
    from .verify_light import SCENE, check, program_directory
else:
    from verify_field import GUST
    from verify_light import SCENE, check, program_directory

ROOT = Path(__file__).resolve().parents[1]
CYCLE = 11880
METER = """extends Node3D

func wet_pixels_seek(i: int) -> void:
    var stage = $Stage
    stage.set_process(false)
    stage.defer_updates = true
    stage.set_weather({"wet":0. if i == 6 else 1.})
    stage.view = ["paint","lit","reflection","weather","lit","lit","weather","paint","paint"][i]
    stage.wet_pixels_seek([6339,6339,6339,6780,6780,7336,6780,6038,6535][i])
"""


def fixture():
    # The fifth timer release is at 6039 ms. It samples the same pose as the worked flight.
    return {
        "size": [160, 96],
        "horizon": 58,
        "hour": 19,
        "mist": 0,
        "wet": 1,
        "wind": 0.05,
        "rain": 0,
        "cycle_ms": CYCLE,
        "keys": [{"ms": 0}, {"ms": 3000}],
        "gusts": [GUST],
        "ranks": True,
        "interaction": {},
        "actors": [
            {
                "name": "maple",
                "source": "maple-source",
                "motion": "maple-motion.json",
                "at": [150, 65],
                "ms": 110,
                "wind": {"bend": {"hz": 0.9, "damping": 0.35}},
                "drip": {"socket": "spray", "start_ms": 99, "interval_ms": 1485, "drop": 1.5},
            }
        ],
        "lights": [{"name": "lamp", "at": [103, 78], "height": 27, "power": 2.5, "range": 66}],
    }


def samples(scene, label):
    from wet_pixels import stage_field, stage_preview

    randomizer = random.Random(767)
    times = randomizer.sample(range(CYCLE * 2), 500)
    play = []
    for t in sorted(set(times) | {0, 6038, 6039, 6339, 6535, 6536, 7335, 7336, CYCLE, CYCLE * 2}):
        rows = []
        for face, _, _, pose in stage_preview.poses(scene, t, actors_only=True, with_index=True):
            rows.append([face["name"], pose, stage_field.drops(scene, face, t)])
        play.append([t, rows, stage_field.rings(scene, t)])
    seeks = [i for i, row in enumerate(play) if row[0] in times]
    randomizer.shuffle(seeks)
    return {"play": play, "seeks": seeks, "fixture": label}


def probes(args, root):
    from wet_pixels import godot, stage
    from wet_pixels.vault import read_json, write_json

    env = godot._isolated(root / "profile")
    engine = godot._engine(args.bin, env)
    probe = Path(__file__).with_name("probe_drips.gd").resolve()
    for label in ("timer", "raised", "one-shot"):
        plan = fixture()
        tree = plan["actors"][0]
        if label == "raised":
            tree.update(at=[40, 75], flip=True, lift=11)
            tree["drip"].update(start_ms=14, interval_ms=83)
        if label == "one-shot":
            for key in ("ranks", "keys", "cycle_ms", "gusts"):
                del plan[key]
            tree["drip"].update(start_ms=6536, interval_ms=147)
        project = root / ("game-" + label)
        stage.build(plan, project, root=root)
        table = args.out / (label + ".json")
        write_json(table, samples(read_json(project / "stage.json"), label))
        cmd = [engine, "--headless", "--path", project]
        for name, flags in (
            ("import", ["--import"]),
            ("drips", ["--quit-after", "20", "--script", probe, "--", table]),
        ):
            log = godot._run([*cmd, *flags], env)
            (args.out / f"{label}-{name}.log").write_text(log, encoding="utf-8")
            godot._errors(log)
        check("500 random seeks" in log, "The drop probe did not finish")
        print(label, log.strip())


def compare(args, root):
    from PIL import Image, ImageChops
    from wet_pixels import godot, stage
    from wet_pixels.vault import write_json

    frames = []
    for name in ("plain", "timer"):
        plan = fixture()
        if name == "plain":
            del plan["actors"][0]["drip"]
        project = root / name
        stage.build(plan, project, root=root)
        (project / "meter.gd").write_text(METER, encoding="utf-8")
        (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
        path = args.out / name
        godot.capture(
            project, path, scene="meter.tscn", times=list(range(9)), executable=args.bin, import_first=True
        )
        frames.append([Image.open(path / f"{i:04d}.png").convert("RGB") for i in range(9)])
    delta = [ImageChops.difference(a, b) for a, b in zip(*frames)]
    boxes = [diff.getbbox() for diff in delta]
    write_json(args.out / "changed.json", boxes)
    check(boxes[0] == (111, 41, 112, 43), f"Unexpected falling stamp {boxes[0]}")
    check(boxes[8] == (111, 64, 112, 65), "The stamp entered the page border before landing")
    check(delta[1].getpixel((111, 41)) != (0, 0, 0), "Unlit drop")
    check(delta[2].crop((106, 83, 117, 95)).getbbox(), "No reflection near the predicted point")
    check(boxes[3] and boxes[4], "No ring on wet ground after rain stopped")
    check(boxes[5:8] == [None] * 3, "Ring persisted, disturbed dry ground or appeared before release")
    print("Timer, wet ring, reflection and dry control matched", boxes)


def ballot(args, root):
    """Review timer versus no timer in the same room, before any water-storage model."""
    from PIL import Image
    from examples.first_room import make_plan
    from wet_pixels import blind, godot, preview, stage
    from wet_pixels.vault import write_json

    room = root / "room"
    room.mkdir()
    plan = make_plan(room)
    plan.update(
        cycle_ms=CYCLE,
        keys=[
            {"ms": 0, "rain": 0.75},
            {"ms": 2400, "rain": 0.75},
            {"ms": 2900, "rain": 0},
            {"ms": 11000, "rain": 0},
        ],
    )
    tree = next(a for a in plan["actors"] if a["name"] == "maple")
    tree.update(source="maple-source", motion="maple-motion.json", ms=110, compose="require")
    pairs = []
    times = list(range(2200, 8140, 40))
    for trial, hour in enumerate((18.5, 15, 2), 1):
        plan["hour"] = hour
        pair = {"id": f"rain-{trial}", "question": "Which scene feels more convincing as the rain clears?"}
        sides = []
        for side in ("a", "b"):
            if side == "a":
                tree["drip"] = {"socket": "spray", "start_ms": 880, "interval_ms": 1485}
            else:
                del tree["drip"]
            name = f"{trial}-{side}"
            project, shots = root / name, root / (name + "-shots")
            stage.build(plan, project, root=room)
            godot.capture(
                project, shots, scene="stage.tscn", times=times, executable=args.bin, import_first=True
            )
            frames = [Image.open(shots / f"{i:04d}.png").convert("RGBA") for i in range(len(times))]
            pair[side] = name + ".webp"
            preview.movie(args.out / pair[side], frames, [40] * len(times), size=plan["size"])
            sides.append(frames)
        changes = sum(a.tobytes() != b.tobytes() for a, b in zip(*sides))
        check(0 < changes < len(times), "The two clips must agree between drops and differ during flight")
        print(f"Trial {trial}: {changes} of {len(times)} native frames differ")
        pairs.append(pair)
    path = args.out / "pairs.json"
    write_json(path, pairs, expected=None)
    print(blind.write(path, args.out / "ballot"))


def run(args):
    args.out = out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples.wharf import maple

        maple(root)
        probes(args, root)
        if args.graphics:
            compare(args, root)
        if args.ballot:
            ballot(args, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument("--ballot", action="store_true", help="Render a blind timer trial at three hours")
    parser.add_argument("--graphics", action="store_true", help="Compare the rendered stamp with a control")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

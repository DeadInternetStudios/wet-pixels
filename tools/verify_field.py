#!/usr/bin/env python3
"""Compare the weather field on the portable stage, Godot playback and arbitrary seeks."""

import argparse
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .verify_light import check, program_directory
else:
    from verify_light import check, program_directory

ROOT = Path(__file__).resolve().parents[1]
GUST = {
    "at_ms": 2000,
    "from_x": 0,
    "speed": 60,
    "gain": 0.8,
    "rise_ms": 500,
    "hold_ms": 600,
    "fall_ms": 1400,
}
E3 = {4400: 40, 5000: 57, 5300: 72, 5600: 74, 6200: 68, 7000: 39}


def fixture(root):
    from examples.first_room import make_plan
    from wet_pixels import Drawing

    plan = make_plan(root)
    plan.update(
        wind=0.05,
        cycle_ms=11880,
        ranks=True,
        keys=[{"ms": t, "rain": value} for t, value in [(0, 0.9), (3000, 0.9), (3010, 0), (11870, 0)]],
        gusts=[GUST],
    )
    plan["actors"] = [actor for actor in plan["actors"] if actor["name"] != "maple"]
    for x in range(30, 151, 30):
        plan["actors"].append(
            {
                "name": f"tree-{x}",
                "source": "maple-source",
                "motion": "maple-motion.json",
                "at": [x, 65],
                "ms": 110,
                "wind": {"bend": {"hz": 0.9, "damping": 0.35}},
            }
        )
    tree = plan["actors"][-1]
    plan["actors"].append({**tree, "compose": "never", "name": "baked"})
    plan["actors"].append(
        {
            **tree,
            "name": "offset",
            "at": [42, 69],
            "flip": True,
            "wind": {"bend": {"hz": 2, "damping": 0.5}, "stagger": True},
        }
    )
    bank = Drawing.load(root / "maple")
    for i, frame in enumerate(bank.frames):
        frame.ms = (90, 130)[i % 2]
    bank.save(root / "uneven")
    plan["actors"].append(
        {
            "name": "uneven",
            "source": "uneven",
            "at": [145, 66],
            "wind": {"bend": {"hz": 0.9, "damping": 0.35}, "signed": True, "phases": 12, "stagger": True},
        }
    )
    return plan


def samples(scene):
    from wet_pixels import stage_field, stage_preview

    randomizer = random.Random(331)
    times = randomizer.sample(range(scene["cycle_ms"] * 2), 500)
    rows = []
    for t in sorted(set(times) | E3.keys() | {0, 11880, 23760}):
        poses, bends = {}, {}
        for face, _, _, pose in stage_preview.poses(scene, t, actors_only=True, with_index=True):
            poses[face["name"]] = pose
            if "bend" in face.get("wind", {}):
                bends[face["name"]] = stage_field.bend_of(scene, face, t)
        if t in E3:
            check(poses["tree-150"] == poses["baked"] == E3[t], "Incorrect reference pose")
        rows.append([t, poses, bends, stage_field.wind_at(scene, (150, 65), t)])
    order = [i for i, row in enumerate(rows) if row[0] in times]
    randomizer.shuffle(order)
    return {"play": rows, "seeks": order}


def ballot(args, root):
    """Keep the middle tree and the clock fixed. Vary only the transit across the row."""
    from PIL import Image

    from wet_pixels import blind, godot, preview, stage, stage_preview
    from wet_pixels.vault import read_json, write_json

    times = list(range(1320, 9240, 110))
    pairs = []
    for trial, spacing in enumerate((30, 80, 52), 1):
        middle = 36 + 2 * spacing + 18
        actors = [
            {
                "name": f"plant-{i}",
                "source": "maple-source",
                "motion": "maple-motion.json",
                "at": [middle + (i - 2) * spacing, 75],
                "ms": 110,
                "wind": {"bend": {"hz": 0.9, "damping": 0.35}},
            }
            for i in range(5)
        ]
        sign = -1 if trial == 3 else 1
        size = [4 * spacing + 96, 100]
        plan = dict(
            size=size,
            horizon=64,
            hour=12,
            rain=0,
            wet=0,
            wind=0.05,
            lights=[],
            backdrop={"color": "#90adba"},
            ground={"color": "#536a59"},
            cycle_ms=11880,
            keys=[{"ms": 0}, {"ms": 3000}],
            actors=actors,
            ranks=True,
        )
        pair = {"id": f"wind-{trial}", "question": "Which movement feels more natural?"}
        series = []
        for side in ("a", "b"):
            # At the control speed the entire delay rounds to zero on the millisecond clock.
            origin = middle - sign * 3 * spacing
            speed = sign * (spacing * 2 if side == "a" else 1e20)
            gust = {**GUST, "from_x": origin, "gain": 0.8 * sign, "speed": speed}
            if side == "b":
                gust["at_ms"] += 1500
            name = f"{trial}-{side}"
            project, shots = root / name, root / (name + "-shots")
            stage.build({**plan, "gusts": [gust]}, project, root=root)
            scene = read_json(project / "stage.json")
            series.append(
                [
                    [p for _, _, _, p in stage_preview.poses(scene, ms, actors_only=True, with_index=True)]
                    for ms in times
                ]
            )
            godot.capture(
                project, shots, scene="stage.tscn", times=times, executable=args.bin, import_first=True
            )
            pair[side] = name + ".webp"
            frames = (Image.open(shots / f"{i:04d}.png").convert("RGBA") for i in range(len(times)))
            preview.movie(args.out / pair[side], frames, [110] * len(times), size=size)
        check(all(len(set(row)) == 1 for row in series[1]), "Control row went out of sync")
        check(all(x[2] == y[2] for x, y in zip(*series)), "Middle tree changed")
        check(series[0] != series[1], "Missing travel across the row")
        pairs.append(pair)
    path = args.out / "pairs.json"
    write_json(path, pairs, expected=None)
    print(blind.write(path, args.out / "ballot"))


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from wet_pixels import godot, stage
        from wet_pixels.vault import read_json, write_json

        plan = fixture(root)
        project = root / "game"
        stage.build(plan, project, root=root)
        scene = read_json(project / "stage.json")
        write_json(out / "samples.json", samples(scene))
        env = godot._isolated(root / "profile")
        cmd = [godot._engine(args.bin, env), "--headless", "--path", project]
        probe = Path(__file__).with_name("probe_field.gd").resolve()
        for name, flags in (
            ("import", ["--import"]),
            ("field", ["--quit-after", "20", "--script", probe, "--", out / "samples.json"]),
        ):
            log = godot._run([*cmd, *flags], env)
            (out / (name + ".log")).write_text(log, encoding="utf-8")
            godot._errors(log)
        check("500 random seeks" in log, "The field probe did not finish")
        print(log.strip())
        if args.ballot:
            ballot(args, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument(
        "--ballot", action="store_true", help="Render three blind pairs on a graphics device"
    )
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

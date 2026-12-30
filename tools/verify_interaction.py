#!/usr/bin/env python3
"""Exercise the published example and its game controller without opening a window."""

import argparse
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile
from PIL import Image, ImageChops

if __package__:
    from .verify_light import SCENE, check, program_directory
else:
    from verify_light import SCENE, check, program_directory

ROOT = Path(__file__).resolve().parents[1]

BRIDGE = """extends Node3D
@onready var stage = $Stage

func wet_pixels_seek(index: int) -> void:
    stage.set_process(false)
    stage.defer_updates = true
    stage.wet_pixels_seek(0)
    stage.view = "paint" if index < 84 else "lit"
    var wind := float(floori(index/12.)-3)/3. if index < 84 else 0.
    stage.set_weather({"wind":wind,"rain":0.,"mist":0.})
    stage.set_hour(0.)
    stage.set_light("flame", Color.WHITE, 8. if index == 85 else 0., 160., 0.)
    # Two periods allow the filtered gust to settle. The artist's first
    # phase is registered at exactly the same instant in every group.
    stage.wet_pixels_seek(2640 + (index%12)*110 if index < 84 else 2640)
"""


def verify_pages(project, scene, out):
    """Compare every address byte, guard pixel, logical pose and picked texel with the Python reference."""
    from wet_pixels import stage_parts

    tree = next(face for face in scene["surfaces"] if face["name"] == "maple")
    data = tree["score"]
    w, h = tree["cell"]
    owners = json.loads((out / "owners.json").read_text(encoding="utf-8"))
    check(len(owners) == 168, "Expected two complete passes over all 84 poses")
    with (
        Image.open(project / "paint.png") as atlas,
        Image.open(project / "ident.png") as ident,
        (out / "pages.rgba").open("rb") as stream,
    ):
        for i, (pose, part, sx, sy, ax, ay) in enumerate(owners):
            check(pose == (i if i < 84 else (i * 43 + 17) % 84), "Incorrect pose order")
            k = data["pose"][pose]
            page = stage_parts.page(tree, k, atlas, ident)
            border = Image.new("RGBA", (w + 2, h + 2))
            border.paste(page, (1, 1))
            raw = border.tobytes()
            check(stream.read(len(raw)) == raw, f"Address page differs at pose {pose}, sample {i}")
            r, g, b, a = page.getpixel((18, 27))
            check(a == 255 and (ax, ay) == (r | (b & 15) << 8, g | (b >> 4) << 8), "Wrong address")
            p = next(item for item in data["parts"] if item["name"] == part)
            x, y = p["uv"]
            _, _, width, height = p["ident"]
            check(0 <= ax - x < width and 0 <= ay - y < height, "Wrong owner")
            check([sx, sy] == [ax - x + p["at"][0], ay - y + p["at"][1]], "Wrong source texel")
        check(not stream.read(1), "Unexpected extra pages")
    print(f"Matched {len(owners)} address pages, borders and owners")


PARITY = """extends Node3D
@onready var stage = $Stage

func wet_pixels_seek(i: int) -> void:
    stage.set_process(false)
    stage.defer_updates = true
    stage.place_actor("maple", Vector2i(80,65))
    if i < 504:
        var index := i % 84
        var flip := i % 168 >= 84
        stage.flip_actor("maple", flip)
        stage.view = ["paint","normals","shadow"][floori(i/168.)]
        stage.set_hour(14.)
        stage.wind = (floori(index/12.)-3) / (-3. if flip else 3.)
        stage.wet_pixels_seek(2640 + (index%12)*110)
        if stage.actor_pose("maple").frame != index: push_error("Wrong maple pose")
    elif i < 568:
        var k := floori((i-504)/8.) % 4
        stage.flip_actor("maple", i >= 536)
        stage.view = stage.VIEWS[(i-504)%8]
        stage.set_hour([0.,6.,12.,18.5][k])
        stage.wind = [-1.,-.6,.3,1.][k]
        stage.wet_pixels_seek(2640 + k*330)
    else:
        var ms := (i-568)*83 + 5
        stage.flip_actor("maple", (i-568)%5 == 0)
        stage.view = "lit"
        stage.set_hour(18.5)
        stage.wind = sin(ms*.001)
        stage.wet_pixels_seek(ms)
"""


def compare_graphics(project, oracle, out, engine):
    """Compare native frames against the original standalone viewer, then replay random seeks."""
    from wet_pixels import godot

    baseline = list(range(568))
    sequence = list(range(568, 768))
    seeks = random.Random(480270).sample(sequence, len(sequence))
    for game, label, order in (
        (oracle, "baked", baseline),
        (project, "composed", baseline + sequence + seeks),
    ):
        (game / "meter.gd").write_text(PARITY, encoding="utf-8")
        (game / "meter.tscn").write_text(SCENE, encoding="utf-8")
        godot.capture(
            game,
            out / label,
            scene="meter.tscn",
            times=order,
            executable=engine,
            import_first=game == oracle,
        )

    def error(left, right):
        with Image.open(left) as a, Image.open(right) as b:
            difference = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
            return max(pair[1] for pair in difference.getextrema())

    maximum = 0
    for i in baseline:
        name = f"{i:04d}.png"
        delta = error(out / "baked" / name, out / "composed" / name)
        lit = i >= 504 and (i - 504) % 8 == 0
        check(delta <= int(lit), f"Baked and composed frame {i} differ by {delta}")
        maximum = max(maximum, delta)
    for i, index in enumerate(seeks, 768):
        shots = out / "composed"
        check(
            not error(shots / f"{index:04d}.png", shots / f"{i:04d}.png"), f"Seek {i} changed frame {index}"
        )
    result = {"pairs": len(baseline), "maximum": maximum, "seeks": len(seeks), "seek_maximum": 0}
    (out / "comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Compared {len(baseline)} baked/composed frames (max {maximum}) and matched {len(seeks)} seeks")


def graphics(project, reference, shots, engine):
    """Compare every canopy pose on the GPU with the unmodified painted cel."""
    from wet_pixels import godot, stage_preview

    (project / "meter.gd").write_text(BRIDGE, encoding="utf-8")
    (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
    godot.capture(project, shots, scene="meter.tscn", times=list(range(86)), executable=engine)
    scene = json.loads((reference / "stage.json").read_text(encoding="utf-8"))
    tree = next(face for face in scene["surfaces"] if face["name"] == "maple")
    bank = tree.pop("wind")
    frames = tree["frames"]
    check(len(frames) == 84 and bank["phases"] == 12 and bank["signed"], "Unexpected maple bank")
    atlas = Image.open(reference / "paint.png").convert("RGBA")
    region = (96, 0, 160, 40)
    for i, frame in enumerate(frames):
        # Bypass the selector on the reference side. Include the gaps and
        # background so a doubled pixel fails just as a missing pixel does.
        tree["frames"] = [frame]
        # The loose leaf at the release point has its own animation clock.
        ms = 2640 + (i % 12) * 110
        expected = stage_preview.layout(scene, atlas, ms).convert("RGB").crop(region)
        actual = Image.open(shots / f"{i:04d}.png").convert("RGB").crop(region)
        if actual.tobytes() != expected.tobytes():
            expected.save(shots / "expected.png")
            raise ValueError(f"Canopy changed at pose {i}. Compare {i:04d}.png with expected.png")
    off, on = [Image.open(shots / f"{i:04d}.png").convert("RGB") for i in (84, 85)]
    delta = ImageChops.difference(off, on)
    check(delta.crop((48, 0, 96, 40)).getbbox() is None, "A nearby lamp lit the distant skyline")
    check(delta.crop((64, 69, 105, 88)).getbbox() is not None, "The same lamp failed to light the floor")
    print(f"Matched {len(frames)} canopy poses and checked foreground light against the sky in {shots}")


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        scratch = Path(work).resolve()
        sys.path.insert(0, str(program_directory(args.program.resolve(), scratch)))
        sys.path.insert(1, str(ROOT / "examples"))
        from first_room import build
        from wet_pixels import godot, stage_motion, stage_preview
        from wet_pixels.install import install

        sample = scratch / "sample"
        build(sample, composed=args.composed)
        project = sample / "game"
        install(project)
        env = godot._isolated(scratch / "profile")
        cmd = [godot._engine(args.bin, env), "--headless", "--path", project]
        data = out / "states.json"
        probe = Path(__file__).with_name("probe_interaction.gd").resolve()
        tasks = [
            ("import", ["--import"]),
            ("launch", ["--quit-after", "5"]),
            ("probe", ["--quit-after", "30", "--script", probe, "--", data]),
        ]
        if args.composed:
            pages = Path(__file__).with_name("probe_composition.gd").resolve()
            tasks.append(("pages", ["--quit-after", "45", "--script", pages, "--", out]))
        for label, flags in tasks:
            log = godot._run([*cmd, *flags], env)
            (out / (label + ".log")).write_text(log, encoding="utf-8")
            godot._errors(log)
        result = json.loads(data.read_text(encoding="utf-8"))
        check(result["passed"], "One or more stage checks failed")
        scene = json.loads((project / "stage.json").read_text(encoding="utf-8"))
        if args.composed:
            verify_pages(project, scene, out)
        panel = next(face for face in scene["surfaces"] if face["name"] == "tail")
        for ms, offsets in result["rows"]:
            check(
                offsets == stage_motion.drape_rows(scene, panel, ms), f"Portable drape differs at {ms} ms"
            )
        for ms, index in result["maple"]:
            face, frame = next(
                (face, frame)
                for face, frame, _ in stage_preview.poses(scene, ms, actors_only=True)
                if face["name"] == "maple"
            )
            check(stage_motion.logical_frames(face)[index] is frame, f"Portable canopy differs at {ms} ms")
        print(f"Checked {len(result['checks'])} game and surface behaviors in {out}")
        if args.graphics:
            reference = project
            if args.composed:
                build(scratch / "reference")
                reference = scratch / "reference/game"
            graphics(project, reference, out / "shots", args.bin)
            if args.composed:
                compare_graphics(project, reference, out, args.bin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument("--composed", action="store_true", help="Verify the maple's address pages too")
    parser.add_argument("--graphics", action="store_true", help="Also measure the rendered canopy and sky")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (OSError, ValueError, ImportError, BadZipFile) as error:
        parser.exit(1, f"{error}\n")

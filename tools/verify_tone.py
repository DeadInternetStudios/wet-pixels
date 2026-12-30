#!/usr/bin/env python3
"""Exercise the actual stage shader with the public maple and controlled light."""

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

func wet_pixels_seek(i: int) -> void:
    var stage = $Stage
    stage.defer_updates = true
    stage.set_hour(i%24)
    stage.view = "key" if i < 24 else "energy"
    stage.wet_pixels_seek(5600)
"""


RAMPS = {
    "schema": 1,
    "ramps": [
        {
            "name": "leaf",
            "inks": ["#52233a", "#8d2834", "#bf4730", "#f17b3d", "#ffac54"],
            "lift": 2,
            "drop": 2,
        },
        {"name": "bark", "inks": ["#201e32", "#312839", "#805051", "#a95246"], "lift": 1, "drop": 2},
    ],
    "layers": {"ink": ["bark"], "tips": ["leaf", "bark"]},
}
LAMP = {
    "name": "lamp",
    "at": [104, 71],
    "height": 33,
    "range": 60,
    "power": 5,
    "color": "#ffac54",
    "glow": 0,
}
SWEEP = """extends Node3D

func wet_pixels_seek(i: int) -> void:
    var stage = $Stage
    stage.defer_updates = true
    stage.view = "lit"
    stage.set_hour(i if i < 24 else 0)
    if i < 35:
        stage.set_light("lamp", Color.WHITE, 0., 60., 0.)
        if i >= 24:
            stage.view = "step"
            stage.set_hour(12)
            var k := float(i-24)/10.
            stage.set_environment_light(lerpf(1.,.05,k),Vector3.ONE.lerp(Vector3(.12,.14,.2),k))
    else:
        stage.restore_environment_light()
        stage.restore_light("lamp")
        if i < 76:
            stage.move_light("lamp",Vector2(84+i-35,71),33.)
        else:
            stage.view = ["reflection","bounce","shadow","step","paint","lit","lit","lit","lit"][i-76]
            stage.set_hour([0.,0.,0.,0.,0.,0.,18.5,12.,0.][i-76])
            stage.wet = 1. if i == 76 else 0.
            stage.bounce = 1. if i == 77 else 0.
            if i == 84 and stage.recipe.has("tone"): stage.ramp_light = false
    stage.wet_pixels_seek(5600)
"""


def midnight(stepped):
    """The actual material is wood. Include its nonzero specular term in the reference."""
    from math import exp, hypot, sqrt
    from wet_pixels import tone

    delta = -10.5, -3.5 / 0.894427191, 6 / 0.4472135955
    distance = hypot(*delta)
    q = (distance / 60) ** 2
    power = [5 * (1 - q) ** 2 / (1 + 4 * q) * c for c in tone.pigment("#ffac54")]
    direction = [v / distance for v in delta]
    key = 0.1839, 0.2122, 0.3152
    energy = [k + p * (0.445 + 0.64 * direction[2]) for k, p in zip(key, power)]
    if stepped:
        ink = tone.shade(RAMPS["ramps"][0]["inks"], 2, energy, key)["out"]
    else:
        ink = [c * e for c, e in zip(tone.pigment("#bf4730"), energy)]
    half = [a + b + 0.0001 for a, b in zip(direction, [0, 0.4472135955, 0.894427191])]
    specular = 58 / 255
    gloss = (half[-1] / hypot(*half)) ** (9 + 59 * specular)
    color = [v + e * specular * (0.13 + specular) * gloss for v, e in zip(ink, power)]
    peak = max(color)
    scale = (0.76 + 0.24 * (1 - exp(-4.16 * (peak - 0.76)))) / peak if peak > 0.76 else 1
    return tuple(round(sqrt(c * scale) * 255) for c in color)


def flicker(frames, mask):
    """One visible maple texel changed, with all eight immediate neighbors unchanged."""
    alone = changes = 0
    for a, b in zip(frames, frames[1:]):
        p, q = a.load(), b.load()
        moved = {(x, y) for x, y in mask if p[x, y] != q[x, y]}
        changes += len(moved)
        alone += sum(
            not any((x + u, y + v) in moved for u in (-1, 0, 1) for v in (-1, 0, 1) if u or v)
            for x, y in moved
        )
    return {"isolated": alone / (len(frames) - 1), "changed": changes / (len(frames) - 1)}


def compare(args, root):
    from wet_pixels.vault import write_json

    write_json(root / "ramps.json", RAMPS, expected=None)
    spec = {**plan(), "lights": [LAMP]}
    toned = {**spec, "tone": {"ramps": "ramps.json", "tint": 0.35, "gain_steps": 3}}
    ramp = capture(args, root, toned, "ramp", SWEEP, 85)
    ordinary = capture(args, root, spec, "ordinary", SWEEP, 85)
    for i in [*range(24), 77, 78, 80, 84]:
        check(ramp[i].tobytes() == ordinary[i].tobytes(), f"Mismatch at control {i}")
    for i in range(24, 35):
        check(not ramp[i].getbbox(), f"Open eclipse step changed at sample {i}")
    check(ramp[79].getpixel((114, 28)) == (34, 0, 0), "Expected a two-ink lift at the trace")
    check(ramp[76].tobytes() != ordinary[76].tobytes(), "Reflection ignored ramps")
    report = {}
    pixels = ramp[80].load()
    mask = {
        (x, y)
        for x in range(96, 160)
        for y in range(1, 65)
        if pixels[x, y] not in [(41, 50, 68), (96, 101, 116)]
    }
    check(len(mask) > 500, "Too few painted maple texels")
    for name, frames in [("ordinary", ordinary), ("ramp", ramp)]:
        actual = frames[81].getpixel((114, 28))
        target = midnight(name == "ramp")
        check(max(abs(a - b) for a, b in zip(actual, target)) <= 2, f"{name} lamp {actual} vs {target}")
        report[name] = {"lamp": actual, "reference": target, **flicker(frames[35:76], mask)}
    report["isolated_target_met"] = report["ramp"]["isolated"] <= 1.5 * report["ordinary"]["isolated"]
    print(report)
    return report


def plan():
    return {
        "size": [160, 96],
        "wind": 1,
        "hour": 0,
        "wet": 0,
        "mist": 0,
        "lights": [],
        "bounce": 0,
        "shadows": False,
        "view": "key",
        "actors": [
            {
                "name": "maple",
                "source": "maple-source",
                "motion": "maple-motion.json",
                "at": [150, 65],
                "ms": 110,
                "material": "wood",
            }
        ],
    }


def capture(args, root, spec, label, script, count):
    from wet_pixels import godot, stage

    project = root / label
    out = args.out / label
    stage.build(spec, project, root=root)
    (project / "meter.gd").write_text(script, encoding="utf-8")
    (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
    run = godot.capture(
        project, out, scene="meter.tscn", times=list(range(count)), executable=args.bin, import_first=True
    )
    frames = []
    for shot in run["shots"]:
        with Image.open(out / shot["file"]) as image:
            frames.append(image.convert("RGB"))
    return frames


REVIEW = """extends Node3D
const HOURS = [0.,6.,8.,12.,16.,18.5,20.,21.,12.,23.]

func wet_pixels_seek(i: int) -> void:
    var stage = $Stage
    var trial := int(i/66)
    var frame := i%33
    stage.defer_updates = true
    stage.ramp_light = i%66 >= 33
    stage.set_hour(HOURS[trial])
    stage.rain = .65 if trial in [1,6] else 0.
    stage.snow = .4 if trial == 7 else 0.
    stage.cover = .25 if trial == 7 else 0.
    stage.wet = 0. if trial in [0,2,4] else 1.
    if trial == 8: stage.set_environment_light(.05,Vector3(.12,.14,.2))
    else: stage.restore_environment_light()
    var t := frame*TAU/33.
    var pos := Vector2(124.-20.*cos(t),71.)
    var color := Color("9ad4ff") if trial in [2,6,9] else Color("ffac54")
    stage.set_light("lamp",color,5.,60.,.06)
    stage.move_light("lamp",pos,33.+9.*sin(t))
    stage.wet_pixels_seek(frame * 80)
"""


def ballot(args, root):
    """Ten pairs, identical cameras and clocks. Only the blinded page goes to the reviewers."""
    from examples.first_room import make_plan
    from wet_pixels import blind
    from wet_pixels.vault import write_json

    room = root / "room"
    room.mkdir()
    spec = make_plan(room)
    spec["lights"].append(LAMP)
    tree = next(a for a in spec["actors"] if a["name"] == "maple")
    tree.update(source="maple-source", motion="maple-motion.json", ms=110, compose="require")
    del tree["wind"]["phases"]
    write_json(room / "palette.json", RAMPS, expected=None)
    spec["tone"] = {"ramps": "palette.json"}
    frames = capture(args, room, spec, "study", REVIEW, 660)
    pairs = []
    for trial in range(10):
        pair = {
            "id": f"light-{trial + 1}",
            "question": "Which keeps the shapes clearer as the light moves?",
        }
        start = trial * 66
        a, b = frames[start : start + 33], frames[start + 33 : start + 66]
        check(any(x.tobytes() != y.tobytes() for x, y in zip(a, b)), f"Identical trial {trial + 1}")
        for side, images in [("a", a), ("b", b)]:
            pair[side] = f"{trial + 1}-{side}.webp"
            images[0].save(
                args.out / pair[side],
                save_all=True,
                append_images=images[1:],
                duration=80,
                loop=0,
                lossless=True,
                method=4,
            )
        pairs.append(pair)
    path = args.out / "pairs.json"
    write_json(path, pairs, expected=None)
    print(blind.write(path, args.out / "ballot"))


def run(args):
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples.wharf import maple
        from wet_pixels.vault import write_json

        maple(root)
        frames = capture(args, root, plan(), "open", METER, 48)
        check(frames[0].tobytes() != frames[12].tobytes(), "The light did not change at noon")
        for i in range(24):
            diff = ImageChops.difference(frames[i], frames[i + 24])
            check(not diff.getbbox(), f"Open energy differs at hour {i}")
        print("Key and open energy matched for all 24 hours")
        report = {"open_hours": 24, **compare(args, root)}
        write_json(args.out / "report.json", report, expected=None)
        if args.ballot:
            ballot(args, root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin")
    parser.add_argument("--ballot", action="store_true", help="Build ten blind full-stage pairs")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

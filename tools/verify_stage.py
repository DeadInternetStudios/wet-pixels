#!/usr/bin/env python3
"""Exercise the actual pixel stage with local calibration patterns and a real graphics device."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
SIZE = (256, 144)
STEPS = [
    0,
    64,
    65,
    154,
    155,
    300,
    301,
    302,
    400,
    401,
    410,
    411,
    420,
    421,
    500,
    501,
    502,
    *range(600, 651),
    700,
    764,
    765,
    854,
    855,
    1000,
    1100,
    1101,
    1102,
    1200,
    1201,
    1202,
    1203,
    1204,
    *range(1300, 1312),
    1400,
    1401,
    1402,
    1403,
    600,
    300,
    0,
]

# Exercise the public runtime controls via the same capture hook available to games.
BRIDGE = """extends Node3D
@onready var stage = $Stage

func wet_pixels_seek(ms: int) -> void:
    stage.wet_pixels_seek(0)
    if not stage.play_actor("window","idle",true):
        push_error("Could not start idle clip")
    stage.shadows = true
    stage.reflections = true
    stage.bounce = 1.
    stage.set_weather({})
    stage.set_hour(0.)
    stage.restore_light("source")
    stage.restore_surface_light("ground")
    stage.flip_actor("test16",false)
    stage.pose_actor("window",-1)
    stage.place_actor("window",Vector2i(48,95))
    stage.view = "paint"
    var clock := ms
    if ms >= 300:
        stage.pose_actor("window",0)
        clock = 0
    if ms in [300,301,302]:
        stage.view = "shadow"
        if ms == 301: stage.shadows = false
        if ms == 302: stage.move_light("source",Vector2(88,67),52.)
    if ms in [400,401]:
        stage.view = "bounce"
        if ms == 401: stage.set_hour(12.)
    if ms in [410,411]:
        stage.view = "reflection"
        stage.reflections = ms == 410
    if ms in [420,421]:
        stage.view = "weather"
        stage.set_weather({"wet":1.,"cover":float(ms == 421),"wind":0.})
    if ms in [500,501,502]:
        stage.view = "lit"
        if ms == 501: stage.bounce = 0.
        if ms == 502: stage.place_actor("window",Vector2i(77,98),13)
    if ms >= 600 and ms < 700:
        stage.view = "lit"
        stage.set_weather({"rain":1., "wet":.93, "wind":.3})
        clock = (ms - 600)*40
    if ms >= 700 and ms < 1200:
        clock = ms - 700
        if not stage.play_actor("window","strike",true):
            push_error("Could not switch to a registered action")
        stage.wet_pixels_seek(clock)
        stage.play_actor("window","strike")
        if stage.actor_finished("window") != (clock >= 155):
            push_error("One-shot playback did not reach its authored end")
        if stage.play_actor("window","missing"):
            push_error("Accepted a missing clip")
        if ms >= 1100:
            clock = 0
            stage.view = ["shadow","reflection","bounce"][ms-1100]
    if ms == 1200:
        stage.flip_actor("test16",true)
    if ms in [1201,1202,1203]:
        stage.view = "lit" if ms != 1203 else "shadow"
        var ink := Color.RED if ms == 1201 else Color.BLUE
        if not stage.set_light("source",ink,0. if ms == 1203 else 3.,310.,0.):
            push_error("Could not change light settings")
    if ms == 1204:
        stage.view = "weather"
        stage.set_weather({"wet":0.},2.)
        stage.set_weather({"wind":-.75})
        if not is_equal_approx(stage.climate(1000).wet,.5):
            push_error("A wind change cancelled the wet surface transition")
        if stage.climate(12000).hour != 0.:
            push_error("Pinned hour drifted")
        stage.follow_sun()
        if stage.climate(12000).hour != 12.:
            push_error("Could not resume sunlight")
        clock = 1000
    if ms >= 1300 and ms < 1312:
        # A wall on the last row has no visible ground in front of it.
        stage.view = "weather"
        stage.place_actor("window",Vector2i(48,144))
        stage.set_hour(12.)
        stage.set_weather({"rain":1., "wet":0., "cover":0., "snow":0., "wind":0.})
        clock = (ms - 1300)*40
    if ms == 1400:
        stage._grab_light(Vector2(50,17))
        if stage._drag != 0 or not stage._lamp_overrides.source.is_equal_approx(Vector3(48,67,52)):
            push_error("The pointer grabbed off center and the light jumped")
        stage._drag_to(Vector2(57,21))
        if not stage._lamp_overrides.source.is_equal_approx(Vector3(55,67,48)):
            push_error("The light lost its grab offset or original depth")
        stage._grab_light(Vector2(250,142))
        if stage._drag != -1: push_error("Empty space grabbed a light")
        stage.release_light("source")
    if ms >= 1400 and ms <= 1403:
        # Compare the same exposure with and without a halo. In the second
        # pair the lamp is behind an opaque part of the window.
        stage.view = "lit"
        stage.reflections = false
        stage.bounce = 0.
        stage.set_weather({"wet":0.})
        stage.set_surface_light("ground",1.,0.,0.,0.)
        stage.set_light("source", Color.WHITE, 1., 32., float(ms % 2))
        if ms < 1402:
            stage.move_light("source",Vector2(180.5,117),.5)
        else:
            stage.move_light("source",Vector2(36.5,85),4.5)
    stage.wet_pixels_seek(clock)
"""


def plan(root):
    # The first cel has a 10 px aperture. Its twin is opaque.
    shutter = Image.new("RGBA", (64, 24), (216, 216, 216, 255))
    shutter.paste((0, 0, 0, 0), (11, 7, 21, 17))
    # Test the two sides of the actual GPU cutoff in both the artwork and the shadow.
    shutter.paste((40, 250, 160, 127), (14, 7, 19, 17))
    shutter.paste((216, 216, 216, 128), (5, 7, 8, 17))
    shutter.save(root / "shutter.png")
    # A wider action with a different origin and two holds. The fixed mark stays put.
    wide = Image.new("RGBA", (84, 32))
    for i, ink in enumerate(("#901223", "#347afb")):
        wide.paste(ink, (5 + 42 * i, 3, 37 + 42 * i, 27))
        wide.putpixel((21 + 42 * i, 26), (255, 255, 255, 255))
    wide.save(root / "wide.png")
    ramp = Image.new("RGB", (256, 62), (230, 26, 10))
    for x in range(256):
        ramp.putpixel((x, 0), (x, x, x))
    ramp.save(root / "red.png")
    Image.new("RGB", ramp.size, (16, 230, 33)).save(root / "green.png")
    actors = [
        {
            "name": "window",
            "at": [48, 95],
            "ms": [65, 90],
            "initial": "idle",
            "clips": {
                "idle": {"source": "shutter.png", "cell": [32, 24]},
                "strike": {"source": "wide.png", "cell": [42, 32], "pivot": [21, 27], "loop": False},
            },
        }
    ]
    for i, side in enumerate((16, 32, 64)):
        # Solid registration marks of three pitches, including flip and a noncentral pivot.
        mark = Image.new("RGBA", (side, side))
        mark.paste((21 + side, 30 + side, 51 + side, 255), (1, 1, side // 3, side))
        mark.putpixel((side - 1, 2), (255, 255, 255, 255))
        filename = f"sample{side}.png"
        mark.save(root / filename)
        actors.append(
            {
                "name": f"test{side}",
                "source": filename,
                "at": [85 + i * 34, 97],
                "pivot": [side // 3, side],
                "flip": i == 1,
            }
        )
    return {
        "size": list(SIZE),
        "horizon": 62,
        "hour": 0,
        "cycle_ms": 24000,
        "keys": [{"ms": 0, "hour": 0}, {"ms": 12000, "hour": 12}],
        "mist": 0,
        "view": "paint",
        "wet": 1,
        "backdrop": "red.png",
        "day_backdrop": "green.png",
        "ground": {"color": "#999999"},
        "lights": [
            {"name": "source", "at": [48, 67], "height": 52, "color": "#ffffff", "power": 3, "range": 310}
        ],
        "actors": actors,
        "platforms": [{"name": "shelter", "at": [220, 112], "size": [52, 6, 34], "lift": 44}],
    }


def verify(source, shots, layout, steps):
    def shot(ms):
        return Image.open(shots / f"{steps.index(ms):04d}.png").convert("RGBA")

    def same(a, b, message):
        diff = ImageChops.difference(a, b)
        if any(value[1] for value in diff.getextrema()):
            diff.convert("RGB").save(shots / "difference.png")
            raise ValueError(f"{message} {diff.getextrema()}")

    def check(predicate, message):
        if not predicate:
            raise ValueError(message)

    scene = json.loads((source / "stage.json").read_text())
    atlas = Image.open(source / "paint.png")
    for ms in steps[:5]:
        same(shot(ms), layout(scene, atlas, ms), f"Native registration at {ms} ms")
    check(shot(64).getpixel((48, 82)) != shot(65).getpixel((48, 82)), "Frame change missed")
    check(shot(0).getpixel((48, 82))[:3] == (153, 153, 153), "Alpha 127 covered the floor")
    check(shot(0).getpixel((38, 82))[:3] == (216, 216, 216), "Alpha 128 lost its ink")
    for ms in (0, 300, 600):
        last = len(steps) - 1 - steps[::-1].index(ms)
        other = Image.open(shots / f"{last:04d}.png").convert("RGBA")
        same(shot(ms), other, f"Non-deterministic seek at {ms} ms")
    hole = (48, 105)
    solid = (34, 105)
    check(shot(300).getpixel(hole)[0] == 255, "An open cell obscured the lamp")
    check(shot(300).getpixel(solid)[0] == 0, "Opaque cells failed to shade the tiles")
    check(shot(301).getpixel(solid)[0] == 255, "Shadow switch did not release tiles")
    check(shot(302).getpixel(hole)[0] == 0, "The shadow did not follow the lamp")
    red = shot(400).getpixel((13, 69))
    green = shot(401).getpixel((13, 69))
    check(red[0] > red[1] * 2 and green[1] > green[0] * 2, f"No diffuse transfer {red}, {green}")
    check(
        shot(410).convert("RGB").getbbox() and not shot(411).convert("RGB").getbbox(), "Reflection toggle"
    )
    check(
        shot(420).getpixel((220, 94))[2] == 0 and shot(420).getpixel((178, 94))[2] > 180,
        "Wetness under shelter",
    )
    check(
        shot(421).getpixel((220, 94))[0] == 0 and shot(421).getpixel((178, 94))[0] > 150,
        "Snow under shelter",
    )
    for t, text in [(501, "Light transfer"), (502, "Actor placement")]:
        check(shot(t).tobytes() != shot(500).tobytes(), text)
    check(shot(602).tobytes() != shot(600).tobytes(), "Static precipitation")
    mark = next(f for f in scene["surfaces"] if f["name"] == "test16")
    mark["flip"] = True
    mark["left"] += 2 * mark["pivot"][0] - mark["cell"][0]
    same(shot(1200), layout(scene, atlas, 0), "Noncentral pivot moved when flipped")
    mark["left"] -= 2 * mark["pivot"][0] - mark["cell"][0]
    mark["flip"] = False
    for t, channel in ((1201, 0), (1202, 2)):
        # The near edge below the shutter is in shadow. Sample through its hole.
        c = shot(t).getpixel(hole)
        check(c[channel] > c[2 - channel] * 2, f"Light color did not change at {t} ms: {c}")
        check(c[channel] > 2 * shot(t).getpixel((48, 96))[channel], "Direct color leaked into the shadow")
    check(shot(1203).getpixel(solid)[0] == 255, "An extinguished lamp cast a shadow")
    check(108 <= shot(1204).getpixel((17, 82))[2] <= 124, "Surface transition lost its independent clock")
    check(shot(1204).getpixel((178, 94))[2] == 0, "Wind failed to shift the sheltered region")
    drops = [shot(t).convert("RGB") for t in range(1300, 1312)]
    for label, box in (("near wall", (33, 121, 63, 143)), ("last row", (0, 143, 256, 144))):
        samples = [rain.crop(box) for rain in drops]
        visible = sum(sample.getbbox() is not None for sample in samples)
        check(visible >= 6, f"Rain cut off at {label} ({visible} frames)")
        check(len({sample.tobytes() for sample in samples}) >= 6, f"Rain stuck at {label}")
    halo = ImageChops.difference(shot(1400), shot(1401))
    for y in (112, 120):
        check(min(halo.getpixel((180, y))[:3]) > 25, f"Halo cut off at row {y}")
    same(shot(1402), shot(1403), "Light halo leaked through an opaque wall")
    actor = next(f for f in scene["surfaces"] if f["name"] == "window")
    actor.update(initial="strike", loop=False)
    for tick in (700, 764, 765, 854, 855, 1000):
        same(shot(tick), layout(scene, atlas, tick - 700), f"Registered clip at {tick}")
        check(shot(tick).getpixel((48, 94))[:3] == (255, 255, 255), "Clip pivot moved")
    check(shot(764).getpixel((48, 90)) != shot(765).getpixel((48, 90)), "Clip hold changed")
    check(shot(765).getpixel((48, 90)) == shot(1000).getpixel((48, 90)), "One-shot restarted")
    check(shot(1100).getpixel(hole)[0] == 0, "Opening did not close in the new shadow")
    check(shot(1101).tobytes() != shot(410).tobytes(), "Reflection still shows previous action")
    check(shot(1102).tobytes() != shot(400).tobytes(), "Indirect pass still shows previous action")
    return {
        "snapshots": len(steps),
        "paint_matches": 5,
        "clip_matches": 6,
        "repeat_matches": 3,
        "bounce_rgb": [red[:3], green[:3]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--program",
        type=Path,
        default=ROOT / "skills/pixel/scripts",
        help="Standalone program directory or installed skill's scripts directory",
    )
    parser.add_argument("--bin")
    parser.add_argument(
        "--mac", action="store_true", help="Also export the actual stage and capture the macOS launch"
    )
    parser.add_argument("-o", "--out", type=Path, required=True)
    opt = parser.parse_args()
    sys.path.insert(0, str(opt.program.resolve()))
    from wet_pixels import stage, godot
    from wet_pixels.install import install
    from wet_pixels.stage_preview import layout

    root = opt.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    project = root / "meter"
    stage.build(plan(root), project, root=root)
    install(project)
    (project / "probe.gd").write_text(BRIDGE, encoding="utf-8")
    (project / "probe.tscn").write_text(
        "[gd_scene load_steps=3 format=3]\n"
        '[ext_resource type="Script" path="res://probe.gd" id="1"]\n'
        '[ext_resource type="PackedScene" path="res://stage.tscn" id="2"]\n'
        '[node name="Probe" type="Node3D"]\nscript = ExtResource("1")\n'
        '[node name="Stage" parent="." instance=ExtResource("2")]\n',
        encoding="utf-8",
    )
    shots = root / "shots"
    result = godot.capture(
        project, shots, scene="probe.tscn", times=STEPS, import_first=True, executable=opt.bin
    )
    report = verify(project, shots, layout, STEPS)
    report.update(engine=result["engine"], gpu=result["gpu"], renderer=result["renderer"])
    if opt.mac:
        from mac_stage import Stage, DEFAULT_TEMPLATES, build, launch

        local = root / "mac"
        local.mkdir()
        release = Stage(SIZE)
        archive = build(project, local, opt.bin, DEFAULT_TEMPLATES, release)
        frames = launch(archive, local, 12, release)
        atlas = Image.open(project / "paint.png")
        scene = json.loads((project / "stage.json").read_text())
        expected = {layout(scene, atlas, t).convert("RGB").tobytes() for t in (0, 65)}
        images = sorted(frames.glob("frame*.png"))
        decoded = {Image.open(s).convert("RGB").tobytes() for s in images}
        if decoded != expected:
            raise ValueError(f"Packaged stage did not render both registered cels exactly. See {frames}")
        report["packaged_matches"] = len(images)
    (root / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()

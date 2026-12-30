#!/usr/bin/env python3
"""Verify exact storage, pose selection and alignment of existing drawings in the native renderer."""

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
    var index := i % 9
    var clip := "walk" if index else "idle"
    var reverse := i%18 >= 9
    var frame := maxi(0,index-1)
    if not stage.play_actor("courier",clip): push_error("Could not switch actions")
    var start := frame * 65 + 5 * frame * (frame-1)
    if frame > 0:
        stage.pose_actor("courier",start-1)
        if stage.actor_pose("courier").frame != frame-1: push_error("Early change at %d" % i)
    stage.pose_actor("courier",start)
    if not stage.recipe.has("faces"): stage.flip_actor("courier",reverse)
    stage.view = ["paint","normals","shadow","lit"][int(i/18)]
    stage.wet_pixels_seek(5600)
    var pose: Dictionary = stage.actor_pose("courier")
    if pose.frame != frame or pose.clip != clip: push_error("Wrong cel at %d" % i)
    if pose.pivot != Vector3(40,54,0): push_error("Pivot moved at %d" % i)
    if (pose.events == ["plant"]) != (index in [1,5]): push_error("Wrong event at %d" % i)
    if not pose.sockets.has("hand") or pose.contacts.is_empty(): push_error("Missing marks")
    for y in range(32,54):
        var hit: Dictionary = stage.explain(Vector2(40,y))
        if hit.get("actor") == "courier":
            if int(hit.pose) != index or hit.cell != hit.source: push_error("Wrong source at %d" % i)
            return
    push_error("No painted courier in the center column at %d" % i)
"""


def build(root, mode):
    from wet_pixels import stage

    actor = {
        "name": "courier",
        "clips": {"idle": {"source": "idle"}, "walk": {"source": "layers"}},
        "at": [40, 54],
        "compose": "never" if mode == "bank" else "require",
    }
    plan = {
        "size": [80, 68],
        "horizon": 28,
        "actors": [actor],
        "ranks": mode == "rank",
        "lights": [{"at": [17, 47], "height": 26, "range": 85, "color": "#ffa558"}],
    }
    folder = root / mode
    stage.build(plan, folder, root=root)
    (folder / "meter.gd").write_text(METER, encoding="utf-8")
    (folder / "meter.tscn").write_text(SCENE, encoding="utf-8")
    return folder


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples.first_room import courier
        from wet_pixels import Drawing, godot, stage_preview
        from wet_pixels.vault import read_json, write_json

        courier(root / "idle", False)
        courier(root / "walk", True)
        drawing = Drawing.load(root / "walk")
        # Partition the example cel for this test only. Its decoded pixels must stay identical.
        upper = drawing.add_layer("upper")
        for i, image in enumerate(drawing.layers[0].images):
            drawing.frames[i].ms = 65 + 10 * i
            rect = (0, 0, image.width, 14)
            upper.images[i].paste(image.crop(rect), rect)
            image.paste((0, 0, 0, 0), rect)
        drawing.save(root / "layers")
        projects = {mode: build(root, mode) for mode in ("bank", "parts", "rank")}
        reference = []
        patches = []
        comparisons = []
        for mode, folder in projects.items():
            face = read_json(folder / "stage.json")["surfaces"][2]
            with Image.open(folder / "paint.png") as atlas:
                for i, frame in enumerate(face["frames"]):
                    image = stage_preview.texture(face, frame, atlas)
                    if mode == "bank":
                        reference.append(image.tobytes())
                        patches.append(frame["patches"])
                    else:
                        check(image.tobytes() == reference[i], f"Decoded cel {i} differs")
                        check(frame["patches"] == patches[i], f"Light samples changed for cel {i}")
            if not args.graphics:
                continue
            indices = [i for i in range(72) if mode != "rank" or i % 18 < 9]
            capture = godot.capture(
                folder,
                out / mode,
                scene="meter.tscn",
                times=indices,
                executable=args.bin,
                import_first=True,
            )
            if mode == "bank":
                continue
            for shot in capture["shots"]:
                i = shot["ms"]
                with (
                    Image.open(out / mode / shot["file"]) as a,
                    Image.open(out / "bank" / f"{i:04d}.png") as b,
                ):
                    diff = ImageChops.difference(a.convert("RGB"), b.convert("RGB"))
                    maximum = max(ch[1] for ch in diff.getextrema())
                    comparisons.append({"cel": i, "mode": mode, "max": maximum})
                    check(maximum <= int(i >= 54), f"{mode} native frame {i} differs by {maximum}")
        report = {"cels": len(reference), "native": comparisons}
        write_json(out / "comparison.json", report)
        print(f"Matched {len(reference)} authored cels and patch sets, compared {len(comparisons)} frames")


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

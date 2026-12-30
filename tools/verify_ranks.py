#!/usr/bin/env python3
"""Verify overlapping ranks against a full redraw of independently decoded address pages."""

import argparse
from itertools import accumulate
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

if __package__:
    from .bench_stage import rank_fixture
    from .verify_light import SCENE, check, program_directory
else:
    from bench_stage import rank_fixture
    from verify_light import SCENE, check, program_directory

ROOT = Path(__file__).resolve().parents[1]
LABELS = ("direct", "lit", "shadow", "reflection", "weather", "snow", "paint", "normals")
METER = """extends Node3D

func wet_pixels_seek(i: int) -> void:
    $Stage.set_process(false)
    $Stage.defer_updates = true
    $Stage.view = ["lit","lit","shadow","reflection","weather","lit","paint","normals"][i]
    $Stage.bounce = 0. if i == 0 else 1.
    $Stage.set_weather({"rain":0. if i==5 else .34,"snow":.65 if i==5 else 0.,"cover":.7 if i==5 else 0.})
    $Stage.wet_pixels_seek(5600)
"""


def frame_error(before, after):
    """Peak channel error per pixel. The mean and percentile include identical pixels."""
    check(before.size == after.size, "Rank frame sizes differ")
    r, g, b = ImageChops.difference(before.convert("RGB"), after.convert("RGB")).split()
    peaks = ImageChops.lighter(r, ImageChops.lighter(g, b))
    histogram = peaks.histogram()
    count = before.width * before.height
    changed = count - histogram[0]
    return {
        "changed": changed,
        "fraction": changed / count,
        "mean": sum(i * n for i, n in enumerate(histogram)) / count,
        "p99": next(i for i, n in enumerate(accumulate(histogram)) if n >= ceil(count * 0.99)),
        "max": peaks.getextrema()[1],
    }


def compare(root, plan, out, engine):
    from wet_pixels import godot, stage
    from wet_pixels.vault import write_json

    baseline = None
    results = {}
    for label, columns in (("separate", 0), ("ranked", None), ("columns-2", 2), ("columns-4", 4)):
        atlas = stage.Atlas()
        scene = stage.prepare({**plan, "ranks": label != "separate"}, root, atlas)
        if label != "separate":
            check(len(scene["faces"]) == 6, "Expected four ranks and two fixed surfaces")
            for rank in scene["faces"]:
                if "members" in rank:
                    check(rank["columns"] == 8, "Unexpected default column count")
                    if columns:
                        rank["columns"] = columns
        project = root / label
        project.mkdir()
        stage.sample(atlas, scene)
        scene["atlas"] = list(atlas.write(project))
        stage._project(project, scene)
        (project / "meter.gd").write_text(METER, encoding="utf-8")
        (project / "meter.tscn").write_text(SCENE, encoding="utf-8")
        shots = out / label
        indices = [1] if columns else list(range(len(LABELS)))
        capture = godot.capture(
            project, shots, scene="meter.tscn", times=indices, executable=engine, import_first=True
        )
        files = {LABELS[s["ms"]]: shots / s["file"] for s in capture["shots"]}
        if baseline is None:
            baseline = files
            continue
        results[label] = {}
        for key, path in files.items():
            with Image.open(baseline[key]) as a, Image.open(path) as b:
                results[label][key] = frame_error(a, b)
        print(label, results[label]["lit"])
    write_json(out / "comparison.json", results)
    return results["ranked"]


def graphics(root, out, engine):
    root.mkdir()
    out.mkdir()
    plan = rank_fixture(root, 30, mirrored=True)
    result = compare(root, plan, out, engine)
    check(result["paint"]["max"] == 0, "Ranked paint differs")
    check(result["direct"]["fraction"] <= 0.0002, f"Direct light differs: {result['direct']}")
    check(result["lit"]["mean"] <= 1 and result["lit"]["p99"] <= 4, f"Bounce differs: {result['lit']}")


def cells(project, scene, out):
    from wet_pixels import stage_parts

    with (
        Image.open(project / "paint.png") as atlas,
        Image.open(project / "ident.png") as ident,
        (out / "cells.rgba").open("xb") as file,
    ):
        for rank in scene["faces"]:
            for i in rank.get("members", ()):
                actor = scene["surfaces"][i]
                for j in range(len(actor["frames"])):
                    image = stage_parts.page(actor, j, atlas, ident)
                    if actor["flip"]:
                        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                    file.write(image.tobytes())


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        scratch = Path(work).resolve()
        sys.path.insert(0, str(program_directory(args.program.resolve(), scratch)))
        from wet_pixels import Drawing, godot, stage
        from wet_pixels.vault import read_json, write_json

        project = scratch / "game"
        plan = rank_fixture(scratch, 120, mirrored=True)
        # A transparent pixel in a later instance must not claim the same atlas address behind it.
        plan["actors"][8]["at"][0] = 29
        off_center = Drawing.load(scratch / "two-part")
        off_center.pivot = 13, 29
        off_center.save(scratch / "off-center")
        plan["actors"][3].update(source="off-center", wind={"signed": False, "response_ms": 0})
        report = stage.build(plan, project, root=scratch)
        write_json(out / "build.json", report)
        scene = read_json(project / "stage.json")
        check(len(scene["faces"]) == 6 and len(scene["surfaces"]) == 122, "Expected four ranks")
        check(
            scene["surfaces"][6]["score"]["parts"] == scene["surfaces"][10]["score"]["parts"],
            "Repeated members should share atlas and identity rectangles",
        )
        cells(project, scene, out)
        env = godot._isolated(scratch / "profile")
        cmd = [godot._engine(args.bin, env), "--headless", "--path", project]
        probe = Path(__file__).with_name("probe_ranks.gd").resolve()
        tasks = [("import", ["--import"]), ("probe", ["--quit-after", "30", "--script", probe, "--", out])]
        for label, flags in tasks:
            log = godot._run([*cmd, *flags], env)
            (out / (label + ".log")).write_text(log, encoding="utf-8")
            godot._errors(log)
        check("Matched 1000" in log, "The redraw probe did not finish")
        check("two spares" in log, "The runtime API probe did not finish")
        check(log.count('"rank": false') == 1, "Expected exactly one warning for exhausted spares")
        print(log.strip())
        if args.graphics:
            graphics(scratch / "graphics", out / "graphics", args.bin)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT, help="Checkout or standalone program ZIP")
    parser.add_argument("--bin", help="Godot 4.8 stable executable")
    parser.add_argument("--graphics", action="store_true", help="Compare native ranked and separate frames")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

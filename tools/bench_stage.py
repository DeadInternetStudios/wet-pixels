#!/usr/bin/env python3
"""Measure a fixed wet stage with K independent worlds and a synchronized readback."""

from __future__ import annotations

import argparse
import json
import math
import platform
import sys
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops

if __package__:
    from .verify_light import SCENE, program_directory
else:
    from verify_light import SCENE, program_directory

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (2, 4, 6, 8, 10, 12)

# The parent viewport contains copy one. Reading it back also waits for its nested viewports.
METER = """extends Node3D
const Scene = preload("res://stage.tscn")
const Counts = @COUNTS@
const Moving = @MOVING@
var copies: Array[SubViewport] = []

func _ready() -> void:
    for i in range(Counts.max() - 1):
        var view := SubViewport.new()
        view.size = get_viewport().size
        view.own_world_3d = true
        view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
        add_child(view)
        view.add_child(Scene.instantiate())
        copies.append(view)

func wet_pixels_seek(ms: int) -> void:
    var parent := get_viewport()
    var samples := {}
    var cpu := []
    var uploads := 0
    $Stage.wet_pixels_seek(ms)
    if Moving:
        for view in copies:
            view.render_target_update_mode = SubViewport.UPDATE_DISABLED
            for cache in view.find_children("*", "SubViewport", true, false):
                cache.render_target_update_mode = SubViewport.UPDATE_DISABLED
        for i in 630:
            if i == 30: uploads = $Stage._composer.uploads
            var start := Time.get_ticks_usec()
            $Stage.advance(1./60.)
            var elapsed := Time.get_ticks_usec() - start
            if i >= 30: cpu.append(elapsed / 1000.)
            RenderingServer.force_draw(false)
            parent.get_texture().get_image()
        uploads = $Stage._composer.uploads - uploads
        $Stage.wet_pixels_seek(ms)
    for view in copies:
        view.get_child(0).call(&"wet_pixels_seek", ms)
    for k in Counts:
        for i in copies.size():
            var mode := SubViewport.UPDATE_ALWAYS if i + 1 < k else SubViewport.UPDATE_DISABLED
            copies[i].render_target_update_mode = mode
            for cache in copies[i].find_children("*", "SubViewport", true, false):
                cache.render_target_update_mode = mode
        var times := []
        for i in range(@FRAMES@ + 3):
            if Moving:
                var tick := ms + roundi((i+1) * 1000./60.)
                $Stage.wet_pixels_seek(tick)
                for j in range(k - 1):
                    copies[j].get_child(0).call(&"wet_pixels_seek", tick)
            var start := Time.get_ticks_usec()
            RenderingServer.force_draw(false)
            var image := parent.get_texture().get_image()
            var elapsed := Time.get_ticks_usec() - start
            if image == null or image.get_size() != parent.size:
                push_error("No native viewport readback")
                return
            if i >= 3:
                times.append(elapsed / 1000.)
        # Check outside the timed interval. A camera with a pending transform can render a blank world.
        var expected := parent.get_texture().get_image().get_data()
        for i in range(k - 1):
            if copies[i].get_texture().get_image().get_data() != expected:
                push_error("Benchmark copies rendered different frames")
                return
        samples[k] = times
    var report := FileAccess.open("res://samples.json", FileAccess.WRITE)
    report.store_string(JSON.stringify({"samples": samples, "cpu_samples":cpu, "uploads":uploads,
        "driver": RenderingServer.get_video_adapter_api_version()}))
    report.close()
"""


def cpu_summary(samples):
    """Include every stage advance, even when no part changes during a hold."""
    if len(samples) != 600 or any(t < 0 or not math.isfinite(t) for t in samples):
        raise ValueError("Expected 600 nonnegative, finite stage update samples")
    return {
        "mean_ms": mean(samples),
        "median_ms": median(samples),
        "p99_ms": sorted(samples)[math.ceil(len(samples) * 0.99) - 1],
        "max_ms": max(samples),
    }


def slope_ms(samples):
    """Fit the median elapsed milliseconds against the number of copies, with a free intercept."""
    if len(samples) < 2:
        raise ValueError("Measure at least two different copy counts")
    if any(not values or any(t < 0 or not math.isfinite(t) for t in values) for values in samples.values()):
        raise ValueError("Use finite, nonnegative timings at each copy count")
    center = mean(samples)
    return sum((k - center) * median(v) for k, v in samples.items()) / sum(
        (k - center) ** 2 for k in samples
    )


def difference(before, after):
    """Compare RGB levels. Only changed pixels contribute to the mean."""
    if before.size != after.size:
        raise ValueError("Compare captures of the same size")
    r, g, b = ImageChops.difference(before.convert("RGB"), after.convert("RGB")).split()
    peaks = ImageChops.lighter(r, ImageChops.lighter(g, b))
    histogram = peaks.histogram()
    changed = sum(histogram[1:])
    total = sum(level * count for level, count in enumerate(histogram))
    return {"changed": changed, "maximum": peaks.getextrema()[1], "mean": total / changed if changed else 0}


def fixture(plants):
    """Reuse the unmodified one-cel maple in staggered rows over reflective ground."""
    actors = []
    for i in range(plants):
        row, column = divmod(i, 10)
        actors.append(
            {
                "name": f"plant-{i}",
                "source": "maple-source",
                "at": [36 + 48 * column + 12 * (row % 2), 145 + 32 * row],
                "material": "wood",
            }
        )
    return {
        "size": [480, 270],
        "horizon": 120,
        "actors": actors,
        "interactive": False,
        "lights": [
            {"at": [60 + i * 120, 190], "color": color, "height": 45, "range": 125, "power": 2.4}
            for i, color in enumerate(("#ffac54", "#86bdff") * 2)
        ],
        "environment": {"bounces": 2, "sky_occlusion": 0.55},
        "hour": 18.5,
        "rain": 0.34,
        "wet": 1,
    }


def rank_fixture(root, plants, *, mirrored=False):
    """Two solid test masks, staggered holds and four depth rows. No external drawings required."""
    from wet_pixels import Drawing
    from wet_pixels.vault import write_json

    test = Drawing(20, 29, pivot=(10, 29))
    test.cel().image.paste((116, 87, 50, 255), (8, 12, 10, 29))
    test.add_layer("top", "paint").images[0].paste((90, 133, 65, 255), (4, 6, 16, 18))
    test.save(root / "two-part")
    offsets = [(n, int(abs(n) == 3)) for n in (0, 1, 2, 3, 2, 1, 0, -1, -2, -3, -2, -1)]
    write_json(root / "motion.json", {"tracks": {"top": offsets}, "levels": 3})
    plan = fixture(0)
    plan.update(ranks=True, wind=1)
    for i in range(plants):
        column, row = divmod(i, 4)
        count = (plants + 3 - row) // 4
        x = (2 * column + 1) * 240 // count
        plan["actors"].append(
            {
                "name": f"plant-{i}",
                "at": [x, 145 + row * 32],
                "source": "two-part",
                "motion": "motion.json",
                "material": "wood",
                "offset_ms": (i * 43) % 1320,
                "ms": 110,
                "flip": mirrored and bool((column + row) % 2),
            }
        )
    return plan


def run(args):
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(args.program.resolve(), root)), str(ROOT)]
        from examples.wharf import maple
        from wet_pixels import godot, stage
        from wet_pixels.install import install
        from wet_pixels.vault import read_json, write_json

        out = args.out.resolve()
        out.mkdir(parents=True, exist_ok=False)
        plan = args.plan.resolve() if args.plan else root / "plan.json"
        if args.ranks is not None:
            if not 1 <= args.ranks <= 512:
                raise ValueError("Use 1 to 512 members with --ranks")
            write_json(plan, rank_fixture(root, args.ranks))
        elif not args.plan:
            maple(root)
            write_json(plan, fixture(args.plants))
        game = root / "game"
        build = stage.build(plan, game)
        # Measure the selected program's current runtime even with a legacy input plan.
        install(game)
        script = METER.replace("@COUNTS@", str(list(COUNTS))).replace("@FRAMES@", str(args.frames))
        script = script.replace("@MOVING@", "true" if args.ranks else "false")
        (game / "meter.gd").write_text(script, encoding="utf-8")
        (game / "meter.tscn").write_text(SCENE, encoding="utf-8")
        capture = godot.capture(
            game,
            out / "shots",
            scene="meter.tscn",
            times=[args.ms],
            executable=args.bin,
            import_first=True,
        )
        data = read_json(game / "samples.json")
        samples = {int(k): values for k, values in data["samples"].items()}
        if sorted(samples) != list(COUNTS) or any(len(v) != args.frames for v in samples.values()):
            raise ValueError("Incomplete synchronized timings")
        report = {
            **capture,
            **data,
            "platform": platform.platform(),
            "plan": read_json(plan),
            "method": "Median draw and readback per K, 3 warm-ups, least-squares slope with intercept",
            "ms_per_copy": slope_ms(samples),
        }
        if args.ranks:
            report["method"] += ", advance at 60 Hz before each timed draw"
            report["cpu_method"] = "Time.get_ticks_usec around advance, 30 warm-ups, readback outside"
            report["cpu"] = cpu_summary(data["cpu_samples"])
            report["ranks"] = build["ranks"]
            if not data["uploads"]:
                raise ValueError("No dirty rank pages during the CPU trial")
        if args.before:
            before = args.before.resolve()
            old = read_json(before / "result.json")
            for key in ("engine", "renderer", "gpu", "driver", "size", "shots", "plan", "method"):
                if old[key] != report[key]:
                    raise ValueError(f"Different {key} in reference run")
            if old["ms_per_copy"] <= 0 or report["ms_per_copy"] <= 0:
                raise ValueError("Timing slope is not positive, repeat on an idle machine")
            with (
                Image.open(before / "shots/0000.png") as original,
                Image.open(out / "shots/0000.png") as new,
            ):
                report["difference"] = difference(original, new)
            report["reduction_percent"] = 100 * (1 - report["ms_per_copy"] / old["ms_per_copy"])
        write_json(out / "result.json", report)
        quiet = ("plan", "samples", "cpu_samples")
        print(json.dumps({k: v for k, v in report.items() if k not in quiet}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT, help="Checkout or standalone program ZIP")
    parser.add_argument("--bin", help="Godot 4.8 stable executable")
    scene = parser.add_mutually_exclusive_group()
    scene.add_argument("--plants", type=int, default=30, choices=range(1, 31))
    scene.add_argument("--ranks", type=int, help="Moving two-part members in four ranks, 1 to 512")
    scene.add_argument("--plan", type=Path, help="Use a local stage plan instead of the standard load")
    parser.add_argument("--ms", type=int, default=5600)
    parser.add_argument("--frames", type=int, default=9, choices=range(1, 31))
    parser.add_argument("--before", type=Path, help="Reference output for speed and RGB comparisons")
    parser.add_argument("-o", "--out", type=Path, required=True)
    try:
        run(parser.parse_args())
    except (ValueError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")

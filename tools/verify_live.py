#!/usr/bin/env python3
"""Measure a real save through the live watcher, compilation and the first rendered frame."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import random
import shutil
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from PIL import Image, ImageChops

if __package__:
    from .verify_light import check, program_directory
else:
    from verify_light import check, program_directory

ROOT = Path(__file__).resolve().parents[1]
METER = """extends SceneTree
var live
var view := SubViewport.new()
var observed := -1

func _initialize() -> void:
    begin.call_deferred()

func begin() -> void:
    live = load("res://addons/wet_pixels/live.tscn").instantiate()
    view.size = Vector2i(160,96)
    view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
    root.add_child(view)
    view.add_child(live)
    RenderingServer.frame_post_draw.connect(record)

func _process(_delta: float) -> bool:
    # macOS can suppress draws for fully hidden windows. Submit the pending viewport explicitly.
    if live and live.generation != observed and live.stage:
        RenderingServer.force_draw(false)
    return FileAccess.file_exists("res://stop")

func record() -> void:
    if live.generation == observed or not live.stage: return
    observed = live.generation
    var image := view.get_texture().get_image()
    var name := "res://frame-%04d" % observed
    image.save_png(name + ".png")
    var ready := FileAccess.open(name+".txt",FileAccess.WRITE)
    ready.store_string(str(observed))
"""


def _measure(process, bench, watch, settings, out):
    from wet_pixels.vault import write_json

    project = bench.project
    next_poll = time.perf_counter() + 0.15
    rng = random.Random(480270)
    times = []

    def step():
        nonlocal next_poll
        if process.poll() is not None:
            raise ValueError(f"Viewer exited ({process.returncode})")
        if time.perf_counter() >= next_poll:
            bench.poll(watch)
            next_poll = time.perf_counter() + 0.15
        time.sleep(0.002)

    def shown(generation):
        path = project / f"frame-{generation:04d}.txt"
        deadline = time.perf_counter() + 30
        while not path.exists():
            if time.perf_counter() >= deadline:
                raise ValueError(f"Missing frame {generation}")
            step()
        elapsed = time.perf_counter()
        shutil.copyfile(path.with_suffix(".png"), out / path.with_suffix(".png").name)
        return elapsed

    shown(1)
    for i in range(20):
        # Vary the edit's phase relative to both polling clocks.
        start = time.perf_counter() + rng.uniform(0.002, 0.149)
        while time.perf_counter() < start:
            step()
        settings["hour"] = 0 if i % 2 == 0 else 12
        write_json(bench.plan, settings)
        saved = time.perf_counter()
        times.append(round((shown(2 + i) - saved) * 1000, 3))
    bench.plan.write_text("{", encoding="utf-8")
    shown(22)
    check((project / "error.txt").exists(), "A broken plan did not surface a diagnostic")
    write_json(bench.plan, settings)
    shown(23)
    (project / "reload.request").touch()
    shown(24)
    return times


def _compare(out):
    def frame(i):
        with Image.open(out / f"frame-{i:04d}.png") as source:
            return source.convert("RGB")

    night, day, error = frame(2), frame(21), frame(22)
    check(night.size == (160, 96), "Viewport is not at native pitch")
    check(ImageChops.difference(night, day).getbbox(), "A successful save did not update the screen")
    check(ImageChops.difference(error, day).getbbox(), "Missing error overlay")
    # Artwork below the message must be the same frame and must still be visible.
    check(
        error.crop((0, 72, 160, 96)).tobytes() == day.crop((0, 72, 160, 96)).tobytes(),
        "The last good picture was lost during an error",
    )
    for i in (23, 24):
        check(day.tobytes() == frame(i).tobytes(), "Failed to recover the previous picture")


def run(options):
    out = options.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as work:
        root = Path(work).resolve()
        sys.path[:0] = [str(program_directory(options.program.resolve(), root)), str(ROOT / "examples")]
        from first_room import make_plan
        from wet_pixels import godot
        from wet_pixels.live import Live
        from wet_pixels.live_watch import Watch
        from wet_pixels.vault import write_json

        source = root / "sample"
        source.mkdir()
        plan = source / "room.json"
        settings = make_plan(source)
        if options.composed:
            tree = next(a for a in settings["actors"] if a["name"] == "maple")
            tree.update(source="maple-source", motion="maple-motion.json", ms=110, compose="require")
        write_json(plan, settings)
        project = root / "project"
        bench = Live(plan, project, at=5600, view="paint")
        watch = Watch(plan)
        watch.changed()
        bench.start()
        env = godot._isolated(root / "profile")
        engine = godot._engine(options.bin, env)
        cmd = [engine, "--headless", "--path", project]
        probe = Path(__file__).with_name("probe_live.gd").resolve()
        for label, flags in [
            ("import", ["--import"]),
            ("reload", ["--quit-after", "30", "--script", probe]),
        ]:
            log = godot._run([*cmd, *flags], env)
            (out / (label + ".log")).write_text(log, encoding="utf-8")
            godot._errors(log)
        check("LIVE CHECK 100" in log, "Reload probe did not finish")
        hit = json.loads((project / "pick.json").read_text(encoding="utf-8"))
        detail = bench.inspect(hit)
        check("maple" in detail and "pose 14" in detail, "Click did not resolve to the displayed pose")
        (out / "picked.txt").write_text(detail, encoding="utf-8")
        (project / "pick.json").unlink()
        write_json(project / "start.json", {"at": 5600, "view": "lit"})
        (project / "meter.gd").write_text(METER, encoding="utf-8")
        args = [
            "--path",
            str(project),
            "--audio-driver",
            "Dummy",
            "--log-file",
            str(out / "engine.log"),
            "--resolution",
            "160x96",
            "--quit-after",
            "12000",
            "--script",
            "res://meter.gd",
        ]
        command = godot._background(engine, args, env, out)
        with (out / "process.log").open("w") as stream:
            process = subprocess.Popen(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
            try:
                samples = _measure(process, bench, watch, settings, out)
            finally:
                (project / "stop").touch()
                process.wait(timeout=45)
        for log in out.glob("*.log"):
            godot._errors(log.read_text(encoding="utf-8", errors="replace"))
        driver = (out / "engine.log").read_text(encoding="utf-8", errors="replace").splitlines()[:5]
        median = statistics.median(samples)
        report = {
            "machine": platform.platform(),
            "driver": driver,
            "composed": options.composed,
            "method": "Plan save to frame_post_draw, forced native viewport readback, PNG, 150/100 ms polls",
            "samples_ms": samples,
            "median_ms": median,
        }
        print(json.dumps(report, indent=2))
        write_json(out / "result.json", report)
        _compare(out)
        check(median < 600, "Median save to screen exceeded 600 ms")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin", help="Godot 4.8 stable executable")
    parser.add_argument("--composed", action="store_true")
    parser.add_argument("-o", "--out", type=Path, required=True, help="New evidence directory")
    run(parser.parse_args())

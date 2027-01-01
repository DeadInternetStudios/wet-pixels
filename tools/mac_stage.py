#!/usr/bin/env python3
"""Build a Mac app from a trusted compiled stage and compare live playback to independent seeks."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from zipfile import ZipFile

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import __version__, godot  # noqa: E402

DEFAULT_TEMPLATES = Path.home() / "Library/Application Support/Godot/export_templates/4.8.stable"


@dataclass(frozen=True)
class Stage:
    window: tuple[int, int]
    title: str = "Wet Pixels"
    files: tuple[str, ...] = ("stage.tscn", "stage.json")
    slug: str = "wet-pixels"
    version: str = __version__


def _export_preset(release) -> str:
    preset = Path(__file__).with_name("macos.cfg").read_text(encoding="utf-8")
    for key in ("application/short_version", "application/version"):
        preset, count = re.subn(
            rf'^{key}="[^"\n]*"$',
            lambda _: f'{key}="{release.version}"',
            preset,
            flags=re.MULTILINE,
        )
        if count != 1:
            raise ValueError(f"Expected one {key} in the macOS export preset")
    app_id = "viewer" if release.slug == "wet-pixels" else release.slug.replace("-", "")
    return preset.replace("local.wetpixels.viewer", "local.wetpixels." + app_id)


def build(project, folder, executable, templates, release):
    if not all((project / file).is_file() for file in ("project.godot", *release.files)):
        raise ValueError(f"Provide the compiled {release.title} project folder")
    if folder.is_relative_to(project.resolve()):
        raise ValueError("Build outside the source project")
    source = folder / "source"
    shutil.copytree(project, source, ignore=shutil.ignore_patterns(".godot", "*.uid", "*.import"))
    (source / "export_presets.cfg").write_text(_export_preset(release), encoding="utf-8")
    home = folder / "build-home"
    env = godot._isolated(home)
    binary = godot._engine(executable, env)
    destination = home / "Library/Application Support/Godot/export_templates/4.8.stable"
    destination.mkdir(parents=True)
    for name in ("macos.zip", "version.txt"):
        shutil.copyfile(templates / name, destination / name)
    archive = folder / f"{release.slug}-mac.zip"
    for label, flags in [("import", ["--import"]), ("export", ["--export-release", "macOS", archive])]:
        path = folder / f"{label}.log"
        with path.open("w") as log:
            result = subprocess.run(
                [binary, "--headless", "--path", source, *flags],
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env,
                timeout=300,
            )
        godot._errors(path.read_text())
        result.check_returncode()
        print(label, path, flush=True)
    with ZipFile(archive) as bundle:
        if issue := bundle.testzip():
            raise ValueError(f"Corrupt exported file {issue}")
    return archive


def launch(archive, folder, count, release):
    installed = folder / "installed"
    subprocess.run(["/usr/bin/ditto", "-xk", archive, installed], check=True)
    app = installed / f"{release.title}.app"
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", "--verbose=2", app], check=True)
    home = folder / "launch-home"
    env = godot._isolated(home)
    shots = folder / "shots"
    shots.mkdir()
    print(f"Capturing {count} frames from {app}", flush=True)
    subprocess.run(
        [
            "/usr/bin/open",
            "-Wngj",
            "-a",
            app,
            "--env",
            f"HOME={home}",
            "--env",
            f"CFFIXED_USER_HOME={home}",
            "--stdout",
            folder / "stdout.log",
            "--stderr",
            folder / "stderr.log",
            "--args",
            "--log-file",
            folder / "engine.log",
            "--audio-driver",
            "Dummy",
            "--quit-after",
            str(count),
            "--resolution",
            f"{release.window[0]}x{release.window[1]}",
            "--fixed-fps",
            "25",
            "--write-movie",
            shots / "frame.png",
        ],
        env=env,
        timeout=150 + count,
        check=True,
    )
    for name in ("stdout.log", "stderr.log", "engine.log"):
        godot._errors((folder / name).read_text())
    if len(list(shots.glob("frame*.png"))) != count:
        raise ValueError(f"Wrong number of exported frames. See logs in {folder}")
    return shots


def compare_stage(folder, shots, count, executable):
    """Compare the live Mac viewport with an independent seek at every process tick."""
    # Godot records after _process, before scaling the viewport into the window.
    native_size = tuple(json.loads((folder / "source/stage.json").read_text(encoding="utf-8"))["size"])
    reference = folder / "reference"
    godot.capture(
        folder / "source",
        reference,
        scene="stage.tscn",
        times=[(i + 1) * 40 for i in range(count)],
        executable=executable,
    )
    for i in range(count):
        with Image.open(shots / f"frame{i:08d}.png") as src, Image.open(reference / f"{i:04d}.png") as ref:
            if src.size != native_size or ref.size != native_size:
                raise ValueError(f"Unexpected native resolution at tick {i}: {src.size}, {ref.size}")
            diff = ImageChops.difference(src.convert("RGB"), ref.convert("RGB"))
            if diff.getbbox():
                diff.save(shots / "difference.png")
                raise ValueError(f"Lighting test differs at tick {i}, {diff.getbbox()}. See {shots}")
    print(f"{count}/{count} lit frames match the native viewport, starting at 40 ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="Trusted project from the stage command")
    parser.add_argument("--out", "-o", type=Path, required=True, help="Fresh working directory")
    parser.add_argument("--templates", type=Path, default=DEFAULT_TEMPLATES)
    parser.add_argument("--bin", dest="executable", help="Godot 4.8 stable executable")
    parser.add_argument("--frames", type=int, default=30, help="Number of 40 ms ticks to check")
    args = parser.parse_args()
    if sys.platform != "darwin":
        parser.error("Use a Mac with a local graphics session")
    if not 1 <= args.frames <= 8192:
        parser.error("Use between 1 and 8192 frames")
    try:
        project = args.project.resolve()
        w, h = json.loads((project / "stage.json").read_text(encoding="utf-8"))["size"]
        scale = max(1, min(6, 1152 // w, 720 // h))
        stage = Stage((w * scale, h * scale))
        folder = args.out.resolve()
        folder.mkdir(parents=True)
        archive = build(project, folder, args.executable, args.templates, stage)
        shots = launch(archive, folder, args.frames, stage)
        compare_stage(folder, shots, args.frames, args.executable)
        print(archive)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

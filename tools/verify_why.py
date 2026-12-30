#!/usr/bin/env python3
"""Check planted ink, track and shadow faults on the full-resolution viewer."""

import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__:
    from .verify_light import check, program_directory
else:
    from verify_light import check, program_directory

ROOT = Path(__file__).resolve().parents[1]


def run(options):
    out = options.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as scratch:
        sys.path[:0] = [
            str(program_directory(options.program.resolve(), Path(scratch))),
            str(ROOT / "examples"),
        ]
        from wharf import maple
        from wet_pixels import Drawing, explain
        from wet_pixels.vault import read_json, write_json

        maple(out)
        source = Drawing.load(out / "maple-source")
        source.cel("tips").dot("#cc00aa", (16, 27))
        source.save(out / "changed")
        tracks = read_json(out / "maple-motion.json")
        tracks["tracks"]["tips"][2][0] += 1
        write_json(out / "shift.json", tracks, expected=None)
        plan = {
            "size": [160, 96],
            "wind": 1,
            "hour": 0,
            "rain": 0,
            "wet": 0,
            "mist": 0,
            "actors": [
                {
                    "name": "maple",
                    "source": "changed",
                    "motion": "shift.json",
                    "at": [150, 65],
                    "ms": 110,
                    "material": "wood",
                }
            ],
            "platforms": [{"name": "screen", "at": [121, 71], "size": [5, 42, 1]}],
            "lights": [
                {"name": "flame", "at": [130, 80], "height": 36, "range": 65, "power": 3},
                {"name": "clear", "at": [101, 80], "height": 36, "range": 65, "power": 3},
            ],
        }
        path = out / "plan.json"
        write_json(path, plan, expected=None)
        report = explain.trace(path, 115, 28, ms=5600, executable=options.bin)
        write_json(out / "trace.json", report, expected=None)
        check(
            report["part"] == "tips" and report["source"] == [16, 27] and report["ink"] == "#cc00aa",
            "Wrong ink",
        )
        check(report["offset"] == [3, 0] and report["pose"] == 74, "Wrong track")
        lights = report["light"]["lamps"]
        check(lights["flame"]["blocker"] == "screen-front", "Missed blocker")
        check(lights["clear"]["blocker"] is None, "Blocked the clear ray")
        check(sum(lights["clear"]["energy"]) > 10 * sum(lights["flame"]["energy"]), "Wrong lamp selection")
        check(report["light"]["sun"] == [0, 0, 0], "Sunlight at midnight")
        print(explain.describe(report))
        print("All three planted faults identified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--program", type=Path, default=ROOT)
    parser.add_argument("--bin", help="Godot 4.8 stable executable")
    parser.add_argument("-o", "--out", type=Path, required=True, help="New evidence directory")
    run(parser.parse_args())

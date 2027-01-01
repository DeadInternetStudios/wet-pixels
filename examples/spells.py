#!/usr/bin/env python3
"""Stage all Sprite Fusion effects on the wharf using only the drawings bundled here."""

import argparse
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))

from wet_pixels import files, stage

if __package__:
    from .first_room import make_plan
else:
    from first_room import make_plan


def cues():
    # Keep one clock for the weather and the courier. An explicit loop=False
    # lets a field play for one cycle before the next change of weather.
    effects = []

    def cue(ms, kind, *, mount=None, at=None, scale=0.68, **settings):
        placement = {}
        if mount:
            placement["attach"] = {"actor": "courier"}
            if mount != "pivot":
                placement["attach"].update(socket=mount, depth=2)
        elif at is not None:
            placement["at"] = list(at)
        effects.append(
            dict(name=kind, kind=kind, start_ms=ms, loop=False, scale=scale, **placement, **settings)
        )

    cue(0, "fog", at=(80, 66), scale=1, intensity=0.68)
    cue(0, "fireflies", scale=1)
    cue(500, "falling-leaves", scale=0.9)
    cue(2000, "sparkle", at=(114, 68), lift=19)
    cue(3200, "pickup", mount="hand", to=(28, -13))
    cue(4430, "heal", mount="pivot", variant="mana")
    cue(6100, "rain", duration_ms=4200, scale=0.86)
    cue(6700, "shield", mount="pivot")
    cue(7440, "lightning", at=(59, 76))
    cue(8930, "muzzle-flash", mount="hand", offset=(3, 0))
    cue(9070, "impact", at=(126, 70), lift=9, variant="ricochet")
    cue(9370, "explosion", at=(126, 70), scale=0.76)
    cue(9950, "fire", at=(125, 70), duration_ms=3200)
    cue(10000, "embers", scale=0.84)
    cue(11700, "movement", mount="pivot")
    cue(12300, "slash", mount="hand", offset=(1, -3), scale=0.85)
    cue(12420, "blood", at=(109, 70), lift=16)
    cue(13600, "poison", at=(104, 71))
    cue(15500, "snow", scale=0.9)
    cue(15700, "ice", at=(88, 70), variant="spikes")
    cue(17700, "bubbles", scale=0.85)
    cue(19000, "power-up", mount="pivot")
    cue(20300, "black-hole", at=(120, 71), lift=36)
    cue(21000, "energy", mount="hand", variant="beam", to=(34, -27))
    cue(22800, "holy-light", at=(120, 71))
    return effects


def build(output):
    with files.publish(output) as root:
        plan = make_plan(root, short_awning=True)
        plan.update(rain=0, wet=1, wind=-0.26, vfx=cues())
        path = root / "spells.json"
        path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        stage.build(path, root / "game")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--out", required=True, type=Path)
    try:
        build(parser.parse_args().out)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")

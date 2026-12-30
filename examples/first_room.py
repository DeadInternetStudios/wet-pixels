#!/usr/bin/env python3
"""Build a tiny editable room and a game-owned Godot controller from original pixels."""

import argparse
import json
from pathlib import Path
import shutil
import sys

from PIL import Image, ImageDraw

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))

from wet_pixels import Drawing, Exposure, files, stage, wind

if __package__:
    from .wharf import maple, shelter
else:
    from wharf import maple, shelter

INK = {
    "k": "#202237",
    "b": "#38435e",
    "t": "#6eb0b5",
    "c": "#bc5734",
    "o": "#f69536",
    "y": "#ffe383",
    "w": "#fff9db",
}
COAT = (
    ".....kkkkkk.....",
    "....kcyyyook....",
    "...kcoooooook...",
    "...kcookkkkkkk..",
    "..kccokbkkkkbk..",
    "..kccokkkktktk..",
    "..kccokkkkwkwk..",
    "...kcckbbbbbk...",
    "....kktwtttk....",
    "...kcooooyokk...",
    "..kkcocookoookk.",
    "..kbkccookkoybk.",
    "..kbkcooookkkk..",
    "...kccooyook....",
    "..kccooooook....",
    "..kkkkkkkkkk....",
)


def stamp(image, x, y, rows):
    pen = ImageDraw.Draw(image)
    for j, row in enumerate(rows):
        for i, symbol in enumerate(row):
            if symbol != ".":
                pen.point((x + i, y + j), INK[symbol])


def courier(path, walking):
    # Different canvas sizes exercise registration between actions.
    px, py = (10, 21) if walking else (8, 20)
    doc = Drawing(2 * px, py, pivot=(px, py), count=8 if walking else 1)
    for i, image in enumerate(doc.layers[0].images):
        phase = i % 4
        bob = int(walking and phase in (1, 2))
        if walking:
            foot = "near" if i < 4 else "far"
            support = 3 - 2 * phase
            free = -support
            rise = 1 + bob
            contacts = {foot: (px + support, py)}
        else:
            support, free, rise = -2, 2, 0
            contacts = {"near": (px - 2, py), "far": (px + 2, py)}
        for x, lift in ((free, rise), (support, 0)):
            stamp(image, px + x - 1, py - 5 - lift, ("kk.", "bk.", "bk.", "kbb", "kkk"))
        stamp(image, px - 8, py - 19 - bob, COAT)
        doc.frames[i] = Exposure(
            ms=80,
            sockets={
                "hand": (px + 6, py - 7 - bob),
                "knot": (px - 3, py - 10 - bob),
                "hem": (px - 3, py - 8 - bob),
            },
            contacts=contacts,
            boxes={"body": (px - 5, py - 19 - bob, 10, 19 + bob)},
            events=["plant"] if walking and phase == 0 else [],
        )
    doc.save(path)


def make_plan(root, *, short_awning=False):
    # The playable eave ends just past the walking lane. Keep the original deep roof
    # available to reproduce the 0.2.0 compiler reference with make_plan(root).
    front, depth, lift = (70, 12, 30) if short_awning else (82, 18, 38)
    courier(root / "idle", False)
    courier(root / "walk", True)
    scarf = Drawing(11, 3)
    stamp(scarf.layers[0].images[0], 0, 0, ("ttttttttwt.", "ttttttttwtt", "bbbbbbbbtb."))
    wind.poses(scarf, groups=7, phases=6).save(root / "scarf")
    tail = Drawing(5, 7, pivot=(4, 0))
    stamp(tail.layers[0].images[0], 0, 0, ("...cc", "..koc", "..koc", ".kcoc", ".kcoc", "kccck", "kkkk."))
    tail.frames[0].sockets["tip"] = (1, 7)
    tail.save(root / "tail")
    lamp = Drawing(7, 8, pivot=(1, 0))
    stamp(
        lamp.layers[0].images[0],
        0,
        0,
        (".kkkk..", "....k..", "..kkokk", "..koyok", "..kywyk", "..kywyk", "..koyok", "..kkkkk"),
    )
    lamp.frames[0].sockets["wick"] = (4, 5)
    lamp.save(root / "lantern")
    shelter(root)
    maple(root)
    leaf = Drawing(7, 5, pivot=(3, 5), count=4, ms=110)
    for cel, rows in zip(
        leaf.layers[0].images,
        (
            (".......", ".......", ".ccoo..", "..cyyok", "kkk...."),
            (".......", "....c..", "...oyk.", "..coo..", ".kk...."),
            ("...k...", "...o...", "...y...", "...c...", "....k.."),
            (".......", ".k.....", ".oyo...", "..ccok.", "......."),
        ),
        strict=True,
    ):
        stamp(cel, 0, 0, rows)
    leaf.save(root / "leaf")

    tile = Image.new("RGB", (36, 12), "#596078")
    pen = ImageDraw.Draw(tile)
    for y, x in [(0, 10), (6, 28)]:
        pen.line((0, y, 35, y), "#43495f")
        pen.line((x, y, x, y + 5), "#43495f")
        pen.line((x - 8, y + 1, x - 1, y + 1), "#666e83")
    tile.save(root / "slate.png")
    # A distant row of wharf windows. Just one ink emits light at night.
    wall = Image.new("RGB", (160, 58), "#657696")
    pen = ImageDraw.Draw(wall)
    for y, shade in [
        (0, "#405785"),
        (7, "#50668e"),
        (16, "#607897"),
        (23, "#74899e"),
        (31, "#8793a7"),
        (37, "#ae9b9f"),
        (41, "#e3ac84"),
    ]:
        pen.rectangle((0, y, 159, 57), shade)
    for x, y, w in [(37, 15, 12), (44, 16, 19), (73, 24, 14), (83, 23, 11), (51, 33, 16), (85, 31, 20)]:
        pen.line((x, y, x + w, y), "#a1a0ac")
    for x, y, w in [(42, 32, 14), (59, 24, 11), (71, 36, 16), (90, 32, 15), (100, 19, 16)]:
        pen.rectangle((x, y, x + w, 56), "#566782")
        pen.line((x + 3, y, x + 3, y - 3), "#566782")
    for x, y, w in [
        (0, 13, 26),
        (24, 27, 24),
        (45, 37, 22),
        (65, 41, 22),
        (84, 36, 24),
        (106, 20, 17),
        (119, 30, 25),
        (142, 11, 19),
    ]:
        pen.rectangle((x, y, x + w, 57), "#404866")
        pen.rectangle((x + 5, y - 5, x + 7, y), "#404866")
        for i in range(x + 3, x + w - 3, 5):
            for j in range(y + 4, 51, 7):
                lit = (i * 3 + j) % 7 in (1, 4) and j % 3
                pen.rectangle((i, j, i + 1, j + 2), "#df9456" if lit else "#303650")
    pen.rectangle((0, 52, 159, 57), "#242c42")
    pen.line((0, 52, 159, 52), "#67758a")
    wall.save(root / "wharf.png")
    return {
        "size": [160, 96],
        "horizon": 58,
        "hour": 18.5,
        "wet": 1,
        "wind": -0.53,
        "rain": 0.34,
        "environment": {"sky_occlusion": 0.55, "bounces": 2},
        "interaction": {"surface": "ground"},
        "ground": {"source": "slate.png", "material": "stone"},
        "backdrop": {"source": "wharf.png", "distant": True, "inks": {"#df9456": [0.1, 0.32, 0]}},
        "platforms": [
            {
                "name": "awning",
                "at": [22, front],
                "size": [44, 4, depth],
                "lift": lift,
                "front": {"source": "eaves.png", "material": "wood"},
                "top": {"source": "tiles.png", "material": "stone"},
            },
        ],
        "actors": [
            {
                "name": "shed",
                "source": "shed",
                "at": [0, 66],
                "material": "wood",
                "inks": {"#91dcff": "light", "#def8ff": "light", "#eb9650": [0.12, 0.41, 0]},
                "snow_catch": 0,
            },
            {
                "name": "maple",
                "source": "maple",
                "at": [150, 65],
                "material": "wood",
                "wind": {"signed": True, "phases": 12, "response_ms": 300},
                "snow_catch": 0.55,
            },
            {
                "name": "courier",
                "at": [80, 69],
                "footsteps": ["near", "far"],
                "clips": {"idle": {"source": "idle"}, "walk": {"source": "walk"}},
                "fabric": {"colors": [INK["c"], INK["o"], INK["y"]]},
                "snow_catch": 0.47,
            },
            {
                "name": "lantern",
                "source": "lantern",
                "material": "metal",
                "snow_catch": 0,
                "inks": {INK["y"]: "light", INK["w"]: "light"},
                "attach": {"actor": "courier", "socket": "hand", "depth": 1, "follow_flip": True},
            },
            {
                "name": "tail",
                "source": "tail",
                "attach": {"actor": "courier", "socket": "hem", "depth": -1, "follow_flip": True},
                "fabric": True,
                "drape": {"pin": 2, "reach": 3},
                "snow_catch": 0.1,
            },
            {
                "name": "scarf",
                "source": "scarf",
                "fabric": True,
                "wind": {"phases": 6, "response_ms": 140},
                "attach": {"actor": "courier", "socket": "knot"},
                "snow_catch": 0,
            },
            {
                "name": "leaf",
                "source": "leaf",
                "at": [104, 76],
                "lift": 43,
                "drift": {"rest_frame": 0},
                "snow_catch": 0.15,
            },
        ],
        "lights": [
            {
                "name": "flame",
                "attach": {"actor": "lantern", "socket": "wick"},
                "range": 36,
                "color": "#ffac54",
                "power": 2.4,
                "glow": 0.27,
            },
            {
                "name": "shed-lamp",
                "attach": {"actor": "shed", "socket": "bulb"},
                "range": 57,
                "color": "#86bdff",
                "power": 1.7,
                "glow": 0.26,
            },
        ],
    }


def build(output, *, composed=False):
    with files.publish(output) as root:
        plan = root / "room.json"
        spec = make_plan(root, short_awning=True)
        if composed:
            tree = next(actor for actor in spec["actors"] if actor["name"] == "maple")
            tree.update(source="maple-source", motion="maple-motion.json", ms=110, compose="require")
            del tree["wind"]["phases"]
        plan.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
        game = root / "game"
        stage.build(plan, game)
        # Only this new, disposable example project gets a parent and a main scene.
        for name in ("controller.gd", "play.tscn"):
            shutil.copyfile(Path(__file__).with_name(name), game / name)
        config = game / "project.godot"
        original = config.read_text(encoding="utf-8")
        config.write_text(original.replace("res://stage.tscn", "res://play.tscn"), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--composed", action="store_true", help="Compile the maple from its motion tracks")
    parser.add_argument("--out", "-o", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.out, composed=args.composed)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(
        f"Open {args.out / 'game' / 'project.godot'} in Godot 4.8 and press F5. Move with the arrow keys."
    )

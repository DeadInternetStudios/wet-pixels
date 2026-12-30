"""Original scenery for the first room, painted on the same grid as the courier."""

import json

from PIL import Image, ImageDraw

from wet_pixels import Drawing, wind


def maple(root):
    # The trunk and forks are continuous underneath the moving leaf clusters.
    tree = Drawing(84, 64, pivot=(54, 64))
    trunk = ImageDraw.Draw(tree.cel().image)
    bark, edge, shade = "#312839", "#805051", "#201e32"
    trunk.polygon(
        [
            (43, 63),
            (50, 59),
            (52, 54),
            (52, 48),
            (48, 42),
            (45, 32),
            (47, 30),
            (51, 40),
            (56, 44),
            (58, 54),
            (58, 58),
            (64, 63),
        ],
        bark,
    )
    trunk.polygon(
        [
            (54, 63),
            (56, 58),
            (55, 46),
            (50, 37),
            (51, 25),
            (54, 22),
            (55, 34),
            (59, 28),
            (55, 40),
            (59, 48),
            (59, 58),
            (67, 63),
        ],
        shade,
    )
    trunk.line([(44, 62), (50, 59), (53, 53), (52, 48), (48, 42)], edge)
    trunk.line([(49, 63), (54, 55), (55, 52)], shade)
    trunk.line([(51, 47), (54, 50), (54, 47), (50, 42)], "#513444")
    for path in [
        [(51, 41), (45, 35), (35, 30), (25, 29), (18, 26)],
        [(48, 35), (41, 26), (35, 23), (33, 16), (28, 12)],
        [(54, 47), (58, 36), (66, 28), (71, 27)],
        [(51, 38), (53, 23), (48, 16), (45, 10)],
    ]:
        trunk.line(path, shade, width=3)
        trunk.line([(x - 1, y - 1) for x, y in path], edge)
    for path in [
        [(40, 33), (28, 34), (23, 33)],
        [(28, 30), (24, 24), (19, 23)],
        [(35, 24), (27, 21), (23, 21)],
        [(43, 28), (45, 19), (41, 16)],
        [(53, 30), (59, 20), (64, 18)],
        [(59, 35), (66, 33)],
    ]:
        trunk.line(path, bark, width=2)
    # A patch is a rigid group of pixels. Give it a complete silhouette,
    # including dark undersides, sparse sky holes and a few bright tips.
    patch = (
        "       aa     ",
        "  a bbbaabba  ",
        "   bbbbbbbbba ",
        " abbbcbbbbccba",
        "bbccccbccccc  ",
        "  cc cccdcccbb",
        " c  dcc dd c  ",
        "    d  d   c  ",
    )
    dusk = ("#a95246", "#7a3642", "#50263c", "#362439")
    rust = ("#ffac54", "#e36c39", "#ac3f34", "#722540")
    red = ("#f17b3d", "#bf4730", "#8d2834", "#52233a")

    def foliage(name, patches):
        pen = ImageDraw.Draw(tree.add_layer(name).images[0])
        for i, (x, y, colors) in enumerate(patches):
            for row, line in enumerate(patch):
                for col, code in enumerate(line[:: (-1 if i % 2 else 1)]):
                    if code != " ":
                        pen.point((x + col, y + row), colors[ord(code) - 97])

    foliage(
        "inner",
        [
            (26, 12, dusk),
            (36, 9, dusk),
            (45, 15, dusk),
            (52, 11, dusk),
            (58, 16, dusk),
            (17, 22, dusk),
            (30, 17, dusk),
            (36, 14, dusk),
        ],
    )
    foliage(
        "high",
        [
            (21, 10, red),
            (31, 7, red),
            (39, 5, rust),
            (48, 7, red),
            (57, 10, rust),
            (38, 11, red),
            (48, 13, dusk),
        ],
    )
    foliage(
        "bough",
        [
            (12, 19, rust),
            (19, 16, red),
            (29, 17, dusk),
            (27, 23, red),
            (36, 21, dusk),
            (53, 21, red),
            (61, 19, rust),
        ],
    )
    foliage(
        "tips", [(7, 24, red), (16, 25, dusk), (22, 28, red), (33, 14, rust), (45, 11, red), (59, 25, dusk)]
    )
    # Full rightward gust in integer cels. At rest the canopy is perfectly still.
    tracks = {
        "inner": [(x, 0) for x in (0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0)],
        "high": [
            (x, y)
            for x, y in zip(
                (1, 2, 2, 3, 3, 2, 2, 1, 1, 1, 0, 1), (0, 0, -1, -1, -1, 0, 0, 0, 0, 0, 0, 0), strict=True
            )
        ],
        "bough": [(x, 0) for x in (1, 1, 1, 2, 2, 2, 2, 1, 1, 1, 1, 0)],
        "tips": [
            (1, 0),
            (1, 0),
            (2, 0),
            (3, -1),
            (4, -1),
            (4, -1),
            (3, -1),
            (2, 0),
            (2, 0),
            (3, -1),
            (2, 0),
            (1, 0),
        ],
    }
    tree.frames[0].sockets.update(root=tree.pivot, spray=(13, 28))
    motion = {"tracks": tracks, "sockets": {"spray": "tips"}}
    tree.save(root / "maple-source")
    (root / "maple-motion.json").write_text(json.dumps(motion, indent=2) + "\n", encoding="utf-8")
    wind.clusters(tree, ms=110, **motion).save(root / "maple")


def shelter(root):
    # In the game the courier passes in front of this back wall and below
    # the lip of the roof. Both the socket and the window belong to the wall.
    shed = Drawing(44, 34, pivot=(0, 34))
    wall = ImageDraw.Draw(shed.cel().image)
    wall.rectangle((0, 0, 41, 33), "#392d3e")
    for y in range(1, 34, 4):
        wall.line((0, y, 40, y), "#594150")
        wall.line((0, y + 3, 40, y + 3), "#2b2638")
    wall.rectangle((2, 12, 22, 29), "#201e32")
    wall.rectangle((4, 14, 20, 24), "#995338")
    for x in (6, 11, 16):
        wall.rectangle((x, 14, x + 2, 23), "#eb9650")
        wall.line((x + 3, 14, x + 3, 24), "#523037")
    wall.line((4, 19, 21, 19), "#572f35")
    for x in (0, 23, 38):
        wall.rectangle((x, 0, x + 3, 33), "#281f30")
        wall.line((x + 3, 10, x + 3, 32), "#88574b")
    wall.rectangle((0, 31, 42, 33), "#2a2333")
    wall.line((0, 31, 42, 31), "#8c655b")
    wall.line((30, 0, 30, 13), "#171d2d")
    wall.rectangle((27, 13, 33, 19), "#171d2d")
    wall.rectangle((28, 14, 32, 17), "#91dcff")
    wall.rectangle((29, 14, 31, 17), "#def8ff")
    shed.frames[0].sockets["bulb"] = (30, 16)
    shed.save(root / "shed")
    slate = Image.new("RGB", (11, 5), "#425069")
    pen = ImageDraw.Draw(slate)
    pen.line((0, 4, 10, 4), "#253448")
    pen.line((0, 3, 10, 3), "#75899b")
    pen.line((1, 0, 1, 3), "#2b3b57")
    pen.line((2, 0, 2, 2), "#596781")
    slate.save(root / "tiles.png")
    fascia = Image.new("RGB", (11, 4), "#463344")
    pen = ImageDraw.Draw(fascia)
    pen.line((0, 0, 10, 0), "#ab7057")
    pen.line((0, 3, 10, 3), "#221d31")
    pen.rectangle((0, 1, 2, 2), "#77504c")
    fascia.save(root / "eaves.png")

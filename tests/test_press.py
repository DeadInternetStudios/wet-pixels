"""Round-trip registered clips through Press using synthetic pixels."""

import json
import struct
import sys
import unittest
from io import BytesIO
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import ase_layers
from wet_pixels.ase_data import Tag, decode_aseprite
from wet_pixels.drawing import Drawing
from wet_pixels.press import proof

SIZE = (4, 3)
PIVOT = (1, 3)
LAYERS = (
    ("ink", "paint"),
    ("path", "guide"),
    ("wash", "paint"),
    ("mask", "mask"),
    ("normal", "normal"),
    ("specular", "specular"),
)
CELS = ((0, 0, 4, 3), (4, 0, 8, 3), (0, 3, 4, 6), (4, 3, 8, 6), (0, 6, 4, 9))


def make_clip(name, holds, *, first=0, size=SIZE, pivot=PIVOT, loop=True):
    drawing = Drawing(*size, count=len(holds), clip=name, pivot=pivot, loop=loop)
    for layer_name, role in LAYERS[1:]:
        drawing.add_layer(layer_name, role)
    for i, hold in enumerate(holds):
        drawing.frames[i].ms = hold
        marker = 30 + 15 * (first + i)
        drawing.layer("ink").images[i].putpixel((3, 2), (marker, 50, 90, 137))
        drawing.layer("ink").images[i].putpixel((1, 1), (0, 0, 0, 255))
        drawing.layer("wash").images[i].putpixel((1, 1), (255, 100, 50, 128))
        for layer_index, layer in enumerate(drawing.layers):
            if layer.role != "paint":
                layer.images[i].putpixel((0, 0), (marker, 20 + 15 * layer_index, 230, 219))
                layer.images[i].putpixel((1, 1), (marker, 230, 20, 255))
    return drawing


class PressTests(unittest.TestCase):
    def setUp(self):
        self.windup = make_clip("windup", (31, 72, 133))
        self.land = make_clip("land", (45, 205), first=3, loop=False)
        frame = self.windup.frames[1]
        frame.sockets["tip"] = (5, -2)
        frame.contacts["toe"] = (2, 3)
        frame.boxes["body"] = (-1, 0, 3, 2)
        frame.events.extend(("touch", "flash"))
        self.land.frames[0].events.append("landed")

    def test_registered_png_and_editable_aseprite_round_trip(self):
        result = proof((self.windup, self.land), columns=2)
        data = decode_aseprite(result.aseprite)
        self.assertEqual((data.size, data.color_depth), (SIZE, 32))
        self.assertEqual(struct.unpack_from("<hhHH", result.aseprite, 36), (0, 0, 4, 3))
        self.assertEqual([frame.duration_ms for frame in data.frames], [31, 72, 133, 45, 205])
        self.assertEqual(data.tags, (Tag("windup", 0, 2, "forward", 0), Tag("land", 3, 4, "forward", 1)))
        self.assertEqual(
            [(layer.name, layer.kind) for layer in data.layers], [(n, "image") for n, _ in LAYERS]
        )
        self.assertEqual(ase_layers.visible_layers(data), [0, 2])

        with Image.open(BytesIO(result.png)) as sheet:
            self.assertEqual((sheet.format, sheet.mode, sheet.size), ("PNG", "RGBA", (8, 9)))
            self.assertEqual(ase_layers.sheet(data, columns=2).tobytes(), sheet.tobytes())
            for i, box in enumerate(CELS):
                with self.subTest(frame=i):
                    expected = Image.new("RGBA", SIZE)
                    expected.putpixel((3, 2), (30 + 15 * i, 50, 90, 137))
                    expected.putpixel((1, 1), (128, 50, 25, 255))
                    self.assertEqual(sheet.crop(box).tobytes(), expected.tobytes())
            self.assertIsNone(sheet.crop((4, 6, 8, 9)).getbbox())

        for layer_index, (name, _) in enumerate(LAYERS):
            with self.subTest(layer=name):
                sheet = ase_layers.sheet(data, layers=[layer_index], columns=2)
                cels = self.windup.layer(name).images + self.land.layer(name).images
                for box, cel in zip(CELS, cels):
                    self.assertEqual(sheet.crop(box).tobytes(), cel.tobytes())
                self.assertIsNone(sheet.crop((4, 6, 8, 9)).getbbox())

    def test_index_preserves_pivot_and_clip_relative_metadata(self):
        result = proof(iter((self.windup, self.land)))
        index = json.loads(json.dumps(result.index))
        clips = index.pop("clips")
        self.assertEqual(
            index,
            {
                "format": "wet_pixels.press.v1",
                "size": [4, 3],
                "pivot": [1, 3],
                "columns": 2,
                "rows": 3,
                "layers": [{"name": name, "role": role} for name, role in LAYERS],
            },
        )
        timing = [[(0, 31), (31, 72), (103, 133)], [(0, 45), (45, 205)]]
        registration = {
            (0, 1): {
                "sockets": {"tip": [5, -2]},
                "contacts": {"toe": [2, 3]},
                "boxes": {"body": [-1, 0, 3, 2]},
                "events": ["touch", "flash"],
            },
            (1, 0): {"events": ["landed"]},
        }
        self.assertEqual(len(clips), 2)
        for i, (name, first, count, loop, duration) in enumerate(
            (("windup", 0, 3, True, 236), ("land", 3, 2, False, 250))
        ):
            with self.subTest(clip=name):
                clip = clips[i]
                frames = clip.pop("frames")
                self.assertEqual(
                    clip,
                    {"clip": name, "first": first, "count": count, "loop": loop, "duration_ms": duration},
                )
                self.assertEqual(len(frames), count)
                for j, (at, hold) in enumerate(timing[i]):
                    left, top, _, _ = CELS[first + j]
                    expected = {
                        "rect": [left, top, 4, 3],
                        "at_ms": at,
                        "ms": hold,
                        "sockets": {},
                        "contacts": {},
                        "boxes": {},
                        "events": [],
                    }
                    expected.update(registration.get((i, j), {}))
                    self.assertEqual(frames[j], expected)

    def test_rejects_unregistered_or_invalid_drawings(self):
        different_role = make_clip("different-role", (10,))
        different_role.layer("path").role = "mask"
        different_order = make_clip("different-order", (10,))
        different_order.layers.reverse()
        invalid = make_clip("invalid", (10,))
        invalid.frames[0].ms = 0
        for drawings, message in (
            ([], "Supply at least one"),
            ([self.windup, object()], "Supply at least one"),
            ([self.windup, make_clip("different-size", (10,), size=(5, 3))], "same canvas and pivot"),
            ([self.windup, make_clip("different-pivot", (10,), pivot=(2, 3))], "same canvas and pivot"),
            ([self.windup, different_role], "layer order, names and roles"),
            ([self.windup, different_order], "layer order, names and roles"),
            ([self.windup, self.windup], "own name"),
            ([self.windup, invalid], "hold"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                proof(drawings)

    def test_rejects_invalid_columns_and_oversized_sheet_extent(self):
        for columns in (False, 0, 1.5, 4):
            with self.subTest(columns=columns), self.assertRaisesRegex(ValueError, "column count"):
                proof(self.windup, columns=columns)
        drawing = Drawing(4097, 1, count=2)
        with self.assertRaisesRegex(ValueError, "smaller volumes"):
            proof(drawing, columns=2)

    def test_aseprite_hold_limit(self):
        drawing = Drawing(1, 1, ms=65535)
        result = proof(drawing)
        self.assertEqual(decode_aseprite(result.aseprite).frames[0].duration_ms, 65535)
        self.assertEqual(result.index["clips"][0]["duration_ms"], 65535)
        drawing.frames[0].ms = 65536
        with self.assertRaisesRegex(ValueError, "holds cannot exceed 65535"):
            proof(drawing)


if __name__ == "__main__":
    unittest.main()

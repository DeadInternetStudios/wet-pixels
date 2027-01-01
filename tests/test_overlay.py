"""Exercise overlay storage with small synthetic relief banks."""

import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.folio import FolioReader, FolioWriter
from wet_pixels.overlay import combine
from wet_pixels.pigment import Pigments

try:
    import numpy
except ImportError:
    numpy = None


def paint_page(pixels):
    strip = Image.new("RGBA", (len(pixels), 1))
    strip.putdata(pixels)
    page = Image.new("RGBA", (strip.width + 2, 3))
    page.paste(strip, (1, 1))
    return page


def write_bank(path, pages, clips, *, plate=None, varnish=None, toned=()):
    layout = {"version": 1, "clips": clips, "scene": {"name": path.stem}}
    if toned:
        layout["toned"] = list(toned)
    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("Source", path.stem)
    save = Image.Image.save

    def save_with_source(image, file, **options):
        save(image, file, pnginfo=pnginfo, **options)

    with patch.object(Image.Image, "save", save_with_source), FolioWriter(path) as bank:
        for number, paint in enumerate(pages):
            relief = Image.new("RGBA", paint.size)
            relief.putdata(
                [(9, 136, 127, a) if a else (0, 0, 0, 0) for a in paint.getchannel("A").tobytes()]
            )
            bank.add(f"paint/{number}", paint, {"page": number, "source": path.stem})
            bank.add(f"map/{number}", relief, {"page": number, "source": path.stem})
        if plate is not None:
            bank.add(f"plate/{plate}", Image.new("L", (3, 2), 174), {"source": path.stem})
        if varnish is not None:
            bank.add("plate/varnish", varnish.texture(), {})
        bank.add("layout", Image.new("RGBA", (1, 1)), layout)


def read_bank(path):
    with FolioReader(path) as bank:
        entries = bank.entries
        return (
            {row["key"]: row["meta"] for row in entries},
            {row["key"]: bank.read_png(i) for i, row in enumerate(entries)},
        )


def open_png(png):
    with Image.open(BytesIO(png)) as image:
        return image.copy()


class OverlayTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.base = self.root / "master.wpbank"
        self.extra = self.root / "addition.wpbank"
        self.output = self.root / "combined.wpbank"

    def write_plain_pair(self, *, extra_clip="slope", extra_plate="clouds"):
        first = paint_page([(45, 93, 136, 87)])
        second = paint_page([(92, 54, 25, 151), (106, 170, 144, 255)])
        write_bank(
            self.base,
            [first, second],
            {"ridge": [[0, 1, 1, 1, 1, -3, 5, 37], [1, 1, 1, 2, 1, 6, 8, 61]]},
            plate="distance",
        )
        write_bank(
            self.extra,
            [second, first],
            {extra_clip: [[1, 1, 1, 1, 1, -5, -2, 23], [0, 1, 1, 2, 1, 4, 6, 119]]},
            plate=extra_plate,
        )

    def test_disjoint_banks_keep_encoded_pngs_and_offset_only_added_pages(self):
        self.write_plain_pair()
        base_bytes, extra_bytes = self.base.read_bytes(), self.extra.read_bytes()
        base, base_pngs = read_bank(self.base)
        extra, extra_pngs = read_bank(self.extra)
        scene = {"instances": [{"clip": "slope", "point": [-2, 4]}, {"clip": "ridge", "point": [6, 9]}]}

        combine(self.base, self.extra, self.output, layout=scene)

        combined, pngs = read_bank(self.output)
        self.assertEqual(self.base.read_bytes(), base_bytes)
        self.assertEqual(self.extra.read_bytes(), extra_bytes)
        self.assertEqual(
            set(combined),
            {
                "paint/0",
                "map/0",
                "paint/1",
                "map/1",
                "plate/distance",
                "paint/2",
                "map/2",
                "paint/3",
                "map/3",
                "plate/clouds",
                "layout",
            },
        )
        self.assertEqual(list(combined)[-1], "layout")
        self.assertEqual(
            combined["layout"],
            {
                "version": 1,
                "clips": {
                    "ridge": base["layout"]["clips"]["ridge"],
                    "slope": [[3, 1, 1, 1, 1, -5, -2, 23], [2, 1, 1, 2, 1, 4, 6, 119]],
                },
                "scene": scene,
            },
        )
        for key in base:
            with self.subTest(key=key):
                self.assertEqual(pngs[key], base_pngs[key])
                if key != "layout":
                    self.assertEqual(combined[key], base[key])
        for source, target in (
            ("paint/0", "paint/2"),
            ("map/0", "map/2"),
            ("paint/1", "paint/3"),
            ("map/1", "map/3"),
            ("plate/clouds", "plate/clouds"),
        ):
            with self.subTest(source=source):
                self.assertEqual(pngs[target], extra_pngs[source])
                self.assertEqual(combined[target], extra[source])

    @unittest.skipIf(numpy is None, "Optional pigment remapping requires NumPy")
    def test_shared_varnish_remaps_both_address_bytes_only_inside_keyed_cells(self):
        rows = [((shade, 1, 2), (4, 5, 6), (7, 8, 9)) for shade in range(255)]
        colors = ((11, 22, 33), (44, 55, 66), (77, 88, 99))
        master, addition = Pigments(), Pigments()
        for row in rows:
            master.mix(*row)
        master_mark = master.mix(*colors, light=13, gloss=17, motion=19)
        new = addition.mix(*colors, light=13, gloss=17, motion=31)
        shared = addition.mix(*colors, light=13, gloss=17, motion=19)
        for row in rows[1:254]:
            addition.mix(*row)
        low = addition.mix(*rows[0])

        write_bank(
            self.base,
            [paint_page([master_mark.vary(84, alpha=128).bytes()])],
            {"master-keyed": [[0, 1, 1, 1, 1, -2, 3, 23]]},
            varnish=master,
            toned=("master-keyed",),
        )
        plain_pixels = [(1, 0, 203, 77), (255, 240, 39, 201)]
        extra_page = paint_page(
            [
                new.vary(137, alpha=1).bytes(),
                shared.vary(59, alpha=123).bytes(),
                (0, 0, 0, 0),
                low.vary(232, alpha=251).bytes(),
                (0, 0, 0, 0),
                *plain_pixels,
            ]
        )
        clips = {"new-keyed": [[0, 1, 1, 4, 1, -3, 5, 71]], "plain": [[0, 6, 1, 2, 1, 7, 9, 119]]}
        write_bank(self.extra, [extra_page], clips, varnish=addition, toned=("new-keyed",))
        base_bytes, extra_bytes = self.base.read_bytes(), self.extra.read_bytes()

        combine(self.base, self.extra, self.output, layout={})

        self.assertEqual(self.base.read_bytes(), base_bytes)
        self.assertEqual(self.extra.read_bytes(), extra_bytes)
        base, base_pngs = read_bank(self.base)
        _, extra_pngs = read_bank(self.extra)
        combined, pngs = read_bank(self.output)
        self.assertEqual(combined["layout"]["toned"], ["master-keyed", "new-keyed"])
        self.assertEqual(
            combined["layout"]["clips"],
            {
                **base["layout"]["clips"],
                "new-keyed": [[1, 1, 1, 4, 1, -3, 5, 71]],
                "plain": [[1, 6, 1, 2, 1, 7, 9, 119]],
            },
        )
        for key in ("paint/0", "map/0", "layout"):
            self.assertEqual(pngs[key], base_pngs[key])
        self.assertEqual(pngs["map/1"], extra_pngs["map/0"])

        expected_page = paint_page(
            [
                (1, 1, 137, 1),
                (0, 1, 59, 123),
                (0, 0, 0, 0),
                (1, 0, 232, 251),
                (0, 0, 0, 0),
                *plain_pixels,
            ]
        )
        self.assertEqual(open_png(pngs["paint/1"]).tobytes(), expected_page.tobytes())
        expected_table = open_png(base_pngs["plate/varnish"])
        for column, rgb in enumerate((*colors, (13, 17, 31))):
            expected_table.putpixel((1 + column * 256, 1), (*rgb, 255))
        table = open_png(pngs["plate/varnish"])
        self.assertEqual(table.size, expected_table.size)
        self.assertEqual(table.tobytes(), expected_table.tobytes())

    @unittest.skipIf(numpy is None, "Optional pigment remapping requires NumPy")
    def test_preserves_original_varnish_png_when_table_needs_no_new_rows(self):
        first = ((11, 14, 17), (21, 24, 27), (31, 34, 37))
        second = ((19, 16, 13), (29, 26, 23), (39, 36, 33))
        master, addition = Pigments(), Pigments()
        master_mark = master.mix(*first)
        master.mix(*second)
        addition.mix(*second)
        extra_mark = addition.mix(*first)
        for path, palette, key, mark in (
            (self.base, master, "master-keyed", master_mark),
            (self.extra, addition, "new-keyed", extra_mark),
        ):
            write_bank(
                path,
                [paint_page([mark.bytes()])],
                {key: [[0, 1, 1, 1, 1, 0, 3, 53]]},
                varnish=palette,
                toned=(key,),
            )

        combine(self.base, self.extra, self.output, layout={})

        _, base = read_bank(self.base)
        _, combined = read_bank(self.output)
        self.assertEqual(combined["plate/varnish"], base["plate/varnish"])
        self.assertEqual(open_png(combined["paint/1"]).getpixel((1, 1)), master_mark.bytes())

    def assert_rejected(self, error, *, output=None, extra=None):
        output = self.output if output is None else output
        extra = self.extra if extra is None else extra
        before = {path: path.read_bytes() for path in self.root.iterdir()}
        with self.assertRaises(error):
            combine(self.base, extra, output, layout={})
        self.assertEqual({path: path.read_bytes() for path in self.root.iterdir()}, before)

    def test_duplicate_clip_rejects_and_publishes_nothing(self):
        self.write_plain_pair(extra_clip="ridge")
        self.assert_rejected(ValueError)

    def test_duplicate_plate_rejects_and_publishes_nothing(self):
        self.write_plain_pair(extra_plate="distance")
        self.assert_rejected(ValueError)

    def test_existing_destination_or_input_is_never_overwritten(self):
        self.write_plain_pair()
        self.output.write_bytes(b"existing file")
        for output in (self.output, self.base, self.extra):
            with self.subTest(output=output.name):
                self.assert_rejected(FileExistsError, output=output)

    @unittest.skipIf(numpy is None, "Optional pigment remapping requires NumPy")
    def test_malformed_keyed_cells_never_publish_partial_bank(self):
        master, addition = Pigments(), Pigments()
        master_mark = master.mix((1, 2, 3), (4, 5, 6), (7, 8, 9))
        mark = addition.mix((11, 12, 13), (14, 15, 16), (17, 18, 19))
        write_bank(
            self.base,
            [paint_page([master_mark.bytes()])],
            {"master-keyed": [[0, 1, 1, 1, 1, 0, 0, 37]]},
            varnish=master,
            toned=("master-keyed",),
        )
        keyed_cell = [0, 1, 1, 2, 1, 0, 3, 53]
        for name, second_pixel, clips in (
            ("overlap", mark.bytes(), {"plain": [[0, 2, 1, 1, 1, 0, 4, 89]]}),
            ("unknown-address", (2, 0, 101, 219), {}),
        ):
            with self.subTest(name=name):
                extra = self.root / f"{name}.wpbank"
                write_bank(
                    extra,
                    [paint_page([mark.bytes(), second_pixel])],
                    {"keyed": [keyed_cell], **clips},
                    varnish=addition,
                    toned=("keyed",),
                )
                self.assert_rejected(ValueError, extra=extra)


if __name__ == "__main__":
    unittest.main()

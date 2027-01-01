"""Check edited exposures and preservation in small toned landscape banks."""

import sys
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.folio import FolioReader, FolioWriter
from wet_pixels.landscape import Landscape, Medium
from wet_pixels.pigment import Pigments
from wet_pixels.retake import Edit, retake

try:
    import numpy
except ImportError:
    numpy = None


KEYS = ((16, 41, 67), (73, 105, 143), (171, 193, 239), (21, 65, 99))
NEW_SHADOW = (8, 24, 39)
FIRST = (3, 2)
SECOND = (4, 2)
PLASTER_EXTENSION = (0, 5)


def read_bank(path):
    with FolioReader(path) as bank:
        return (
            {entry["key"]: entry["meta"] for entry in bank.entries},
            {entry["key"]: bank.read_png(i) for i, entry in enumerate(bank.entries)},
        )


def open_png(png):
    with Image.open(BytesIO(png)) as image:
        return image.copy()


def read_cell(bank, clip, frame=0):
    metadata, pngs = bank
    row = metadata["layout"]["clips"][clip][frame]
    page, x, y, width, height, *_ = row
    box = (x, y, x + width, y + height)
    paint = open_png(pngs[f"paint/{page}"]).crop(box)
    material = open_png(pngs[f"map/{page}"]).crop(box)
    return row, paint, material


@unittest.skipIf(numpy is None, "Optional landscape retakes require NumPy")
class RetakeTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.base = root / "base.wpbank"
        self.target = root / "retake.wpbank"
        generated = root / "generated.wpbank"

        self.pigments = Pigments()
        mark = self.pigments.mix(*KEYS[:3], light=21, gloss=65, motion=99)
        other = self.pigments.mix((4, 12, 23), (46, 61, 93), (120, 144, 158))
        first = Image.new("RGBA", (9, 7))
        first.putpixel(FIRST, mark.vary(97, alpha=127).bytes())
        first.putpixel(SECOND, mark.vary(17).bytes())
        second = Image.new("RGBA", first.size)
        second.putpixel((6, 3), other.vary(38, alpha=163).bytes())
        companion = Image.new("RGBA", (2, 3), other.vary(73, alpha=205).bytes())
        holds = [37, 91]
        pivot = (1, 6)
        self.before = self.pigments.sequence([first, second], holds=holds, clip="lead", pivot=pivot)
        self.companion = self.pigments.sequence([companion], holds=[71], clip="companion")

        override = Image.new("L", first.size)
        override.putpixel(FIRST, Medium.GLASS)
        landscape = Landscape(page_size=16)
        landscape.add_toned(
            "lead",
            self.pigments,
            [first, second],
            pivot=pivot,
            holds=holds,
            medium=Medium.FIGURE,
            override=[override, None],
        )
        landscape.add_toned("companion", self.pigments, companion, pivot=self.companion.pivot, holds=71)
        landscape.add("plain", Image.new("RGBA", (7, 5), (11, 33, 99, 153)), pivot=(-2, 5), holds=63)
        landscape.add_plate("ground", Image.new("L", (3, 2), 174))
        landscape.write(generated, {"instances": [{"clip": "lead", "point": [-7, 13]}], "clock": [37, 128]})
        with FolioReader(generated) as reader, FolioWriter(self.base) as writer:
            for i, entry in enumerate(reader.entries):
                metadata = entry["meta"]
                if entry["key"] in ("layout", "plate/ground"):
                    metadata = {**metadata, "source": {"name": "synthetic", "revision": 3}}
                writer.copy_from(reader, i, metadata=metadata)
        self.base_bytes = self.base.read_bytes()

    def edited_shadow(self, before):
        after = deepcopy(before)
        color = after.cel("shadow").image
        color.putpixel(FIRST, (*NEW_SHADOW, color.getpixel(FIRST)[3]))
        return after

    def assert_keys(self, varnish, mark, colors):
        red, green, *_ = mark
        self.assertNotEqual((red, green), (0, 0))
        self.assertEqual(
            [varnish.getpixel((key * 256 + red, green)) for key in range(4)],
            [(*rgb, 255) for rgb in colors],
        )

    def assert_invalid_edit(self, before, after):
        with self.assertRaises(ValueError):
            retake(self.base, self.target, Edit(before, after))
        self.assertFalse(self.target.exists())
        self.assertEqual(self.base.read_bytes(), self.base_bytes)

    def plaster_master(self):
        before = deepcopy(self.before)
        guides = before.add_layer("plaster", "mask").images
        guides[0].putpixel(FIRST, (48, 0, 0, 255))
        guides[0].putpixel(SECOND, (234, 255, 1, 127))
        guides[0].putpixel(PLASTER_EXTENSION, (121, 128, 255, 255))
        guides[0].putpixel((1, 4), (92, 255, 128, 255))
        guides[1].putpixel((6, 3), (83, 255, 128, 255))
        base = self.base.with_name("plaster.wpbank")
        landscape = Landscape(page_size=16)
        landscape.add_toned(
            before.clip,
            self.pigments,
            before.layer("marks").images,
            pivot=before.pivot,
            holds=[frame.ms for frame in before.frames],
            medium=Medium.FIGURE,
            plaster=guides,
        )
        landscape.write(base, {})
        return base, before

    def test_plaster_retake_only_changes_the_enabled_height_byte(self):
        base, before = self.plaster_master()
        after = deepcopy(before)
        guide = after.cel("plaster").image
        guide.putpixel(FIRST, (187, 0, 0, 255))
        guide.putpixel(SECOND, (241, 255, 1, 127))

        self.assertEqual(retake(base, self.target, Edit(before, after)), 1)
        master_metadata, master_pngs = read_bank(base)
        metadata, pngs = read_bank(self.target)
        self.assertEqual(metadata, master_metadata)
        page, x, y, *_ = metadata["layout"]["clips"][before.clip][0]
        paint_key = f"paint/{page}"
        map_key = f"map/{page}"
        self.assertEqual(open_png(pngs[paint_key]).tobytes(), open_png(master_pngs[paint_key]).tobytes())
        self.assertEqual(pngs["plate/varnish"], master_pngs["plate/varnish"])
        expected = open_png(master_pngs[map_key])
        height, *rest = expected.getpixel((x, y))
        self.assertEqual(height, 48)
        expected.putpixel((x, y), (187, *rest))
        self.assertEqual(open_png(pngs[map_key]).tobytes(), expected.tobytes())

    def test_plaster_retake_follows_a_growing_trim_and_preserves_adjacent_cel(self):
        base, before = self.plaster_master()
        after = deepcopy(before)
        after.cel("ink").image.putpixel(PLASTER_EXTENSION, (153, 85, 49, 19))

        self.assertEqual(retake(base, self.target, Edit(before, after)), 1)
        master = read_bank(base)
        result = read_bank(self.target)
        old_row, _, old_material = read_cell(master, before.clip)
        row, paint, material = read_cell(result, before.clip)
        self.assertEqual(row[3:], [5, 4, 1, 4, 37])
        self.assertEqual(material.getpixel((3, 0)), old_material.getpixel((0, 0)))
        self.assertEqual(material.getpixel((0, 3))[:2], (121, 0x8F))
        self.assertEqual(material.getpixel((1, 2)), (0, 0, 0, 0))
        self.assertEqual(material.getchannel("A").tobytes(), paint.getchannel("A").tobytes())

        adjacent_row, adjacent_paint, adjacent_material = read_cell(result, before.clip, 1)
        master_row, master_paint, master_material = read_cell(master, before.clip, 1)
        self.assertEqual(old_row[0], master_row[0])
        self.assertEqual(adjacent_row, master_row)
        self.assertEqual(adjacent_paint.tobytes(), master_paint.tobytes())
        self.assertEqual(adjacent_material.tobytes(), master_material.tobytes())

    def test_plaster_retake_rejects_a_stale_guide_on_an_edited_frame(self):
        base, before = self.plaster_master()
        original = base.read_bytes()
        before.cel("plaster").image.putpixel(FIRST, (49, 0, 0, 255))

        with self.assertRaisesRegex(ValueError, "Relief changed at lead/0"):
            retake(base, self.target, Edit(before, self.edited_shadow(before)))
        self.assertFalse(self.target.exists())
        self.assertEqual(base.read_bytes(), original)

    def test_changes_one_key_and_preserves_surrounding_data(self):
        after = self.edited_shadow(self.before)
        fingerprints = (self.before.fingerprint(), after.fingerprint())
        master = read_bank(self.base)
        retake(self.base, self.target, Edit(self.before, after))
        result = read_bank(self.target)

        base_metadata, base_pngs = master
        metadata, pngs = result
        base_layout = base_metadata["layout"]
        layout = metadata["layout"]
        self.assertEqual(set(layout["clips"]), set(base_layout["clips"]))
        self.assertEqual(
            {key: value for key, value in layout.items() if key != "clips"},
            {key: value for key, value in base_layout.items() if key != "clips"},
        )
        self.assertEqual(metadata["plate/ground"], base_metadata["plate/ground"])
        self.assertEqual(pngs["plate/ground"], base_pngs["plate/ground"])
        for clip, frame in (("lead", 1), ("plain", 0), ("companion", 0)):
            with self.subTest(clip=clip, frame=frame):
                row, paint, material = read_cell(result, clip, frame)
                base_row, base_paint, base_material = read_cell(master, clip, frame)
                self.assertEqual(row[3:], base_row[3:])
                self.assertEqual(paint.tobytes(), base_paint.tobytes())
                self.assertEqual(material.tobytes(), base_material.tobytes())

        row, paint, material = read_cell(result, "lead")
        base_row, base_paint, base_material = read_cell(master, "lead")
        self.assertEqual(row[3:], base_row[3:])
        self.assertEqual(paint.getpixel((0, 0))[2:], (97, 127))
        self.assertEqual(paint.getpixel((1, 0)), base_paint.getpixel((1, 0)))
        self.assertEqual(material.tobytes(), base_material.tobytes())
        varnish = open_png(pngs["plate/varnish"])
        self.assert_keys(varnish, paint.getpixel((0, 0)), (NEW_SHADOW, *KEYS[1:]))
        self.assert_keys(varnish, base_paint.getpixel((0, 0)), KEYS)
        self.assertEqual(self.base.read_bytes(), self.base_bytes)
        self.assertEqual((self.before.fingerprint(), after.fingerprint()), fingerprints)

    def test_portable_palette_renumbering_preserves_unedited_cels(self):
        plates = self.pigments.pick_up(self.before)
        registration = {
            "holds": [frame.ms for frame in self.before.frames],
            "clip": self.before.clip,
            "pivot": self.before.pivot,
            "portable": True,
        }
        before = self.pigments.sequence(plates, **registration)
        shadow = (1, 24, 39)
        pigment = self.pigments.mix(shadow, *KEYS[1:3], light=21, gloss=65, motion=99)
        plates[0].putpixel(FIRST, pigment.vary(97, alpha=127).bytes())
        after = self.pigments.sequence(plates, **registration)

        point = (6, 3)
        self.assertNotEqual(
            before.cel("marks", 1).image.getpixel(point)[0], after.cel("marks", 1).image.getpixel(point)[0]
        )
        self.assertEqual(retake(self.base, self.target, Edit(before, after)), 1)
        result = read_bank(self.target)
        _, paint, _ = read_cell(result, "lead")
        self.assert_keys(open_png(result[1]["plate/varnish"]), paint.getpixel((0, 0)), (shadow, *KEYS[1:]))

    def test_marks_use_control_b_and_ink_coverage(self):
        after = deepcopy(self.before)
        after.cel("marks").image.putpixel(FIRST, (9, 3, 121, 0))
        after.cel("marks", 1).image.putpixel((6, 3), (127, 4, 38, 77))

        self.assertEqual(retake(self.base, self.target, Edit(self.before, after)), 1)
        _, paint, _ = read_cell(read_bank(self.target), "lead")
        self.assertEqual(paint.getpixel((0, 0))[2:], (121, 127))

    def test_new_partial_ink_extends_trim_and_preserves_registration(self):
        after = deepcopy(self.before)
        point = (0, 5)
        color = (153, 85, 49)
        after.cel("ink").image.putpixel(point, (*color, 19))
        after.cel("marks").image.putpixel(point, (0, 0, 203, 0))
        retake(self.base, self.target, Edit(self.before, after, medium=Medium.STONE))
        result = read_bank(self.target)

        row, paint, material = read_cell(result, "lead")
        self.assertEqual(row[3:], [5, 4, 1, 4, 37])
        self.assertEqual(paint.getchannel("A").tobytes(), material.getchannel("A").tobytes())
        self.assertEqual(paint.getpixel((0, 3))[2:], (203, 19))
        self.assertEqual(paint.getpixel((3, 0))[2:], (97, 127))
        self.assertEqual(material.getpixel((0, 3))[0], 1)
        self.assertEqual(material.getpixel((0, 3))[2] >> 4, Medium.STONE)
        self.assertEqual(material.getpixel((3, 0))[2] >> 4, Medium.GLASS)
        self.assert_keys(
            open_png(result[1]["plate/varnish"]),
            paint.getpixel((0, 3)),
            (color, color, color, (0, 0, 0)),
        )

    def test_rejects_duplicate_clip_edits_without_publishing(self):
        with self.assertRaises(ValueError):
            retake(
                self.base,
                self.target,
                Edit(self.before, self.edited_shadow(self.before)),
                Edit(self.before, self.edited_shadow(self.before)),
            )
        self.assertFalse(self.target.exists())
        self.assertEqual(self.base.read_bytes(), self.base_bytes)

    def test_rejects_mismatched_edit_clip_or_untoned_clip(self):
        before = self.before
        after = self.edited_shadow(before)
        after.clip = "companion"
        self.assert_invalid_edit(before, after)

        for clip in ("missing", "plain"):
            with self.subTest(clip=clip):
                reference = deepcopy(before)
                reference.clip = clip
                self.assert_invalid_edit(reference, self.edited_shadow(reference))

    def test_rejects_drawing_pairs_with_different_registration_or_timing(self):
        wrong_size = self.edited_shadow(self.before)
        wrong_size.width += 1
        for layer in wrong_size.layers:
            layer.images = [image.crop((0, 0, *wrong_size.size)) for image in layer.images]
        wrong_pivot = self.edited_shadow(self.before)
        wrong_pivot.pivot = (2, 6)
        wrong_hold = self.edited_shadow(self.before)
        wrong_hold.frames[1].ms += 1
        wrong_count = self.edited_shadow(self.before)
        wrong_count.remove(1)
        for field, after in (
            ("size", wrong_size),
            ("pivot", wrong_pivot),
            ("hold", wrong_hold),
            ("count", wrong_count),
        ):
            with self.subTest(field=field):
                self.assert_invalid_edit(self.before, after)

    def test_rejects_registration_or_timing_that_disagrees_with_the_bank(self):
        wrong_pivot = deepcopy(self.before)
        wrong_pivot.pivot = (2, 6)
        wrong_hold = deepcopy(self.before)
        wrong_hold.frames[1].ms += 1
        wrong_count = deepcopy(self.before)
        wrong_count.remove(1)
        for field, before in (("pivot", wrong_pivot), ("hold", wrong_hold), ("count", wrong_count)):
            with self.subTest(field=field):
                self.assert_invalid_edit(before, self.edited_shadow(before))

    def test_rejects_stale_reference_on_an_edited_frame(self):
        stale = deepcopy(self.before)
        stale.cel("ink").image.putpixel(SECOND, (32, 54, 76, 255))
        self.assert_invalid_edit(stale, self.edited_shadow(stale))

    def test_rejects_stale_control_on_an_edited_frame(self):
        stale = deepcopy(self.before)
        marks = stale.cel("marks").image
        red, green, control, alpha = marks.getpixel(FIRST)
        marks.putpixel(FIRST, (red, green, control + 1, alpha))
        self.assert_invalid_edit(stale, self.edited_shadow(stale))

    def test_preserves_an_existing_destination_and_the_base(self):
        self.target.write_bytes(b"existing destination")
        edit = Edit(self.before, self.edited_shadow(self.before))
        for path in (self.target, self.base):
            with self.subTest(path=path.name), self.assertRaises(FileExistsError):
                retake(self.base, path, edit)
        self.assertEqual(self.target.read_bytes(), b"existing destination")
        self.assertEqual(self.base.read_bytes(), self.base_bytes)


if __name__ == "__main__":
    unittest.main()

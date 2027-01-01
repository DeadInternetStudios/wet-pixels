"""Check pigment addresses, keyed rows and coverage using synthetic marks."""

import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.drawing import Drawing
from wet_pixels.folio import FolioReader
from wet_pixels.landscape import Landscape
from wet_pixels.pigment import Mark, Patch, Pigments

try:
    import numpy
except ImportError:
    numpy = None


SHADOW = (11, 23, 35)
LOW = (53, 65, 77)
HIGH = (91, 103, 115)
RESPONSE_A = (137, 149, 161)
RESPONSE_B = (179, 191, 203)
ROW_A = (SHADOW, LOW, HIGH, RESPONSE_A)
ROW_B = (SHADOW, LOW, HIGH, RESPONSE_B)


def near_boundary():
    pigments = Pigments()
    for channel in range(1, 255):
        pigments.mix((channel, 0, 0), (0, 0, 0), (0, 0, 0))
    return pigments


def mix_row(pigments, row):
    shadow, low, high, (light, gloss, motion) = row
    return pigments.mix(shadow, low, high, light=light, gloss=gloss, motion=motion)


class PigmentTableTests(unittest.TestCase):
    def test_mark_bytes_and_variations_preserve_address(self):
        mark = Mark(256, control=173, alpha=91)
        self.assertEqual(Mark(255).bytes(), (255, 0, 0, 255))
        self.assertEqual(mark.bytes(), (0, 1, 173, 91))
        self.assertEqual(Mark(65535, control=255, alpha=255).bytes(), (255, 255, 255, 255))
        self.assertEqual(mark.vary().bytes(), (0, 1, 173, 91))
        self.assertEqual(mark.vary(0).bytes(), (0, 1, 0, 91))
        self.assertEqual(mark.vary(alpha=0).bytes(), (0, 1, 173, 0))
        self.assertEqual(mark.vary(29, alpha=1).bytes(), (0, 1, 29, 1))
        self.assertEqual(mark.bytes(), (0, 1, 173, 91))

    def test_mark_bytes_reject_invalid_addresses_and_channels(self):
        for mark in (
            Mark(0),
            Mark(-1),
            Mark(65536),
            Mark(True),
            Mark(1.0),
            Mark(1, control=-1),
            Mark(1, control=256),
            Mark(1, control=False),
            Mark(1, alpha=-1),
            Mark(1, alpha=256),
            Mark(1, alpha=127.0),
        ):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                mark.bytes()

    def test_texture_keeps_four_keys_at_address_page_boundary(self):
        pigments = near_boundary()
        first = mix_row(pigments, ROW_A)
        self.assertEqual((len(pigments), first.address), (255, 255))
        before = pigments.texture()
        self.assertEqual((before.mode, before.size), ("RGBA", (1024, 1)))

        second = mix_row(pigments, ROW_B)
        self.assertEqual((len(pigments), second.address), (256, 256))
        after = pigments.texture()
        self.assertEqual((after.mode, after.size), ("RGBA", (1024, 2)))
        self.assertEqual(after.crop((0, 0, 1024, 1)).tobytes(), before.tobytes())
        for key, (first_rgb, second_rgb) in enumerate(zip(ROW_A, ROW_B)):
            with self.subTest(key=key):
                self.assertEqual(after.getpixel((key * 256, 0)), (0, 0, 0, 255))
                self.assertEqual(after.getpixel((key * 256 + 255, 0)), (*first_rgb, 255))
                self.assertEqual(after.getpixel((key * 256, 1)), (*second_rgb, 255))
                self.assertEqual(after.getpixel((key * 256 + 1, 1)), (0, 0, 0, 0))

    def test_deduplicates_whole_rows_with_shared_colors_and_distinct_responses(self):
        pigments = Pigments()
        first = mix_row(pigments, ROW_A)
        duplicate = pigments.mix("0b1723", "#35414D", [*HIGH, 255], light=137, gloss=149, motion=161)
        self.assertEqual(duplicate, first)
        self.assertEqual(len(pigments), 1)
        self.assertEqual(pigments.row(first.vary(255, alpha=1)), ROW_A)

        responses = ((138, 149, 161), (137, 150, 161), (137, 149, 162))
        for address, response in enumerate(responses, 2):
            row = (SHADOW, LOW, HIGH, response)
            mark = mix_row(pigments, row)
            self.assertEqual(mark.address, address)
            self.assertEqual(pigments.row(mark), row)
            self.assertEqual(mix_row(pigments, row), mark)
        self.assertEqual(len(pigments), 4)

    def test_ramp_interpolates_keys_response_coverage_and_control(self):
        pigments = Pigments()
        start = mix_row(pigments, ((10, 20, 30), (40, 50, 60), (70, 80, 90), (20, 30, 40)))
        end = mix_row(pigments, ((30, 60, 90), (60, 90, 120), (90, 120, 150), (40, 70, 100)))
        start = start.vary(22, alpha=18)
        end = end.vary(82, alpha=198)

        first, middle, last = pigments.ramp(start, end, n=3)

        self.assertEqual((first, last), (start, end))
        self.assertEqual(middle.bytes(), (3, 0, 52, 108))
        self.assertEqual(pigments.row(middle), ((20, 40, 60), (50, 70, 90), (80, 100, 120), (30, 50, 70)))
        self.assertEqual(len(pigments), 3)
        for steps in (True, 1, 65536, 3.0):
            with self.subTest(steps=steps), self.assertRaisesRegex(ValueError, "steps"):
                list(pigments.ramp(start, end, n=steps))

    def test_invalid_records_are_rejected_without_allocating_addresses(self):
        pigments = Pigments()
        first = mix_row(pigments, ROW_A)
        for mark in (0, Mark(0), Mark(2), Mark(True), Mark(1.0), Mark("1")):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                pigments.row(mark)
        for shadow, response in (
            ((*SHADOW, 254), RESPONSE_A),
            (SHADOW, (-1, 149, 161)),
            (SHADOW, (137, 256, 161)),
            (SHADOW, (137, 149, True)),
        ):
            with self.subTest(shadow=shadow, response=response), self.assertRaises(ValueError):
                mix_row(pigments, (shadow, LOW, HIGH, response))
        self.assertEqual(len(pigments), 1)
        self.assertEqual(pigments.row(first), ROW_A)


@unittest.skipIf(numpy is None, "Optional pigment decoding requires NumPy")
class PigmentProofTests(unittest.TestCase):
    def setUp(self):
        self.pigments = near_boundary()
        first = mix_row(self.pigments, ROW_A)
        second = mix_row(self.pigments, ROW_B)
        self.plate = Image.new("RGBA", (5, 1))
        self.plate.putdata(
            [
                first.vary(229, alpha=1).bytes(),
                second.vary(17, alpha=127).bytes(),
                second.vary(92, alpha=0).bytes(),
                first.vary(0, alpha=255).bytes(),
                (0, 0, 73, 0),
            ]
        )

    def test_index_chooses_each_visible_swatch_once_and_scales_coverage(self):
        source = Image.new("RGBA", (3, 2))
        source.putdata([(*LOW, 1), (*HIGH, 127), (*LOW, 255), (*SHADOW, 255), (*HIGH, 255), (1, 2, 3, 0)])
        original = source.tobytes()
        choices = {LOW: Mark(255, 229), HIGH: Mark(256, 17, 128), SHADOW: None}
        seen = []

        def choose(rgb):
            self.assertTrue(all(type(channel) is int for channel in rgb))
            seen.append(rgb)
            return choices[rgb]

        indexed = self.pigments.index(source, choose)

        self.assertCountEqual(seen, choices.keys())
        self.assertEqual((indexed.mode, indexed.size), ("RGBA", source.size))
        empty = (0, 0, 0, 0)
        marks = [(255, 0, 229, 1), (0, 1, 17, 64), (255, 0, 229, 255), empty, (0, 1, 17, 128), empty]
        response = [
            (*RESPONSE_A, 1),
            (*RESPONSE_B, 64),
            (*RESPONSE_A, 255),
            empty,
            (*RESPONSE_B, 128),
            empty,
        ]
        self.assertEqual(indexed.tobytes(), b"".join(map(bytes, marks)))
        self.assertEqual(self.pigments.decode(indexed, 3).tobytes(), b"".join(map(bytes, response)))
        self.assertEqual(source.tobytes(), original)

    def test_index_converts_rgb_and_skips_a_fully_transparent_source(self):
        source = Image.new("RGB", (1, 1), HIGH)
        indexed = self.pigments.index(source, {HIGH: Mark(256, 51)}.__getitem__)
        self.assertEqual(indexed.getpixel((0, 0)), (0, 1, 51, 255))

        source = Image.new("RGBA", (2, 2), (*HIGH, 0))

        def choose(rgb):
            self.fail(f"Transparent swatch was passed to choose: {rgb}")

        indexed = self.pigments.index(source, choose)
        self.assertEqual((indexed.mode, indexed.size, indexed.tobytes()), ("RGBA", (2, 2), bytes(16)))

    def test_index_rejects_bad_swatch_marks(self):
        source = Image.new("RGBA", (1, 1), (*HIGH, 255))
        for mark in (0, Mark(0), Mark(257, alpha=0), Mark(255, control=256), Mark(255, alpha=-1)):
            with self.subTest(mark=mark), self.assertRaises(ValueError):
                self.pigments.index(source, lambda _: mark)
        self.assertEqual(len(self.pigments), 256)

    def test_glaze_quantizes_and_reuses_rows_while_preserving_control_and_coverage(self):
        target = ((43, 47, 51), (85, 89, 93), (123, 127, 131), (233, 229, 225))
        target_mark = mix_row(self.pigments, target).vary(22, alpha=0)
        pixels = [
            Mark(255, 173, 127),
            Mark(255, 9, 1),
            Mark(255, 44, 219),
            Mark(256, 31),
            Mark(256, 92, 0),
            Mark(255, 249, 8),
        ]
        source = Image.new("RGBA", (7, 1))
        source.putdata([pixel.bytes() for pixel in pixels] + [(0, 0, 73, 0)])
        original = source.tobytes()
        amounts = [-1.0, 0.13, 0.25, 0.5, 1.0, 2.0, 1.0]

        glazed = self.pigments.glaze(source, target_mark, amounts, levels=4)

        self.assertEqual((glazed.mode, glazed.size), ("RGBA", source.size))
        self.assertEqual(len(self.pigments), 259)
        self.assertEqual(glazed.getchannel("B").tobytes(), source.getchannel("B").tobytes())
        self.assertEqual(glazed.getchannel("A").tobytes(), source.getchannel("A").tobytes())
        for x in (0, 4, 6):
            self.assertEqual(glazed.getpixel((x, 0)), source.getpixel((x, 0)))
        self.assertEqual(glazed.getpixel((1, 0))[:2], glazed.getpixel((2, 0))[:2])
        self.assertEqual(glazed.getpixel((5, 0))[:2], target_mark.bytes()[:2])

        quarter = ((19, 29, 39), (61, 71, 81), (99, 109, 119), (161, 169, 177))
        half = ((27, 35, 43), (69, 77, 85), (107, 115, 123), (206, 210, 214))
        for key, (quarter_rgb, half_rgb, target_rgb) in enumerate(zip(quarter, half, target)):
            with self.subTest(key=key):
                proof = self.pigments.decode(glazed, key)
                self.assertEqual(proof.getpixel((1, 0)), (*quarter_rgb, 1))
                self.assertEqual(proof.getpixel((2, 0)), (*quarter_rgb, 219))
                self.assertEqual(proof.getpixel((3, 0)), (*half_rgb, 255))
                self.assertEqual(proof.getpixel((5, 0)), (*target_rgb, 8))

        repeated = self.pigments.glaze(source, target_mark, amounts, levels=4)
        self.assertEqual(repeated.tobytes(), glazed.tobytes())
        self.assertEqual(len(self.pigments), 259)
        self.assertEqual(source.tobytes(), original)

    def test_glaze_accepts_zero_weight_and_returns_an_independent_plate(self):
        original = self.plate.tobytes()
        glazed = self.pigments.glaze(self.plate, Mark(256), 0)
        self.assertEqual(glazed.tobytes(), original)
        glazed.putpixel((0, 0), (0, 0, 0, 0))
        self.assertEqual(self.plate.tobytes(), original)
        self.assertEqual(len(self.pigments), 256)

    def test_glaze_rejects_invalid_weights_targets_and_plates(self):
        target = Mark(256)
        for amount in (float("nan"), float("inf"), [0, 1]):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                self.pigments.glaze(self.plate, target, amount)
        for levels in (0, 256, True, 2.0):
            with self.subTest(levels=levels), self.assertRaisesRegex(ValueError, "glaze levels"):
                self.pigments.glaze(self.plate, target, 0.5, levels=levels)
        with self.assertRaisesRegex(ValueError, "Unregistered pigment"):
            self.pigments.glaze(self.plate, Mark(257), 0.5)
        with self.assertRaisesRegex(ValueError, "RGBA"):
            self.pigments.glaze(self.plate.convert("RGB"), target, 0.5)
        unregistered = Image.new("RGBA", (1, 1), Mark(257).bytes())
        with self.assertRaisesRegex(ValueError, "Unregistered pigment"):
            self.pigments.glaze(unregistered, target, 0.5)
        self.assertEqual(len(self.pigments), 256)

    def test_glaze_validates_the_entire_plate_before_allocating_rows(self):
        for pixel, amount in (
            (Mark(257).bytes(), 0.5),
            (Mark(257).bytes(), [0.5, 0.0]),
            (Mark(257, alpha=0).bytes(), 0.5),
            ((0, 0, 0, 1), 0.0),
        ):
            with self.subTest(pixel=pixel, amount=amount):
                source = Image.new("RGBA", (2, 1))
                source.putdata([Mark(255).bytes(), pixel])
                original = source.tobytes()
                with self.assertRaisesRegex(ValueError, "Unregistered pigment"):
                    self.pigments.glaze(source, Mark(256), amount)
                self.assertEqual(len(self.pigments), 256)
                self.assertEqual(source.tobytes(), original)

    def test_decode_uses_both_address_bytes_without_premultiplying_rgb(self):
        original = self.plate.tobytes()
        self.assertEqual(self.plate.getpixel((0, 0)), (255, 0, 229, 1))
        self.assertEqual(self.plate.getpixel((1, 0)), (0, 1, 17, 127))
        for key, (first, second) in enumerate(zip(ROW_A, ROW_B)):
            with self.subTest(key=key):
                proof = self.pigments.decode(self.plate, key)
                expected = bytes((*first, 1, *second, 127, *second, 0, *first, 255, 0, 0, 0, 0))
                self.assertEqual(
                    (proof.mode, proof.size, proof.tobytes()), ("RGBA", self.plate.size, expected)
                )
                proof.putpixel((0, 0), (0, 0, 0, 0))
                self.assertEqual(self.plate.tobytes(), original)
        self.assertEqual(
            self.pigments.decode(self.plate).tobytes(), self.pigments.decode(self.plate, 1).tobytes()
        )

    def test_decode_rejects_bad_channels_keys_and_unregistered_addresses(self):
        for key in (-1, 4, True, 1.0):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "light key"):
                self.pigments.decode(self.plate, key)
        for mode in ("RGB", "L", "P"):
            with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "four-channel"):
                self.pigments.decode(Image.new(mode, (1, 1)))
        for pixel in ((0, 0, 217, 1), Mark(257, alpha=0).bytes(), Mark(65535).bytes()):
            with self.subTest(pixel=pixel), self.assertRaisesRegex(ValueError, "Unregistered pigment"):
                self.pigments.decode(Image.new("RGBA", (1, 1), pixel))

    def test_proof_retains_control_and_coverage_through_mask_roundtrip(self):
        original = self.plate.tobytes()
        drawing = self.pigments.proof(self.plate, clip="synthetic", pivot=(-3, 2))
        self.assertEqual((drawing.clip, drawing.pivot, drawing.size), ("synthetic", (-3, 2), (5, 1)))
        roles = [(layer.name, layer.role) for layer in drawing.layers]
        self.assertEqual(
            roles,
            [
                ("ink", "paint"),
                ("shadow", "guide"),
                ("day", "guide"),
                ("marks", "mask"),
                ("response", "mask"),
            ],
        )
        with TemporaryDirectory() as directory:
            saved = Path(directory) / "proof"
            drawing.save(saved)
            reopened = Drawing.load(saved)

        self.assertEqual([(layer.name, layer.role) for layer in reopened.layers], roles)
        marks = reopened.cel("marks").image
        self.assertEqual(marks.tobytes(), original)
        for key, name in enumerate(("shadow", "ink", "day", "response")):
            with self.subTest(layer=name):
                recovered = self.pigments.decode(marks, key)
                stored = reopened.cel(name).image
                self.assertEqual(stored.tobytes(), recovered.tobytes())
                self.assertEqual(stored.getchannel("A").tobytes(), bytes((1, 127, 0, 255, 0)))
        marks.putpixel((1, 0), (0, 0, 0, 0))
        self.assertEqual(drawing.cel("marks").image.tobytes(), original)
        self.assertEqual(self.plate.tobytes(), original)

    def test_sequence_roundtrip_keeps_cel_order_layers_pivot_and_holds(self):
        frames = [self.plate, self.plate.transpose(Image.Transpose.FLIP_LEFT_RIGHT)]
        drawing = self.pigments.sequence(iter(frames), holds=iter([23, 71]), clip="series", pivot=(-8, 3))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "series"
            drawing.save(path)
            reopened = Drawing.load(path)

        self.assertEqual(
            (reopened.clip, reopened.pivot, reopened.size), ("series", (-8, 3), self.plate.size)
        )
        self.assertEqual([frame.ms for frame in reopened.frames], [23, 71])
        for i, marks in enumerate(frames):
            with self.subTest(frame=i):
                self.assertEqual(reopened.cel("marks", i).image.tobytes(), marks.tobytes())
                for key, name in enumerate(("shadow", "ink", "day", "response")):
                    expected = self.pigments.decode(marks, key)
                    self.assertEqual(reopened.cel(name, i).image.tobytes(), expected.tobytes())

    def test_portable_drawings_ignore_foreign_rows_and_insertion_order(self):
        tables = Pigments(), near_boundary()
        copies = []
        for i, pigments in enumerate(tables):
            if i:
                mix_row(pigments, ROW_B)
            a = mix_row(pigments, ROW_A).vary(37, alpha=200)
            b = mix_row(pigments, ROW_B).vary(131, alpha=50)
            first, second = (Image.new("RGBA", (4, 2)) for _ in range(2))
            first.putpixel((1, 0), b.bytes())
            second.putpixel((0, 1), a.bytes())
            sheet = pigments.sequence([first, second], holds=[10, 170], portable=True)
            copies.append(sheet)
            self.assertEqual(sheet.layer("marks").images[0].getpixel((1, 0)), (2, 0, 131, 50))
            self.assertEqual(sheet.layer("marks").images[1].getpixel((0, 1)), (1, 0, 37, 200))
            self.assertEqual(
                [x.tobytes() for x in pigments.pick_up(sheet)], [first.tobytes(), second.tobytes()]
            )
        self.assertEqual(copies[0].fingerprint(), copies[1].fingerprint())
        self.assertEqual(len(tables[0]), 2)
        self.assertEqual(len(tables[1]), 256)

    def test_sequence_rejects_empty_mismatched_and_invalid_poses(self):
        for frames, holds, error in (
            ([], [], "hold"),
            ([self.plate], [], "hold"),
            ([None], [23], "RGBA|image"),
            ([self.plate, Image.new("RGBA", (1, 1))], [23, 71], "common RGBA"),
            ([self.plate.convert("RGB")], [23], "common RGBA"),
            ([self.plate], [0], "hold"),
            ([self.plate], [600001], "hold"),
            ([self.plate], [True], "hold"),
            ([Image.new("RGBA", (1, 1), Mark(257).bytes())], [23], "Unregistered pigment"),
        ):
            with self.subTest(error=error, holds=holds), self.assertRaisesRegex(ValueError, error):
                self.pigments.sequence(frames, holds=holds)

    def test_pick_up_rebuilds_saved_edited_rows_and_coverage_in_a_different_table(self):
        drawing = self.pigments.sequence([self.plate, self.plate], holds=[23, 71])
        edited = ((3, 5, 7), (22, 34, 56), (65, 67, 69), (23, 45, 67))
        for name, rgb, alpha in zip(("shadow", "ink", "day", "response"), edited, (1, 173, 249, 12)):
            drawing.cel(name).image.putpixel((0, 0), (*rgb, alpha))
        drawing.cel("marks").image.putpixel((0, 0), (250, 251, 211, 0))

        added = (123, 125, 127)
        drawing.cel("ink").image.putpixel((2, 0), (*added, 1))
        for name in ("shadow", "day", "response"):
            drawing.cel(name).image.putpixel((2, 0), (22, 33, 44, 0))
        drawing.cel("ink").image.putpixel((3, 0), (*LOW, 0))
        drawing.cel("marks").image.putpixel((3, 0), Mark(255, 52).bytes())

        with TemporaryDirectory() as directory:
            path = Path(directory) / "edits"
            drawing.save(path)
            reopened = Drawing.load(path)

        before = reopened.fingerprint()
        destination = Pigments()
        second = mix_row(destination, ROW_B)
        first = mix_row(destination, ROW_A)
        imported, unedited = destination.pick_up(reopened)

        self.assertEqual(len(destination), 4)
        self.assertEqual(reopened.fingerprint(), before)
        self.assertEqual(unedited.getpixel((0, 0)), first.vary(229, alpha=1).bytes())
        self.assertEqual(unedited.getpixel((1, 0)), second.vary(17, alpha=127).bytes())
        self.assertEqual(imported.getpixel((1, 0)), unedited.getpixel((1, 0)))
        self.assertEqual(imported.getchannel("B").tobytes(), bytes((211, 17, 92, 52, 73)))
        self.assertEqual(imported.getchannel("A").tobytes(), bytes((173, 127, 1, 0, 0)))
        self.assertEqual(imported.getpixel((3, 0)), (0, 0, 52, 0))
        fallback = (added, added, added, (0, 0, 0))
        for key, (edited_rgb, fallback_rgb) in enumerate(zip(edited, fallback)):
            with self.subTest(key=key):
                decoded = destination.decode(imported, key)
                self.assertEqual(decoded.getpixel((0, 0)), (*edited_rgb, 173))
                self.assertEqual(decoded.getpixel((2, 0)), (*fallback_rgb, 1))

    def test_pick_up_keeps_control_in_an_empty_ink_cel(self):
        blank = Image.new("RGBA", (1, 1), (0, 0, 81, 0))
        drawing = self.pigments.sequence([blank], holds=[23])
        drawing.cel("shadow").image.putpixel((0, 0), (*SHADOW, 255))
        drawing.cel("response").image.putpixel((0, 0), (*RESPONSE_A, 255))
        destination = Pigments()

        (imported,) = destination.pick_up(drawing)

        self.assertEqual(imported.getpixel((0, 0)), (0, 0, 81, 0))
        self.assertEqual(len(destination), 0)

    def test_pick_up_rejects_missing_layers_and_invalid_cel_data(self):
        missing_layers = Drawing(1, 1)
        missing_layers.cel().image.putpixel((0, 0), (*LOW, 255))
        missing_guides = Drawing(1, 1)
        missing_guides.add_layer("marks", "mask")
        wrong_mode = self.pigments.proof(self.plate)
        wrong_mode.layer("response").images[0] = Image.new("RGB", self.plate.size)
        destination = Pigments()
        invalid = (
            ("missing drawing", None, "drawing"),
            ("missing layers", missing_layers, "layer"),
            ("missing guides in empty cel", missing_guides, "layer"),
            ("wrong response mode", wrong_mode, "RGBA"),
        )
        for case, drawing, error in invalid:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, error):
                destination.pick_up(drawing)
        self.assertEqual(len(destination), 0)

    def test_pick_up_rolls_back_rows_and_can_retry_when_a_later_cel_overflows_the_table(self):
        frames = [Image.new("RGBA", (1, 1), Mark(address).bytes()) for address in (255, 256)]
        drawing = self.pigments.sequence(frames, holds=[23, 71])
        destination = Pigments()
        black = (0, 0, 0)
        for address in range(1, 65535):
            destination.mix((address % 256, address // 256, 0), black, black)

        with self.assertRaisesRegex(ValueError, "pigment"):
            destination.pick_up(drawing)

        self.assertEqual(len(destination), 65534)
        self.assertEqual(destination.row(Mark(65534)), ((254, 255, 0), black, black, black))
        drawing.remove(1)
        (imported,) = destination.pick_up(drawing)
        self.assertEqual(len(destination), 65535)
        self.assertEqual(imported.getpixel((0, 0)), Mark(65535).bytes())
        self.assertEqual(destination.row(Mark(65535)), ROW_A)

    def test_indexed_landscape_keeps_proofs_and_address_masks_registered_in_folio(self):
        first = Image.new("RGBA", (12, 8))
        first.paste(self.plate, (2, 3))
        second = Image.new("RGBA", (9, 10))
        second.paste(Mark(256, 183, 199).bytes(), (3, 5, 9, 7))
        blank = Image.new("RGBA", (2, 3))
        frames = [first, second, blank]
        pivots = [(-1, 12), (8, -4), (-3, -8)]
        holds = [1, 600000, 7]
        expected_marks = [
            self.plate.crop((0, 0, 4, 1)),
            second.crop((3, 5, 9, 7)),
            blank.crop((0, 0, 1, 1)),
        ]
        palette = self.pigments.texture()
        landscape = Landscape(page_size=16)
        landscape.add_indexed("indexed", self.pigments, frames, pivots=pivots, holds=holds)
        landscape.add_plate("pigments", palette)
        first.putpixel((2, 3), (0, 0, 0, 0))

        with TemporaryDirectory() as directory:
            path = Path(directory) / "indexed.wpbank"
            landscape.write(path, {"label": "indexed test"})
            with FolioReader(path) as reader:
                entries = reader.entries
                images = {}
                for position, entry in enumerate(entries):
                    with Image.open(io.BytesIO(reader.read_png(position))) as png:
                        images[entry["key"]] = png.copy()

        self.assertEqual(images["plate/pigments"].tobytes(), palette.tobytes())
        layout = entries[-1]["meta"]
        self.assertEqual(layout["scene"], {"label": "indexed test"})
        rects = layout["clips"]["indexed"]
        registrations = [[4, 1, -3, 9, 1], [6, 2, 5, -9, 600000], [1, 1, -3, -8, 7]]
        self.assertEqual([row[3:] for row in rects], registrations)
        for rect, marks in zip(rects, expected_marks):
            with self.subTest(rect=rect):
                page, x, y, w, h, *_ = rect
                box = (x, y, x + w, y + h)
                mask = images[f"map/{page}"].crop(box)
                proof = images[f"paint/{page}"].crop(box)
                self.assertEqual(mask.tobytes(), marks.tobytes())
                self.assertEqual(proof.tobytes(), self.pigments.decode(marks).tobytes())

    def test_indexed_landscape_rejects_invalid_frames_without_registering_the_clip(self):
        landscape = Landscape(page_size=16)
        for frames, pivots, holds, error in (
            ([], [], [], "frame"),
            ([self.plate], [(0, 0)], [], "hold"),
            ([self.plate], [], [10], "pivot"),
            ([self.plate.convert("RGB")], [(0, 0)], [10], "RGBA"),
            ([self.plate], [(1.0, 0)], [10], "integer"),
            ([self.plate], [(0, 0)], [0], "hold"),
            ([Image.new("RGBA", (15, 1), Mark(255).bytes())], [(0, 0)], [10], "does not fit"),
            ([Image.new("RGBA", (1, 1), Mark(257).bytes())], [(0, 0)], [10], "Unregistered pigment"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                landscape.add_indexed("indexed", self.pigments, frames, pivots=pivots, holds=holds)
            self.assertNotIn("indexed", landscape.clips)

        frames = [self.plate, self.plate.convert("RGB")]
        with self.assertRaisesRegex(ValueError, "RGBA"):
            landscape.add_indexed("indexed", self.pigments, frames, pivots=[(0, 0)] * 2, holds=[10, 10])
        self.assertNotIn("indexed", landscape.clips)
        with self.assertRaisesRegex(ValueError, "pigment table"):
            landscape.add_indexed("indexed", None, [self.plate], pivots=[(0, 0)], holds=[10])
        landscape.add_indexed("indexed", self.pigments, [self.plate], pivots=[(0, 0)], holds=[10])
        with self.assertRaisesRegex(ValueError, "unique nonempty"):
            landscape.add_indexed("indexed", self.pigments, [self.plate], pivots=[(0, 0)], holds=[10])


class PatchTests(unittest.TestCase):
    def setUp(self):
        self.corners = ((10, -4), (26, -4), (26, 20), (10, 20))
        self.patch = Patch((8, 8), self.corners)

    def test_coons_guide_interpolates_corners_sag_and_center(self):
        corners = ((-2, 1), (10, 3), (12, 11), (-4, 9))
        patch = Patch((8, 6), corners, top=(1, -3), right=(3, 2), bottom=(-2, 4), left=(-4, -1))
        for grid, expected in (
            *zip(((0, 0), (8, 0), (8, 6), (0, 6)), corners),
            ((4, 0), (5, -1)),
            ((8, 3), (14, 9)),
            ((4, 6), (2, 14)),
            ((0, 3), (-7, 4)),
            ((2, 0), (1.75, -0.75)),
            ((4, 3), (3, 7)),
        ):
            with self.subTest(grid=grid):
                self.assertEqual(patch(*grid), expected)

    def test_grid_extends_past_edges_and_paths_keep_joins(self):
        self.assertEqual(self.patch(-2, 10), (6, 26))
        self.assertEqual(
            self.patch.path((0, 0), (6, 0), (6, 4), step=3),
            [(10, -4), (16, -4), (22, -4), (22, 2), (22, 8)],
        )
        self.assertEqual(
            self.patch.outline(2, 2, 4, 2, step=2),
            [(14, 2), (18, 2), (22, 2), (22, 8), (18, 8), (14, 8), (14, 2)],
        )

    def test_guide_rejects_invalid_dimensions_coordinates_and_path_sizes(self):
        for dimensions in ((0, 8), (8, -1), (float("inf"), 8), (8, float("nan"))):
            with self.subTest(size=dimensions), self.assertRaisesRegex(ValueError, "dimensions"):
                Patch(dimensions, self.corners)
        with self.assertRaisesRegex(ValueError, "coordinates"):
            Patch((8, 8), self.corners, top=(float("inf"), 0))
        with self.assertRaisesRegex(ValueError, "points"):
            self.patch.path()
        for step in (0, -1, float("inf"), float("nan")):
            with self.subTest(step=step), self.assertRaisesRegex(ValueError, "step"):
                self.patch.path((0, 0), (8, 8), step=step)
        with self.assertRaisesRegex(ValueError, "shorter lines"):
            self.patch.path((0, 0), (65536, 0), step=1)


if __name__ == "__main__":
    unittest.main()

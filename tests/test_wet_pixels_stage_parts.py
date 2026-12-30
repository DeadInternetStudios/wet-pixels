"""Compose a layered cel from ink addresses and compare it with the painted pose bank."""

import sys
import tempfile
import unittest
from base64 import b64decode
from hashlib import sha256
from pathlib import Path

from PIL import Image, ImageColor, features

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "skills/pixel/scripts"), str(ROOT)]
from examples.first_room import make_plan
from examples.wharf import maple
from wet_pixels import Drawing, stage, stage_parts, wind
from wet_pixels.vault import read_json

TRUNK, MOSS, LEAF = "#51382f", "#4f7a4a", "#d6603a"
TRACKS = {"branch": [(1, 0), (2, 0)], "leaf": [(2, -1), (1, 1)]}


def stem():
    """A root, a branch and a leaf in 12 x 10. The leaf covers part of the branch and has one hole."""
    doc = Drawing(12, 10, pivot=(6, 10))
    doc.layers.clear()
    for name, ink, dots in (
        ("trunk", TRUNK, [(5, y) for y in range(3, 10)] + [(6, 9)]),
        ("branch", MOSS, [(x, 4) for x in range(3, 8)]),
        ("leaf", LEAF, [(2, 3), (3, 3), (4, 3), (2, 4), (4, 4), (3, 5)]),
    ):
        image = doc.add_layer(name, "paint").images[0]
        for dot in dots:
            image.putpixel(dot, (*ImageColor.getrgb(ink), 255))
    return doc


class StageParts(unittest.TestCase):
    def check(self, doc, tracks, levels):
        score = stage_parts.compile_score(doc, tracks, levels=levels)
        # Use distinct high nibbles on the two axes to catch a swapped address.
        places, x = [], 300
        for part in score.parts:
            places.append((x, 516))
            x += part.paint.width
        paint = Image.new("RGBA", (x, 516 + max(p.paint.height for p in score.parts)))
        for part, at in zip(score.parts, places, strict=True):
            paint.paste(part.paint, at)
        ident, rects = stage_parts.write_ident(score.parts, places)
        bank = wind.clusters(doc, tracks, levels=levels)
        self.assertEqual(len(score.pose), bank.count)
        for i in range(bank.count):
            page = stage_parts.compose(score, ident, rects, score.pose[i])
            want = bank.flatten(i)
            self.assertEqual(stage_parts.decode(page, paint).tobytes(), want.tobytes(), f"pose {i}")
        return score

    def test_every_pose_matches_the_painted_bank(self):
        score = self.check(stem(), TRACKS, 2)
        self.assertEqual(score.pose, [0, 1, 2, 3, 4, 4, 5, 6, 7, 8])
        self.assertEqual(score.arrangements[0], ((0, 0), (-1, 0), (-2, -1)))
        self.assertEqual(score.arrangements[8], ((0, 0), (2, 0), (1, 1)))

    def test_the_maple_keeps_all_84_poses(self):
        with tempfile.TemporaryDirectory() as folder:
            maple(Path(folder))
            doc = Drawing.load(Path(folder) / "maple-source")
            tracks = read_json(Path(folder) / "maple-motion.json")["tracks"]
            score = self.check(doc, tracks, 3)
        self.assertEqual((len(score.pose), len(score.arrangements)), (84, 39))
        self.assertEqual(sum(p.paint.width * p.paint.height for p in score.parts), 7575)
        self.assertEqual(len(stage_parts.pack_offsets(score)), 1040)

    def test_example_room_compiles_to_the_released_bytes(self):
        # Wet Pixels 0.2.0, built with Pillow 10.0.1 (zlib) and 13.0.0 (zlib-ng).
        # Hash all compiled files by name and content. The installed add-on is copied separately.
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root / "compiled"
            stage.build(make_plan(root), output, root=root)
            digest = sha256()
            for path in sorted(output.iterdir()):
                if path.name != "addons":
                    digest.update(path.name.encode() + b"\0" + sha256(path.read_bytes()).digest())
            complete = sha256()
            for path in sorted(p for p in output.rglob("*") if p.is_file()):
                name = path.relative_to(output).as_posix().encode()
                complete.update(name + b"\0" + sha256(path.read_bytes()).digest())
        expected = (
            "11d2c7747f83fa3602c43b9404832382f4fd27935af26396ab6c4bfc97c4635d"
            if "zlib-ng" in features.version_codec("zlib")
            else "55da8d0d8137c28cdcaf28e3653dc575b53ba42c0b27329fb748c7218cf07797"
        )
        self.assertEqual(digest.hexdigest(), expected)
        expected_project = (
            "749fdc31c566999bc96f4e06035c25997bdd68b284c642c2e3c01bcda39b03c3"
            if "zlib-ng" in features.version_codec("zlib")
            else "f332471fb565f73a39b3a77d0000fd9e0b819266e0ba88ed46d2105251023406"
        )
        self.assertEqual(complete.hexdigest(), expected_project)

    def test_soft_alpha_uses_the_baked_bank(self):
        doc = stem()
        doc.layers[2].images[0].putpixel((3, 5), (214, 96, 58, 180))
        with self.assertRaisesRegex(stage_parts.Bake, "leaf has soft alpha"):
            stage_parts.compile_score(doc, TRACKS, levels=2)

    def test_the_origin_stays_empty(self):
        score = stage_parts.compile_score(stem(), TRACKS, levels=2)
        with self.assertRaisesRegex(ValueError, "reserved"):
            stage_parts.write_ident(score.parts, [(0, 0), (9, 0), (18, 0)])

    def test_multiple_cels_use_the_baked_bank(self):
        doc = stem()
        doc.insert(1, copy_from=0)
        with self.assertRaisesRegex(stage_parts.Bake, "more than one cel"):
            stage_parts.compile_score(doc, TRACKS)

    def test_nonpaint_layers_use_the_baked_bank(self):
        for role in ("guide", "mask", "normal", "specular"):
            with self.subTest(role=role):
                doc = stem()
                doc.add_layer("detail", role)
                with self.assertRaises(stage_parts.Bake) as failure:
                    stage_parts.compile_score(doc, TRACKS)
                self.assertIn("detail", str(failure.exception))
                self.assertIn(role, str(failure.exception))

    def test_oversized_cells_use_the_baked_bank(self):
        for size in ((511, 12), (12, 511)):
            with self.subTest(size=size):
                doc = Drawing(*size)
                doc.layer("ink").images[0].putpixel((1, 1), (255, 255, 255, 255))
                with self.assertRaisesRegex(stage_parts.Bake, "510"):
                    stage_parts.compile_score(doc, {"ink": [(0, 0)]})

    def test_a_fitting_cell_can_exceed_the_baked_bank_budget(self):
        doc = Drawing(510, 510)
        doc.cel().image.putpixel((255, 255), (1, 2, 3, 255))
        tracks = {"ink": [(1, 0)] * 10}
        with self.assertRaisesRegex(ValueError, "smaller cluster bank"):
            wind.clusters(doc, tracks)
        score = stage_parts.compile_score(doc, tracks)
        self.assertEqual((score.cell, score.phases, score.levels), (doc.size, 10, 3))
        self.assertEqual((score.parts[0].at, score.parts[0].paint.size), ((255, 255), (1, 1)))
        self.assertEqual((len(score.pose), len(score.arrangements)), (70, 3))

    def assert_bad_tracks_match(self, doc, tracks, *, levels=3):
        with self.assertRaises(ValueError) as baked:
            wind.clusters(doc, tracks, levels=levels)
        with self.assertRaises(ValueError) as composed:
            stage_parts.compile_score(doc, tracks, levels=levels)
        self.assertIs(type(composed.exception), ValueError)
        self.assertEqual(str(composed.exception), str(baked.exception))

    def test_invalid_tracks_match_baked_errors(self):
        doc = stem()
        for case, tracks in (
            ("not a mapping", None),
            ("no tracks", {}),
            ("unknown layer", {"missing": [(0, 0)]}),
            ("unequal phases", {"branch": [(0, 0)], "leaf": [(0, 0), (0, 0)]}),
            ("empty path", {"leaf": []}),
            ("invalid path", {"leaf": "00"}),
            ("short point", {"leaf": [(0,)]}),
            ("fractional coordinate", {"leaf": [(0, 0.5)]}),
            ("lateral travel", {"leaf": [(3, 0)]}),
            ("vertical travel", {"leaf": [(0, -4)]}),
            ("pose limit", {"leaf": [(0, 0)] * 586}),
        ):
            with self.subTest(case=case):
                self.assert_bad_tracks_match(doc, tracks)

    def test_invalid_levels_match_baked_errors(self):
        doc = stem()
        for levels in (0, 32, False, 2.5, "3"):
            with self.subTest(levels=levels):
                self.assert_bad_tracks_match(doc, TRACKS, levels=levels)

    def test_offsets_are_little_endian_signed_in_paint_order(self):
        tracks = {"branch": [(2, 1)], "leaf": [(-1, -3)]}
        score = stage_parts.compile_score(stem(), tracks, levels=1)
        expected = bytes.fromhex(
            "00 00 00 00  fe ff 01 00  01 00 fd ff "  # Left
            "00 00 00 00  00 00 00 00  00 00 00 00 "  # Calm
            "00 00 00 00  02 00 01 00  ff ff fd ff"  # Right
        )
        self.assertEqual(b64decode(stage_parts.pack_offsets(score), validate=True), expected)

    def test_identity_pixels_encode_full_addresses_and_clear_holes(self):
        paint = Image.new("RGBA", (2, 2), (60, 90, 120, 0))
        paint.putpixel((0, 0), (60, 90, 120, 255))
        paint.putpixel((1, 1), (60, 90, 120, 255))
        part = stage_parts.Part("leaf", (0, 0), paint)
        for at, first, last in (
            ((0x234, 0xA56), (0x34, 0x56, 0xA2, 255), (0x35, 0x57, 0xA2, 255)),
            ((4094, 4094), (254, 254, 255, 255), (255, 255, 255, 255)),
        ):
            with self.subTest(at=at):
                ident, [(x, y, _, _)] = stage_parts.write_ident([part], [at])
                self.assertEqual(ident.getpixel((x, y)), first)
                self.assertEqual(ident.getpixel((x + 1, y + 1)), last)
                self.assertEqual(ident.getpixel((x + 1, y)), (0, 0, 0, 0))
                self.assertEqual(ident.getpixel((x, y + 1)), (0, 0, 0, 0))

    def test_atlas_placements_stay_within_twelve_bit_bounds(self):
        part = stage_parts.Part("leaf", (0, 0), Image.new("RGBA", (2, 2), (60, 90, 120, 255)))
        for at in ((-1, 1), (1, -1), (4096, 0), (0, 4096), (4095, 1), (1, 4095)):
            with self.subTest(at=at), self.assertRaises(ValueError):
                stage_parts.write_ident([part], [at])

    def test_identity_strip_wraps_below_the_tallest_part_in_each_row(self):
        sizes = [(510, 3), (510, 7), (4, 2), (510, 2), (510, 4), (5, 3)]
        parts = [
            stage_parts.Part(f"piece-{i}", (0, 0), Image.new("RGBA", size, (60, 90, 120, 255)))
            for i, size in enumerate(sizes)
        ]
        ident, rects = stage_parts.write_ident(parts, [(1, i * 10) for i in range(len(parts))])
        self.assertEqual(ident.width, 1024)
        self.assertEqual(
            rects,
            [
                (0, 0, 510, 3),
                (510, 0, 510, 7),
                (1020, 0, 4, 2),
                (0, 7, 510, 2),
                (510, 7, 510, 4),
                (0, 11, 5, 3),
            ],
        )
        self.assertEqual(ident.getpixel((4, 13)), (5, 52, 0, 255))

    def test_empty_paint_layers_do_not_join_arrangements(self):
        doc = stem()
        blank = doc.add_layer("blank", before="branch").images[0]
        blank.putpixel((0, 0), (60, 90, 120, 0))
        score = self.check(doc, {"blank": [(1, 0), (-1, 0)]}, 2)
        self.assertEqual([part.name for part in score.parts], ["trunk", "branch", "leaf"])
        self.assertEqual(score.arrangements, [((0, 0),) * 3])
        self.assertEqual(score.pose, [0] * 10)

    def test_all_empty_layers_compile_to_one_transparent_arrangement(self):
        doc = Drawing(4, 3)
        doc.add_layer("blank")
        score = stage_parts.compile_score(doc, {"ink": [(1, 0), (-1, 0)]}, levels=1)
        self.assertEqual(score.parts, [])
        self.assertEqual(score.arrangements, [()])
        self.assertEqual(score.pose, [0] * 6)
        ident, rects = stage_parts.write_ident(score.parts, [])
        self.assertEqual(rects, [])
        page = stage_parts.compose(score, ident, rects, score.pose[0])
        self.assertEqual(page.size, doc.size)
        self.assertEqual(page.tobytes(), doc.flatten().tobytes())
        decoded = stage_parts.decode(page, Image.new("RGBA", (1, 1)))
        self.assertEqual(decoded.tobytes(), doc.flatten().tobytes())


if __name__ == "__main__":
    unittest.main()

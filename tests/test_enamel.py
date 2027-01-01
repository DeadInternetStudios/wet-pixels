"""Check editable enamel layers and their relief atlas encoding."""

import io
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels.enamel import imprint, layer
from wet_pixels.folio import FolioReader
from wet_pixels.landscape import Landscape, Medium, relief
from wet_pixels.pigment import Pigments

try:
    import numpy
except ImportError:
    numpy = None


@unittest.skipIf(numpy is None, "Optional enamel relief requires NumPy")
class EnamelTests(unittest.TestCase):
    def test_layer_preserves_grid_registration_and_normalizes_vectors(self):
        normals = [[(3e307, 0, 4e307), (0, -4, 3), (0, 0, 2)], [(-5, 0, 0), (0, 7, 0), (3, 4, 0)]]
        film = layer(normals, (0.0, 0.5, 1.0))

        self.assertEqual((film.mode, film.size), ("RGBA", (3, 2)))
        expected = (
            ((204, 128, 0, 255), (128, 26, 128, 255), (128, 128, 255, 255)),
            ((1, 128, 0, 255), (128, 255, 128, 255), (204, 230, 255, 255)),
        )
        for y, row in enumerate(expected):
            for x, pixel in enumerate(row):
                with self.subTest(x=x, y=y):
                    self.assertEqual(film.getpixel((x, y)), pixel)

    def test_layer_leaves_deselected_zero_and_rear_normals_unpainted(self):
        normals = [[(0, 0, 1), (0, 0, 1), (0, 0, 0), (0, 1, -1), (1e308, 0, -1e-308)]]
        film = layer(normals, 0.25, mask=[[True, False, True, True, True]])

        self.assertEqual(film.tobytes(), bytes((128, 128, 64, 255)) + bytes(16))

    def test_layer_rejects_empty_malformed_or_nonfinite_normal_grids(self):
        for field in (
            [],
            [[]],
            [[0, 0, 1]],
            [[(1, 2)]],
            [[(float("nan"), 0, 1)]],
            [[(0, 0, float("inf"))]],
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "finite xyz"):
                layer(field, 0.5)

    def test_layer_rejects_invalid_thickness_and_selection(self):
        normals = [[(0, 0, 1), (0, 0, 1)]]
        for thickness in (-0.01, 1.01, float("nan"), float("inf"), [0.1, 0.2, 0.3]):
            with self.subTest(thickness=thickness), self.assertRaises(ValueError):
                layer(normals, thickness)
        for mask in ([[1, 0]], [True, False], [[True], [False]]):
            with self.subTest(mask=mask), self.assertRaisesRegex(ValueError, "boolean selection"):
                layer(normals, 0.5, mask=mask)

    def test_all_thickness_codes_are_disjoint_from_ordinary_metal(self):
        paint = Image.new("RGBA", (8, 6))
        ink = (68, 109, 141, 255)
        for x in range(8):
            paint.putpixel((x, 5), ink)
            for bit, y in ((1, 0), (2, 2), (4, 4)):
                if not x & bit:
                    paint.putpixel((x, y), ink)
        ordinary = relief(paint, 9, Medium.METAL).crop((0, 5, 8, 6))
        film = layer([[(0, 0, 1)] * 8], [grade / 7 for grade in range(8)])
        coated = imprint(ordinary, film)

        ordinary_blue = ordinary.getchannel("B").tobytes()
        coated_blue = coated.getchannel("B").tobytes()
        self.assertEqual(ordinary_blue, bytes((160, 163, 164, 167, 168, 171, 172, 175)))
        self.assertEqual(coated_blue, bytes((161, 162, 165, 166, 169, 170, 173, 174)))
        self.assertTrue(set(coated_blue).isdisjoint(ordinary_blue))
        self.assertEqual(coated.getchannel("G").tobytes(), bytes((0x88,)) * 8)

    def test_figure_film_keeps_the_diffuse_class_and_can_reload_legacy_coats(self):
        paint = Image.new("RGBA", (8, 1), (190, 82, 42, 255))
        living = relief(paint, 9, Medium.FIGURE)
        film = layer([[(0, 0, 1)] * 8], [i / 7.0 for i in range(8)])
        coated = imprint(living, film)
        legacy = imprint(living, film, metal_only=True)
        self.assertEqual(coated.getchannel("B").tobytes(), bytes((81, 82, 85, 86, 89, 90, 93, 94)))
        self.assertEqual(legacy.getchannel("B").tobytes(), bytes((161, 162, 165, 166, 169, 170, 173, 174)))
        for ch in "RGA":
            self.assertEqual(coated.getchannel(ch).tobytes(), legacy.getchannel(ch).tobytes())

    def test_imprint_projects_hand_edited_normals_to_the_disk_before_packing(self):
        data = Image.new("RGBA", (5, 1), (21, 0x88, 160, 255))
        film = Image.new("RGBA", data.size)
        vectors = ((255, 255), (1, 255), (0, 0), (255, 218), (128, 1))
        film.putdata([(*xy, 0, 255) for xy in vectors])

        coated = imprint(data, film)

        self.assertEqual(coated.getchannel("G").tobytes(), bytes((0xDD, 0x3D, 0x33, 0xEC, 0x81)))

    def test_imprint_requires_selected_opaque_paint_and_preserves_height_and_alpha(self):
        alphas = ((255, 0), (255, 127), (255, 128), (254, 255), (128, 255), (1, 255), (0, 255))
        data = Image.new("RGBA", (len(alphas), 1))
        film = Image.new("RGBA", data.size)
        data.putdata([(30 + x, 0x79, 168, alpha) for x, (alpha, _) in enumerate(alphas)])
        film.putdata([(128, 255, 255, selection) for _, selection in alphas])
        original_data, original_film = data.tobytes(), film.tobytes()

        coated = imprint(data, film)

        expected = data.copy()
        expected.putpixel((2, 0), (32, 0x8F, 174, 255))
        self.assertEqual(coated.tobytes(), expected.tobytes())
        self.assertEqual(data.tobytes(), original_data)
        self.assertEqual(film.tobytes(), original_film)

    def test_imprint_rejects_unregistered_or_non_rgba_images(self):
        data = Image.new("RGBA", (2, 3))
        gray = Image.new("L", data.size)
        for base, film in ((data, Image.new("RGBA", (3, 2))), (data, gray), (gray, data), (data, None)):
            with self.subTest(base=base, film=film), self.assertRaisesRegex(ValueError, "registered RGBA"):
                imprint(base, film)

    def test_add_and_add_toned_register_enamel_with_trimmed_frames(self):
        pigments = Pigments()
        ink = pigments.mix((10, 20, 30), (40, 50, 60), (70, 80, 90))
        size = (8, 9)
        origins = ((2, 3), (4, 5))
        layers = [Image.new("RGBA", size), Image.new("RGBA", size)]
        shared = Image.new("RGBA", size)
        shared.putpixel((0, 0), (255, 255, 255, 255))
        marks = []
        edited = (((0, 0), 0xF8, 161), ((1, 0), 0x81, 174))
        for index, (x, y) in enumerate(origins):
            frame = Image.new("RGBA", size)
            frame.putpixel((x, y), ink.vary(45).bytes())
            frame.putpixel((x + 1, y), ink.vary(81).bytes())
            frame.putpixel((x + 1, y + 1), ink.vary(173, alpha=127).bytes())
            marks.append(frame)
            (dx, dy), _, _ = edited[index]
            swatch = ((255, 128, 0, 255), (128, 1, 255, 255))[index]
            layers[index].putpixel((x + dx, y + dy), swatch)
            shared.putpixel((x + dx, y + dy), swatch)

        proofs = [pigments.decode(frame, 2) for frame in marks]
        landscape = Landscape(page_size=16)
        settings = {"pivot": (3, 8), "holds": [29, 73], "medium": Medium.STONE}
        landscape.add("painted", proofs, enamel=layers, **settings)
        landscape.add_toned("toned", pigments, marks, enamel=shared, **settings)

        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "enamel.wpbank"
            landscape.write(path, {})
            with FolioReader(path) as reader:
                layout = reader.entries[-1]["meta"]
                images = {}
                for position, entry in enumerate(reader.entries):
                    if entry["key"].startswith(("paint/", "map/")):
                        with Image.open(io.BytesIO(reader.read_png(position))) as png:
                            images[entry["key"]] = png.copy()

        self.assertEqual(layout["toned"], ["toned"])
        for name, sources in (("painted", proofs), ("toned", marks)):
            for index, (row, (x, y)) in enumerate(zip(layout["clips"][name], origins, strict=True)):
                with self.subTest(clip=name, frame=index):
                    page, u, v, w, h, px, py, hold = row
                    self.assertEqual((w, h, px, py, hold), (2, 2, 3 - x, 8 - y, (29, 73)[index]))
                    atlas_box = (u, v, u + w, v + h)
                    source_box = (x, y, x + w, y + h)
                    paint = images[f"paint/{page}"].crop(atlas_box)
                    self.assertEqual(paint.tobytes(), sources[index].crop(source_box).tobytes())
                    expected = relief(proofs[index].crop(source_box), py, Medium.STONE)
                    point, green, blue = edited[index]
                    height, _, _, alpha = expected.getpixel(point)
                    expected.putpixel(point, (height, green, blue, alpha))
                    self.assertEqual(images[f"map/{page}"].crop(atlas_box).tobytes(), expected.tobytes())

    def test_add_and_add_toned_reject_bad_enamel_lengths_sizes_and_modes(self):
        pigments = Pigments()
        ink = pigments.mix((10, 20, 30), (40, 50, 60), (70, 80, 90))
        frame = Image.new("RGBA", (4, 5), ink.bytes())
        frames = [frame, frame]
        landscape = Landscape(page_size=16)
        film = Image.new("RGBA", frame.size)
        for add, args in ((landscape.add, (frames,)), (landscape.add_toned, (pigments, frames))):
            for enamel, error in (
                ([film], "frame count"),
                ([None, Image.new("RGBA", (5, 4))], "matching enamel layer"),
                (Image.new("L", frame.size), "registered RGBA"),
            ):
                with (
                    self.subTest(add=add.__name__, enamel=enamel),
                    self.assertRaisesRegex(ValueError, error),
                ):
                    add("invalid", *args, enamel=enamel)
        self.assertEqual(landscape.clips, {})


if __name__ == "__main__":
    unittest.main()

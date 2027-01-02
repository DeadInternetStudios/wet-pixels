"""Decode exported proofs, including repeated cels, short holds and transparent erasures."""

from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageSequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import Drawing
from wet_pixels.preview import apng, movie, preview
from wet_pixels.review import paths, proof


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        art = Drawing(12, 9, count=4, loop=False)
        for i, hold in enumerate((35, 73, 43, 119)):
            frame = art.frames[i]
            frame.ms = hold
            frame.sockets = {"eye": [5, 4], "boot": [4 + i, 8], "star": [-18, -20]}
            if i < 2:
                frame.contacts["boot"] = [6, 8]
        for i in [0, 1]:
            art.cel(i=i).rows(0, 0, ["ab", "ba"], key={"a": "#404040", "b": "#414141"})
        art.cel(i=3).dot("#3abdef82", (4, 3))
        self.doc = art

    def test_lossless_hold_erasure_and_partial_alpha(self):
        p = self.root / "proof.apng"
        self.assertEqual(preview(self.doc, p, scale=3), 270)
        with Image.open(p) as decoded:
            self.assertEqual(decoded.info["loop"], 1)
            self.assertEqual(decoded.n_frames, 4)
            for i, im in enumerate(ImageSequence.Iterator(decoded)):
                self.assertEqual(im.info["duration"], self.doc.frames[i].ms)
                src = self.doc.flatten(i).resize((36, 27), Image.Resampling.NEAREST)
                self.assertEqual(src.tobytes(), im.convert("RGBA").tobytes())

    def test_webp_preserves_hold_duration_visible_pixels_and_erasure(self):
        path = self.root / "actors.webp"
        self.assertEqual(preview(self.doc, path, scale=3), 270)
        with Image.open(path) as decoded:
            self.assertEqual(decoded.info["loop"], 1)
            elapsed = 0
            for i in range(decoded.n_frames):
                decoded.seek(i)
                decoded.load()
                self.assertEqual(decoded.info["timestamp"], elapsed)
                src = self.doc.flatten(self.doc.at(elapsed)).resize((36, 27), Image.Resampling.NEAREST)
                self.assertEqual(src.tobytes(), decoded.convert("RGBA").tobytes())
                elapsed += decoded.info["duration"]
            self.assertEqual(elapsed, 270)

    def test_movie_can_reuse_one_canvas_and_rejects_bad_sequences(self):
        a = Image.new("RGBA", (12, 8), "teal")

        def rolling():
            for n in range(3):
                a.putpixel((n, 2), (1, 21, 53, 255))
                yield a

        path = self.root / "sequential.webp"
        movie(path, rolling(), [41, 32, 63], size=a.size)
        with Image.open(path) as decoded:
            self.assertEqual(decoded.n_frames, 3)
            for i in range(3):
                decoded.seek(i)
                self.assertEqual(decoded.convert("RGB").getpixel((i + 1, 2)), (0, 128, 128))
                self.assertEqual(decoded.convert("RGB").getpixel((i, 2)), (1, 21, 53))
        for ext in (".apng", ".webp", ".gif"):
            for count in (1, 3):
                out = self.root / ("bad" + ext)
                with self.assertRaises(ValueError):
                    movie(out, [a] * count, [50, 40], size=a.size)
                self.assertFalse(out.exists())

    def test_long_hold_and_first_frame(self):
        seq = BytesIO()
        a = self.doc.flatten()
        apng(seq, [a], [87001], size=a.size)
        with Image.open(seq) as decoded:
            self.assertEqual(sum(f.info["duration"] for f in ImageSequence.Iterator(decoded)), 87001)
        p = self.root / "one.png"
        preview(self.doc, p, frame=3)
        with Image.open(p) as png:
            self.assertEqual(png.tobytes(), self.doc.flatten(3).tobytes())
        with self.assertRaises(FileExistsError):
            preview(self.doc, p, frame=0)

    def test_gif_near_colours_and_accumulated_timing(self):
        p = self.root / "proof.gif"
        preview(self.doc, p, matte="#ffffff")
        with Image.open(p) as decoded:
            self.assertNotIn("loop", decoded.info)
            self.assertEqual(decoded.convert("RGB").getpixel((0, 0)), (64, 64, 64))
            self.assertEqual(decoded.convert("RGB").getpixel((1, 0)), (65, 65, 65))
            self.assertEqual(sum(f.info["duration"] for f in ImageSequence.Iterator(decoded)), 270)

    def test_gif_exact_palette_preserves_close_shades_without_quantizer_collisions(self):
        path = self.root / "shades.gif"
        shades = [
            (64, 64, 64),
            (65, 65, 65),
            (64, 64, 66),
            (64, 64, 68),
            (10, 20, 24),
            (10, 20, 25),
            (10, 20, 26),
            (10, 20, 28),
        ]
        first = Image.new("RGBA", (len(shades), 2), (255, 255, 255, 255))
        second = first.copy()
        for x, rgb in enumerate(shades):
            first.putpixel((x, 0), (*rgb, 255))
            second.putpixel((x, 1), (*shades[-(x + 1)], 255))
        movie(path, [first, second], [50, 50], size=first.size)
        with Image.open(path) as decoded:
            self.assertEqual(decoded.n_frames, 2)
            for i, expected in enumerate((first, second)):
                decoded.seek(i)
                self.assertEqual(decoded.convert("RGB").tobytes(), expected.convert("RGB").tobytes())

    def test_decline_clipped_gif_and_bad_index_without_leaving_partial_file(self):
        self.doc.frames[1].ms = 1
        for ext, frame in ((".gif", None), (".png", 40)):
            p = self.root / ("test" + ext)
            with self.assertRaises(ValueError):
                preview(self.doc, p, frame=frame)
            self.assertFalse(p.exists())

    def test_gif_cues_include_repeated_long_holds_and_one_pixel_motion(self):
        path = self.root / "cues.gif"
        image = Image.new("RGBA", (18, 15), "#141418")

        def frames():
            yield image
            yield image
            image.putpixel((8, 11), (20, 21, 24, 255))
            yield image
            image.putpixel((8, 11), (20, 20, 24, 255))
            yield image

        holds = [600000, 600000, 30, 20]
        self.assertEqual(movie(path, frames(), holds, size=image.size, scale=5), sum(holds))
        with Image.open(path) as gif:
            self.assertEqual(gif.n_frames, 4)
            self.assertEqual(gif.info["loop"], 0)
            for i, frame in enumerate(ImageSequence.Iterator(gif)):
                self.assertEqual(frame.info["duration"], holds[i])
                rgb = frame.convert("RGB")
                self.assertEqual(rgb.getpixel((44, 59)), (20, 21 if i == 2 else 20, 24))
                self.assertEqual(rgb.getpixel((45, 59)), (20, 20, 24))

    def test_spooled_gif_with_more_than_256_colors_and_reused_canvas(self):
        path = self.root / "limited.gif"
        im = Image.new("RGBA", (31, 16))
        im.putdata([(x % 256, x // 256 * 240, 20, 255) for x in range(31 * 16)])
        alt = im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        movie(path, [im, alt, im], [50] * 3, size=im.size)
        with Image.open(path) as gif:
            self.assertEqual(gif.n_frames, 3)
            first = gif.convert("RGB")
            gif.seek(1)
            self.assertEqual(
                first.transpose(Image.Transpose.FLIP_LEFT_RIGHT).tobytes(), gif.convert("RGB").tobytes()
            )
            gif.seek(2)
            self.assertEqual(first.tobytes(), gif.convert("RGB").tobytes())

    def test_art_silhouette_and_changed_cells_are_non_mutating(self):
        art = self.doc
        initial = art.fingerprint()
        a = proof(art, frames=[0, 3], columns=2, pin="eye", region=(2, 0, 9, 9))
        b = proof(art, against=art, frames=[0, 3], columns=2, pin="@pivot", region=(2, 0, 9, 9))
        self.assertEqual(a.width, b.width)
        self.assertGreater(b.height, a.height)
        self.assertEqual(initial, art.fingerprint())
        with self.assertRaisesRegex(ValueError, "No 'contact:boot' on cel 2"):
            proof(art, pin="contact:boot")

    def test_chart_gaps_and_all_six_palette_entries(self):
        chart = paths(self.doc, ["eye", "boot", "contact:boot", "star", "eye", "boot"])
        self.assertEqual(chart.mode, "RGB")
        with self.assertRaisesRegex(ValueError, "Unknown track"):
            paths(self.doc, ["contact:star"])

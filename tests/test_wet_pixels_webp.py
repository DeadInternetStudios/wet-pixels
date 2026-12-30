"""Decode full canvases after sparse skips, erasures and repeated WebP frames."""

from pathlib import Path
import random
import sys
import tempfile
import unittest

from PIL import Image, ImageSequence, features

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels.preview import movie


@unittest.skipUnless(features.check("webp"), "WebP support is required")
class StreamTests(unittest.TestCase):
    def assert_movie(self, frames, holds, scale, loop=True):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "proof.webp"
            duration = movie(target, iter(frames), holds, scale=scale, size=frames[0].size, loop=loop)
            self.assertEqual(duration, sum(holds))
            with Image.open(target) as src:
                self.assertEqual(src.n_frames, len(frames))
                self.assertEqual(src.info["loop"], 0 if loop else 1)
                for i, frame in enumerate(ImageSequence.Iterator(src)):
                    exact = frames[i].resize(src.size, Image.Resampling.NEAREST)
                    self.assertEqual(frame.convert("RGBA").tobytes(), exact.tobytes())
                    self.assertEqual(frame.info["duration"], holds[i])
                    self.assertEqual(frame.info["timestamp"], sum(holds[:i]))

    def test_one_cel_has_a_real_hold(self):
        image = Image.new("RGBA", (1, 1), (255, 2, 9, 0))
        self.assert_movie([image], [103272], 1)

    def test_odd_origins_long_holds_repeats_and_invisible_rgb(self):
        canvas = Image.new("RGBA", (23, 11), (42, 3, 200, 255))
        frames = [canvas.copy()]
        for pos, color in [
            ((1, 1), (9, 9, 9, 110)),
            ((3, 7), (212, 120, 0, 0)),
            ((1, 1), (33, 33, 33, 0)),
            ((3, 7), (120, 3, 11, 0)),
            ((22, 10), (34, 22, 10, 224)),
        ]:
            canvas.putpixel(pos, color)
            frames.append(canvas.copy())
        frames.extend([canvas.copy()] * 3)
        for scale in [1, 2, 3]:
            self.assert_movie(frames, [43, 11, 123, 17, 218, 600000, 43, 35, 2], scale, False)

    def test_random_sparse_opaque_edits(self):
        rng = random.Random(1414)
        canvas = Image.new("RGBA", (71, 31), (43, 81, 120, 255))
        frames = []
        for i in range(19):
            for _ in range(i % 7):
                x, y = rng.randrange(71), rng.randrange(31)
                canvas.putpixel((x, y), (rng.randrange(256), 38, i, 255))
            frames.append(canvas.copy())
        self.assert_movie(frames, [33] * 19, 3)

    def test_exceeds_the_old_whole_movie_buffer(self):
        with tempfile.TemporaryDirectory() as work:
            target = Path(work) / "game.webp"
            canvas = Image.new("RGBA", (64, 48), "#123456")

            def sequence():
                for x in range(16):
                    canvas.putpixel((x, 37), (77, x, 255, 255))
                    yield canvas

            self.assertEqual(movie(target, sequence(), [80] * 16, size=canvas.size, scale=32), 1280)
            with Image.open(target) as reel:
                self.assertEqual(reel.size, (2048, 1536))
                self.assertEqual(reel.n_frames, 16)
                reel.seek(15)
                self.assertEqual(reel.convert("RGBA").getpixel((485, 1190)), (77, 15, 255, 255))
            self.assertLess(target.stat().st_size, 50000)

"""Lossless random access from one file. No runtime codec outside a browser."""

from base64 import b64decode
from contextlib import redirect_stdout, redirect_stderr
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest

from PIL import Image, features

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.reel import review, write, index
from wet_pixels.cli import main


def unpack(page):
    listing = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page)[1])
    videos = [
        b64decode(b, validate=True)
        for b in re.findall(r'<script type="application/octet-stream" id="film-\d+">(.*?)</script>', page)
    ]
    return listing["items"], videos


def seek(data, frames, i, size):
    start = i
    while start and not frames[start][-1]:
        start -= 1
    image = Image.new("RGBA", size)
    for _, a, b, x, y, flag, _ in frames[start : i + 1]:
        block = b"RIFF" + struct.pack("<I", 4 + b - a) + b"WEBP" + data[a:b]
        with Image.open(BytesIO(block)) as tile:
            tile = tile.convert("RGBA")
            if flag == 2:
                image.paste(tile, (x, y))
            else:
                image.alpha_composite(tile, (x, y))
    return image


@unittest.skipUnless(features.check("webp"), "WebP support is required")
class ReelTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.target = self.root / "edit.html"
        self.art = self.root / "red & gold"
        doc = Drawing(23, 9, count=39)
        for i, frame in enumerate(doc.frames):
            tile = doc.cel("ink", i).image
            if i >= 6:
                tile.paste("#77395b", (0, 0, *tile.size))
            tile.putpixel((i % 22, 2), (220, i, 33, 255))
            frame.ms = (i + 1) * 3
        doc.frames[4].events = ["flash"]
        doc.save(self.art)
        self.doc = doc

    def test_seek_forward_backward_and_erase(self):
        review([self.art], self.target)
        entries, videos = unpack(self.target.read_text())
        e = entries[0]
        self.assertEqual(e["cues"], [[30, ["flash"]]])
        self.assertEqual(e["ms"], self.doc.duration)
        self.assertEqual(len(e["frames"]), 39)
        self.assertEqual([f[0] for f in e["frames"]], [t for t, _ in self.doc.timeline()])
        self.assertTrue(all(e["frames"][i][-1] for i in [0, 16, 32]))
        self.assertTrue(any(f[-2] == 0 for f in e["frames"]))
        for i in reversed(range(self.doc.count)):
            self.assertEqual(
                seek(videos[0], e["frames"], i, self.doc.size).tobytes(), self.doc.flatten(i).tobytes()
            )
        with self.assertRaises(FileExistsError):
            review([self.art], self.target)

    def test_safe_captions_and_single_frame(self):
        still = self.root / "a.png"
        self.doc.flatten().save(still)
        name = 'End</title><script>1</script> & " '
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(
                main(["reel", str(self.art), str(still), "--title", name, "-o", str(self.target)]), 0
            )
        data = self.target.read_text(encoding="utf-8")
        self.assertNotIn(name, data)
        self.assertNotIn(str(self.root), data)
        rows, movies = unpack(data)
        self.assertEqual(rows[0]["name"], "red & gold")
        self.assertEqual(rows[1]["ms"], 100)
        self.assertEqual(len(rows[1]["frames"]), 1)
        self.assertEqual(len(movies), 2)
        self.assertNotRegex(data, r'<(?:link|script|img) [^>]*(?:src|href)="https?:')

    def test_bad_envelope(self):
        review([self.art], self.target)
        _, movies = unpack(self.target.read_text())
        full = movies[0]
        for data in (b"", full[:-1], full.replace(b"VP8L", b"VP8 ", 1)):
            with self.assertRaises(ValueError):
                index(data, self.doc.size)
        with self.assertRaisesRegex(ValueError, "poster"):
            index(full, (20, 20))
        with self.assertRaises(ValueError):
            write(self.root / "x.html", [])
        self.assertFalse((self.root / "x.html").exists())


if __name__ == "__main__":
    unittest.main()

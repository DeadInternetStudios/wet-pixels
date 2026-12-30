"""Unlabelled two-take sheets, timing, private inputs and publication."""

from base64 import b64decode
from contextlib import redirect_stdout, redirect_stderr
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

from PIL import Image, features, PngImagePlugin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing, ballot, blind
from wet_pixels.cli import main
from wet_pixels.ora_out import write_ora
from wet_pixels.preview import movie


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def media(html):
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html)[1])


def unpack(track, i):
    page, cell = divmod(i, track["capacity"])
    raw = b64decode(track["pages"][page].split(",", 1)[1], validate=True)
    with Image.open(BytesIO(raw)) as atlas:
        w, h = track["w"], track["h"]
        row, col = divmod(cell, track["cols"])
        return atlas.crop((col * w, row * h, (col + 1) * w, (row + 1) * h)).convert("RGBA")


class BlindReviewTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.out = self.root / "ballot"
        self.plan = self.root / "plan.json"
        self.still = self.root / "undisclosed.png"
        self.pic = Image.new("RGBA", (17, 13), "#382d5e")
        info = PngImagePlugin.PngInfo()
        info.add_text("author", "confidential-artist")
        self.pic.save(self.still, pnginfo=info)

    def prepare(self, *rows):
        self.plan.write_text(json.dumps(list(rows)), encoding="utf-8")

    def cels(self, n=35):
        d = Drawing(17, 13, count=n)
        d.add_layer("secret-guide", "guide")
        for i, k in enumerate(d.frames):
            d.cel("ink", i).image.putpixel((i % 17, i % 12), (67, 240, i, 255))
            d.cel("secret-guide", i).image.putpixel((0, 12), (222, 90, 10, 255))
            k.ms = i + 3
            k.events = ["private-cue"]
        d.save(self.root / "unpublished")
        return d

    def test_blind_publication_and_random_access(self):
        d = self.cels()
        write_ora(d, self.root / "confidential.ora", frame=8)
        q = "曙 / </script><script>window.leak=1</script>\n& <what?>"
        self.prepare(
            dict(id="hidden-tag", a="unpublished", b=self.still.name, expected="a", question=q),
            dict(id="secret-id", a=self.still.name, b="confidential.ora"),
        )
        receipt = blind.write(self.plan, self.out, seed=700)
        key = read(self.out / "key.json")
        html = (self.out / "index.html").read_text(encoding="utf-8")
        view = media(html)
        self.assertEqual(receipt["token"], view["token"])
        self.assertEqual(view["questions"], ballot.public(key)["questions"])
        self.assertIn(q, view["questions"])
        self.assertEqual(set(view), {"version", "token", "questions", "pairs", "sources"})
        self.assertEqual(view["pairs"][0], [0, 1])
        self.assertEqual(len(view["sources"]), 3)
        for word in (
            "<script>window.leak",
            "private-cue",
            "secret-guide",
            "confidential",
            "secret-id",
            "hidden-tag",
            "unpublished",
            "undisclosed.png",
            str(self.root),
        ):
            self.assertNotIn(word, html)
        for pair, trial in zip(view["pairs"], key["trials"]):
            sides = ("a", "b") if trial["left"] == "a" else ("b", "a")
            for side, j in zip(sides, pair):
                track = view["sources"][j]
                if trial[side] == "unpublished":
                    self.assertEqual(len(track["pages"]), 3)
                    self.assertEqual(track["starts"], [t for t, k in d.timeline()])
                    self.assertEqual(track["ms"], d.duration)
                    for i in reversed(range(d.count)):
                        self.assertEqual(unpack(track, i).tobytes(), d.flatten(i).tobytes())
                else:
                    expected = self.pic if trial[side] == self.still.name else d.flatten(8)
                    self.assertEqual(unpack(track, 0).tobytes(), expected.tobytes())
                    raw = b64decode(track["pages"][0].split(",", 1)[1])
                    self.assertNotIn(b"confidential-artist", raw)
        self.assertFalse((self.out / "plates").exists())

    def test_one_seed_one_presentation_change_pixels_or_timing_changes_token(self):
        d = self.cels(2)
        self.prepare(dict(id="one", a="unpublished", b=self.still.name))
        first = blind.write(self.plan, self.out, seed=4)
        again = self.root / "same"
        self.assertEqual(first["token"], blind.write(self.plan, again, seed=4)["token"])
        self.assertEqual((self.out / "index.html").read_bytes(), (again / "index.html").read_bytes())
        self.pic.putpixel((0, 3), (20, 38, 195, 255))
        self.pic.save(self.still)
        changed = blind.write(self.plan, self.root / "paint", seed=4)
        self.assertNotEqual(first["token"], changed["token"])
        d.frames[0].ms += 1
        d.save(self.root / "altered")
        self.assertNotEqual(
            blind._pack(self.root / "unpublished")[1], blind._pack(self.root / "altered")[1]
        )
        with self.assertRaises(FileExistsError):
            blind.write(self.plan, self.out, seed=4)

    def test_two_different_clocks_in_anonymous_pngs(self):
        d = self.cels(3)
        second = Drawing(17, 13, count=2)
        second.frames[0].ms, second.frames[1].ms = 4, 18
        for i, color in enumerate(("#c8115a", "#e8dd68")):
            second.cel("ink", i).image.paste(color, (0, 0, 17, 13))
        second.save(self.root / "revision")
        self.prepare(dict(id="secret", a="unpublished", b="revision", expected="b"))
        stream = StringIO()
        with redirect_stdout(stream):
            self.assertEqual(
                main(["ballot", str(self.plan), "-o", str(self.out), "--seed", "3", "--plates"]), 0
            )
        receipt = json.loads(stream.getvalue())
        folder = Path(receipt["plates"])
        key = read(self.out / "key.json")
        info = read(folder / "questions.json")
        draft = read(folder / "response.json")
        self.assertEqual(draft["token"], info["token"])
        self.assertEqual(key["token"], info["token"])
        self.assertEqual(draft["answers"], [{"choice": None, "note": ""}])
        for word in ("secret", "expected", "unpublished", "revision"):
            self.assertNotIn(word, json.dumps(info))
        (page,) = info["trials"][0]["sheets"]
        self.assertEqual(page["starts_ms"], [0, 3, 4, 7])
        self.assertEqual(page["holds_ms"], [3, 1, 3, 15])
        k = page["scale"]
        with Image.open(folder / page["file"]) as out:
            for j, (a, b) in enumerate(((0, 0), (1, 0), (1, 1), (2, 1))):
                original = [d.flatten(a), second.flatten(b)]
                if key["trials"][0]["left"] == "b":
                    original.reverse()
                for side, im in enumerate(original):
                    x = 128 + side * (17 * k + 12)
                    y = 46 + j * (13 * k + 12)
                    tile = out.crop((x, y, x + 17 * k, y + 13 * k))
                    matte = Image.new("RGB", im.size, "#151a27")
                    matte.paste(im, mask=im)
                    self.assertEqual(tile.tobytes(), matte.resize(tile.size, 0).tobytes())
        draft["answers"][0] = {"choice": "right", "note": "跡\nTwo."}
        self.assertEqual(ballot.tally(key, draft)["results"][0]["note"], "跡\nTwo.")

    @unittest.skipUnless(features.check("webp"), "WebP support is required")
    def test_webp_holds_and_invisible_rgb(self):
        d = self.cels(19)
        path = self.root / "paint.webp"
        movie(path, (d.flatten(i) for i in range(d.count)), [f.ms for f in d.frames], size=d.size)
        data, identity = blind._pack(path)
        self.assertEqual(identity, blind._pack(self.root / "unpublished")[1])
        self.assertEqual(data["starts"], [t for t, f in d.timeline()])
        self.assertEqual(unpack(data, 17).tobytes(), d.flatten(17).tobytes())
        Image.new("RGBA", (10, 10), (50, 90, 100, 0)).save(
            self.root / "secret.webp", lossless=True, exact=True
        )
        self.assertEqual(unpack(blind._pack(self.root / "secret.webp")[0], 0).tobytes(), bytes(400))

    def test_failure_does_not_publish_key_or_answer_page(self):
        (self.root / "broken.webp").write_bytes(b"not webp")
        self.prepare(dict(id="demo", a=self.still.name, b="broken.webp"))
        with redirect_stderr(StringIO()):
            self.assertEqual(main(["ballot", str(self.plan), "-o", str(self.out)]), 2)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".wet-pixels-*")))

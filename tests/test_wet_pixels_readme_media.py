"""Check that the public README media ships with the source release."""

import re
import unittest
from html.parser import HTMLParser
from pathlib import PurePosixPath
from struct import unpack_from
from urllib.parse import unquote, urlsplit

from PIL import Image, features

from tools.package_core import LIST, ROOT, _regular


DESTINATION = r"""\(\s*(?:<([^>\n]+)>|([^\s)]+))(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)"""
MARKDOWN_IMAGE = re.compile(r"!\[[^\]\n]*\]" + DESTINATION)
MARKDOWN_LINK = re.compile(r"(?<!!)\[(?:[^\[\]\n]|\[[^\]\n]*\])*\]" + DESTINATION)
PREVIEW_FORMATS = {".gif": "GIF", ".webp": "WEBP"}


class ReadmeLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.links = []
        self.pictures = []
        self.anchor = ""
        self.picture = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "img" and attributes.get("src"):
            self.images.append(attributes["src"])
        if tag == "a":
            self.anchor = attributes.get("href") or ""
            if self.anchor:
                self.links.append(self.anchor)
        if tag == "picture":
            self.picture = []
            self.pictures.append((self.anchor, self.picture))
        elif self.picture is not None:
            self.picture.append((tag, attributes))

    def handle_endtag(self, tag):
        if tag == "a":
            self.anchor = ""
        if tag == "picture":
            self.picture = None


def relative_media_paths(targets, *suffixes):
    paths = []
    for target in targets:
        url = urlsplit(target)
        path = PurePosixPath(unquote(url.path))
        if not (url.scheme or url.netloc or path.is_absolute()) and path.suffix.lower() in suffixes:
            paths.append(path)
    return paths


class ReadmeMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        readme = re.sub(r"<!--.*?-->|^```.*?^```[^\n]*", "", readme, flags=re.DOTALL | re.MULTILINE)
        markup = ReadmeLinks()
        markup.feed(readme)
        markup.close()
        markup.images.extend(angle or bare for angle, bare in MARKDOWN_IMAGE.findall(readme))
        markup.links.extend(angle or bare for angle, bare in MARKDOWN_LINK.findall(readme))
        cls.pngs = relative_media_paths(markup.images, ".png")
        cls.previews = relative_media_paths(markup.images, *PREVIEW_FORMATS)
        cls.pictures = markup.pictures
        cls.videos = sorted(set(relative_media_paths(markup.links, ".mp4")))
        cls.manifest = set((ROOT / LIST).read_text(encoding="utf-8").splitlines())

    def public_file(self, relative):
        self.assertTrue(
            relative.is_relative_to("launch"), f"README media must live under launch/: {relative}"
        )
        self.assertNotIn("..", relative.parts)
        self.assertNotIn("\\", relative.as_posix())
        self.assertIn(relative.as_posix(), self.manifest)
        return _regular(ROOT, relative)

    def test_responsive_cover_and_github_social_preview(self):
        _, cover = self.pictures[0]
        self.assertEqual(cover[-1][0], "img")
        self.assertEqual(cover[-1][1].get("width"), "100%")
        for tag, attrs in cover:
            src = attrs["srcset" if tag == "source" else "src"]
            self.assertIn(src, self.manifest)
            self.assertTrue(_regular(ROOT, PurePosixPath(src)).is_file())

        social = PurePosixPath("docs/img/brand/social-preview.png")
        self.assertIn(social.as_posix(), self.manifest)
        path = _regular(ROOT, social)
        self.assertLess(path.stat().st_size, 1_000_000)
        with Image.open(path, formats=("PNG",)) as card:
            self.assertEqual(card.size, (1280, 640))
            self.assertFalse(card.is_animated)
            card.verify()

    def test_three_distinct_embedded_pngs(self):
        self.assertEqual(len(self.pngs), 3, self.pngs)
        self.assertEqual(len(set(self.pngs)), 3, self.pngs)
        for relative in self.pngs:
            with (
                self.subTest(path=relative),
                Image.open(self.public_file(relative), formats=("PNG",)) as png,
            ):
                self.assertFalse(png.is_animated)
                png.verify()

    def test_two_distinct_mp4_links(self):
        self.assertEqual(len(self.videos), 2, self.videos)
        for relative in self.videos:
            with self.subTest(path=relative), self.public_file(relative).open("rb") as video:
                self.assertEqual(video.read(8)[4:], b"ftyp")

    def test_two_looping_previews_with_reduced_motion_stills(self):
        self.assertEqual(len(self.previews), 2, self.previews)
        linked_videos = []
        for href, children in self.pictures:
            images = [attrs.get("src") or "" for tag, attrs in children if tag == "img"]
            previews = relative_media_paths(images, *PREVIEW_FORMATS)
            if not previews:
                continue
            with self.subTest(picture=href):
                self.assertEqual([tag for tag, _ in children], ["source", "img"])
                preview = previews[0]
                still = preview.with_suffix(".png")
                video = preview.with_suffix(".mp4")
                source = children[0][1]
                self.assertEqual(source.get("media"), "(prefers-reduced-motion: reduce)")
                self.assertEqual(relative_media_paths([source.get("srcset") or ""], ".png"), [still])
                self.assertNotIn(still, self.pngs, "Posters are separate from the three gallery pictures")
                with Image.open(self.public_file(still), formats=("PNG",)) as poster:
                    self.assertFalse(poster.is_animated)
                    poster.verify()
                self.assertEqual(relative_media_paths([href], ".mp4"), [video])
                self.assert_looping_preview(self.public_file(preview))
                linked_videos.append(video)
        self.assertEqual(sorted(linked_videos), self.videos)

    def assert_looping_preview(self, path):
        image_format = PREVIEW_FORMATS[path.suffix.lower()]
        if image_format == "WEBP" and not features.check("webp"):
            self.assert_looping_webp_metadata(path)
            return
        with Image.open(path, formats=(image_format,)) as preview:
            self.assertTrue(preview.is_animated)
            self.assertEqual(preview.info.get("loop"), 0)

    def assert_looping_webp_metadata(self, path):
        data = path.read_bytes()
        self.assertEqual(unpack_from("<4sI4s", data), (b"RIFF", len(data) - 8, b"WEBP"))
        offset = 12
        loops = []
        frames = 0
        while offset < len(data):
            tag, size = unpack_from("<4sI", data, offset)
            start = offset + 8
            offset = start + size + size % 2
            self.assertLessEqual(offset, len(data))
            if tag == b"ANIM":
                self.assertEqual(size, 6)
                loops.append(data[start + 4 : start + 6])
            if tag == b"ANMF":
                self.assertGreater(size, 16)
                frames += 1
        self.assertEqual(loops, [b"\x00\x00"])
        self.assertGreater(frames, 1)

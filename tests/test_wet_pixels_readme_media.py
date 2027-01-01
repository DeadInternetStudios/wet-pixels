"""Check that the public README media ships with the source release."""

import re
import unittest
from base64 import b64decode
from html.parser import HTMLParser
from io import BytesIO
from pathlib import PurePosixPath
from struct import unpack_from
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

from PIL import Image, ImageChops, features

from tools.package_core import LIST, ROOT, _regular


DESTINATION = r"""\(\s*(?:<([^>\n]+)>|([^\s)]+))(?:\s+(?:"[^"\n]*"|'[^'\n]*'))?\s*\)"""
MARKDOWN_IMAGE = re.compile(r"!\[[^\]\n]*\]" + DESTINATION)
MARKDOWN_LINK = re.compile(r"(?<!!)\[(?:[^\[\]\n]|\[[^\]\n]*\])*\]" + DESTINATION)
PREVIEW_FORMATS = {".gif": "GIF", ".webp": "WEBP"}
FILM_BASE = "https://deadinternetstudios.github.io/wet-pixels/"
FEATURED_VIDEOS = tuple(
    PurePosixPath(f"launch/{name}.mp4") for name in ("last-train", "tidekeeper", "light-and-weather")
)
SVG_NS = "{http://www.w3.org/2000/svg}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"
EMBEDDED_PNG = "data:image/png;base64,"
CSS_KEYFRAMES = r"(?i)@(?:-\w+-)?keyframes\b"
CSS_ANIMATION = r"(?im)(?:^|[;{])\s*(?:-\w+-)?animation(?:-[\w-]+)?\s*:"
SVG_MOTION_TAGS = {"animate", "animateColor", "animateMotion", "animateTransform", "script", "set"}


class ReadmeLinks(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.images = []
        self.linked_images = []
        self.links = []
        self.pictures = []
        self.anchor = ""
        self.picture = None
        self.feed(source)
        self.close()
        self.images.extend(angle or bare for angle, bare in MARKDOWN_IMAGE.findall(source))
        self.links.extend(angle or bare for angle, bare in MARKDOWN_LINK.findall(source))

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "img" and attributes.get("src"):
            self.images.append(attributes["src"])
            self.linked_images.append((self.anchor, attributes["src"]))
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
        cls.readme = readme
        markup = ReadmeLinks(readme)
        cls.pngs = relative_media_paths(markup.images, ".png")
        cls.previews = relative_media_paths(markup.images, *PREVIEW_FORMATS)
        cls.pictures = markup.pictures
        cls.links = markup.links
        cls.video_links = [link for link in markup.links if urlsplit(link).path.endswith(".mp4")]
        cls.videos = sorted(PurePosixPath(link.removeprefix(FILM_BASE)) for link in cls.video_links)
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
        self.assertEqual([tag for tag, _ in cover], ["source", "source", "source", "img"])
        self.assertEqual(cover[-1][1].get("width"), "100%")
        reduce_motion = "(prefers-reduced-motion:reduce)"
        wide_viewport = "(min-width:760px)"
        variants = (
            ("lg.still", {reduce_motion, wide_viewport}),
            ("sm.still", {reduce_motion}),
            ("lg", {wide_viewport}),
            ("sm", set()),
        )
        for (tag, attrs), (variant, expected_media) in zip(cover, variants):
            clauses = re.split(r"\s+and\s+", attrs["media"].lower()) if tag == "source" else []
            self.assertEqual({"".join(clause.split()) for clause in clauses}, expected_media)
            src = attrs["srcset" if tag == "source" else "src"]
            self.assertEqual(src, f"docs/img/readme/wet-pixels.{variant}.svg")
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

    def read_cover_png(self, name, size):
        relative = PurePosixPath(f"readme/{name}.png")
        self.assertIn(relative.as_posix(), self.manifest)
        with Image.open(_regular(ROOT, relative), formats=("PNG",)) as png:
            self.assertEqual(png.size, size)
            self.assertFalse(png.is_animated)
            return png.convert("RGBA")

    def test_cover_brand_rasters_and_motion(self):
        mark = self.read_cover_png("mark", (96, 96))
        sheet = self.read_cover_png("mark-sheet", (15 * 96, 14 * 96))
        wordmark = self.read_cover_png("wordmark", (223, 35))
        first_cel = sheet.crop((0, 0, *mark.size))
        self.assertIsNone(
            ImageChops.difference(first_cel, mark).getbbox(alpha_only=False),
            "The still mark must match the first cel of the sprite sheet",
        )

        for variant in ("lg", "sm", "lg.still", "sm.still"):
            with self.subTest(variant=variant):
                still = variant.endswith(".still")
                relative = PurePosixPath(f"docs/img/readme/wet-pixels.{variant}.svg")
                svg = ElementTree.parse(_regular(ROOT, relative)).getroot()
                self.assertEqual(svg.tag, f"{SVG_NS}svg")
                visible_text = " ".join(" ".join(node.itertext()) for node in svg.iter(f"{SVG_NS}text"))
                visible_text = " ".join(visible_text.split())
                self.assertIn("DEAD INTERNET STUDIOS", visible_text.upper())
                self.assertIn("Pixel art, solved. With dynamic lighting.", visible_text)
                self.assert_embedded_cover_pngs(svg, mark if still else sheet, wordmark)

                styles = [node.text or "" for node in svg.iter(f"{SVG_NS}style")]
                styles.extend(node.get("style", "") for node in svg.iter())
                css = re.sub(r"/\*.*?\*/", "", "\n".join(styles), flags=re.DOTALL)
                if still:
                    tags = {node.tag.rsplit("}", 1)[-1] for node in svg.iter()}
                    self.assertFalse(tags & SVG_MOTION_TAGS)
                    self.assertNotRegex(css, CSS_KEYFRAMES)
                    self.assertNotRegex(css, CSS_ANIMATION)
                else:
                    self.assertRegex(css, CSS_KEYFRAMES)
                    self.assertRegex(css, CSS_ANIMATION)

    def assert_embedded_cover_pngs(self, svg, *rasters):
        expected = {raster.size: raster for raster in rasters}
        for node in svg.iter(f"{SVG_NS}image"):
            href = node.get("href") or node.get(XLINK_HREF, "")
            self.assertTrue(href.startswith(EMBEDDED_PNG), "Cover images must be embedded PNGs")
            with Image.open(BytesIO(b64decode(href.removeprefix(EMBEDDED_PNG))), formats=("PNG",)) as png:
                self.assertFalse(png.is_animated)
                self.assertIn(png.size, expected)
                difference = ImageChops.difference(png.convert("RGBA"), expected.pop(png.size))
                self.assertIsNone(
                    difference.getbbox(alpha_only=False), f"Cover PNG differs at size {png.size}"
                )
        self.assertFalse(expected, f"Missing cover PNGs at sizes {list(expected)}")

    def test_lighting_breakdown_and_three_screenshots(self):
        names = ("moon-gate", "spin-cycle", "bigger-fish")
        screenshots = [f"launch/{name}.png" for name in names]
        section = re.search(r"^## Screenshots\s*$(.*?)(?=^## |\Z)", self.readme, re.MULTILINE | re.DOTALL)
        self.assertIsNotNone(section)
        gallery = ReadmeLinks(section.group(1))
        self.assertEqual(gallery.linked_images, [(path, path) for path in screenshots])
        self.assertEqual(gallery.links, screenshots)
        self.assertEqual(
            self.pngs,
            [PurePosixPath("launch/last-train-light.png"), *map(PurePosixPath, screenshots)],
        )
        self.assertEqual(
            {path for path in self.manifest if path.startswith("launch/moon-gate")},
            {"launch/moon-gate.png"},
        )
        for relative in self.pngs:
            with (
                self.subTest(path=relative),
                Image.open(self.public_file(relative), formats=("PNG",)) as png,
            ):
                self.assertFalse(png.is_animated)
                png.verify()

    def test_three_distinct_mp4_links(self):
        self.assertCountEqual(self.video_links, [f"{FILM_BASE}{path}" for path in FEATURED_VIDEOS])
        self.assertEqual(self.videos, sorted(FEATURED_VIDEOS))
        for relative in self.videos:
            with self.subTest(path=relative), self.public_file(relative).open("rb") as video:
                self.assertEqual(video.read(8)[4:], b"ftyp")

    def test_film_guides_and_sprite_fusion_credit(self):
        last_train_guide = "docs/last-train.md"
        tidekeeper_guide = "docs/vfx.md"
        tidekeeper_index = "launch/tidekeeper-index.png"

        self.assertIn(last_train_guide, self.links)
        credit = re.search(
            r"^## Thank you, Sprite Fusion[ \t]*$(.*?)(?=^## |\Z)",
            self.readme,
            re.MULTILINE | re.DOTALL,
        )
        self.assertIsNotNone(credit)
        credit_links = ReadmeLinks(credit.group(1)).links
        for href in (
            "https://www.spritefusion.com/",
            "https://www.spritefusion.com/pixel-art-vfx",
            f"{FILM_BASE}launch/tidekeeper.mp4",
            f"{tidekeeper_guide}#tidekeeper",
            tidekeeper_index,
        ):
            self.assertIn(href, credit_links)

        self.assertIn(last_train_guide, self.manifest)
        self.assertTrue(_regular(ROOT, PurePosixPath(last_train_guide)).is_file())
        self.assertIn(tidekeeper_guide, self.manifest)
        guide = _regular(ROOT, PurePosixPath(tidekeeper_guide)).read_text(encoding="utf-8")
        self.assertRegex(guide, r"(?im)^#{1,6}[ \t]+tidekeeper[ \t]*$")
        with Image.open(self.public_file(PurePosixPath(tidekeeper_index)), formats=("PNG",)) as index:
            index.verify()

    def test_three_looping_previews_with_reduced_motion_stills(self):
        self.assertEqual(sorted(self.previews), [video.with_suffix(".webp") for video in self.videos])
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
                self.assertEqual(href, f"{FILM_BASE}{video}")
                self.assert_looping_preview(self.public_file(preview))
                linked_videos.append(video)
        self.assertEqual(linked_videos, list(FEATURED_VIDEOS))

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

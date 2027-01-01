"""Exercise the native VFX API without external assets or an engine."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, features

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import files, vfx


SIZE = (177, 113)
BURST = {
    "kind": "explosion",
    "duration_ms": 257,
    "fps": 28,
    "at": [76, 75],
    "lift": 5,
    "offset": [7, -2],
    "flip": True,
    "intensity": 0.25,
}
HOLDS = (37, 37, 37, 36, 37, 37, 36)


class VfxApiTests(unittest.TestCase):
    def assert_same_pixels(self, actual, expected):
        self.assertEqual((actual.mode, actual.size), (expected.mode, expected.size))
        self.assertIsNone(ImageChops.difference(actual, expected).getbbox(alpha_only=False))

    def test_catalog_presets_and_variants_render_seekable_layers(self):
        for entry in vfx.catalog():
            kind = entry["kind"]
            times = [entry["duration_ms"] * step // 8 for step in (3, 0, 7, 1, 5, 2, 6, 4)]
            for variant in (None, *entry["variants"]):
                effect = kind if variant is None else {"kind": kind, "variant": variant}
                with self.subTest(kind=kind, variant=variant):
                    first = vfx.layers(effect, times[0], size=SIZE)
                    first_back, first_front = first.back.image.copy(), first.front.image.copy()
                    initial = first.image()
                    visible = False
                    animated = False
                    for ms in times:
                        layers = vfx.layers(effect, ms, size=SIZE)
                        for plane in (layers.back, layers.front):
                            self.assertEqual((plane.image.mode, plane.image.size), ("RGBA", SIZE))
                        composed = Image.new("RGBA", SIZE)
                        composed.alpha_composite(layers.back.image)
                        composed.alpha_composite(layers.front.image)
                        self.assert_same_pixels(vfx.frame(effect, ms, size=SIZE), composed)
                        visible |= composed.getbbox() is not None
                        delta = ImageChops.difference(composed, initial)
                        animated |= delta.getbbox(alpha_only=False) is not None
                    self.assertTrue(visible, "every sampled frame was transparent")
                    self.assertTrue(animated, "every sampled frame was identical")
                    revisited = vfx.layers(effect, times[0], size=SIZE)
                    self.assert_same_pixels(revisited.back.image, first_back)
                    self.assert_same_pixels(revisited.front.image, first_front)
                    self.assertEqual(revisited.light, first.light)

    def test_loop_wraps_and_one_shot_expires(self):
        duration = BURST["duration_ms"]
        effect = {**BURST, "loop": True}
        for elapsed in (0, 74, duration - 1):
            with self.subTest(elapsed=elapsed):
                first = vfx.layers(effect, elapsed, size=SIZE)
                wrapped = vfx.layers(effect, 12 * duration + elapsed, size=SIZE)
                self.assertIsNotNone(first.image().getbbox())
                self.assert_same_pixels(wrapped.image(), first.image())
                self.assertEqual(wrapped.light, first.light)

        self.assertIsNotNone(vfx.frame(BURST, duration - 1, size=SIZE).getbbox())
        for ms in (duration, duration * 12):
            with self.subTest(ms=ms):
                expired = vfx.layers(BURST, ms, size=SIZE)
                self.assertIsNone(expired.back.image.getbbox())
                self.assertIsNone(expired.front.image.getbbox())
                self.assertIsNone(expired.light)

    def test_seed_changes_particle_positions_and_palette_remaps_the_ink(self):
        palette = ["#181818", "#484848", "#787878", "#b0b0b0", "#efefef"]
        normal = vfx.frame({"kind": "rain", "seed": 0}, 180, size=SIZE)
        other_seed = vfx.frame({"kind": "rain", "seed": 43}, 180, size=SIZE)
        recolored = vfx.frame({"kind": "rain", "seed": 0, "palette": palette}, 180, size=SIZE)

        particle_delta = ImageChops.difference(normal.getchannel("A"), other_seed.getchannel("A"))
        self.assertIsNotNone(particle_delta.getbbox())
        red, green, blue, alpha = recolored.split()
        self.assert_same_pixels(alpha, normal.getchannel("A"))
        self.assert_same_pixels(red, green)
        self.assert_same_pixels(green, blue)
        self.assertIsNotNone(ImageChops.difference(recolored, normal).getbbox(alpha_only=False))

    def test_flip_mirrors_paint_offset_and_light_at_a_registered_anchor(self):
        effect = {
            "kind": "energy",
            "variant": "bolt",
            "at": [36, 67],
            "lift": 7,
            "offset": [9, -6],
            "to": [53, 11],
        }
        flipped = {**effect, "at": [SIZE[0] - 36, 67], "flip": True}
        original = vfx.layers(effect, 540, size=SIZE)
        mirrored = vfx.layers(flipped, 540, size=SIZE)

        self.assertIsNotNone(original.image().getbbox())
        for source, target in ((original.back, mirrored.back), (original.front, mirrored.front)):
            self.assert_same_pixels(target.image, source.image.transpose(Image.Transpose.FLIP_LEFT_RIGHT))
        self.assertIsNotNone(original.light)
        self.assertEqual(mirrored.light, (SIZE[0] - original.light[0], *original.light[1:]))
        self.assertIsNone(vfx.layers({**effect, "light": 0}, 540, size=SIZE).light)
        muted = vfx.layers({**effect, "intensity": 0}, 540, size=SIZE)
        self.assertIsNone(muted.image().getbbox())
        self.assertIsNone(muted.light)

    def test_status_uses_actor_alpha_and_preserves_a_hole(self):
        effect = {"kind": "ice", "variant": "freeze", "at": [37, 83]}
        mask = Image.new("L", SIZE)
        ink = ImageDraw.Draw(mask)
        ink.rectangle((135, 12, 147, 24), fill=255)
        ink.rectangle((139, 16, 143, 20), fill=0)
        ink.rectangle((155, 12, 167, 24), fill=96)
        actor = Image.new("RGBA", SIZE, (3, 251, 17))
        actor.putalpha(mask)

        base = vfx.layers(effect, 250, size=SIZE)
        status = vfx.layers(effect, 250, size=SIZE, actor=mask)
        self.assert_same_pixels(status.back.image, base.back.image)
        self.assert_same_pixels(vfx.frame(effect, 250, size=SIZE, actor=actor), status.image())
        opaque = status.front.image.getpixel((137, 17))[3]
        partial = status.front.image.getpixel((160, 17))[3]
        self.assertGreater(partial, 0)
        self.assertLess(partial, opaque)
        self.assertEqual(status.front.image.getpixel((141, 18))[3], 0)
        self.assertGreater(status.front.image.getpixel((134, 17))[3], 0)

        for wrong in (Image.new("RGB", SIZE), Image.new("L", (1, 1))):
            with self.subTest(mode=wrong.mode, size=wrong.size):
                with self.assertRaisesRegex(ValueError, "actor"):
                    vfx.frame(effect, 250, size=SIZE, actor=wrong)

    def test_dash_wake_follows_actor_mask_on_the_back_layer(self):
        mask = Image.new("L", SIZE)
        ImageDraw.Draw(mask).rectangle((88, 14, 91, 18), fill=255)
        left, _, right, _ = mask.getbbox()
        for flip in (False, True):
            with self.subTest(flip=flip):
                effect = {"kind": "movement", "variant": "dash", "at": [30, 83], "flip": flip}
                base = vfx.layers(effect, 35, size=SIZE)
                wake = vfx.layers(effect, 35, size=SIZE, actor=mask)
                self.assert_same_pixels(wake.front.image, base.front.image)
                trail = ImageChops.difference(wake.back.image, base.back.image).getbbox(alpha_only=False)
                self.assertIsNotNone(trail)
                if flip:
                    self.assertGreaterEqual(trail[0], right)
                else:
                    self.assertLessEqual(trail[2], left)

    def test_canvas_and_exposure_count_are_bounded(self):
        for size in ((0, 1), (4097, 1), (1, 2161)):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "canvas"):
                vfx.frame("fire", 0, size=size)
        with self.assertRaisesRegex(ValueError, "1024 frames"):
            vfx.frame({"kind": "fire", "duration_ms": 60_000, "fps": 60}, 0, size=SIZE)

        outside = {"kind": "energy", "variant": "orb", "at": [-150, 0]}
        clipped = vfx.frame(outside, 230, size=(13, 7))
        self.assertEqual((clipped.mode, clipped.size), ("RGBA", (13, 7)))
        self.assertIsNone(clipped.getbbox())

    def test_drawing_exact_holds_flatten_and_editable_round_trip(self):
        drawing = vfx.drawing(BURST, size=SIZE)
        self.assertEqual((drawing.size, drawing.pivot, drawing.loop), (SIZE, (69, 68), False))
        self.assertEqual(
            [(layer.name, layer.role) for layer in drawing.layers], [("back", "paint"), ("front", "paint")]
        )
        self.assertEqual(tuple(exposure.ms for exposure in drawing.frames), HOLDS)
        self.assertEqual(drawing.duration, BURST["duration_ms"])
        self.assertTrue(any("glow" in exposure.sockets for exposure in drawing.frames))
        for index, (start, exposure) in enumerate(drawing.timeline()):
            with self.subTest(index=index):
                sample = vfx.layers(BURST, start, size=SIZE)
                self.assert_same_pixels(drawing.cel("back", index).image, sample.back.image)
                self.assert_same_pixels(drawing.cel("front", index).image, sample.front.image)
                self.assertEqual(exposure.sockets.get("glow"), sample.light[:2] if sample.light else None)
                flattened = drawing.flatten(index)
                self.assert_same_pixels(flattened, vfx.frame(BURST, start, size=SIZE))
                self.assert_same_pixels(flattened, vfx.frame(BURST, start + exposure.ms - 1, size=SIZE))

        with TemporaryDirectory() as scratch:
            source = Path(scratch) / "burst"
            vfx.write(BURST, source, size=SIZE)
            restored = files.open_art(source)
            self.assertEqual(restored.fingerprint(), drawing.fingerprint())

            mark = (11, 99, 221, 255)
            restored.cel("front").image.putpixel((0, 0), mark)
            self.assertEqual(restored.flatten().getpixel((0, 0)), mark)
            self.assert_same_pixels(restored.cel("back").image, drawing.cel("back").image)
            self.assert_same_pixels(restored.cel("front", 1).image, drawing.cel("front", 1).image)
            edited = Path(scratch) / "edited"
            files.save(restored, edited)
            self.assertEqual(files.open_art(edited).fingerprint(), restored.fingerprint())

    def test_png_matches_a_native_seek(self):
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "burst.png"
            vfx.write(BURST, path, size=SIZE, at_ms=74)
            with Image.open(path) as still:
                self.assertEqual(still.n_frames, 1)
                self.assert_same_pixels(still, vfx.frame(BURST, 74, size=SIZE))

    def assert_lossless_preview(self, extension, image_format, loop):
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / f"burst.{extension}"
            effect = {**BURST, "loop": loop}
            report = vfx.write(effect, path, size=SIZE)
            self.assertEqual((report["frames"], report["duration_ms"]), (len(HOLDS), sum(HOLDS)))
            with Image.open(path) as movie:
                self.assertEqual((movie.format, movie.size), (image_format, SIZE))
                self.assertEqual(movie.n_frames, len(HOLDS))
                self.assertEqual(movie.info["loop"], 0 if loop else 1)
                elapsed = 0
                for index, hold in enumerate(HOLDS):
                    with self.subTest(format=extension, index=index):
                        movie.seek(index)
                        frame = vfx.frame(effect, elapsed, size=SIZE)
                        self.assert_same_pixels(movie.convert("RGBA"), frame)
                        self.assertEqual(movie.info["duration"], hold)
                    elapsed += hold

    def test_apng_keeps_native_pixels_exact_holds_and_one_shot_playback(self):
        self.assert_lossless_preview("apng", "PNG", loop=False)

    @unittest.skipUnless(features.check("webp"), "Pillow WebP support is required")
    def test_webp_keeps_native_pixels_exact_holds_and_looping(self):
        self.assert_lossless_preview("webp", "WEBP", loop=True)

    def test_gif_has_an_opaque_matte_and_cumulative_centisecond_holds(self):
        effect = {"kind": "sparkle", "duration_ms": 257, "fps": 28, "scale": 0.5, "loop": True}
        holds = (40, 30, 40, 40, 30, 40, 40)
        with TemporaryDirectory() as scratch:
            path = Path(scratch) / "sparkle.gif"
            report = vfx.write(effect, path, size=SIZE)
            self.assertEqual((report["frames"], report["duration_ms"]), (len(holds), sum(holds)))
            with Image.open(path) as movie:
                self.assertEqual((movie.format, movie.size, movie.n_frames), ("GIF", SIZE, len(holds)))
                self.assertEqual(movie.info["loop"], 0)
                matte = movie.convert("RGB").getpixel((0, 0))
                background = Image.new("RGB", SIZE, matte)
                visible = False
                for index, hold in enumerate(holds):
                    movie.seek(index)
                    cel = movie.convert("RGBA")
                    self.assertEqual(movie.info["duration"], hold)
                    self.assertEqual(cel.getchannel("A").getextrema(), (255, 255))
                    self.assertEqual(cel.getpixel((0, 0)), (*matte, 255))
                    visible |= ImageChops.difference(cel.convert("RGB"), background).getbbox() is not None
                self.assertTrue(visible, "every frame matched the matte")

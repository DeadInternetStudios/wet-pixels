"""Exercise editable wind drawings and their Stage plans through the CLI."""

import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, cli, stage, wind


RED = (185, 49, 54, 255)
GOLD = (246, 187, 87, 255)


def visible_colors(image):
    return {rgba for _, rgba in image.getcolors(image.width * image.height) if rgba[3]}


def snapshot(folder):
    return {
        path.relative_to(folder): path.read_bytes() if path.is_file() else None
        for path in folder.rglob("*")
    }


class WindCLITests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "banner art.png"
        self.paint = Image.new("RGBA", (26, 12))
        self.paint.paste(RED, (2, 3, 24, 7))
        self.paint.paste(GOLD, (2, 7, 24, 9))
        self.paint.save(self.source)

    def wind(self, source, output, *options, status=0):
        with redirect_stdout(StringIO()) as stdout, redirect_stderr(StringIO()) as stderr:
            try:
                result = cli.main(list(map(str, ("wind", source, *options, "-o", output))))
            except SystemExit as exc:
                result = exc.code
        self.assertEqual(result, status, stdout.getvalue() + stderr.getvalue())
        if status:
            self.assertTrue(stderr.getvalue().strip())
        else:
            return json.loads(stdout.getvalue())

    def cluster_inputs(self, **motion):
        source = self.root / "layered clusters"
        drawing = Drawing(*self.paint.size, ms=135, pivot=(8, 10))
        drawing.layers[0].images[0].putpixel((8, 8), RED)
        drawing.add_layer("trim").images[0].putpixel((13, 6), GOLD)
        drawing.frames[0].sockets["tip"] = (13, 6)
        drawing.save(source)

        settings = self.root / "cluster motion.json"
        data = {"tracks": {"trim": [[2, 0], [3, -1]]}, **motion}
        settings.write_text(json.dumps(data), encoding="utf-8")
        return source, settings

    def test_png_produces_a_deterministic_registered_strip_and_relocatable_plan(self):
        before = self.source.read_bytes()
        output = self.root / "wind strip"
        second = self.root / "second strip"
        options = ("--groups", 5, "--phases", 4, "--ms", 75)
        self.wind(self.source, output, *options)
        self.wind(self.source, second, *options)

        strip = Drawing.load(output / "strip")
        plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(strip.count, 20)
        self.assertEqual({frame.ms for frame in strip.frames}, {75})
        for i, frame in enumerate(strip.frames):
            with self.subTest(cel=i):
                self.assertEqual(tuple(frame.sockets["tie"]), tuple(strip.pivot))
                self.assertIn("tip", frame.sockets)
                self.assertEqual(visible_colors(strip.flatten(i)), {RED, GOLD})
        self.assertEqual(Drawing.load(second / "strip").fingerprint(), strip.fingerprint())
        self.assertEqual(json.loads((second / "plan.json").read_text(encoding="utf-8")), plan)
        self.assertEqual(self.source.read_bytes(), before)

        (actor,) = plan["actors"]
        self.assertEqual(actor["source"], "strip")
        self.assertTrue(actor["fabric"] is True or isinstance(actor["fabric"], dict))
        self.assertEqual(actor["wind"]["phases"], 4)
        moved = output.rename(self.root / "moved strip")
        report = stage.build(moved / "plan.json", self.root / "compiled", godot=False)
        (compiled,) = report["actors"]
        self.assertEqual(compiled["frames"], 20)
        self.assertEqual(compiled["duration_ms"], 4 * 75)

    def test_one_cel_drawing_retains_editable_layers_at_default_timing(self):
        source = self.root / "layered banner"
        drawing = Drawing(*self.paint.size, ms=135)
        drawing.layers[0].images[0].paste(RED, (2, 3, 24, 7))
        drawing.add_layer("trim").images[0].paste(GOLD, (2, 7, 24, 9))
        drawing.save(source)
        before = snapshot(source)

        output = self.root / "wind"
        self.wind(source, output)

        strip = Drawing.load(output / "strip")
        self.assertEqual(strip.count, 9 * 8)
        self.assertEqual({frame.ms for frame in strip.frames}, {80})
        plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["actors"][0]["wind"]["phases"], 8)
        layers = [layer for layer in strip.layers if layer.role == "paint"]
        self.assertEqual([layer.name for layer in layers], ["ink", "trim"])
        for layer, color in zip(layers, (RED, GOLD)):
            for image in layer.images:
                self.assertEqual(visible_colors(image), {color}, layer.name)
        self.assertEqual(snapshot(source), before)

    def test_clusters_save_an_editable_bank_and_relocatable_signed_plan(self):
        source, settings = self.cluster_inputs(levels=2, sockets={"tip": "trim"})
        before = snapshot(source)
        authored_motion = settings.read_bytes()
        output = self.root / "wind clusters"

        report = self.wind(source, output, "--clusters", settings, "--ms", 105)

        self.assertEqual((report["frames"], report["groups"], report["phases"]), (10, 5, 2))
        self.assertEqual(report["pivot"], [8, 10])
        bank = Drawing.load(output / "clusters")
        self.assertEqual(bank.count, report["frames"])
        self.assertEqual(tuple(bank.pivot), (8, 10))
        self.assertEqual({frame.ms for frame in bank.frames}, {105})
        self.assertEqual([layer.name for layer in bank.layers], ["ink", "trim"])
        tip = tuple(bank.frames[-1].sockets["tip"])
        self.assertEqual(tip, (16, 5))
        self.assertEqual(bank.layer("trim").images[-1].getpixel(tip), GOLD)
        self.assertEqual(snapshot(source), before)
        self.assertEqual(settings.read_bytes(), authored_motion)

        plan = json.loads((output / "plan.json").read_text(encoding="utf-8"))
        (actor,) = plan["actors"]
        self.assertEqual(actor["source"], "clusters")
        self.assertEqual(actor["wind"]["phases"], 2)
        self.assertIs(actor["wind"]["signed"], True)
        self.assertNotIn("fabric", actor)
        self.assertNotIn("drape", actor)

        destination = self.root / "elsewhere"
        destination.mkdir()
        moved = output.rename(destination / output.name)
        built = stage.build(moved / "plan.json", self.root / "compiled clusters", godot=False)
        (compiled,) = built["actors"]
        self.assertEqual(compiled["frames"], 10)
        self.assertEqual(compiled["duration_ms"], 2 * 105)
        self.assertIs(compiled["wind"]["signed"], True)

    def test_tracks_only_use_cluster_defaults(self):
        source, settings = self.cluster_inputs()
        output = self.root / "default clusters"
        report = self.wind(source, output, "--clusters", settings)

        self.assertEqual(report["groups"], 7)
        self.assertEqual(report["pivot"], [8, 10])
        bank = Drawing.load(output / "clusters")
        self.assertEqual(bank.count, 14)
        self.assertEqual({frame.ms for frame in bank.frames}, {100})

    def test_clusters_reject_explicit_strip_options_before_writing(self):
        source, settings = self.cluster_inputs()
        for flag, value in (("--groups", 9), ("--phases", 8)):
            with self.subTest(flag=flag):
                output = self.root / f"unwritten {flag}"
                self.wind(source, output, "--clusters", settings, flag, value, status=2)
                self.assertFalse(output.exists())

    def test_invalid_cluster_motion_leaves_no_output(self):
        source, settings = self.cluster_inputs()
        cases = {
            "malformed JSON": '{"tracks":',
            "unknown field": json.dumps({"tracks": {"trim": [[0, 0]]}, "levles": 2}),
            "missing tracks": "{}",
            "missing layer": json.dumps({"tracks": {"unknown trim": [[0, 0]]}}),
        }
        for issue, contents in cases.items():
            with self.subTest(issue=issue):
                settings.write_text(contents, encoding="utf-8")
                output = self.root / f"unwritten {issue}"
                self.wind(source, output, "--clusters", settings, status=2)
                self.assertFalse(output.exists())

    def test_invalid_options_leave_no_output(self):
        for flag, value in (("--groups", 1), ("--phases", 0), ("--ms", 0)):
            with self.subTest(flag=flag):
                output = self.root / f"unwritten {flag}"
                self.wind(self.source, output, flag, value, status=2)
                self.assertFalse(output.exists())

    def test_invalid_sources_leave_no_output(self):
        blank = self.root / "blank.png"
        Image.new("RGBA", self.paint.size, (*RED[:3], 0)).save(blank)
        narrow = self.root / "one column.png"
        column = Image.new("RGBA", self.paint.size)
        column.putpixel((3, 4), RED)
        column.save(narrow)

        animated = self.root / "animated.png"
        next_frame = self.paint.copy()
        next_frame.putpixel((3, 4), GOLD)
        self.paint.save(animated, save_all=True, append_images=[next_frame])
        multiple = self.root / "two cels"
        drawing = Drawing(*self.paint.size, count=2)
        for image in drawing.layers[0].images:
            image.paste(self.paint)
        drawing.save(multiple)

        for source in (blank, narrow, animated, multiple):
            with self.subTest(source=source.name):
                output = self.root / f"unwritten {source.stem}"
                self.wind(source, output, status=2)
                self.assertFalse(output.exists())

    def test_existing_output_is_preserved(self):
        output = self.root / "existing"
        output.mkdir()
        (output / "notes.txt").write_text("artist notes", encoding="utf-8")
        before = snapshot(output)

        self.wind(self.source, output, status=2)
        self.assertEqual(snapshot(output), before)

        source, settings = self.cluster_inputs()
        self.wind(source, output, "--clusters", settings, status=2)
        self.assertEqual(snapshot(output), before)


class WindGeometry(unittest.TestCase):
    def test_one_pixel_thread_keeps_all_stripes_attached_even_on_the_diagonal(self):
        doc = Drawing(24, 1)
        for i in range(24):
            doc.layers[0].images[0].putpixel((i, 0), (i, 91, 206, 255))
        out = wind.poses(doc)
        for i, frame in enumerate(out.frames):
            pixels = out.flatten(i)
            ink = [
                (pixels.getpixel((x, y))[0], x, y)
                for y in range(pixels.height)
                for x in range(pixels.width)
                if pixels.getpixel((x, y))[3]
            ]
            chain = sorted(ink)
            self.assertEqual([k for k, _, _ in chain], list(range(24)))
            for (_, x, y), (_, u, v) in zip(chain, chain[1:]):
                self.assertEqual(max(abs(x - u), abs(y - v)), 1)
            for name, (_, x, y) in [("tie", chain[0]), ("tip", chain[-1])]:
                u, v = frame.sockets[name]
                self.assertIn(x - u, (-1, 0))
                self.assertIn(y - v, (-1, 0))

    def test_calm_is_an_exact_turn_with_tangent_normals(self):
        # Include transparent padding and both odd and even widths. A
        # half-pixel origin used to drop the upper border on a 5 px strip.
        for h in (1, 2, 5, 8):
            doc = Drawing(24, 16)
            marks = Image.new("RGBA", (17, h))
            for y in range(h):
                for x in range(17):
                    marks.putpixel((x, y), (40 + y, 80 + x, 19, 255))
            doc.layers[0].images[0].paste(marks, (2, 3))
            doc.add_layer("bevel", "normal").images[0].paste((191, 145, 232, 255), (2, 3, 19, 3 + h))
            doc.add_layer("coat", "specular").images[0].paste((7, 13, 51, 255), (2, 3, 19, 3 + h))
            bank = wind.poses(doc, groups=3, phases=4)
            expected = marks.transpose(Image.Transpose.ROTATE_270)
            for i in range(4):
                cel = bank.flatten(i)
                box = cel.getbbox()
                self.assertEqual(cel.crop(box).size, expected.size)
                self.assertEqual(cel.crop(box).tobytes(), expected.tobytes())
                normal = bank.layer("bevel").images[i].crop(box)
                self.assertEqual(visible_colors(normal), {(145, 65, 232, 255)})
                self.assertEqual(visible_colors(bank.layer("coat").images[i].crop(box)), {(7, 13, 51, 255)})
                self.assertEqual(bank.frames[i].sockets["tip"], (bank.pivot[0], bank.pivot[1] + 17))

    def test_flutter_advances_without_extending_the_strip(self):
        art = Drawing(28, 4)
        art.layers[0].images[0].paste(RED, (0, 0, 28, 4))
        bank = wind.poses(art)
        means = []
        for k in range(9):
            reach = []
            for frame in bank.frames[8 * k : 8 * k + 8]:
                x, y = frame.sockets["tip"]
                dx, dy = x - bank.pivot[0], y - bank.pivot[1]
                self.assertLessEqual(dx**2 + dy**2, 29**2)
                reach.append(dx)
            means.append(sum(reach) / len(reach))
        self.assertTrue(all(a < b for a, b in zip(means, means[1:])))
        self.assertGreaterEqual(means[-1], 26)
        self.assertGreater(len({bank.flatten(i).tobytes() for i in range(64, 72)}), 4)

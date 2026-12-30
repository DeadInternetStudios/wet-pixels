import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from zipfile import ZipFile

from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "pixel" / "scripts"))
from wet_pixels import Drawing, cli, stage, stage_gif, stage_preview
from wet_pixels.vault import read_json


class Stages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        src = Image.new("RGBA", (32, 16), (91, 17, 3, 0))
        src.paste((225, 120, 14, 255), (3, 3, 10, 14))
        src.paste((4, 52, 153, 255), (22, 1, 25, 9))
        src.save(self.root / "art.png")
        self.art = src
        self.actor = {"name": "sam", "source": "art.png", "cell": [16, 16], "ms": [65, 115], "at": [32, 38]}
        self.plan = {"size": [64, 56], "horizon": 27, "actors": [self.actor], "lights": []}
        self.out = self.root / "stage"

    def compile(self, **changes):
        stage.build({**self.plan, **changes}, self.out, root=self.root)
        return read_json(self.out / "stage.json")

    def snapshot(self, scene, ms=0):
        with Image.open(self.out / "paint.png") as atlas:
            return stage_preview.layout(scene, atlas, ms)

    def cli(self, code, *argv):
        stream = io.StringIO()
        with redirect_stdout(stream), redirect_stderr(stream):
            self.assertEqual(cli.main(list(map(str, argv))), code, stream.getvalue())
        return stream.getvalue()

    def test_pivot_uses_sheet_baseline_not_current_bbox(self):
        s = self.compile()
        actor = s["surfaces"][-1]
        self.assertEqual(actor["pivot"], [8, 14])
        self.assertEqual((actor["left"], actor["lift"]), (24, -2))
        a = self.snapshot(s, 64)
        self.assertEqual(a.getpixel((27, 37)), (225, 120, 14, 255))
        self.assertEqual(a.getpixel((27, 38)), (96, 101, 116, 255))
        b = self.snapshot(s, 65)
        self.assertEqual(b.getpixel((30, 32)), (4, 52, 153, 255))
        self.assertEqual(b.getpixel((30, 33)), (96, 101, 116, 255))
        self.assertEqual(self.snapshot(s, 180).tobytes(), a.tobytes())
        with Image.open(self.out / "paint.png") as atlas:
            for i, frame in enumerate(actor["frames"]):
                x, y = frame["uv"]
                self.assertEqual(
                    self.art.crop((16 * i, 0, 16 * i + 16, 16)).tobytes(),
                    atlas.crop((x, y, x + 16, y + 16)).tobytes(),
                )

    def test_floor_contact_follows_the_shader_cutout(self):
        # A low-opacity trail under the second cel must not lift either pose off the floor.
        self.art.putpixel((6, 14), (233, 85, 44, 128))
        self.art.putpixel((22, 15), (90, 254, 11, 127))
        self.art.save(self.root / "art.png")
        draft = self.root / "draft.json"
        report = json.loads(self.cli(0, "plan", self.root / "art.png", "--cell", 16, 16, "-o", draft))
        self.assertEqual(report["pivot"], [8, 15])
        s = self.compile()
        actor = s["surfaces"][-1]
        self.assertEqual(actor["pivot"], report["pivot"])
        self.assertEqual(self.snapshot(s).getpixel((30, 37)), (233, 85, 44, 255))
        self.assertEqual(self.snapshot(s, 65).getpixel((30, 38)), (96, 101, 116, 255))
        x, y = actor["frames"][1]["uv"]
        with Image.open(self.out / "paint.png") as atlas:
            self.assertEqual(atlas.getpixel((x + 6, y + 15)), (90, 254, 11, 127))

    def test_invisible_neighbors_do_not_change_surface_normals(self):
        art = Image.new("RGBA", (6, 3))
        art.putpixel((1, 1), (255, 255, 255, 255))
        art.putpixel((4, 1), (255, 255, 255, 128))
        art.putpixel((5, 1), (255, 255, 255, 127))
        art.save(self.root / "edge.png")
        s = self.compile(actors=[{"source": "edge.png", "cell": [3, 3], "relief": 1}])
        with Image.open(self.out / "slope.png") as atlas:
            origins = (frame["uv"] for frame in s["surfaces"][-1]["frames"])
            a, b = [atlas.getpixel((x + 1, y + 1)) for x, y in origins]
        self.assertEqual(a, b)

    def test_declared_drawing_pivot_survives(self):
        d = Drawing(32, 32, pivot=(9, 23), loop=False)
        d.layers[0].images[0].putpixel((8, 2), (255, 255, 255, 255))
        d.save(self.root / "doc")
        s = self.compile(actors=[{"source": "doc", "at": [26, 35]}])
        actor = s["surfaces"][-1]
        self.assertFalse(actor["loop"])
        self.assertEqual(actor["pivot"], [9, 23])
        self.assertEqual(self.snapshot(s).getpixel((25, 14)), (255, 255, 255, 255))

    def test_standalone_viewer_records_at_native_resolution_without_jitter(self):
        self.compile()
        configuration = (self.out / "project.godot").read_text()
        self.assertIn('window/stretch/mode="viewport"', configuration)
        self.assertIn('window/stretch/scale_mode="integer"', configuration)
        self.assertIn("window/size/viewport_width=64", configuration)
        self.assertIn("window/size/viewport_height=56", configuration)
        self.assertIn("[physics]\ncommon/physics_jitter_fix=0.0", configuration)

    def test_environment_is_optional_for_existing_shots(self):
        scene = self.compile()
        self.assertNotIn("environment", scene)
        self.assertNotIn('"environment"', (self.out / "stage.tscn").read_text())

    def test_environment_round_trips_into_the_standalone_recipe(self):
        sky = {
            "sun_energy": 0.0,
            "sky_energy": [0.02, 0.07, 0.13],
            "sky_occlusion": 0.8,
            "occlusion_radius": 32,
            "bounces": 2,
        }
        scene = self.compile(environment=sky)
        self.assertEqual(scene["environment"], sky)
        recipe = (self.out / "stage.tscn").read_text().split("recipe = ")[1]
        self.assertEqual(json.loads(recipe)["environment"], sky)
        self.assertEqual(self.snapshot(scene).getpixel((27, 37)), (225, 120, 14, 255))

    def test_environment_defaults_match_the_first_bounce(self):
        scene = self.compile(environment={})
        self.assertEqual(
            scene["environment"],
            {
                "sun_energy": 1.0,
                "sky_energy": [1.0, 1.0, 1.0],
                "sky_occlusion": 0.0,
                "occlusion_radius": 48.0,
                "bounces": 1,
            },
        )

    def test_environment_rejects_bad_energy_and_pass_counts(self):
        for invalid in (
            False,
            {"sun_energy": True},
            {"sun_energy": -1},
            {"sky_energy": [1, 1]},
            {"sky_energy": [1, 1, 5]},
            {"sky_energy": [1, float("nan"), 1]},
            {"sky_energy": "#abcdef"},
            {"sky_occlusion": 1.1},
            {"occlusion_radius": 0},
            {"bounces": 0},
            {"bounces": 3},
            {"bounces": 1.5},
            {"unknown": 1},
        ):
            with self.subTest(environment=invalid), self.assertRaises(ValueError):
                self.compile(environment=invalid)
            self.assertFalse(self.out.exists())

    def test_integer_scaling_flip_lift_and_original_ink_lookup(self):
        self.actor.update(
            pivot=[9, 14],
            scale=2,
            lift=5,
            flip=True,
            swap={"#e1780e": "#001122"},
            inks={"#e1780e": "light"},
            loop=False,
        )
        s = self.compile()
        actor = s["surfaces"][-1]
        x, y = actor["frames"][0]["uv"]
        with Image.open(self.out / "response.png") as response:
            self.assertEqual(response.getpixel((x + 4, y + 4)), (36, 255, 0))
        first = self.snapshot(s)
        for dx in (0, 1):
            for dy in (0, 1):
                self.assertEqual(first.getpixel((42 + dx, 31 + dy)), (0, 17, 34, 255))
        self.assertEqual(self.snapshot(s, 10000).tobytes(), self.snapshot(s, 65).tobytes())
        self.assertIn("pose_actor", (self.out / "addons/wet_pixels/stage.gd").read_text())
        self.assertTrue((self.out / "addons/wet_pixels/stage_weather.gdshaderinc").is_file())
        self.assertNotIn(str(self.root), (self.out / "stage.tscn").read_text())
        self.assertNotIn("art.png", (self.out / "stage.tscn").read_text())
        with Image.open(self.root / "art.png") as original:
            self.assertEqual(original.tobytes(), self.art.tobytes())

    def test_sky_and_timing_cross_midnight(self):
        s = self.compile(
            backdrop={"color": "#000011"},
            day_backdrop={"color": "#fefad8"},
            cycle_ms=6000,
            keys=[{"ms": 0, "hour": 23}, {"ms": 2000, "hour": 1}, {"ms": 4000, "hour": 12}],
        )
        self.assertEqual(self.snapshot(s, 1000).getpixel((0, 0)), (0, 0, 17, 255))
        self.assertEqual(self.snapshot(s, 4000).getpixel((0, 0)), (254, 250, 216, 255))
        self.assertEqual(self.snapshot(s, 1000).getpixel((0, 0)), self.snapshot(s, 7000).getpixel((0, 0)))

    def test_textured_ledge_and_alpha_sort(self):
        Image.new("RGB", (4, 3), (15, 155, 83)).save(self.root / "ledge.png")
        p = {
            "name": "block",
            "at": [31, 39],
            "size": [17, 9, 4],
            "front": {"color": "#0e144d"},
            "top": "ledge.png",
        }
        s = self.compile(platforms=[p])
        image = self.snapshot(s)
        self.assertEqual(image.getpixel((28, 32)), (14, 20, 77, 255))
        self.assertEqual(image.getpixel((23, 26)), (15, 155, 83, 255))
        self.assertEqual(image.getpixel((34, 25)), (41, 50, 68, 255))
        self.assertEqual(image.getpixel((28, 27)), (225, 120, 14, 255))

    def test_pack_import_in_plan_is_private_and_relocatable(self):
        archive = self.root / "pack.zip"
        with ZipFile(archive, "w") as f:
            f.write(self.root / "art.png", "folder/a.png")
            f.writestr("License.md", "terms")
            f.writestr("Example/project.godot", "ignored")
        self.actor.update(source="pack.zip", member="folder/a.png", license="See License.md", credit="Test")
        self.compile()
        receipt = read_json(self.out / "sources.json")["sources"][0]
        self.assertEqual(
            (receipt["credit"], receipt["license"], receipt["member"]),
            ("Test", "See License.md", "folder/a.png"),
        )
        self.assertFalse((self.out / "pack.zip").exists())
        self.assertFalse((self.out / "Example").exists())
        self.assertEqual(list(self.out.rglob("project.godot")), [self.out / "project.godot"])

    def test_atomic_failure(self):
        for changes in (
            {"actors": [{**self.actor, "scale": 0.5}]},
            {"actors": [self.actor, self.actor]},
            {"actors": [{**self.actor, "at": [30, 26]}]},
            {"actors": [{**self.actor, "material": "nonsense"}]},
            {"lights": [{}] * 9},
            {"cycle_ms": 300, "keys": [{"ms": 0}, {"ms": 300}]},
            {"day_backdrop": "art.png"},
            {"wind": 2},
            {"wett": 0.5},
            {"size": [10, 20]},
            {"actors": [{**self.actor, "name": "abc\nxyz"}]},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises((ValueError, TypeError)):
                    self.compile(**changes)
                self.assertFalse(self.out.exists())
        self.compile()
        with self.assertRaises(FileExistsError):
            self.compile()

    def test_exposures_preserve_holds_and_no_tiny_gif_delay(self):
        s = self.compile()
        for start in [0, 63, 64, 1000]:
            seq, delays = stage_preview.exposures(s, start, 241, 30)
            self.assertEqual(start, seq[0])
            self.assertEqual(sum(delays), 241)
            self.assertTrue(all(i in seq for i in [65, 180, 245, 360] if start <= i < start + 241))
            _, delays = stage_preview.exposures(s, start, 241, 90, True)
            self.assertGreaterEqual(min(delays), 20)

    def test_editor_free_cli_and_opaque_preview(self):
        plan = self.root / "in.json"
        plan.write_text(json.dumps(self.plan))
        self.cli(0, "stage", plan, "--no-godot", "-o", self.out)
        self.assertFalse((self.out / "project.godot").exists())
        file = self.root / "still.png"
        self.cli(0, "stage", plan, "--no-godot", "--at-ms", 65, "--zoom", 3, "-o", file)
        with Image.open(file) as preview:
            self.assertEqual(preview.size, (192, 168))
            self.assertEqual(preview.getpixel((90, 96)), (4, 52, 153, 255))
        self.cli(2, "stage", plan, "--zoom", 2, "-o", self.root / "folder")
        self.cli(2, "stage", plan, "--no-godot", "--view", "bounce", "-o", self.root / "bad.png")
        self.assertFalse((self.root / "bad.png").exists())

    def test_local_gif_tables_preserve_moving_ink_and_holds(self):
        scene = self.compile()
        times = [0, 32, 65, 123, 180]
        holds = [32, 33, 58, 57, 40]
        file = self.root / "take.gif"

        def read(i):
            return self.snapshot(scene, times[i]).convert("RGB")

        with Image.open(self.out / "paint.png") as atlas:
            self.assertEqual(stage_gif.write(file, scene, atlas, read, times, holds, 2), 220)
        with Image.open(file) as gif:
            self.assertEqual(gif.info["loop"], 0)
            self.assertEqual(gif.n_frames, len(holds))
            for i, delay in enumerate([30, 40, 50, 60, 40]):
                gif.seek(i)
                self.assertEqual(gif.info["duration"], delay)
                error = ImageChops.difference(gif.convert("RGB"), read(i).resize((128, 112), 0))
                self.assertLessEqual(max(hi for lo, hi in error.getextrema()), 2)


if __name__ == "__main__":
    unittest.main()

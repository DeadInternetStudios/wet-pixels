"""Exercise authored ramp files through the stage compiler and proposal CLI."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image, ImageColor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/pixel/scripts"))
from wet_pixels import Drawing, stage


class RampFiles(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.source = self.root / "layered drawing"
        self.ramps = {
            "schema": 1,
            "ramps": [
                {
                    "name": "matte",
                    "inks": ["#303030", "#404040", "#505050", "#606060"],
                    "lift": 3,
                    "drop": 2,
                },
                {"name": "trim", "inks": ["#202020", "#404040", "#808080"], "lift": 1, "drop": 1},
            ],
            "layers": {"trim": ["trim", "matte"]},
        }
        self.pixels = {
            (1, 1): "#404040",
            (2, 1): "#404040",
            (3, 1): "#505050",
            (4, 1): "#303030",
            (5, 1): "#606060",
            (6, 1): "#202020",
            (7, 1): "#808080",
            (1, 2): "#e0e0e0",
        }
        drawing = Drawing(8, 4)
        ink = drawing.layer("ink").images[0]
        trim = drawing.add_layer("trim").images[0]
        for at, color in self.pixels.items():
            if at != (3, 1):
                ink.putpixel(at, (*ImageColor.getrgb(color), 255))
            if at in ((2, 1), (3, 1)):
                trim.putpixel(at, (*ImageColor.getrgb(color), 255))
        drawing.save(self.source)
        self.ramp_file = self.write_json("palette.json", self.ramps)

    def write_json(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def build(self, label, **settings):
        plan = self.write_json(
            f"{label}.json",
            {"size": [64, 56], "lights": [], "actors": [{"source": self.source.name}], **settings},
        )
        output = self.root / label
        return stage.build(plan, output, godot=False), output

    def run_ramps(self, proposal, proof, *, status=0):
        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "pixel.py"),
                "ramps",
                str(self.source),
                "-o",
                str(proposal),
                "--proof",
                str(proof),
            ],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)

    def test_build_writes_addressed_rgba_maps_and_lists_them_for_packaging(self):
        settings = {"ramps": self.ramp_file.name, "tint": 0.35, "gain_steps": 3}
        _, output = self.build("with-tone", tone=settings)
        self.assertTrue({"tone.png", "ramps.png"}.issubset(stage.compiled_files(output)))
        scene = json.loads((output / "stage.json").read_text(encoding="utf-8"))
        actor = next(surface for surface in scene["surfaces"] if surface["kind"] == "actor")
        x, y = actor["frames"][0]["uv"]

        with (
            Image.open(output / "paint.png") as paint,
            Image.open(output / "tone.png") as tone,
            Image.open(output / "ramps.png") as table,
        ):
            self.assertEqual((tone.mode, tone.size), ("RGBA", paint.size))
            self.assertEqual((table.mode, table.size), ("RGBA", (16, 2)))
            for row, ramp in enumerate(self.ramps["ramps"]):
                for position, color in enumerate(ramp["inks"]):
                    self.assertEqual(table.getpixel((position, row)), (*ImageColor.getrgb(color), 255))
            # The matte ramp spans two stops in three steps and the trim ramp spans four in two.
            self.assertEqual(table.getpixel((15, 0))[:3], (1, 128, 4))
            self.assertEqual(table.getpixel((15, 1))[:3], (0, 128, 3))

            expected = {
                (1, 1): (1, 1, 0x12, 255),  # File order for an unspecified layer.
                (2, 1): (2, 1, 0x11, 255),  # Same ink on the upper layer uses its first choice.
                (3, 1): (1, 2, 0x21, 255),  # Upper layer tries its next choice.
                (4, 1): (1, 0, 0x01, 255),  # The darkest ink may lift by one step.
                (5, 1): (1, 3, 0x20, 255),  # Lift is bounded by the table's last column of ink.
            }
            for (u, v), code in expected.items():
                with self.subTest(texel=(u, v)):
                    address = (x + u, y + v)
                    self.assertEqual(paint.getpixel(address), (*ImageColor.getrgb(self.pixels[u, v]), 255))
                    self.assertEqual(tone.getpixel(address), code)
            self.assertEqual(tone.getpixel((x + 1, y + 2))[0], 0)  # Unmapped ink.
            self.assertEqual(tone.getpixel((x, y))[0], 0)  # Empty texel.

    def test_ranked_still_keeps_the_top_layers_choice_in_a_tight_crop(self):
        settings = {"ramps": self.ramp_file.name}
        _, plain = self.build("plain", tone=settings)
        _, rank = self.build("rank", tone=settings, ranks=True)
        a = json.loads((plain / "stage.json").read_text(encoding="utf-8"))["surfaces"][-1]
        b = json.loads((rank / "stage.json").read_text(encoding="utf-8"))["surfaces"][-1]
        part = b["score"]["parts"][0]
        self.assertEqual(part["at"], [1, 1])
        x, y = a["frames"][0]["uv"]
        u, v = part["uv"]
        with Image.open(plain / "tone.png") as original, Image.open(rank / "tone.png") as packed:
            for dx, dy in self.pixels:
                with self.subTest(at=(dx, dy)):
                    self.assertEqual(
                        original.getpixel((x + dx, y + dy)), packed.getpixel((u + dx - 1, v + dy - 1))
                    )

    def test_missing_ramps_warns_and_omits_optional_files(self):
        _, plain = self.build("plain")
        report, missing = self.build("missing", tone={"ramps": "absent.json"})

        self.assertTrue(report.get("warnings"))
        for output in (plain, missing):
            for name in ("tone.png", "ramps.png"):
                self.assertNotIn(name, stage.compiled_files(output))
                self.assertFalse((output / name).exists())
        for name in ("paint.png", "slope.png", "response.png"):
            self.assertEqual((missing / name).read_bytes(), (plain / name).read_bytes(), name)

    def test_warns_about_an_unused_ink_and_compiles(self):
        unused = "#909090"
        matte, trim = self.ramps["ramps"]
        extended = {**trim, "inks": [*trim["inks"], unused]}
        path = self.write_json("extra-ink-ramps.json", {**self.ramps, "ramps": [matte, extended]})

        report, output = self.build("extra-ink", tone={"ramps": path.name})

        warnings = report.get("warnings", [])
        self.assertTrue(any(unused in str(warning).casefold() for warning in warnings), warnings)
        self.assertTrue((output / "ramps.png").is_file())

    def test_rejects_malformed_ramp_files(self):
        matte = self.ramps["ramps"][0]
        cases = {
            "unsupported-schema": {**self.ramps, "schema": 2},
            "boolean-schema": {**self.ramps, "schema": True},
            "missing-schema": {key: value for key, value in self.ramps.items() if key != "schema"},
            "unknown-ramp": {**self.ramps, "layers": {"trim": ["matte", "unknown"]}},
        }
        for label, inks in (
            ("too-short", ["#303030"]),
            ("too-long", ["#" + f"{n:02x}" * 3 for n in range(16, 32)]),
            ("descending", ["#606060", "#404040"]),
        ):
            cases[label] = {"schema": 1, "ramps": [{**matte, "inks": inks}]}
        for label, data in cases.items():
            with self.subTest(case=label):
                path = self.write_json(f"{label}-ramps.json", data)
                with self.assertRaises(ValueError):
                    self.build(label, tone={"ramps": path.name})

    def test_equal_luminance_error_names_both_inks(self):
        # These RGB values have equal squared luminance with the D.4 weights.
        inks = ["#101e48", "#112515"]
        ramp = {"name": "tie", "inks": inks, "lift": 1, "drop": 1}
        path = self.write_json("tie-ramps.json", {"schema": 1, "ramps": [ramp]})
        with self.assertRaises(ValueError) as failure:
            self.build("tie", tone={"ramps": path.name})
        message = str(failure.exception).casefold()
        for color in inks:
            self.assertIn(color, message)

    def test_rejects_malformed_tint_and_gain_steps(self):
        cases = {"tint": (-0.01, 1.01, True, "0.35"), "gain_steps": (-1, 1.5, True, "3")}
        for key, values in cases.items():
            for index, value in enumerate(values):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.build(f"bad-{key}-{index}", tone={"ramps": self.ramp_file.name, key: value})

    def test_cli_writes_a_buildable_proposal_and_refuses_either_existing_output(self):
        proposal = self.root / "proposal.json"
        proof = self.root / "proof.png"
        self.run_ramps(proposal, proof)

        data = json.loads(proposal.read_text(encoding="utf-8"))
        self.assertEqual(data["schema"], 1)
        self.assertTrue(data["ramps"])
        for ramp in data["ramps"]:
            self.assertLessEqual(2, len(ramp["inks"]))
            self.assertLessEqual(len(ramp["inks"]), 15)
            self.assertTrue(set(ramp["inks"]).issubset(self.pixels.values()))
        with Image.open(proof) as image:
            self.assertEqual(image.format, "PNG")
            image.verify()
        _, output = self.build("proposed-stage", tone={"ramps": proposal.name})
        self.assertTrue({"tone.png", "ramps.png"}.issubset(stage.compiled_files(output)))

        original = {path: path.read_bytes() for path in (proposal, proof)}
        new_proposal = self.root / "new.json"
        new_proof = self.root / "new.png"
        for target, preview in ((proposal, new_proof), (new_proposal, proof)):
            with self.subTest(proposal=target.name, proof=preview.name):
                self.run_ramps(target, preview, status=2)
        self.assertFalse(new_proposal.exists())
        self.assertFalse(new_proof.exists())
        for path, before in original.items():
            self.assertEqual(path.read_bytes(), before, path.name)


if __name__ == "__main__":
    unittest.main()

"""Exercise edge cases in the public VFX drawing, pickup and CLI contracts."""

import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing, vfx
from wet_pixels.cli import main


class VfxContractTests(unittest.TestCase):
    def test_single_pose_with_an_event_keeps_its_source_clock(self):
        effect = {"kind": "fire", "duration_ms": 120, "fps": 20, "intensity": 0}
        cases = (
            (False, 50, False, [0]),
            (True, 50, False, [0, 50, 100]),
            (True, 40, True, [0, 40, 80]),
        )
        for source_loop, hold, take_loop, events in cases:
            with self.subTest(source_loop=source_loop, hold=hold):
                source = Drawing(12, 12, ms=hold, loop=source_loop)
                source.frames[0].events.append("cast")
                result = vfx.compose(source, [effect])
                self.assertEqual(result.duration, 120)
                self.assertEqual(result.loop, take_loop)
                self.assertEqual([ms for ms, frame in result.timeline() if frame.events], events)

    def test_oversized_pickup_png_is_rejected_before_rgba_conversion(self):
        with TemporaryDirectory() as scratch:
            sprite = Path(scratch) / "oversized.png"
            Image.new("RGBA", (65, 1)).save(sprite)
            with patch.object(Image.Image, "convert", side_effect=AssertionError("decoded oversized PNG")):
                with self.assertRaisesRegex(ValueError, "64 × 64"):
                    vfx.frame({"kind": "pickup", "sprite": sprite}, 0)

    def test_missing_kind_is_reported_when_composing(self):
        with self.assertRaisesRegex(ValueError, "Unknown VFX kind"):
            vfx.compose(Drawing(12, 12), [{}])

    def test_cli_snapshot_rejects_out_of_range_time_with_or_without_a_source(self):
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            source = root / "actor.png"
            output = root / "still.png"
            Image.new("RGBA", (12, 12)).save(source)
            args = ["vfx", "fire", "--at-ms", str(2**40 + 1), "-o", str(output)]
            for options in ([], ["--on", str(source)]):
                with self.subTest(options=options):
                    stderr, stdout = StringIO(), StringIO()
                    with redirect_stderr(stderr), redirect_stdout(stdout):
                        code = main(args + options)
                    self.assertEqual(code, 2, stdout.getvalue())
                    self.assertEqual(stdout.getvalue(), "")
                    self.assertRegex(stderr.getvalue(), r"\b(at-ms|time)\b")
                    self.assertFalse(output.exists())

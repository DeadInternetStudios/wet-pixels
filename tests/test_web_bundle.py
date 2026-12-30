"""Exercise offline Web bundle assembly using synthetic Godot export files."""

import base64
import gzip
from html.parser import HTMLParser
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "skills" / "pixel" / "scripts"))

from wet_pixels.web_bundle import assemble

MARKER = "<!--WET_PIXELS_ENGINE-->"
SHELL = f'<!doctype html><body><canvas id="canvas" width="13" height="9"></canvas>{MARKER}</body>'
ENGINE = (
    'const binary = "godot.web.template_release.wasm32.nothreads.wasm";\r\n'
    'const greeting = "雪 & 晴れ";\n'
    "function _godot_js_pwa_cb(p_update_cb){p_update_cb()}\n"
)
NOTICES = (
    "Godot Engine 4.8-stable (official)\r\nPermission is hereby granted.\r\n"
    '雪 © 2026 & "晴れ" </TeMpLaTe><script>void 0</script>\n'
)


def project_pack() -> bytes:
    asset = b"\x00\xff</script>\n"
    header = struct.pack("<4sIIIIIQQ", b"GDPC", 4, 4, 8, 0, 2, 112, 112 + len(asset))
    path = b"res://a\x00"
    directory = struct.pack("<II", 1, len(path)) + path + struct.pack("<QQ20x", 0, len(asset))
    return header.ljust(112, b"\0") + asset + directory


class Embedded(HTMLParser):
    def __init__(self, source: str):
        super().__init__()
        self.tag = None
        self.element_id = None
        self.data = {}
        self.scripts = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "template"}:
            self.tag = tag
            self.element_id = dict(attrs).get("id")
            if self.element_id:
                self.data[self.element_id] = ""
            elif tag == "script":
                self.scripts.append("")

    def handle_endtag(self, tag):
        if tag == self.tag:
            self.tag = self.element_id = None

    def handle_data(self, data):
        if self.element_id:
            self.data[self.element_id] += data
        elif self.tag == "script":
            self.scripts[-1] += data


class WebBundleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.export = Path(directory.name)
        self.files = {
            "index.js": ENGINE.encode(),
            "index.wasm": b"\0asm\x01\0\0\0\0\x05\x04test",
            "index.pck": project_pack(),
            "index.audio.worklet.js": (
                "// 雪 </ScRiPt> & <!--\r\nregisterProcessor('godot-processor', class {});\r\n".encode()
            ),
            "index.audio.position.worklet.js": b"registerProcessor('godot-position-reporting-processor', class {});\n",
            "notices.txt": NOTICES.encode(),
        }
        for name, data in self.files.items():
            (self.export / name).write_bytes(data)

    def test_round_trip_embedded_payloads_and_runtime_notices(self):
        source = assemble(self.export, SHELL)
        embedded = Embedded(source)
        for element_id, name in (
            ("wet-pixels-wasm", "index.wasm"),
            ("wet-pixels-pack", "index.pck"),
            ("wet-pixels-audio", "index.audio.worklet.js"),
            ("wet-pixels-audio-position", "index.audio.position.worklet.js"),
        ):
            with self.subTest(name=name):
                data = base64.b64decode(embedded.data[element_id], validate=True)
                if name.endswith((".pck", ".wasm")):
                    data = gzip.decompress(data)
                self.assertEqual(data, self.files[name])
        self.assertEqual(embedded.data["wet-pixels-notices"], NOTICES)
        self.assertEqual(len(embedded.scripts), 2)
        guarded, boot = embedded.scripts
        guard = 'if(location.protocol==="file:")return;'
        self.assertIn("_godot_js_pwa_cb(p_update_cb){" + guard, guarded)
        self.assertEqual(guarded.replace(guard, ""), f"\n{ENGINE}\n")
        self.assertIn("canvasResizePolicy: 0", boot)
        self.assertIn('<canvas id="canvas" width="13" height="9"></canvas>', source)
        self.assertEqual(source, assemble(self.export, SHELL))

    def test_shell_requires_exactly_one_engine_marker(self):
        for shell in (SHELL.replace(MARKER, ""), SHELL + MARKER):
            with self.subTest(shell=shell), self.assertRaisesRegex(ValueError, "one .* marker"):
                assemble(self.export, shell)

    def test_missing_and_empty_payloads_report_the_file(self):
        for name, data in self.files.items():
            path = self.export / name
            with self.subTest(name=name):
                path.unlink()
                with self.assertRaisesRegex(ValueError, re.escape(name)):
                    assemble(self.export, SHELL)
                path.write_bytes(b"")
                with self.assertRaisesRegex(ValueError, re.escape(name)):
                    assemble(self.export, SHELL)
                path.write_bytes(data)

    def test_incomplete_or_invalid_payloads_report_the_file(self):
        for name, corrupt in (
            ("index.wasm", b"wrong format"),
            ("index.wasm", self.files["index.wasm"][:-1]),
            ("index.wasm", b"\0asm\x02\0\0\0\0\x05\x04test"),
            ("index.pck", b"wrong format"),
            ("index.pck", self.files["index.pck"][:-1]),
            ("index.pck", self.files["index.pck"][:12] + b"\x07" + self.files["index.pck"][13:]),
            ("index.audio.worklet.js", b"\xff"),
            ("index.audio.position.worklet.js", b"// script without processor"),
            ("notices.txt", b"Godot Engine 4.8-stable (official)\n"),
            ("notices.txt", self.files["notices.txt"].replace(b"4.8-stable", b"4.8-beta1")),
        ):
            with (
                self.subTest(name=name, corrupt=corrupt),
                self.assertRaisesRegex(ValueError, re.escape(name)),
            ):
                (self.export / name).write_bytes(corrupt)
                try:
                    assemble(self.export, SHELL)
                finally:
                    (self.export / name).write_bytes(self.files[name])

    def test_unsupported_engine_and_unsafe_html_are_rejected(self):
        for change in (
            ENGINE.replace(".nothreads.wasm", ".wasm"),
            ENGINE.replace("template_release", "template_debug"),
            ENGINE.replace("_godot_js_pwa_cb", "_unexpected_pwa_cb"),
            ENGINE + ENGINE,
        ):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "Godot 4.8 Web release"):
                (self.export / "index.js").write_bytes(change.encode())
                assemble(self.export, SHELL)
        for unsafe in ("</SCRIPT><img src=x>", "<!--<script>"):
            with self.subTest(unsafe=unsafe), self.assertRaisesRegex(ValueError, "Unsafe inline script"):
                (self.export / "index.js").write_bytes((ENGINE + f"// {unsafe}").encode())
                assemble(self.export, SHELL)

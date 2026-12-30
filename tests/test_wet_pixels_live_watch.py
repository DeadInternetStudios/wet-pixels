import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/pixel/scripts"))
from wet_pixels import Drawing
from wet_pixels.live_watch import Watch


class LiveWatch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.plan = self.root / "room.json"

    def plan_with(self, **config):
        self.plan.write_text(json.dumps(config), encoding="utf-8")

    def file(self, name, data=b"first"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def watch(self):
        watcher = Watch(self.plan)
        self.assertTrue(watcher.changed())
        self.assertFalse(watcher.changed())
        return watcher

    def test_timestamps_alone_do_not_trigger_a_change(self):
        self.plan_with(actors=[{"source": "hero.png"}])
        art = self.file("hero.png")
        watch = self.watch()
        for path in (self.plan, art):
            before = path.stat()
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
        self.assertFalse(watch.changed())
        self.file("replacement.png").replace(art)
        self.assertFalse(watch.changed())
        with patch("wet_pixels.live_watch.hashlib.sha256", wraps=hashlib.sha256) as sha256:
            self.assertFalse(watch.changed())
        sha256.assert_not_called()
        before = art.stat()
        art.write_bytes(b"other")
        os.utime(art, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertTrue(watch.changed())
        self.assertFalse(watch.changed())

    def test_tracks_references_and_recovers_after_plan_errors(self):
        watch = self.watch()
        self.plan_with(actors=[{"source": "old.png"}])
        self.assertTrue(watch.changed())
        self.assertFalse(watch.changed())
        art = self.file("old.png")
        self.assertTrue(watch.changed())
        art.unlink()
        self.assertTrue(watch.changed())
        self.assertFalse(watch.changed())
        self.plan.write_bytes(b'{"actors":')
        self.assertTrue(watch.changed())
        self.assertFalse(watch.changed())
        self.file("old.png")
        self.assertTrue(watch.changed())
        self.plan_with(actors=[{"source": "new.png"}])
        self.assertTrue(watch.changed())
        self.file("old.png", b"unreferenced")
        self.assertFalse(watch.changed())
        self.file("new.png")
        self.assertTrue(watch.changed())

    def test_drawing_tracks_its_manifest_and_the_saved_cels(self):
        self.plan_with(actors=[{"source": "drawing"}])
        drawing = Drawing(2, 2, count=2)
        drawing.add_layer("guide", "guide")
        drawing.cel("ink", 1).image.putpixel((0, 0), (1, 2, 3, 255))
        drawing.save(self.root / "drawing")
        watch = self.watch()
        self.file("drawing/layers/guide/0001.png")
        self.file("drawing/layers/spare/0000.png")
        self.assertFalse(watch.changed())
        for name in ("ink/0000.png", "ink/0001.png", "guide/0000.png"):
            self.file(f"drawing/layers/{name}")
            self.assertTrue(watch.changed(), name)
        manifest = self.root / "drawing/drawing.json"
        data = json.loads(manifest.read_text())
        manifest.write_bytes(b'{ "layers": ')
        self.assertTrue(watch.changed())
        self.assertFalse(watch.changed())
        cel = self.root / "drawing/layers/ink/0001.png"
        cel.unlink()
        self.assertTrue(watch.changed())
        manifest.write_text(json.dumps(data))
        self.assertTrue(watch.changed())
        self.file("drawing/layers/ink/0001.png")
        self.assertTrue(watch.changed())
        data["layers"][0]["cels"] = [0, 0]
        manifest.write_text(json.dumps(data))
        self.assertTrue(watch.changed())
        self.file("drawing/layers/ink/0001.png", b"not referenced now")
        self.assertFalse(watch.changed())

    def test_tracks_every_paint_entry_and_clip_inheritance(self):
        self.plan_with(
            backdrop="night.ora",
            day_backdrop={"source": "day.png"},
            ground={"source": "earth.png"},
            platforms=[{"top": "top.png", "front": {"source": "front.png", "normal": "bevel.png"}}],
            actors=[
                {"source": "tree", "motion": "sway.json", "fixes": "ledger.json"},
                {
                    "source": "overridden.png",
                    "normal": "inherited-normal.png",
                    "clips": {
                        "rest": {"source": "rest.png", "timing": "rest.ase"},
                        "run": {"source": "run.png", "response": {"source": "shine.png"}},
                    },
                    "fabric": {"mask": {"source": "cloth.png"}},
                },
            ],
        )
        watch = self.watch()
        files = (
            "night.ora",
            "day.png",
            "earth.png",
            "top.png",
            "front.png",
            "bevel.png",
            "tree/drawing.json",
            "sway.json",
            "ledger.json",
            "rest.png",
            "rest.ase",
            "run.png",
            "shine.png",
            "inherited-normal.png",
            "cloth.png",
        )
        for name in files:
            with self.subTest(name=name):
                self.file(name)
                self.assertTrue(watch.changed())
                self.assertFalse(watch.changed())
        self.file("overridden.png")
        self.assertFalse(watch.changed())

    def test_tracks_named_pack_files_and_archive_membership(self):
        self.plan_with(
            actors=[
                {"source": "paint.zip", "member": "hero.png", "timing": "hero.json"},
                {
                    "source": "library",
                    "member": "local/a%21b%25.png",
                    "timing": "times.ase",
                    "normal": {"source": "library", "member": "nested/maps.zip!normal.png"},
                    "response": {"source": "library", "member": "response.png"},
                },
                {"source": "library", "member": "library.zip!idle.png", "timing": "timing.zip!idle.json"},
            ],
        )
        watch = self.watch()
        for name in ("library/local/a!b%.png", "library/times.ase", "library/response.png"):
            with self.subTest(name=name):
                self.file(name)
                self.assertTrue(watch.changed())
        for name, member in (
            ("paint.zip", "hero.png"),
            ("library/nested/maps.zip", "normal.png"),
            ("library/library.zip", "idle.png"),
            ("library/timing.zip", "idle.json"),
        ):
            with self.subTest(name=name):
                path = self.file(name)
                with ZipFile(path, "w") as archive:
                    archive.writestr(member, b"paint")
                self.assertTrue(watch.changed())
                with ZipFile(path, "w"):
                    pass
                self.assertTrue(watch.changed())
                self.assertFalse(watch.changed())
        self.file("library/local/spare.png")
        self.file("library/spare.zip")
        self.file("hero.json")
        self.assertFalse(watch.changed())

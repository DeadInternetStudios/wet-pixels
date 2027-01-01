"""Check the version published by the add-on and macOS package."""

from configparser import ConfigParser
import unittest

from tools.mac_stage import ROOT, Stage, _export_preset
from wet_pixels import __version__


class ReleaseVersion(unittest.TestCase):
    def test_bundled_versions_match_the_program(self):
        config = ConfigParser()
        config.read(
            [
                ROOT / "skills/pixel/scripts/wet_pixels/addons/wet_pixels/plugin.cfg",
                ROOT / "tools/macos.cfg",
            ],
            encoding="utf-8",
        )
        expected = f'"{__version__}"'
        self.assertEqual(config["plugin"]["version"], expected)
        options = config["preset.0.options"]
        self.assertEqual(options["application/short_version"], expected)
        self.assertEqual(options["application/version"], expected)

    def test_named_release_sets_both_macos_versions(self):
        release = Stage((640, 480), slug="custom-stage", version="9.8.7")
        config = ConfigParser()
        config.read_string(_export_preset(release))
        options = config["preset.0.options"]
        self.assertEqual(options["application/short_version"], '"9.8.7"')
        self.assertEqual(options["application/version"], '"9.8.7"')
        self.assertEqual(options["application/bundle_identifier"], '"local.wetpixels.customstage"')


if __name__ == "__main__":
    unittest.main()

"""The tray icon: the color one by default, or the symbolic one that desktops recolor.
    python3 -m unittest discover -s tests
"""
import os
import sys
import tempfile
import unittest
from unittest import mock
from xml.etree import ElementTree

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
try:
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    import audio_mixer
except (ImportError, ValueError):
    audio_mixer = None
NAME = "io.github.coolguy1333.AudioMixer"
APPS = os.path.join("icons", "hicolor", "scalable", "apps")
SVG = os.path.join(ROOT, "assets", APPS, "amx-tray-symbolic.svg")


class Svg(unittest.TestCase):
    def test_recolorable(self):
        paths = ElementTree.parse(SVG).getroot().findall("{http://www.w3.org/2000/svg}path")
        self.assertTrue(paths)
        for p in paths:
            self.assertEqual(p.get("class"), "ColorScheme-Text")   # KDE recolors this class
            self.assertEqual(p.get("fill"), "currentColor")
            self.assertIsNone(p.get("stroke"))                     # GTK recolors fills only

    def test_packaged(self):
        for f in ("aur/PKGBUILD", "linux/install.sh", "linux/uninstall.sh"):
            with open(os.path.join(ROOT, "packaging", f)) as fh:
                self.assertIn("amx-tray-symbolic.svg", fh.read(), f)


@unittest.skipUnless(audio_mixer, "needs PyGObject with GTK 4")
class Choice(unittest.TestCase):
    def pick(self, cfg, data):
        with mock.patch.object(audio_mixer.GLib, "get_user_data_dir", return_value=data), \
                mock.patch.object(audio_mixer.GLib, "get_system_data_dirs", return_value=[]):
            return audio_mixer.tray_icon(cfg)

    def test_color_is_the_default(self):
        for cfg in ({}, {"tray_symbolic": False}):
            self.assertEqual(self.pick(cfg, "/nonexistent"), (NAME, ""))

    def test_symbolic(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.pick({"tray_symbolic": True}, d), ("amx-tray-symbolic", audio_mixer.ICON_DIR))
            os.makedirs(os.path.join(d, APPS))
            open(os.path.join(d, APPS, "amx-tray-symbolic.svg"), "w").close()
            self.assertEqual(self.pick({"tray_symbolic": True}, d), ("amx-tray-symbolic", ""))


if __name__ == "__main__":
    unittest.main()

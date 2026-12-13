"""Config migration: normalize() loads old config.json files, saved profiles and backups cleanly.
    python3 -m unittest discover -s tests
"""
import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_security import GTK  # noqa: E402


def old_config():
    """A config saved by 1.x with a MIDI instrument channel, the Web Companion on, and a saved profile."""
    midi = {"on": True, "sf2": "/home/me/piano.sf2", "gain": 0.6}
    return {
        "channels": [{"id": "c1", "name": "Keys", "type": "virtual", "apps": [], "midi": dict(midi)},
                     {"id": "c2", "name": "System", "type": "virtual", "system": True}],
        "mixes": [{"id": "m1", "name": "My Mix", "outputs": []}],
        "companion": {"lan": True, "port": 8787, "autostart": True, "token": "x" * 22},
        "profiles": {"Gaming": {"channels": [{"id": "c1", "name": "Keys", "type": "virtual", "midi": dict(midi)}],
                                "mixes": []},
                     "Broken": "not a profile"},
        "profile": "Gaming",
    }


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class RemovedFeatures(unittest.TestCase):
    def setUp(self):
        import audio_mixer
        self.normalize = audio_mixer.normalize

    def test_midi_and_companion_keys_are_dropped(self):
        cfg = self.normalize(old_config())
        self.assertNotIn("companion", cfg)
        self.assertFalse(any("midi" in ch for ch in cfg["channels"]))
        self.assertFalse(any("midi" in ch for ch in cfg["profiles"]["Gaming"]["channels"]))
        # everything else is kept
        self.assertEqual([c["name"] for c in cfg["channels"]], ["Keys", "System"])
        self.assertEqual(cfg["profile"], "Gaming")
        self.assertEqual(cfg["profiles"]["Broken"], "not a profile")

    def test_normalize_twice_is_the_same(self):
        once = self.normalize(old_config())
        self.assertEqual(self.normalize(copy.deepcopy(once)), once)

    def test_profile_without_channels(self):
        cfg = old_config()
        cfg["profiles"] = {"Empty": {"mixes": []}, "Odd": {"channels": "nope"}}
        self.normalize(cfg)                      # no crash
        self.assertEqual(cfg["profiles"]["Odd"]["channels"], "nope")


if __name__ == "__main__":
    unittest.main()

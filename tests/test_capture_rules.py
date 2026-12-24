"""Recording rules: which capture streams the mixer may move to another input.
    python3 -m unittest discover -s tests
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_security import GTK  # noqa: E402

SOURCES = [{"index": 1, "name": "amx_mic_m1"}, {"index": 2, "name": "usb_mic"},
           {"index": 3, "name": "vencord-screen-share"}]


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class RecordingRules(unittest.TestCase):
    def moves(self, source):
        import audio_mixer
        eng = object.__new__(audio_mixer.Engine)
        eng.cfg = {"rec_rules": {"vesktop": "amx_mic_m1"}}
        eng.sources = SOURCES
        eng.recorders_raw = [{"index": 7, "source": source,
                              "properties": {"application.name": "vesktop", "media.name": "RecordStream"}}]
        with mock.patch.object(audio_mixer, "pactl") as pactl:
            eng.enforce_rec_rules()
        return [c.args for c in pactl.call_args_list]

    def test_microphone_capture_follows_the_rule(self):
        self.assertEqual(self.moves(2), [("move-source-output", 7, "amx_mic_m1")])

    def test_screen_share_audio_is_left_alone(self):
        self.assertEqual(self.moves(3), [])

    def test_source_that_is_not_listed_yet_is_left_alone(self):
        self.assertEqual(self.moves(99), [])


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class VirtualMicProperties(unittest.TestCase):
    def test_mix_mic_has_an_application_name_for_screen_share_pickers(self):
        import audio_mixer
        self.assertEqual(audio_mixer.Engine._mic_props("Bob's \"live\" (mic)"),
                         "source_properties=\"device.description='Bobs live (mic)' "
                         "application.name='Bobs live (mic)'\"")


if __name__ == "__main__":
    unittest.main()

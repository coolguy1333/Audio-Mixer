"""Settings ▸ Soundboard ▸ Soundboard off: nothing plays, also not from deck keys or the control socket.
    python3 -m unittest discover -s tests
"""
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_security import GTK  # noqa: E402


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class SoundboardSwitch(unittest.TestCase):
    def server(self, cfg):
        import audio_mixer
        board = mock.Mock()
        board.sound.return_value = {"id": "1234", "name": "Airhorn"}
        board.is_playing.return_value = False
        board.play.return_value = True
        app = types.SimpleNamespace(win=mock.Mock(), board=board, eng=types.SimpleNamespace(cfg=cfg))
        srv = object.__new__(audio_mixer.ControlServer)
        srv.app = app
        return srv, board

    def test_on_by_default(self):
        import amx_extras
        self.assertTrue(amx_extras.soundboard_on({}))
        self.assertFalse(amx_extras.soundboard_on({"soundboard_on": False}))

    def test_off_plays_nothing_but_still_stops(self):
        srv, board = self.server({"channels": [], "mixes": [], "soundboard_on": False})
        for act in ("play", "toggle"):
            self.assertIn("error", srv.command({"cmd": "soundboard", "action": act, "id": "1234"}))
        board.play.assert_not_called()
        self.assertEqual(srv.command({"cmd": "soundboard", "action": "stop_all"}), {"ok": True})
        board.stop_all.assert_called_once()

    def test_on_plays(self):
        srv, board = self.server({"channels": [], "mixes": []})
        self.assertEqual(srv.command({"cmd": "soundboard", "action": "play", "id": "1234"}), {"ok": True})
        board.play.assert_called_once_with("1234")


if __name__ == "__main__":
    unittest.main()

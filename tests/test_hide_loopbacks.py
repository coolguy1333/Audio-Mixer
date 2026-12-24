"""The mixer's loopbacks are hidden from screen share apps (Vesktop, Discord), nothing else.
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


def client(cid, binary, name=None):
    return {"id": cid, "type": "PipeWire:Interface:Client",
            "info": {"props": {"application.process.binary": binary, "application.name": name or binary}}}


@unittest.skipUnless(GTK, "needs PyGObject")
class HideLoopbacks(unittest.TestCase):
    def setUp(self):
        import amx_hide
        self.m = amx_hide
        with mock.patch.object(amx_hide.shutil, "which", return_value=None):
            self.h = amx_hide.PickerHider()        # no pw-dump / pw-cli: nothing is started
        self.assertFalse(self.h.ok)
        self.h.ok = True
        self.sent = []
        self.h._send = self.sent.extend
        self.later = mock.patch.object(amx_hide.GLib, "timeout_add",
                                       side_effect=lambda _ms, fn, *a: fn(*a)).start()
        self.addCleanup(mock.patch.stopall)

    def test_only_screen_share_apps_are_targets(self):
        for b in ("vesktop", "Discord", "DiscordCanary", "equibop", "legcord"):
            self.assertTrue(self.m.is_picker({"application.process.binary": b}), b)
        for b in ("firefox", "wireplumber", "pipewire", "pactl", "obs", "kwin_wayland", ""):
            self.assertFalse(self.m.is_picker({"application.process.binary": b,
                                               "application.name": b}), b)

    def test_stream_nodes_are_the_mixers_own_loopbacks(self):
        inputs = [{"owner_module": "7", "properties": {"object.id": "104", "object.serial": "9001"}},
                  {"owner_module": "8", "properties": {"object.id": "105", "object.serial": "9002"}},
                  {"owner_module": "n/a", "properties": {"object.id": "106", "object.serial": "9003"}}]
        self.assertEqual(self.m.stream_nodes(inputs, {7}), {(104, "9001")})

    def test_new_vesktop_client_gets_the_loopbacks_hidden(self):
        self.h.update({(104, "1"), (105, "2")})
        self.assertEqual(self.sent, [])               # no screen share app yet
        self.h.on_clients([client(255, "vesktop"), client(300, "firefox")])
        self.assertEqual(sorted(self.sent), ["permissions 255 104 0", "permissions 255 105 0"])

    def test_only_new_nodes_are_sent_and_reused_ids_are_hidden_again(self):
        self.h.on_clients([client(255, "vesktop")])
        self.h.update({(104, "1")})
        self.h.update({(104, "1"), (105, "2")})
        self.assertEqual(self.sent, ["permissions 255 104 0", "permissions 255 105 0"])
        self.sent.clear()
        self.h.update({(104, "3")})                    # node 104 was replaced by a new one
        self.assertEqual(self.sent, ["permissions 255 104 0"])

    def test_removed_client_is_forgotten(self):
        self.h.on_clients([client(255, "vesktop")])
        self.h.on_clients([{"id": 255, "info": None}])
        self.h.update({(104, "1")})
        self.assertEqual(self.sent, [])

    def test_monitor_output_split_into_changes(self):
        r = self.m.ChunkReader()
        self.assertEqual(r.feed('[\n  { "id": 1 }\n]\n[\n  { "id"'), [[{"id": 1}]])
        self.assertEqual(r.feed(': 2, "info": null }\n]\n'), [[{"id": 2, "info": None}]])


if __name__ == "__main__":
    unittest.main()

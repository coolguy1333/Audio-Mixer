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

    def test_voice_leveler_settings_are_dropped(self):
        import amx_effects
        mix = {"id": "m1", "name": "My Mix", "outputs": [], "fx": {"level": {"on": True, "Target": -18}}}
        self.assertNotIn("level", amx_effects.fx_of(mix))   # 2.6.0-2.7.1 only: a stale key would break `ctl fx`

    def test_profile_without_channels(self):
        cfg = old_config()
        cfg["profiles"] = {"Empty": {"mixes": []}, "Odd": {"channels": "nope"}}
        self.normalize(cfg)                      # no crash
        self.assertEqual(cfg["profiles"]["Odd"]["channels"], "nope")


if __name__ == "__main__":
    unittest.main()


class DamagedAndImported(unittest.TestCase):
    """Settings that are valid JSON but the wrong shape, and profiles from files."""

    def setUp(self):
        if sys.platform != "win32":              # amx_extras is the Linux mixer's
            from test_security import _extras
            self.ext = _extras()
        if GTK:
            import amx_effects
            self.fx = amx_effects

    @unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
    def test_damaged_effect_settings_start_over(self):
        for fx in ("x", [], {"gate": []}, {"eq": "x"}, {"rack": [{"type": ["overdrive"]}, {"type": {}}]},
                   {"gate": "on", "rack": "x"}):
            ch = {"id": "a", "name": "Mic", "type": "hw", "fx": fx}
            self.assertFalse(self.fx.active(ch), fx)
            self.assertIsInstance(self.fx.nodes(ch), list)
            self.assertEqual(self.fx.fx_of(ch)["rack"], [])

    @unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
    def test_noise_suppression_chain_runs_at_48k(self):
        ch = {"id": "a", "name": "Mic", "type": "hw", "fx": {"denoise": {"on": True}}}
        self.assertIn("audio.rate = 48000", self.fx.make_conf("ca-1", self.fx.nodes(ch), "src", False, "Mic"))
        nds = [n for n in self.fx.nodes(ch) if n[1] != "amx_denoise"]       # e.g. a mix: no suppression in it
        self.assertNotIn("audio.rate", self.fx.make_conf("ca-1", nds, "src", False, "Mic"))

    @unittest.skipIf(sys.platform == "win32", "the Linux mixer's profiles")
    def test_profile_without_a_mix_is_refused(self):
        cfg = old_config()
        self.assertFalse(self.ext.switch_profile(cfg, "Gaming"))         # its mixes list is empty
        self.assertFalse(self.ext.switch_profile(cfg, "Broken"))
        self.assertEqual(len(cfg["mixes"]), 1)
        ok = {"channels": [{"id": "c9", "name": "Chat"}], "mixes": [{"id": "m9", "name": "Stream"}]}
        self.assertTrue(self.ext.profile_ok(ok))
        self.assertTrue(self.ext.profile_ok({"channels": []}))             # no mixes stored: they stay
        for bad in (None, [], {"channels": "x", "mixes": ok["mixes"]}, {"channels": [3], "mixes": ok["mixes"]},
                    {"channels": [], "mixes": []}, {"channels": [], "mixes": [{"name": "no id"}]}):
            self.assertFalse(self.ext.profile_ok(bad), bad)
        cfg["profiles"]["Stream"] = ok
        self.assertTrue(self.ext.switch_profile(cfg, "Stream"))
        self.assertEqual(cfg["mixes"][0]["id"], "m9")

    @unittest.skipIf(sys.platform == "win32", "the Linux mixer's profiles")
    def test_renaming_a_profile_keeps_its_deck_keys(self):
        cfg = {"profiles": {"Gaming": {"channels": []}, "Work": {"channels": []}}, "profile": "Gaming",
               "deck": {"pages": [{"keys": {"0,0": {"action": "profile", "profile": "Gaming"},
                                            "0,1": {"action": "profile", "profile": "Work"}}}, "junk"]}}
        self.assertFalse(self.ext.rename_profile(cfg, "Gaming", "Work"))    # taken
        self.assertFalse(self.ext.rename_profile(cfg, "Gaming", ""))
        self.assertTrue(self.ext.rename_profile(cfg, "Gaming", "Play"))
        keys = cfg["deck"]["pages"][0]["keys"]
        self.assertEqual((keys["0,0"]["profile"], keys["0,1"]["profile"], cfg["profile"]), ("Play", "Work", "Play"))
        self.assertEqual(sorted(cfg["profiles"]), ["Play", "Work"])


class OpenFileLimit(unittest.TestCase):
    def test_drop_ins_are_written_once_and_then_found(self):
        import tempfile
        import amx_system
        with tempfile.TemporaryDirectory() as d:
            self.assertFalse(amx_system.nofile_raised(d))
            files = amx_system.raise_nofile(d)
            self.assertEqual([os.path.relpath(f, d) for f in files],
                             [os.path.join("pipewire.service.d", "nofile.conf"),
                              os.path.join("pipewire-pulse.service.d", "nofile.conf")])
            for f in files:
                with open(f) as fh:
                    self.assertIn("[Service]\nLimitNOFILE=65536\n", fh.read())
            self.assertTrue(amx_system.nofile_raised(d))


class EveryPageKeys(unittest.TestCase):
    """Deck keys that stay in their slot on every page (amx_system.deck_*)."""

    def deck(self):
        return {"cols": 2, "rows": 2, "page": 0, "pages": [
            {"name": "A", "keys": {"0,0": {"action": "page", "mode": "next"}, "0,1": {"action": "stat", "stat": "cpu"}}},
            {"name": "B", "keys": {"0,0": {"action": "media"}, "1,0": {"action": "url", "url": "x"}}}]}

    SLOTS = ["0,0", "0,1", "1,0", "1,1"]

    def test_pin_shows_everywhere_and_unpin_loses_nothing(self):
        import amx_system as s
        d = self.deck()
        self.assertTrue(s.deck_pin(d, 0, "0,0", True))
        self.assertFalse(s.deck_pin(d, 0, "0,0", True))                     # already
        self.assertFalse(s.deck_pin(d, 0, "1,1", True))                     # nothing there
        self.assertEqual([s.deck_key(d, p, "0,0")["action"] for p in (0, 1)], ["page", "page"])
        self.assertEqual(d["pages"][1]["keys"]["0,0"]["action"], "media")   # covered, not deleted
        s.deck_set_key(d, 1, "0,0", {"action": "page", "mode": "prev"})     # edited on page B: still one key
        self.assertEqual(s.deck_key(d, 0, "0,0")["mode"], "prev")
        self.assertTrue(s.deck_pin(d, 1, "0,0", False, self.SLOTS))         # back to page B only
        self.assertEqual(d["pinned"], {})
        self.assertEqual(d["pages"][1]["keys"]["0,0"]["action"], "page")
        self.assertEqual(d["pages"][1]["keys"]["0,1"]["action"], "media")   # the covered key moved to a free slot
        self.assertIsNone(s.deck_key(d, 0, "0,0"))
        self.assertFalse(s.deck_pin(d, 0, "0,0", False, self.SLOTS))

    def test_clearing_and_moving(self):
        import amx_system as s
        d = self.deck()
        s.deck_pin(d, 0, "0,0", True)
        self.assertFalse(s.deck_move_key(d, 0, "0,1", 0, "0,0"))            # a page's key onto an every-page key
        self.assertTrue(s.deck_move_key(d, 1, "0,0", 1, "1,1"))             # the every-page key moves, everywhere
        self.assertEqual(list(d["pinned"]), ["1,1"])
        self.assertEqual(s.deck_key(d, 0, "1,1")["action"], "page")
        self.assertTrue(s.deck_move_key(d, 0, "0,1", 1, "1,0"))             # ordinary keys still swap
        self.assertEqual((d["pages"][1]["keys"]["1,0"]["action"], d["pages"][0]["keys"]["0,1"]["action"]),
                         ("stat", "url"))
        self.assertFalse(s.deck_move_key(d, 0, "0,0", 5, "0,0"))
        s.deck_set_key(d, 0, "1,1", None)                                   # clearing it takes it off every page
        self.assertEqual(d["pinned"], {})

    def test_damaged_and_imported(self):
        import amx_system as s
        for bad in (None, 5, [], "x"):
            d = dict(self.deck(), pinned=bad)
            self.assertEqual(s.deck_pinned(d), {})
        d = dict(self.deck(), pinned={"0,0": "junk", "1,1": {"action": "command", "command": "id"}})
        self.assertEqual(list(s.deck_pinned(d)), ["1,1"])
        self.assertEqual(s.deck_commands({"deck": d}), ["id"])              # shown before a configuration is imported
        self.assertEqual(s.strip_deck_commands({"deck": d}), 1)
        self.assertEqual(d["pinned"], {})

    @unittest.skipIf(sys.platform == "win32", "the Linux mixer's profiles")
    def test_profile_rename_reaches_every_page_keys(self):
        from test_security import _extras
        cfg = {"profiles": {"Gaming": {"channels": []}}, "profile": "Gaming",
               "deck": dict(self.deck(), pinned={"1,1": {"action": "profile", "profile": "Gaming"}})}
        self.assertTrue(_extras().rename_profile(cfg, "Gaming", "Play"))
        self.assertEqual(cfg["deck"]["pinned"]["1,1"]["profile"], "Play")


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class LoadConfig(unittest.TestCase):
    def test_no_mixes_gets_one_instead_of_a_fresh_setup(self):
        import json
        import tempfile
        from unittest import mock
        import audio_mixer
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            with open(path, "w") as f:
                json.dump({"channels": [{"id": "c1", "name": "Keys", "type": "virtual"}], "mixes": [],
                           "theme": "breeze"}, f)
            with mock.patch.object(audio_mixer, "CONF", path):
                cfg = audio_mixer.load_config()
            self.assertEqual((len(cfg["mixes"]), cfg["theme"], cfg["channels"][0]["name"]), (1, "breeze", "Keys"))
            self.assertEqual(os.listdir(tmp), ["config.json"])               # not moved aside as broken

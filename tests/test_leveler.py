"""A mix's Voice leveler: settings, which chains it runs, and what the amx_vlevel plugin does to voices.

Run: python3 -m unittest discover -s tests -p test_leveler.py
"""
import array
import ctypes
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_security import GTK  # noqa: E402

SR = 48000


def config():
    return {
        "channels": [{"id": "aa0001", "name": "System", "type": "virtual", "system": True, "apps": []},
                     {"id": "aa0002", "name": "Friends", "type": "virtual", "apps": ["vesktop"]},
                     {"id": "aa0003", "name": "Music", "type": "virtual", "apps": ["Spotify"]},
                     {"id": "aa0004", "name": "Mic", "type": "hw", "source": "alsa_input.mic", "apps": []}],
        "mixes": [{"id": "bb0001", "name": "Headphones", "outputs": ["alsa_output.x"], "levels": {}},
                  {"id": "bb0002", "name": "Stream", "outputs": ["mic"], "levels": {}}],
    }


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class Settings(unittest.TestCase):
    def setUp(self):
        import amx_effects
        self.fxm = amx_effects

    def test_starts_on_the_voice_chat_channel(self):
        cfg = config()
        lv = self.fxm.leveler_of(cfg["mixes"][0], cfg["channels"])
        self.assertFalse(lv["on"])
        self.assertEqual(lv["channels"], ["aa0002"])
        self.assertEqual(lv["Target"], -18)
        named = [{"id": "cc0001", "name": "Voice chat", "apps": []}, {"id": "cc0002", "name": "Games", "apps": []}]
        self.assertEqual(self.fxm.voice_channels(named), ["cc0001"])

    def test_values_are_kept_in_range_and_ids_cleaned(self):
        mix = {"id": "bb0001", "name": "M", "outputs": [],
               "fx": {"level": {"on": 1, "Target": 99, "Max Boost": "x", "channels": ["aa0002", "../x", 5, "aa0002", "gone00"]}}}
        lv = self.fxm.leveler_of(mix, config()["channels"])
        self.assertIs(lv["on"], True)
        self.assertEqual(lv["Target"], -14)
        self.assertEqual(lv["Max Boost"], 15)
        self.assertEqual(lv["channels"], ["aa0002"])          # bad and missing ids dropped, no repeats

    def test_not_part_of_the_mix_output_chain(self):
        mix = config()["mixes"][0]
        self.fxm.leveler_of(mix, config()["channels"])["on"] = True
        self.assertFalse(self.fxm.active(mix))                 # no device-output chain just for it
        self.assertNotIn("amx_vlevel", [lb for _n, lb, _c in self.fxm.nodes(mix)])
        self.assertEqual(self.fxm.params_of("level"), self.fxm.LEVELER["params"])
        ch = config()["channels"][1]
        self.assertNotIn("level", self.fxm.fx_of(ch))          # channels don't carry one

    def test_nodes(self):
        mix = config()["mixes"][0]
        lv = self.fxm.leveler_of(mix, config()["channels"])
        lv["Speed"] = 4.0
        ((name, label, c),) = self.fxm.leveler_nodes(lv)
        self.assertEqual((name, label), ("s_level", "amx_vlevel"))
        self.assertEqual(c["Enabled"], 1.0)
        self.assertEqual(c["Speed"], 4.0)
        conf = self.fxm.make_conf("vbb0001_aa0002-1", [(name, label, c)], "amx_ch_aa0002", True, "Friends")
        self.assertIn("label = amx_vlevel", conf)
        self.assertIn('"Max Boost" = 15', conf)


class FakeProc:
    def poll(self):
        return None


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class Chains(unittest.TestCase):
    def setUp(self):
        import audio_mixer
        import amx_effects
        self.fxm = amx_effects
        self.eng = audio_mixer.Engine.__new__(audio_mixer.Engine)       # no PipeWire
        self.eng.cfg = audio_mixer.normalize(config())
        self.eng.sources = [{"name": "alsa_input.mic", "channel_map": "front-left,front-right"}]
        for m in self.eng.cfg["mixes"]:
            for ch in self.eng.cfg["channels"]:
                self.eng.cell(m, ch)["on"] = True

    def test_off_means_no_chains(self):
        self.assertEqual(self.eng.level_wanted({}), {})

    def test_one_chain_per_leveled_channel_and_mix(self):
        hp = self.eng.cfg["mixes"][0]
        lv = self.fxm.leveler_of(hp, self.eng.cfg["channels"])
        lv["on"] = True
        lv["channels"] = ["aa0002", "aa0004"]
        w = self.eng.level_wanted({})
        self.assertEqual(set(w), {"vbb0001_aa0002", "vbb0001_aa0004"})   # only in this mix
        self.assertEqual((w["vbb0001_aa0002"]["target"], w["vbb0001_aa0002"]["capture_sink"]), ("amx_ch_aa0002", True))
        self.assertEqual((w["vbb0001_aa0004"]["target"], w["vbb0001_aa0004"]["capture_sink"]), ("alsa_input.mic", False))
        # a channel with effects of its own: the leveler reads what they put out
        w = self.eng.level_wanted({"caa0002": "amx_fx_caa0002-7"})
        self.assertEqual((w["vbb0001_aa0002"]["target"], w["vbb0001_aa0002"]["capture_sink"]),
                         ("amx_fx_caa0002-7", False))
        # not in the mix: nothing to level
        self.eng.cell(hp, self.eng.cfg["channels"][1])["on"] = False
        self.assertNotIn("vbb0001_aa0002", self.eng.level_wanted({}))

    def test_unsafe_ids_are_skipped(self):
        hp = self.eng.cfg["mixes"][0]
        hp["id"] = "bad id;"
        lv = self.fxm.leveler_of(hp, self.eng.cfg["channels"])
        lv["on"] = True
        self.assertEqual(self.eng.level_wanted({}), {})

    def test_sync_scope_leaves_other_chains_alone(self):
        host = self.fxm.FxHost.__new__(self.fxm.FxHost)
        host.procs, host.old, host.gen, host.fails = {}, [], 0, {}
        host.ok = False                                    # don't start anything
        chan = {"proc": FakeProc(), "shape": ("s",), "target": "amx_ch_aa0002", "tag": "caa0002-1", "t": 0}
        host.procs["caa0002"] = chan
        host.sync({}, None, lambda f: f.startswith("v"))
        self.assertIn("caa0002", host.procs)               # out of scope: kept
        host.sync({}, None, lambda f: not f.startswith("v"))
        self.assertEqual(host.old, [chan])                 # in scope and not wanted: replaced

    def test_reap_keeps_the_chain_a_kept_leveler_reads(self):
        host = self.fxm.FxHost.__new__(self.fxm.FxHost)
        killed = []
        host._kill = killed.append
        chan = {"proc": FakeProc(), "target": "amx_ch_aa0002", "tag": "caa0002-1"}
        lev = {"proc": FakeProc(), "target": "amx_fx_caa0002-1", "tag": "vbb0001_aa0002-2"}
        other = {"proc": FakeProc(), "target": "amx_ch_aa0003", "tag": "caa0003-3"}
        host.procs, host.old = {}, [chan, lev, other]
        host.reap({"amx_fx_vbb0001_aa0002-2"})             # a link still plays the old leveler
        self.assertEqual(host.old, [lev, chan])
        self.assertEqual(killed, [other])


def build_plugin(tmp):
    cc = next((c for c in ("cc", "gcc", "clang") if shutil.which(c)), None)
    if not cc:
        return None
    so = os.path.join(tmp, "amx_fx.so")
    r = subprocess.run([cc, "-O2", "-fPIC", "-shared", "-DAMX_NO_RNNOISE", "-o", so,
                        os.path.join(ROOT, "fx", "amx_fx.c"), "-lm"], capture_output=True)
    return so if r.returncode == 0 else None


class Desc(ctypes.Structure):
    _fields_ = [("UniqueID", ctypes.c_ulong), ("Label", ctypes.c_char_p), ("Properties", ctypes.c_int),
                ("Name", ctypes.c_char_p), ("Maker", ctypes.c_char_p), ("Copyright", ctypes.c_char_p),
                ("PortCount", ctypes.c_ulong), ("PortDescriptors", ctypes.c_void_p),
                ("PortNames", ctypes.POINTER(ctypes.c_char_p)), ("PortRangeHints", ctypes.c_void_p),
                ("ImplementationData", ctypes.c_void_p),
                ("instantiate", ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong)),
                ("connect_port", ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_float))),
                ("activate", ctypes.c_void_p), ("run", ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_ulong)),
                ("run_adding", ctypes.c_void_p), ("set_run_adding_gain", ctypes.c_void_p),
                ("deactivate", ctypes.c_void_p), ("cleanup", ctypes.CFUNCTYPE(None, ctypes.c_void_p))]


def voice(seconds, db, f0=150.0, bright=False):
    """A voice-like test sound: a buzz with harmonics, in syllables (4 a second) at about db dBFS RMS.
    bright: more upper harmonics (another voice / microphone)."""
    n = int(seconds * SR)
    out = array.array("f", bytes(4 * n))
    amp = 10 ** (db / 20) * 1.6
    h = (1.0, 0.5, 0.3, 0.2) if not bright else (0.4, 0.3, 0.6, 0.9)
    for i in range(n):
        t = i / SR
        env = max(0.0, math.sin(2 * math.pi * 4 * t) + 0.3)
        w = 2 * math.pi * f0 * t
        out[i] = amp * env * (h[0] * math.sin(w) + h[1] * math.sin(2 * w) + h[2] * math.sin(3 * w) + h[3] * math.sin(12 * w))
    return out


def silence(seconds, db=-70.0):
    n = int(seconds * SR)
    a = 10 ** (db / 20) * math.sqrt(3)
    seed = 12345
    out = array.array("f", bytes(4 * n))
    for i in range(n):                            # a little white noise
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        out[i] = a * (seed / 0x3FFFFFFF - 1.0)
    return out


def rms_db(x, a, b):
    s = sum(v * v for v in x[a:b]) / max(1, b - a)
    return 10 * math.log10(s + 1e-20)


@unittest.skipIf(sys.platform == "win32", "the effects are Linux-only")
class Plugin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        so = build_plugin(cls.tmp)
        if not so:
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise unittest.SkipTest("no C compiler")
        cls.lib = ctypes.CDLL(so)
        cls.lib.ladspa_descriptor.restype = ctypes.POINTER(Desc)
        i = 0
        while True:
            d = cls.lib.ladspa_descriptor(i)
            if not d:
                raise AssertionError("amx_vlevel is not in the plugin")
            if d.contents.Label == b"amx_vlevel":
                break
            i += 1
        cls.d = d

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_plugin(self, x, **ctl):
        D = self.d.contents
        h = D.instantiate(self.d, SR)
        names = [D.PortNames[k].decode() for k in range(D.PortCount)]
        self.assertEqual(names[4:], ["Enabled", "Target", "Max Boost", "Max Cut", "Speed", "Threshold"])
        vals = {"Enabled": 1.0, "Target": -18.0, "Max Boost": 15.0, "Max Cut": 15.0, "Speed": 2.0, "Threshold": -55.0}
        vals.update(ctl)
        cv = {k: ctypes.c_float(v) for k, v in vals.items()}
        for k, n in enumerate(names[4:], 4):
            D.connect_port(h, k, ctypes.byref(cv[n]))
        B = 512
        bufs = [(ctypes.c_float * B)() for _ in range(4)]
        for k in range(4):
            D.connect_port(h, k, bufs[k])
        out = array.array("f", bytes(4 * len(x)))
        for s in range(0, len(x), B):
            m = min(B, len(x) - s)
            for j in range(m):
                bufs[0][j] = bufs[1][j] = x[s + j]
            D.run(h, m)
            out[s:s + m] = array.array("f", bufs[2][:m])
        D.cleanup(h)
        return out

    def test_quiet_and_loud_voices_meet_in_the_middle(self):
        quiet, gap, loud = voice(3, -42), silence(2), voice(3, -12)
        x = quiet + gap + loud
        y = self.run_plugin(x)
        q0, g0, l0 = 0, len(quiet), len(quiet) + len(gap)
        late = int(1.5 * SR)
        q_in, q_out = rms_db(x, q0 + late, g0), rms_db(y, q0 + late, g0)
        l_in, l_out = rms_db(x, l0 + late, len(x)), rms_db(y, l0 + late, len(x))
        self.assertGreater(q_out - q_in, 10)            # brought up (up to Max Boost 15)
        self.assertLessEqual(q_out - q_in, 15.5)
        self.assertLess(l_out - l_in, -6)               # turned down
        self.assertLess(abs(q_out - l_out), 8)          # 30 dB apart before
        # a new speaker is matched quickly: already turned down in their first 0.3 s
        self.assertLess(rms_db(y, l0, l0 + int(0.3 * SR)), rms_db(x, l0, l0 + int(0.3 * SR)) - 3)
        self.assertLess(max(abs(v) for v in y), 0.9)    # under -1 dBFS

    def test_silence_and_noise_are_not_boosted(self):
        x = silence(1) + voice(2, -42) + silence(5)
        y = self.run_plugin(x)
        start = len(x) - 3 * SR                         # well after the voice stopped
        self.assertLess(rms_db(y, start, len(x)) - rms_db(x, start, len(x)), 1.0)
        y = self.run_plugin(silence(4))                 # only noise: left alone
        self.assertLess(abs(rms_db(y, SR, 4 * SR) - rms_db(silence(4), SR, 4 * SR)), 1.0)

    def test_voices_are_told_apart_and_remembered(self):
        """Two people handing over with short pauses (no second of quiet): each gets their own gain, and a
        returning one is right from the start of their turn instead of starting at the other's gain."""
        gap = silence(0.2)
        a1, b1, a2, b2 = voice(2.5, -40, 140), voice(2.5, -14, 230, True), voice(1.5, -40, 140), voice(1.5, -14, 230, True)
        x = a1 + gap + b1 + gap + a2 + gap + b2
        y = self.run_plugin(x)
        pos, spans = 0, []
        for part in (a1, b1, a2, b2):
            spans.append((pos, pos + len(part)))
            pos += len(part) + len(gap)
        gains = [rms_db(y, a + int(0.25 * SR), b) - rms_db(x, a + int(0.25 * SR), b) for a, b in spans]
        self.assertGreater(gains[2], 10)                 # the quiet one, back again: raised at once
        self.assertLess(gains[3], -5)                    # the loud one, back again: lowered at once
        out = [rms_db(y, a + int(0.25 * SR), b) for a, b in spans[2:]]
        self.assertLess(abs(out[0] - out[1]), 6)         # 26 dB apart before

    def test_a_shout_is_cut_at_once(self):
        x = voice(3, -30) + voice(1, -2)
        y = self.run_plugin(x)
        s0 = 3 * SR
        self.assertLess(rms_db(y, s0, s0 + int(0.2 * SR)), rms_db(x, s0, s0 + int(0.2 * SR)) - 10)

    def test_limits_are_respected(self):
        x = voice(4, -50)
        y = self.run_plugin(x, **{"Max Boost": 6.0, "Threshold": -70.0})
        gain = rms_db(y, 2 * SR, 4 * SR) - rms_db(x, 2 * SR, 4 * SR)
        self.assertGreater(gain, 4)
        self.assertLess(gain, 6.5)


if __name__ == "__main__":
    unittest.main()

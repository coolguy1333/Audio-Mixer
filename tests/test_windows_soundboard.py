"""Tests for the Windows soundboard (windows/). They run on any OS without sound devices or network:
    python -m unittest discover -s tests
Skipped when numpy isn't installed (pip install -r windows/requirements.txt)."""
import io
import json
import math
import os
import struct
import sys
import tempfile
import unittest
import unittest.mock
import urllib.error
import urllib.request
import wave
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "windows"))
sys.path.insert(0, ROOT)
os.environ["AMXSB_NO_AUDIO"] = "1"
try:
    import numpy  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False


def wav_bytes(freq=440, secs=0.5, rate=44100, channels=1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate))) * channels
                          for i in range(int(rate * secs)))
        w.writeframes(frames)
    return buf.getvalue()


@unittest.skipUnless(HAVE, "numpy not installed")
class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ["AMXSB_HOME"] = self.tmp.name
        import sb_library
        self.L = sb_library
        self.lib = sb_library.Library()

    def file(self, name, data):
        p = os.path.join(self.tmp.name, name)
        with open(p, "wb") as f:
            f.write(data)
        return p


class Library(Base):
    def test_add_decode_and_duplicates(self):
        s = self.lib.add_file(self.file("a.wav", wav_bytes(440)))
        self.assertAlmostEqual(self.lib.duration(s), 0.5, places=2)
        self.assertEqual(self.lib.pcm(s).shape[1], 2)
        self.assertIsNone(self.lib.add_file(self.file("copy.wav", wav_bytes(440))))
        self.assertEqual(self.lib.skipped, ["copy"])
        self.assertIsNotNone(self.lib.add_file(self.file("b.wav", wav_bytes(660))))
        self.assertEqual(len(self.lib.sounds), 2)

    def test_not_audio_is_refused(self):
        with self.assertRaises(self.L.DecodeError):
            self.lib.add_file(self.file("x.mp3", b"<html>nope</html>" * 50))
        self.assertEqual(self.lib.sounds, [])

    def test_trim_volume_hotkey_and_order(self):
        a = self.lib.add_file(self.file("a.wav", wav_bytes(440)))
        b = self.lib.add_file(self.file("b.wav", wav_bytes(660)))
        self.lib.update(a["id"], start=0.1, end=0.3, vol=250, hotkey="<ctrl>+1", name="  Boom ")
        s = self.lib.sound(a["id"])
        self.assertEqual((s["start"], s["end"], s["vol"], s["hotkey"], s["name"]), (0.1, 0.3, 200, "<ctrl>+1", "Boom"))
        _d, st, en = self.lib.segment(s)
        self.assertEqual((st, en), (4800, 14400))
        self.lib.update(a["id"], end=99)                  # past the end = no end trim
        self.assertIsNone(self.lib.sound(a["id"])["end"])
        self.lib.reorder([b["id"], a["id"]])
        self.assertEqual([x["id"] for x in self.lib.sounds], [b["id"], a["id"]])
        self.assertEqual(self.lib.sound("boom")["id"], a["id"])          # by name too

    def test_damaged_look_settings(self):
        import sb_library
        self.lib.cfg.update(look=["x"], mica="no")
        self.lib.save()
        lib = sb_library.Library()
        self.assertEqual((lib.cfg["look"], lib.cfg["mica"]), ("win11", False))

    def test_settings_persist(self):
        self.lib.add_file(self.file("a.wav", wav_bytes()))
        self.lib.cfg["volume"] = 70
        self.lib.save()
        again = self.L.Library()
        self.assertEqual(again.cfg["volume"], 70)
        self.assertEqual(len(again.sounds), 1)
        self.assertEqual(again.cfg["token"], self.lib.cfg["token"])

    def test_null_or_short_key_is_replaced(self):
        for bad in (None, "", "short", 12345):
            self.lib.cfg["token"] = bad
            self.lib.save()
            again = self.L.Library()
            self.assertIsInstance(again.cfg["token"], str)
            self.assertGreaterEqual(len(again.cfg["token"]), 16)
            self.assertEqual(self.L.Library().cfg["token"], again.cfg["token"])     # and saved, so it stays
        good = again.cfg["token"]
        self.assertEqual(self.L.Library().cfg["token"], good)          # an existing key is kept: pairings stay

    def test_key_is_saved_on_first_run(self):
        again = self.L.Library()                      # nothing was changed in between
        self.assertEqual(again.cfg["token"], self.lib.cfg["token"])

    def test_broken_config_is_kept(self):
        with open(self.lib.conf_path, "w") as f:
            f.write("{broken")
        again = self.L.Library()
        self.assertTrue(again.problem)
        self.assertTrue(os.path.exists(self.lib.conf_path + ".broken"))

    def test_upload_must_be_an_audio_file_type(self):
        for name in ("evil.exe", "notes.txt", "noext", "page.html"):
            with self.assertRaises(self.L.DecodeError):
                self.lib.add_bytes(wav_bytes(), name)
        self.assertEqual(self.lib.sounds, [])
        self.assertIsNotNone(self.lib.add_bytes(wav_bytes(), "Fine.WAV"))

    def test_same_named_uploads_at_once(self):
        import threading
        results, errors = [], []

        def up(freq):
            try:
                results.append(self.lib.add_bytes(wav_bytes(freq), "clip.wav"))
            except Exception as e:          # noqa: BLE001 - collected for the assertion below
                errors.append(e)
        threads = [threading.Thread(target=up, args=(300 + 40 * i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len([r for r in results if r]), 6)        # six different sounds, none lost or mixed up
        self.assertEqual(len({self.L.sha1_file(s["file"]) for s in self.lib.sounds}), 6)
        self.assertEqual(os.listdir(os.path.join(self.lib.cache, "upload")), [])   # temp files removed

    def test_import_size_is_capped(self):
        z = os.path.join(self.tmp.name, "bomb.zip")
        with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zz:
            zz.writestr("sounds/1-big.wav", b"\0" * (4 << 20))       # compresses to a few KB
            zz.writestr("soundboard.json", json.dumps({"sounds": [{"id": "1", "name": "Big",
                                                                    "file": "sounds/1-big.wav"}]}))
        with unittest.mock.patch.object(self.L, "MAX_IMPORT_BYTES", 1 << 20):
            with self.assertRaises(self.L.ImportTooLarge):
                self.lib.import_zip(z)
        self.assertEqual(self.lib.sounds, [])
        self.assertEqual(os.listdir(os.path.join(self.lib.cache, "import")), [])

    def test_export_import_and_linux_export(self):
        a = self.lib.add_file(self.file("a.wav", wav_bytes(440)))
        self.lib.update(a["id"], start=0.2)
        z = os.path.join(self.tmp.name, "b.zip")
        self.lib.export_zip(z)
        self.assertEqual(self.lib.import_zip(z), 0)                        # all already there
        self.lib.remove(a["id"])
        self.assertEqual(self.lib.import_zip(z), 1)
        self.assertEqual(self.lib.sounds[0]["start"], 0.2)
        lz = os.path.join(self.tmp.name, "linux.zip")                      # the Linux mixer's format
        with zipfile.ZipFile(lz, "w") as zz:
            zz.writestr("sounds/1234-horn.wav", wav_bytes(880))
            zz.writestr("../evil.wav", b"x")
            zz.writestr("soundboard.json", json.dumps({"volume": 100, "sounds": [
                {"id": "1234", "name": "Horn", "file": "sounds/1234-horn.wav", "start": 0.0, "end": None, "vol": 80},
                {"id": "6666", "name": "Evil", "file": "../evil.wav"}]}))
        self.assertEqual(self.lib.import_zip(lz), 1)
        self.assertEqual(self.lib.sound("Horn")["vol"], 80)

    def test_import_skips_bad_entries(self):
        z = os.path.join(self.tmp.name, "bad.zip")
        sounds = [{"name": f"S{i}", "file": f"sounds/{i}.wav"} for i in range(5)]
        sounds[1]["start"] = "junk"
        sounds[2]["vol"] = float("nan")
        sounds[3]["end"] = [1]
        with zipfile.ZipFile(z, "w") as zz:
            for i in range(5):
                zz.writestr(f"sounds/{i}.wav", wav_bytes(300 + 100 * i))
            zz.writestr("soundboard.json", json.dumps({"sounds": sounds + ["junk"]}))
        skipped = []
        self.assertEqual(self.lib.import_zip(z, skipped), 2)
        self.assertEqual(skipped, ["S1", "S2", "S3"])
        self.assertEqual(sorted(s["name"] for s in self.lib.sounds), ["S0", "S4"])


class DamagedSettings(unittest.TestCase):
    """Valid JSON of the wrong shape must not stop the app from starting (it used to exit without a word)."""

    def load(self, cfg):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        os.environ["AMXSB_HOME"] = tmp.name
        with open(os.path.join(tmp.name, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        import sb_audio
        import sb_library
        import sb_server
        lib = sb_library.Library()
        sb_server.App(lib, sb_audio.Engine(lib)).state()
        return lib

    @unittest.skipUnless(HAVE, "numpy not installed")
    def test_wrong_shapes_fall_back(self):
        for cfg in ({"sounds": None}, {"sounds": "oops"}, {"sounds": ["x", 3]}, {"volume": "loud"},
                    {"port": "abc"}, {"port": 70000}, {"port": True}, {"popout": None}, {"web_source": "x"}):
            lib = self.load(cfg)
            self.assertEqual(lib.cfg["sounds"], [], cfg)
            self.assertEqual(lib.cfg["port"], 8788, cfg)
            self.assertEqual(lib.cfg["volume"], 100, cfg)

    @unittest.skipUnless(HAVE, "numpy not installed")
    def test_sounds_without_id_or_name_are_repaired(self):
        lib = self.load({"sounds": [{"name": "a", "file": "/nope/a.wav"}, {"id": "1234", "file": "/nope/horn.wav"},
                                    {"id": "1234", "name": "twin", "file": "/nope/b.wav"}, {"id": "9", "name": "x"}]})
        ids = [s["id"] for s in lib.sounds]
        self.assertEqual(len(ids), 3)                                    # the one without a file is left out
        self.assertEqual(len(set(ids)), 3)
        self.assertEqual(lib.sounds[1]["name"], "horn")


class Hotkeys(unittest.TestCase):
    def test_format(self):
        sys.path.insert(0, os.path.join(ROOT, "windows"))
        import sb_hotkeys as hk
        self.assertEqual(hk.to_pynput(["Alt", "Control"], "1"), "<ctrl>+<alt>+1")
        self.assertEqual(hk.to_pynput([], "F13"), "<f13>")
        self.assertEqual(hk.to_pynput(["Shift"], "A"), "<shift>+a")
        self.assertIsNone(hk.to_pynput(["Control"], "Control"))


class FakeWasapi:
    def __init__(self, auto_convert=False):
        self.auto_convert = auto_convert


class FakeSD:
    """PortAudio as Windows shows it: MME (index 0, the PortAudio default) and WASAPI (index 1)."""
    WasapiSettings = FakeWasapi

    def __init__(self, wasapi_works=True):
        self.wasapi_works = wasapi_works
        self.opened = []
        self.default = type("D", (), {"device": [3, 0]})()

    def query_hostapis(self, i=None):
        apis = [{"name": "MME", "default_output_device": 0, "default_input_device": 3},
                {"name": "Windows WASAPI", "default_output_device": 4, "default_input_device": 6}]
        return apis if i is None else apis[i]

    def query_devices(self, i=None):
        d = [{"name": "Microsoft Sound Mapper - Output", "hostapi": 0, "max_output_channels": 2, "max_input_channels": 0},
             {"name": "CABLE Input (VB-Audio Virtual C", "hostapi": 0, "max_output_channels": 8, "max_input_channels": 0},
             {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_output_channels": 2, "max_input_channels": 0},
             {"name": "Microphone (USB Mic)", "hostapi": 0, "max_output_channels": 0, "max_input_channels": 1},
             {"name": "Speakers (Realtek(R) Audio)", "hostapi": 1, "max_output_channels": 2, "max_input_channels": 0},
             {"name": "CABLE Input (VB-Audio Virtual Cable)", "hostapi": 1, "max_output_channels": 2, "max_input_channels": 0},
             {"name": "Microphone (USB Mic)", "hostapi": 1, "max_output_channels": 0, "max_input_channels": 1}]
        return d if i is None else d[i]

    def _stream(self, device=None, extra_settings=None, channels=2, **kw):
        host = self.query_devices(device if device is not None else 0)["hostapi"]
        if extra_settings is not None and host != 1:          # what real PortAudio does (-9984)
            raise RuntimeError("Incompatible host API specific stream info [PaErrorCode -9984]")
        if host == 1 and not self.wasapi_works:
            raise RuntimeError("Invalid sample rate")
        self.opened.append((device, type(extra_settings).__name__, channels))
        return type("S", (), {"start": lambda s: None, "stop": lambda s: None, "close": lambda s: None})()

    OutputStream = InputStream = _stream


@unittest.skipUnless(HAVE, "numpy not installed")
class DeviceChoice(unittest.TestCase):
    """The PaErrorCode -9984 bug: WASAPI settings must only go to WASAPI devices."""

    def setUp(self):
        import sb_audio
        self.A = sb_audio
        self.p1 = unittest.mock.patch.object(sb_audio, "sys", type("S", (), {"platform": "win32"})())
        self.p1.start()
        self.addCleanup(self.p1.stop)

    def use(self, fake):
        p = unittest.mock.patch.object(self.A, "sd", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake

    def test_default_output_uses_wasapi_default(self):
        sd = self.use(FakeSD())
        self.A.Output(None)
        self.assertEqual(sd.opened, [(4, "FakeWasapi", 2)])

    def test_named_and_default_mic(self):
        sd = self.use(FakeSD())
        self.A.Output("CABLE Input (VB-Audio Virtual Cable)")
        self.A.MicPassthrough("default")
        self.A.MicPassthrough("Microphone (USB Mic)")
        self.assertEqual(sd.opened, [(5, "FakeWasapi", 2), (6, "FakeWasapi", 1), (6, "FakeWasapi", 1)])

    def test_falls_back_to_mme_without_wasapi_settings(self):
        sd = self.use(FakeSD(wasapi_works=False))
        self.A.Output(None)
        self.A.Output("CABLE Input (VB-Audio Virtual Cable)")          # MME cuts the name to 31 characters
        self.assertEqual(sd.opened, [(None, "NoneType", 2), (1, "NoneType", 2)])

    def test_unknown_device(self):
        self.use(FakeSD())
        with self.assertRaisesRegex(LookupError, "isn't connected"):
            self.A.Output("Gone (USB)")

    def test_engine_has_no_error_with_defaults(self):
        self.use(FakeSD())
        os.environ["AMXSB_HOME"] = tempfile.mkdtemp()
        import sb_library
        lib = sb_library.Library()
        lib.cfg.update(monitor="default", mic="default", output=None)
        eng = self.A.Engine(lib)
        self.assertEqual(eng.errors, {})


class TrayAndAutostart(unittest.TestCase):
    def test_modules_degrade_gracefully(self):
        import sb_autostart
        import sb_tray
        self.assertTrue(sb_tray.icon_path().endswith("icon.ico"))
        self.assertTrue(os.path.exists(sb_tray.icon_path()))
        self.assertIn("--tray", sb_autostart.command())
        if not sb_autostart.supported():
            self.assertFalse(sb_autostart.enabled())
            with self.assertRaises(OSError):
                sb_autostart.set_enabled(True)


@unittest.skipUnless(HAVE, "numpy not installed")
class Server(Base):
    def setUp(self):
        super().setUp()
        import sb_audio
        import sb_server
        self.engine = sb_audio.Engine(self.lib)
        self.app = sb_server.App(self.lib, self.engine)
        self.quit = []
        self.app.on_quit = lambda: self.quit.append(1)
        self.srv, port = sb_server.serve(self.app, 0)
        self.base = f"http://127.0.0.1:{port}"
        self.tok = self.lib.cfg["token"]
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, data=None, raw=None, headers=None, token=True):
        h = dict(headers or {})
        if token:
            h["X-Token"] = self.tok
        body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
        req = urllib.request.Request(self.base + path, data=body, headers=h)
        with self.opener.open(req, timeout=10) as r:
            b = r.read()
            return json.loads(b) if r.headers.get_content_type() == "application/json" else b

    def code(self, *a, **k):
        try:
            self.call(*a, **k)
            return 200
        except urllib.error.HTTPError as e:
            return e.code

    def test_token_and_host_checks(self):
        self.assertEqual(self.code("/api/state", token=False), 401)
        self.assertEqual(self.code("/api/state", headers={"Host": "evil.example:80"}), 403)
        self.assertEqual(self.code(f"/api/state?t={self.tok}", token=False), 200)
        self.assertEqual(self.code("/", token=False), 200)                 # localhost gets the page
        page = self.call("/")
        self.assertIn(self.tok.encode(), page)
        self.assertEqual(self.code("/api/ping", token=False), 200)

    def test_upload_play_and_delete(self):
        r = self.call("/api/upload", raw=wav_bytes(), headers={"X-Filename": "My%20Beep.wav"})
        self.assertTrue(r["ok"])
        sid = r["sound"]
        st = self.call("/api/state")
        self.assertEqual(st["sounds"][0]["name"], "My Beep")
        r2 = self.call("/api/upload", raw=wav_bytes(), headers={"X-Filename": "again.wav"})
        self.assertIsNone(r2["sound"])
        self.assertEqual(r2["skipped"], ["again"])
        self.assertEqual(self.code(f"/api/play/{sid}"), 409)               # no audio device in tests
        self.assertTrue(self.call(f"/api/sound/{sid}", {"name": "X", "hotkey": "<f9>"})["ok"])
        self.assertEqual(len(self.call(f"/api/peaks/{sid}")), 1000)
        self.assertEqual(self.call("/api/export")[:2], b"PK")
        self.assertTrue(self.call(f"/api/delete/{sid}", {})["ok"])
        self.assertEqual(self.call("/api/state")["sounds"], [])
        bad = self.call("/api/upload", raw=b"not audio" * 100, headers={"X-Filename": "x.mp3"})
        self.assertFalse(bad["ok"])

    def test_online_is_opt_in(self):
        self.assertEqual(self.code("/api/web/search", {"source": 0, "q": "x"}), 403)
        self.call("/api/settings", {"web_sounds": True})
        r = self.call("/api/web/search", {"source": 4, "q": "not a link"})
        self.assertFalse(r["ok"])
        self.assertIn("https://", r["error"])

    def test_show_and_tray_settings(self):
        shown = []
        self.app.on_show = lambda: shown.append(1)
        self.assertTrue(self.call("/api/show", {})["ok"])
        self.call("/api/settings", {"close_to_tray": False})
        st = self.call("/api/state")
        self.assertIs(st["settings"]["close_to_tray"], False)
        self.assertIn("autostart_supported", st)
        import time
        time.sleep(0.2)
        self.assertEqual(shown, [1])

    def test_popout(self):
        self.assertFalse(self.call("/api/popout", {})["ok"])          # no window (browser mode, tests)
        toggled = []
        self.app.on_popout = lambda: toggled.append(1)
        self.assertTrue(self.call("/api/popout", {})["ok"])
        self.assertIs(self.call("/api/state")["popout_on_top"], False)
        self.app.lib.cfg["popout"] = {"on_top": True}
        self.assertIs(self.call("/api/state")["popout_on_top"], True)
        self.assertIn(b"?mini=1", self.call("/"))
        import time
        time.sleep(0.2)
        self.assertEqual(toggled, [1])

    def test_too_large_upload_gets_an_answer(self):
        import sb_server
        with unittest.mock.patch.object(sb_server, "MAX_UPLOAD", 1 << 16):
            try:
                self.call("/api/upload", raw=b"\0" * (1 << 19), headers={"X-Filename": "big.wav"})
                self.fail("accepted")
            except urllib.error.HTTPError as e:                         # not a reset connection
                self.assertEqual(e.code, 400)
                self.assertIn("too large", json.loads(e.read())["error"])
        self.assertEqual(self.code("/api/state"), 200)

    def test_import_keeps_ids_colors_and_reloads_hotkeys(self):
        s = self.lib.add_file(self.file("a.wav", wav_bytes(440)))
        self.lib.update(s["id"], color="#e5484d", hotkey="<ctrl>+1")
        z = os.path.join(self.tmp.name, "b.zip")
        self.lib.export_zip(z)
        self.lib.remove(s["id"])
        reloads = []
        self.app.hotkeys = type("H", (), {"reload": lambda _s: reloads.append(1), "status": "ok"})()
        with open(z, "rb") as f:
            self.assertEqual(self.call("/api/import", raw=f.read())["added"], 1)
        got = self.lib.sounds[0]
        self.assertEqual((got["id"], got["color"], got["hotkey"]), (s["id"], "#e5484d", "<ctrl>+1"))
        self.assertEqual(reloads, [1])

    def test_links_use_the_port_really_served(self):
        self.lib.cfg["lan"] = True
        self.lib.cfg["port"] = 8788
        with unittest.mock.patch("sb_server.lan_ips", lambda: ["192.168.1.5"]):
            urls = self.app.state()["lan_urls"]
        self.assertIn(f":{self.base.rsplit(':', 1)[1]}/", urls[0])
        with open(os.path.join(self.lib.home, "port"), encoding="utf-8") as f:
            self.assertEqual(f.read(), self.base.rsplit(":", 1)[1])

    def test_negative_content_length(self):
        import socket
        port = int(self.base.rsplit(":", 1)[1])
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        s.sendall(f"POST /api/settings HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Token: {self.tok}\r\n"
                  "Content-Type: application/json\r\nContent-Length: -5\r\n\r\n".encode())
        self.assertIn(b" 400 ", s.recv(200))
        s.close()

    def test_key_check_is_constant_time_and_never_raises(self):
        import hmac
        import socket
        with unittest.mock.patch("sb_server.hmac.compare_digest", wraps=hmac.compare_digest) as cd:
            self.assertEqual(self.code("/api/state"), 200)                          # X-Token header
            self.assertTrue(cd.called)
            cd.reset_mock()
            self.assertEqual(self.code(f"/api/state?t={self.tok}", token=False), 200)   # ?t=
            self.assertTrue(cd.called)
        self.assertEqual(self.code("/api/state", token=False), 401)                 # no key at all
        self.assertEqual(self.code("/api/state?t=", token=False), 401)              # empty ?t=
        self.assertEqual(self.code("/api/state", token=False, headers={"X-Token": ""}), 401)
        self.assertEqual(self.code("/api/state", token=False, headers={"X-Token": self.tok[:-1]}), 401)
        self.assertEqual(self.code("/api/state?t=%C3%A9%00x", token=False), 401)    # odd bytes: 401, not 500
        port = int(self.base.rsplit(":", 1)[1])
        s = socket.create_connection(("127.0.0.1", port), timeout=5)            # a non-ASCII header value
        s.sendall(b"GET /api/state HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Token: \xe9\xff\r\n\r\n")
        self.assertIn(b" 401 ", s.recv(200))
        s.close()

    def test_missing_key_in_config_lets_nobody_in(self):
        self.lib.cfg["token"] = None                     # a hand-edited or damaged config.json
        self.assertEqual(self.code("/api/state", token=False), 401)
        self.assertEqual(self.code("/api/state", token=False, headers={"X-Token": "None"}), 401)

    def test_pairing_qr_code(self):
        self.assertEqual(self.code("/api/qr"), 404)                  # phone companion off
        self.lib.cfg["lan"] = True
        svg = self.call("/api/qr")
        self.assertTrue(svg.startswith(b"<svg"))
        self.assertEqual(self.code("/api/qr", token=False), 401)

    def test_settings_and_quit(self):
        self.call("/api/settings", {"volume": 999, "monitor_volume": 50})
        st = self.call("/api/state")["settings"]
        self.assertEqual((st["volume"], st["monitor_volume"]), (200, 50))
        self.call("/api/quit", {})
        import time
        time.sleep(0.2)
        self.assertEqual(self.quit, [1])

    def test_look_and_mica_settings(self):
        st = self.call("/api/state")
        self.assertEqual((st["settings"]["look"], st["settings"]["mica"]), ("win11", False))   # the new default
        self.assertIn("transparency", st)                                   # Settings warns when it's off
        self.assertIn(b'data-look="win11"', self.call("/"))                 # no flash of the classic look
        looks = []
        self.app.on_look = lambda: looks.append(1)
        self.call("/api/settings", {"look": "classic", "mica": True})
        st = self.call("/api/state")["settings"]
        self.assertEqual((st["look"], st["mica"]), ("classic", True))
        self.assertEqual(looks, [1])                                       # the windows get restyled
        self.assertIn(b'data-look="classic"', self.call("/"))
        self.call("/api/settings", {"look": "<script>"})                     # only known looks are kept
        self.assertEqual(self.call("/api/state")["settings"]["look"], "classic")
        self.call("/api/settings", {"volume": 90})
        self.assertEqual(looks, [1])                                       # other settings don't restyle


class LookUpgrade(Base):
    def test_existing_settings_keep_the_classic_look(self):
        # someone who used the soundboard before the Windows 11 look: nothing changes for them
        with open(self.lib.conf_path, "w", encoding="utf-8") as f:
            json.dump({"volume": 80, "token": "x" * 22}, f)
        lib = self.L.Library()
        self.assertEqual((lib.cfg["look"], lib.cfg["mica"], lib.cfg["volume"]), ("classic", False, 80))
        # a choice they made stays
        with open(self.lib.conf_path, "w", encoding="utf-8") as f:
            json.dump({"look": "win11", "token": "x" * 22}, f)
        self.assertEqual(self.L.Library().cfg["look"], "win11")
        # a first run (no settings file) gets the Windows 11 look
        os.remove(self.lib.conf_path)
        self.assertEqual(self.L.Library().cfg["look"], "win11")


class Look(unittest.TestCase):
    """sb_look: the parts that don't need Windows."""

    def test_palette_and_accent_parsing(self):
        import sb_look
        blob = bytes([0x99, 0xEB, 0xFF, 0, 0x4C, 0xC2, 0xFF, 0, 0x00, 0x91, 0xF8, 0, 0x00, 0x78, 0xD4, 0,
                      0x00, 0x5A, 0x9E, 0, 0x00, 0x42, 0x75, 0, 0x00, 0x26, 0x42, 0, 0x88, 0x17, 0x98, 0])
        self.assertEqual(sb_look.parse_palette(blob), {"base": "#0078d4", "dark": "#4cc2ff", "light": "#005a9e"})
        self.assertIsNone(sb_look.parse_palette(b"short"))
        self.assertIsNone(sb_look.parse_palette(None))
        self.assertEqual(sb_look.parse_abgr(0xFFD47800), "#0078d4")
        self.assertIsNone(sb_look.parse_abgr("x"))

    def test_off_windows_it_does_nothing(self):
        import sb_look
        if sys.platform == "win32":
            self.skipTest("Windows")
        self.assertIsNone(sb_look.accent())
        self.assertFalse(sb_look.light_mode())
        self.assertFalse(sb_look.mica_supported())
        self.assertFalse(sb_look.transparency())
        self.assertFalse(sb_look.style_window(object(), "win11", False, True))
        self.assertEqual(sb_look.background("classic", True), "#1d1d1f")
        self.assertEqual(sb_look.background("win11", True), "#f3f3f3")
        self.assertEqual(sb_look.background("win11", False), "#202020")


if __name__ == "__main__":
    unittest.main()

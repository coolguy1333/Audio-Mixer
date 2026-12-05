"""Tests for the security fixes and the setup helpers (Linux mixer side):
- the per-user runtime folder (no shared /tmp files)
- the Host header check, install hints, wmctrl commands
- the QR code encoder
- effect parameters clamped to their ranges
- the phone companion: pairing key, Host check, JSON only, bind address
- the soundboard's backup import (size cap, only audio files)
- the OpenDeck property inspector escapes names
- control commands check their numbers first; public-only downloads (no LAN / loopback links)
    python3 -m unittest discover -s tests
"""
import http.client
import http.server
import importlib.util
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import amx_qr  # noqa: E402
import amx_sounds  # noqa: E402
import amx_system  # noqa: E402


def have_gtk():
    """The real PyGObject with GTK 4 + libadwaita (CI installs them; some dev setups lack them)."""
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, GLib, Gtk  # noqa: F401
        return not isinstance(sys.modules.get("gi"), types.ModuleType) or hasattr(gi, "__file__")
    except (ImportError, ValueError):
        return False


GTK = have_gtk()


# --------------------------------------------------------------------------- runtime folder
@unittest.skipIf(sys.platform == "win32", "Linux run files")
class RuntimeDir(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(tempfile, "tempdir", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def env(self, **kw):
        e = {k: v for k, v in os.environ.items() if k != "XDG_RUNTIME_DIR"}
        e.update(kw)
        return mock.patch.dict(os.environ, e, clear=True)

    def test_xdg_runtime_dir_is_kept(self):
        with self.env(XDG_RUNTIME_DIR="/run/user/1234"):
            self.assertEqual(amx_system.runtime_dir(), "/run/user/1234")

    def test_without_xdg_a_private_folder(self):
        with self.env():
            d = amx_system.runtime_dir()
        self.assertEqual(d, os.path.join(self.tmp, f"audio-mixer-{os.getuid()}"))
        self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)

    def test_loose_permissions_are_tightened(self):
        d = os.path.join(self.tmp, f"audio-mixer-{os.getuid()}")
        os.mkdir(d)
        os.chmod(d, 0o777)
        with self.env():
            self.assertEqual(amx_system.runtime_dir(), d)
        self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)

    def test_planted_symlink_is_not_used(self):
        elsewhere = os.path.join(self.tmp, "attacker")
        os.mkdir(elsewhere)
        os.symlink(elsewhere, os.path.join(self.tmp, f"audio-mixer-{os.getuid()}"))
        home = os.path.join(self.tmp, "home")
        with self.env(HOME=home):
            d = amx_system.runtime_dir()
        self.assertEqual(d, os.path.join(home, ".cache", "audio-mixer", "run"))
        self.assertEqual(stat.S_IMODE(os.stat(d).st_mode), 0o700)

    def test_opendeck_plugin_finds_the_same_socket(self):
        spec = importlib.util.spec_from_file_location(
            "amx_plugin", os.path.join(ROOT, "opendeck", "io.github.lawsonf.audiomixer.sdPlugin", "plugin.py"))
        with self.env():
            want = amx_system.runtime_dir()
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        self.assertEqual(mod.SOCK, os.path.join(want, "audio-mixer.sock"))


# --------------------------------------------------------------------------- small helpers
class Helpers(unittest.TestCase):
    def test_host_check(self):
        ok = amx_system.host_ok
        self.assertTrue(ok("127.0.0.1:8787", lan=False))
        self.assertTrue(ok("localhost:8787", lan=False))
        self.assertTrue(ok("[::1]:8787", lan=False))
        self.assertFalse(ok("192.168.1.5:8787", lan=False))
        self.assertTrue(ok("192.168.1.5:8787", lan=True))
        self.assertTrue(ok("10.0.0.2", lan=True))
        self.assertTrue(ok("myhost.local:8787", lan=True, names=("myhost", "myhost.local")))
        self.assertFalse(ok("evil.example:8787", lan=True))            # DNS rebinding
        self.assertFalse(ok("8.8.8.8:8787", lan=True))                 # not a LAN address
        self.assertFalse(ok("", lan=True))
        self.assertFalse(ok(None, lan=True))

    def test_install_hint_per_distro(self):
        pk = {"arch": "libpulse", "debian": "pulseaudio-utils", "fedora": "pulseaudio-utils",
              "suse": "pulseaudio-utils"}
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for text, want in (('ID=cachyos\nID_LIKE=arch\n', "sudo pacman -S libpulse"),
                           ('ID=ubuntu\nID_LIKE=debian\n', "sudo apt install pulseaudio-utils"),
                           ('ID=linuxmint\nID_LIKE="ubuntu debian"\n', "sudo apt install pulseaudio-utils"),
                           ('ID=fedora\n', "sudo dnf install pulseaudio-utils"),
                           ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', "sudo zypper install pulseaudio-utils")):
            f = os.path.join(d, "os-release")
            with open(f, "w") as fh:
                fh.write(text)
            self.assertEqual(amx_system.install_hint(pk, amx_system.distro_family(f)), want)
        generic = amx_system.install_hint(pk, family="unknown-distro")
        self.assertIn("pacman", generic)
        self.assertIn("apt", generic)
        self.assertIsNone(amx_system.distro_family(os.path.join(d, "missing")))

    def test_wmctrl_commands(self):
        self.assertEqual(amx_system.wmctrl_commands("Deck", skip_taskbar=True, keep_above=False), [
            ["wmctrl", "-F", "-r", "Deck", "-b", "remove,above"],
            ["wmctrl", "-F", "-r", "Deck", "-b", "add,skip_taskbar,skip_pager"]])
        self.assertEqual(amx_system.wmctrl_commands("Deck"), [])

    def test_lan_ips_has_no_loopback(self):
        self.assertFalse(any(ip.startswith("127.") for ip in amx_system.lan_ips()))


# --------------------------------------------------------------------------- QR codes
class QrCodes(unittest.TestCase):
    def finder_at(self, rows, x, y):
        want = [[True] * 7, [True, False, False, False, False, False, True],
                [True, False, True, True, True, False, True], [True, False, True, True, True, False, True],
                [True, False, True, True, True, False, True], [True, False, False, False, False, False, True],
                [True] * 7]
        return [r[x:x + 7] for r in rows[y:y + 7]] == want

    def test_structure(self):
        rows = amx_qr.encode("a")
        self.assertEqual(len(rows), 21)                                    # version 1
        url = "http://192.168.100.200:8787/?t=" + "A" * 22
        rows = amx_qr.encode(url)
        n = len(rows)
        self.assertTrue(n in (25, 29, 33))
        self.assertTrue(all(len(r) == n for r in rows))
        for x, y in ((0, 0), (n - 7, 0), (0, n - 7)):
            self.assertTrue(self.finder_at(rows, x, y), (x, y))
        self.assertTrue(rows[n - 8][8])                                    # the dark module
        with self.assertRaises(amx_qr.TooLong):
            amx_qr.encode("x" * 500)
        svg = amx_qr.to_svg(rows)
        self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"))

    def test_matches_reference_encoder(self):
        try:
            import qrcodegen
        except ImportError:
            self.skipTest("qrcodegen (reference encoder) not installed")
        for text in ("a", "http://10.0.0.7:8787/?t=Zx9_kQ-3fT1aB2cD3eF4gH", "x" * 150, "héllo ✓"):
            for ecl, ref in (("M", qrcodegen.QrCode.Ecc.MEDIUM), ("L", qrcodegen.QrCode.Ecc.LOW)):
                for m in range(8):
                    q = qrcodegen.QrCode.encode_segments([qrcodegen.QrSegment.make_bytes(text.encode())], ref,
                                                         mask=m, boostecl=False)
                    want = [[q.get_module(x, y) for x in range(q.get_size())] for y in range(q.get_size())]
                    self.assertEqual(amx_qr.encode(text, ecl, mask=m), want, (text, ecl, m))


# --------------------------------------------------------------------------- effect parameters
@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class EffectParams(unittest.TestCase):
    def setUp(self):
        import amx_effects
        self.fx = amx_effects

    def test_clamp(self):
        p = self.fx.find_param(self.fx.STD["gate"]["params"], "threshold")      # any letter case
        self.assertEqual(p["port"], "Threshold")
        self.assertEqual(self.fx.clamp(p, 50), 0.0)
        self.assertEqual(self.fx.clamp(p, -1e9), -90.0)
        self.assertEqual(self.fx.clamp(p, "-45"), -45.0)
        for bad in ("nan", "inf", "x", None):
            with self.assertRaises((ValueError, TypeError)):
                self.fx.clamp(p, bad)
        toggle = self.fx.find_param(self.fx.STD["comp"]["params"], "Auto Makeup")
        self.assertEqual(self.fx.clamp(toggle, 0.7), 1.0)
        self.assertEqual(self.fx.find_param(self.fx.params_of("eq"), "output")["hi"], 24)

    def test_stored_values_are_kept_in_range(self):
        ch = {"id": "a", "name": "Mic", "type": "hw", "fx": {
            "gate": {"on": True, "Threshold": 9999, "Attack": "junk"},
            "eq": {"Bass": -99, "Output": 1e9, "bands": [{"type": 99, "freq": 5, "gain": "x", "q": 0}, "junk"]},
            "rack": [{"type": "overdrive", "p": {"Drive": 1e6, "Level": float("nan")}}]}}
        fx = self.fx.fx_of(ch)
        self.assertEqual(fx["gate"]["Threshold"], 0.0)
        self.assertEqual(fx["gate"]["Attack"], 2.0)                             # back to its default
        self.assertEqual(fx["eq"]["Bass"], -15.0)
        self.assertEqual(fx["eq"]["Output"], 24.0)
        b = fx["eq"]["bands"][0]
        self.assertEqual((b["type"], b["freq"], b["gain"], b["q"]), (6, 20.0, 0.0, 0.1))
        self.assertEqual(len(fx["eq"]["bands"]), self.fx.PEQ_N)
        self.assertEqual(fx["rack"][0]["p"]["Drive"], 10.0)
        self.assertEqual(fx["rack"][0]["p"]["Level"], -6.0)

    def test_control_command_clamps(self):
        import audio_mixer
        store = {}
        params = self.fx.params_of("limiter")
        set_param = audio_mixer.ControlServer._set_param
        self.assertIsNone(set_param(store, params, {"param": "ceiling", "value": 30}))
        self.assertEqual(store, {"Ceiling": 0.0})
        self.assertIn("no parameter", set_param(store, params, {"param": "Bogus", "value": 1})["error"])
        self.assertIn("numeric", set_param(store, params, {"param": "Release", "value": "nan"})["error"])
        self.assertEqual(store, {"Ceiling": 0.0})

    def test_bad_numbers_change_nothing(self):
        import audio_mixer
        ch = {"id": "c1", "name": "Mic", "vol": 50, "mute": False, "pan": 0}
        cfg = {"channels": [ch], "mixes": []}
        win = mock.Mock()
        app = types.SimpleNamespace(win=win, eng=types.SimpleNamespace(cfg=cfg, chan=lambda c: None,
                                                                  apply_levels=None))
        srv = object.__new__(audio_mixer.ControlServer)
        srv.app = app
        for bad in ({"vol": "loud"}, {"vol": float("nan")}, {"vol": float("inf")}, {"vol": 150},
                    {"vol": True}, {"delta": float("-inf")}, {"pan": "left"}, {"pan": float("nan")},
                    {"pan": 1e400}, {"pan_delta": float("inf")}):
            r = srv.command({"cmd": "channel", "id": "c1", "mute": True, **bad})
            self.assertIn("error", r, bad)
            self.assertEqual(ch, {"id": "c1", "name": "Mic", "vol": 50, "mute": False, "pan": 0}, bad)
        win.changed.assert_not_called()
        self.assertEqual(srv.command({"cmd": "channel", "id": "c1", "vol": 70.4, "pan": -20}), {"ok": True})
        self.assertEqual((ch["vol"], ch["pan"]), (70, -20))
        self.assertEqual(srv.command({"cmd": "channel", "id": "c1", "delta": 500}), {"ok": True})
        self.assertEqual(ch["vol"], 100)


# --------------------------------------------------------------------------- phone companion
@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class CompanionServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from gi.repository import GLib
        import amx_extras
        cls.ext = amx_extras
        cls.loop = GLib.MainLoop()
        threading.Thread(target=cls.loop.run, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.loop.quit()

    def start(self, lan=True):
        cfg = {"companion": {"lan": lan}}
        self.cmds = []
        app = types.SimpleNamespace(
            eng=types.SimpleNamespace(cfg=cfg), win=None,
            control=types.SimpleNamespace(command=lambda m: (self.cmds.append(m), {"ok": True})[1],
                                          state=lambda: {"channels": []}))
        comp = self.ext.Companion(app)
        self.assertTrue(comp.start(0), comp.error)
        self.addCleanup(comp.stop)
        self.comp, self.token = comp, cfg["companion"]["token"]
        self.port = comp.httpd.server_address[1]
        return comp

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        h.update(headers or {})
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_token_required(self):
        self.start()
        self.assertGreaterEqual(len(self.token), 16)
        st, page = self.req("GET", "/")
        self.assertEqual(st, 403)
        self.assertIn(b"Pair this phone", page)
        self.assertEqual(self.req("GET", "/api/state")[0], 401)
        self.assertEqual(self.req("GET", "/api/state?t=wrong")[0], 401)
        st, page = self.req("GET", f"/?t={self.token}")
        self.assertEqual(st, 200)
        self.assertIn(self.token.encode(), page)                  # filled in for the page's own requests
        self.assertNotIn(b"__TOKEN__", page)
        st, man = self.req("GET", f"/manifest.json?t={self.token}")
        self.assertEqual(json.loads(man)["start_url"], f"/?t={self.token}")
        self.assertEqual(self.req("GET", "/api/state", headers={"X-Token": self.token})[0], 200)

    def test_host_checked(self):
        self.start()
        self.assertEqual(self.req("GET", f"/?t={self.token}", host="evil.example")[0], 403)
        self.assertEqual(self.req("GET", f"/?t={self.token}", host="192.168.1.5:8787")[0], 200)

    def test_commands_need_json_and_key(self):
        self.start()
        body = json.dumps({"cmd": "state"})
        st, _ = self.req("POST", "/api/cmd", body, {"Content-Type": "application/json"})
        self.assertEqual(st, 401)
        st, _ = self.req("POST", "/api/cmd", body, {"Content-Type": "text/plain", "X-Token": self.token})
        self.assertEqual(st, 415)
        st, _ = self.req("POST", "/api/cmd", body, {"Content-Type": "application/x-www-form-urlencoded",
                                                     "X-Token": self.token})
        self.assertEqual(st, 415)
        st, data = self.req("POST", "/api/cmd", body, {"Content-Type": "application/json; charset=utf-8",
                                                        "X-Token": self.token})
        self.assertEqual((st, json.loads(data)), (200, {"ok": True}))
        self.assertEqual(self.cmds, [{"cmd": "state"}])
        self.assertEqual(self.req("OPTIONS", "/api/cmd")[0], 405)

    def test_negative_content_length(self):
        self.start()
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(f"POST /api/cmd HTTP/1.1\r\nHost: 127.0.0.1\r\nX-Token: {self.token}\r\n"
                  "Content-Type: application/json\r\nContent-Length: -1\r\n\r\n".encode())
        self.assertIn(b" 400 ", s.recv(200))
        s.close()

    def test_bind_address(self):
        self.assertEqual(self.start(lan=False).httpd.server_address[0], "127.0.0.1")
        self.comp.stop()
        self.assertEqual(self.start(lan=True).httpd.server_address[0], "0.0.0.0")
        self.assertTrue(all("?t=" + self.token in u for u in self.comp.urls(8787)))


# --------------------------------------------------------------------------- soundboard backups
def _extras():
    """amx_extras, with GTK stubbed out when the real one isn't installed (as in test_sounds)."""
    sys.path.insert(0, os.path.join(ROOT, "tests"))
    import test_sounds
    return test_sounds._import_extras()


@unittest.skipIf(sys.platform == "win32", "the Linux mixer's soundboard")
class BackupImport(unittest.TestCase):
    def setUp(self):
        self.ext = _extras()
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(self.ext, "SOUNDS_DIR", os.path.join(self.tmp, "sounds"))
        p.start()
        self.addCleanup(p.stop)
        self.board = self.ext.Soundboard(types.SimpleNamespace(eng=types.SimpleNamespace(cfg={})))

    def zip(self, members, sounds):
        path = os.path.join(self.tmp, "b.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in members.items():
                z.writestr(name, data)
            z.writestr("soundboard.json", json.dumps({"sounds": sounds}))
        return path

    def test_companion_lan_is_off_by_default(self):
        cc = self.ext.companion_cfg({})
        self.assertFalse(cc["lan"])
        self.assertTrue(self.ext.companion_cfg({"companion": {"lan": True}})["lan"])     # a choice is kept

    def test_zip_bomb_stops(self):
        path = self.zip({"sounds/1-big.wav": b"\0" * (4 << 20)},
                        [{"id": "1", "name": "Big", "file": "sounds/1-big.wav"}])
        with mock.patch.object(self.ext.Soundboard, "MAX_IMPORT_BYTES", 1 << 20):
            with self.assertRaises(self.ext.BackupTooLarge):
                self.board.import_zip(path)
        self.assertEqual(os.listdir(self.ext.SOUNDS_DIR), [])            # nothing half-written left

    def test_only_audio_and_sane_numbers(self):
        path = self.zip({"sounds/1-a.wav": b"RIFFaaaa", "sounds/2-x.desktop": b"[Desktop Entry]"},
                        [{"id": "1", "name": "A", "file": "sounds/1-a.wav", "vol": 1e9, "start": "junk",
                          "end": float("inf")},
                         {"id": "2", "name": "X", "file": "sounds/2-x.desktop"}])
        self.assertEqual(self.board.import_zip(path), 1)
        s = self.board.board["sounds"][0]
        self.assertEqual((s["name"], s["vol"], s["start"], s["end"]), ("A", 200, 0.0, None))


# --------------------------------------------------------------------------- public-only downloads (SSRF)
class _Redirect(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/go":                         # hop to the same server under a name that is checked
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{self.server.server_address[1]}/a.mp3")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", "12")
        self.end_headers()
        self.wfile.write(b"ID3fakeaudio")


class PublicOnlyDownloads(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Redirect)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        p = mock.patch.object(amx_sounds, "CACHE", self.tmp)
        p.start()
        self.addCleanup(p.stop)

    def resolves_to(self, *ips):
        return mock.patch.object(amx_sounds.socket, "getaddrinfo", lambda h, port, **kw: [
            (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
            for ip in ips])

    def test_local_addresses_refused(self):
        for ips in (("127.0.0.1",), ("192.168.0.10",), ("10.1.2.3",), ("169.254.169.254",), ("::1",),
                    ("fe80::1",), ("::ffff:127.0.0.1",), ("100.100.1.1",), ("93.184.216.34", "192.168.0.1")):
            with self.resolves_to(*ips), self.assertRaises(amx_sounds.SourceError, msg=ips):
                amx_sounds.check_public_url("http://name.example/a.mp3")
        with self.resolves_to("93.184.216.34"):
            amx_sounds.check_public_url("https://name.example/a.mp3")
        for bad in ("file:///etc/passwd", "ftp://x.example/a.mp3", "http:///a.mp3"):
            with self.assertRaises(amx_sounds.SourceError):
                amx_sounds.check_public_url(bad)

    def test_fetch_and_links(self):
        self.assertTrue(amx_sounds.fetch(self.base + "/a.mp3"))          # the desktop app may use the LAN
        for call in (lambda: amx_sounds.fetch(self.base + "/b.mp3", public_only=True),
                     lambda: amx_sounds.fetch("ytdlp:" + self.base + "/v", public_only=True),
                     lambda: amx_sounds.resolve_link(self.base + "/page", 1, {"public_only": True})):
            with self.assertRaises(amx_sounds.SourceError):
                call()

    def test_redirects_are_checked(self):
        real = amx_sounds._public_addrs
        allow = lambda host, port: [host] if host == "127.0.0.1" else real(host, port)   # noqa: E731
        with mock.patch.object(amx_sounds, "_public_addrs", allow):
            self.assertTrue(amx_sounds.fetch(self.base + "/a.mp3", public_only=True))   # the first hop works
            with self.assertRaises(amx_sounds.SourceError):
                amx_sounds.fetch(self.base + "/go", public_only=True)


# --------------------------------------------------------------------------- OpenDeck property inspector
@unittest.skipUnless(shutil.which("node"), "needs node")
class PropertyInspector(unittest.TestCase):
    def test_names_are_escaped(self):
        with open(os.path.join(ROOT, "opendeck", "io.github.lawsonf.audiomixer.sdPlugin", "pi.html"),
                  encoding="utf-8") as f:
            page = f.read()
        script = page.split("<script>", 1)[1].split("</script>", 1)[0]
        evil = '<img src=x onerror="alert(1)">'
        test = """
const vm = require('vm');
const els = {offline: {hidden: false}, form: {innerHTML: '', querySelectorAll: () => []}};
const ctx = vm.createContext({document: {getElementById: id => els[id]}, WebSocket: function () {}, console});
vm.runInContext(process.argv[1], ctx);
vm.runInContext(`action = A + 'channel'; settings = {channel: ${JSON.stringify(process.argv[2])}, step: '5"><b>'};
  state = {channels: [{id: 'c1', name: ${JSON.stringify(process.argv[2])}}], mixes: [{id: 'm1', name: 'M&M'}]};
  render();`, ctx);
process.stdout.write(els.form.innerHTML);
"""
        r = subprocess.run(["node", "-e", test, script, evil], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        html = r.stdout
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", html)
        self.assertIn("M&amp;M", html)
        self.assertNotIn("<b>", html)                                   # a bad setting can't add markup


if __name__ == "__main__":
    unittest.main()

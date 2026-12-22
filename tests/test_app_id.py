"""Moving from an earlier app ID (io.github.<name>.AudioMixer) to the current one keeps existing setups working:
- the start-at-login entry is renamed and keeps its Exec= line (it may point at the user's own wrapper)
- a mixer still running under the earlier ID gets the window request instead of a second mixer starting
- install.sh / uninstall.sh remove the earlier menu entry and icon
- opendeck/install.sh moves the buttons in OpenDeck's profiles to the new plugin ID and removes the old copy
    python3 -m unittest discover -s tests
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_security import GTK  # noqa: E402

NEW = "io.github.coolguy1333.AudioMixer"
OLD = "io.github.someone.AudioMixer"            # stands for any earlier ID
PLUGIN_NEW = "io.github.coolguy1333.audiomixer"
PLUGIN_OLD = "io.github.someone.audiomixer"


def tmpdir(test):
    d = tempfile.mkdtemp()
    test.addCleanup(shutil.rmtree, d, True)
    return d


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def read(path):
    with open(path) as f:
        return f.read()


class Ids(unittest.TestCase):
    def test_every_place_uses_the_same_id(self):
        with open(os.path.join(ROOT, "amx_extras.py")) as f:
            self.assertIn(f'APP_ID = "{NEW}"', f.read())
        self.assertTrue(os.path.exists(os.path.join(ROOT, "packaging", NEW + ".desktop")))
        self.assertTrue(os.path.exists(os.path.join(ROOT, "assets", NEW + ".svg")))
        man = json.loads(read(os.path.join(ROOT, "opendeck", PLUGIN_NEW + ".sdPlugin", "manifest.json")))
        self.assertTrue(all(a["UUID"].startswith(PLUGIN_NEW + ".") for a in man["Actions"]))
        self.assertIn(f"Icon={NEW}", read(os.path.join(ROOT, "packaging", NEW + ".desktop")))


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class AutostartMigration(unittest.TestCase):
    def setUp(self):
        import amx_extras
        self.ext = amx_extras
        self.dir = os.path.join(tmpdir(self), "autostart")
        os.makedirs(self.dir)
        self.target = os.path.join(self.dir, NEW + ".desktop")
        p = mock.patch.object(amx_extras, "AUTOSTART_FILE", self.target)
        p.start()
        self.addCleanup(p.stop)

    def old_entry(self, exec_line="Exec=/home/me/.local/bin/audio-mixer-autostart --hidden", name=OLD):
        text = ("[Desktop Entry]\nType=Application\nName=Audio Mixer\n"
                "Comment=Wave Link style software mixer for PipeWire\n"
                f"{exec_line}\nIcon={name}\nTerminal=false\nX-GNOME-Autostart-enabled=true\n")
        write(os.path.join(self.dir, name + ".desktop"), text)
        return text

    def test_old_entry_is_renamed_and_keeps_its_exec_line(self):
        old = self.old_entry("Exec=env GSK_RENDERER=gl /home/me/.local/bin/audio-mixer-autostart --hidden")
        self.assertEqual(self.ext.migrate_autostart(), [f"moved {OLD}.desktop to {NEW}.desktop"])
        self.assertEqual(os.listdir(self.dir), [NEW + ".desktop"])
        self.assertEqual(read(self.target), old.replace(f"Icon={OLD}", f"Icon={NEW}"))
        self.assertTrue(self.ext.autostart_enabled())
        self.assertEqual(self.ext.migrate_autostart(), [])           # nothing left to do the second time

    def test_old_duplicate_goes_when_the_new_entry_exists(self):
        self.old_entry()
        write(self.target, "[Desktop Entry]\nExec=audio-mixer --hidden\n")
        self.ext.migrate_autostart()
        self.assertEqual(os.listdir(self.dir), [NEW + ".desktop"])
        self.assertEqual(read(self.target), "[Desktop Entry]\nExec=audio-mixer --hidden\n")

    def test_another_apps_entry_is_left_alone(self):
        other = "[Desktop Entry]\nType=Application\nName=Other Mixer\nExec=other-mixer\nIcon=x\n"
        write(os.path.join(self.dir, "io.github.other.AudioMixer.desktop"), other)
        write(os.path.join(self.dir, "unrelated.desktop"), "[Desktop Entry]\nExec=audio-mixer\n")
        self.assertEqual(self.ext.migrate_autostart(), [])
        self.assertEqual(read(os.path.join(self.dir, "io.github.other.AudioMixer.desktop")), other)
        self.assertFalse(os.path.exists(self.target))

    def test_no_autostart_folder_is_fine(self):
        self.assertEqual(self.ext.migrate_autostart(os.path.join(self.dir, "missing", NEW + ".desktop")), [])

    def test_new_entries_use_the_app_id_icon(self):
        self.ext.set_autostart(True)
        self.assertIn(f"\nIcon={NEW}\n", read(self.target))


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class HandOver(unittest.TestCase):
    def setUp(self):
        import audio_mixer
        self.am = audio_mixer
        self.run = tmpdir(self)
        p = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": self.run})
        p.start()
        self.addCleanup(p.stop)

    def serve(self):
        got = []
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(os.path.join(self.run, "audio-mixer.sock"))
        srv.listen(1)
        self.addCleanup(srv.close)

        def one():
            conn, _ = srv.accept()
            with conn:
                conn.settimeout(2)
                try:
                    data = conn.recv(4096)
                except OSError:
                    data = b""
                got.append(data)
                if data:
                    conn.sendall(b'{"ok": true}\n')
        t = threading.Thread(target=one, daemon=True)
        t.start()
        return got, t

    def test_nothing_running(self):
        self.assertFalse(self.am.hand_over_to_running(True))

    def test_running_mixer_is_asked_to_show_its_window(self):
        got, t = self.serve()
        self.assertTrue(self.am.hand_over_to_running(True))
        t.join(3)
        self.assertEqual(json.loads(got[0]), {"cmd": "window", "action": "show"})

    def test_tray_start_only_checks(self):
        got, t = self.serve()
        self.assertTrue(self.am.hand_over_to_running(False))
        t.join(3)
        self.assertEqual(got, [b""])


@unittest.skipIf(sys.platform == "win32", "Linux scripts")
class Scripts(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir(self)
        # a pgrep that reports OpenDeck as closed (the tests that need it open replace it)
        self.bin = os.path.join(self.tmp, "bin")
        self.pgrep(running=False)

    def pgrep(self, running):
        write(os.path.join(self.bin, "pgrep"), "#!/bin/sh\nexit %d\n" % (0 if running else 1))
        os.chmod(os.path.join(self.bin, "pgrep"), 0o755)

    def env(self):
        return dict(os.environ, HOME=os.path.join(self.tmp, "home"), XDG_CONFIG_HOME=os.path.join(self.tmp, "config"),
                    XDG_DATA_HOME=os.path.join(self.tmp, "data"), PATH=self.bin + os.pathsep + os.environ["PATH"])

    def sh(self, script):
        return subprocess.run(["sh", script], env=self.env(), capture_output=True, text=True, timeout=60)

    def test_uninstall_removes_earlier_menu_entry_and_icon(self):
        data = os.path.join(self.tmp, "data")
        apps, icons = os.path.join(data, "applications"), os.path.join(data, "icons", "hicolor", "scalable", "apps")
        write(os.path.join(apps, OLD + ".desktop"), f"[Desktop Entry]\nExec=/home/me/.local/bin/audio-mixer\nIcon={OLD}\n")
        write(os.path.join(icons, OLD + ".svg"), "<svg/>")
        write(os.path.join(apps, "io.github.other.AudioMixer.desktop"), "[Desktop Entry]\nExec=other-mixer\n")
        write(os.path.join(icons, "io.github.other.AudioMixer.svg"), "<svg/>")
        r = self.sh(os.path.join(ROOT, "packaging", "linux", "uninstall.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(apps)), ["io.github.other.AudioMixer.desktop"])
        self.assertEqual(sorted(os.listdir(icons)), ["io.github.other.AudioMixer.svg"])

    def test_install_script_removes_earlier_entries_too(self):
        with open(os.path.join(ROOT, "packaging", "linux", "install.sh")) as f:
            install = f.read()
        with open(os.path.join(ROOT, "packaging", "linux", "uninstall.sh")) as f:
            uninstall = f.read()
        block = uninstall[uninstall.index("# menu entries and icons installed by earlier"):uninstall.index("echo")]
        self.assertIn(block, install)

    # ---------------------------------------------------------------- OpenDeck
    def profile(self, plugin):
        """A profile as OpenDeck writes it (DiskProfile): one mixer button, one button of another plugin."""
        def instance(uuid, plugin_dir, ctx):
            return {"action": {"name": "Channel", "uuid": uuid, "plugin": plugin_dir, "tooltip": "",
                               "icon": f"plugins/{plugin_dir}/icons/channel", "disable_automatic_states": False,
                               "visible_in_action_list": True, "supported_in_multi_actions": True,
                               "property_inspector": f"plugins/{plugin_dir}/pi.html", "controllers": ["Keypad"],
                               "states": [{"image": f"plugins/{plugin_dir}/icons/state", "name": "", "text": "",
                                           "show": True, "colour": "#FFFFFF"}]},
                    "context": ctx, "states": [{"image": f"plugins/{plugin_dir}/icons/state", "text": "Mic"}],
                    "current_state": 0, "settings": {"channel": "c1"}, "children": None}
        return {"keys": [instance(f"{plugin}.channel", f"{plugin}.sdPlugin", "Keypad.0.0"),
                         instance("com.example.other.action", "com.example.other.sdPlugin", "Keypad.1.0"), None],
                "sliders": [], "infobars": []}

    def opendeck_setup(self):
        cfg = os.path.join(self.tmp, "config", "opendeck")
        old_plugin = os.path.join(cfg, "plugins", PLUGIN_OLD + ".sdPlugin")
        write(os.path.join(old_plugin, "manifest.json"), "{}")
        write(os.path.join(cfg, "plugins", "com.example.other.sdPlugin", "manifest.json"), "{}")
        prof = os.path.join(cfg, "profiles", "sd-ABC123", "Default.json")
        write(prof, json.dumps(self.profile(PLUGIN_OLD), indent=2))
        return cfg, old_plugin, prof

    def test_opendeck_buttons_move_to_the_new_plugin(self):
        cfg, old_plugin, prof = self.opendeck_setup()
        r = self.sh(os.path.join(ROOT, "opendeck", "install.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(read(prof)), self.profile(PLUGIN_NEW))
        self.assertFalse(os.path.exists(old_plugin))
        self.assertTrue(os.path.exists(os.path.join(cfg, "plugins", PLUGIN_NEW + ".sdPlugin", "plugin.py")))
        self.assertTrue(os.path.exists(os.path.join(cfg, "plugins", "com.example.other.sdPlugin")))
        backups = [d for d in os.listdir(cfg) if d.startswith("profiles.bak-")]
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads(read(os.path.join(cfg, backups[0], "sd-ABC123", "Default.json"))),
                         self.profile(PLUGIN_OLD))
        # running it again changes nothing and makes no new backup
        r = self.sh(os.path.join(ROOT, "opendeck", "install.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len([d for d in os.listdir(cfg) if d.startswith("profiles.bak-")]), 1)

    def test_opendeck_open_leaves_old_buttons_alone(self):
        cfg, old_plugin, prof = self.opendeck_setup()
        self.pgrep(running=True)
        r = self.sh(os.path.join(ROOT, "opendeck", "install.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Quit OpenDeck", r.stdout)
        self.assertEqual(json.loads(read(prof)), self.profile(PLUGIN_OLD))
        self.assertTrue(os.path.exists(old_plugin))
        self.assertTrue(os.path.exists(os.path.join(cfg, "plugins", PLUGIN_NEW + ".sdPlugin")))

    def test_opendeck_fresh_install(self):
        r = self.sh(os.path.join(ROOT, "opendeck", "install.sh"))
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = os.path.join(self.tmp, "config", "opendeck")
        self.assertEqual(os.listdir(os.path.join(cfg, "plugins")), [PLUGIN_NEW + ".sdPlugin"])
        self.assertFalse(os.path.exists(os.path.join(cfg, "profiles")))


if __name__ == "__main__":
    unittest.main()

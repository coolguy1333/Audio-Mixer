"""Keep the mixer's loopbacks out of Discord's screen share audio.

Every fader is a PipeWire loopback, and each loopback has a playback node. Vesktop and Vencord
(venmic) list every node that can play sound in their screen share audio picker, so with
"Granular Selection" on the picker filled up with "loopback-1234-5" entries. The official
Discord app records sink inputs (playback streams) for its screen share sound.

Neither of them needs to see the mixer's plumbing, so this takes away those apps' permission to
see the loopback nodes. Everything else still sees them as before: the sound server (pactl, so
the mixer itself), the session manager that links them, and every other app. A PipeWire client
only loses sight of an object; the audio keeps flowing. PipeWire resets the permission when a
node is removed, so a node that later gets the same id is visible again.

The apps are found by watching PipeWire's clients (`pw-dump --monitor`); the permissions are set
with one long-running `pw-cli`. Both are optional: without them nothing is hidden.
"""
import json
import os
import shutil
import subprocess

from gi.repository import GLib

# Screen share apps, matched against the start of a client's binary or application name
# (lower case). The official app's clients are "Discord", "DiscordCanary", "DiscordPTB".
APPS = ("vesktop", "equibop", "vencord", "legcord", "armcord", "webcord", "discord")


def is_picker(props):
    """True for a PipeWire client of a screen share app (props: the client's properties)."""
    for key in ("application.process.binary", "application.name"):
        name = str(props.get(key) or "").strip().lower()
        if name and name.startswith(APPS):
            return True
    return False


def stream_nodes(inputs, modules):
    """(node id, serial) of the sink inputs (pactl json) that the loopback modules `modules` own.
    The serial tells a node apart from a later one that gets the same id."""
    mods = {str(m) for m in modules}
    out = set()
    for i in inputs:
        if str(i.get("owner_module")) not in mods:
            continue
        p = i.get("properties") or {}
        oid, serial = str(p.get("object.id") or ""), str(p.get("object.serial") or "")
        if oid.isdigit():
            out.add((int(oid), serial))
    return out


class ChunkReader:
    """Splits the output of `pw-dump --monitor` (one JSON array per change) into arrays."""

    def __init__(self):
        self.buf = ""
        self.dec = json.JSONDecoder()

    def feed(self, text):
        self.buf += text
        out = []
        while True:
            s = self.buf.lstrip()
            if not s:
                self.buf = ""
                break
            try:
                obj, end = self.dec.raw_decode(s)
            except ValueError:
                self.buf = s          # incomplete: wait for more
                break
            self.buf = s[end:]
            if isinstance(obj, list):
                out.append(obj)
        return out


class PickerHider:
    START_DELAY_MS = 300     # pw-cli needs its registry before it can address a client
    RETRY_MS = 15            # pw-cli didn't know a new client yet: try again this soon ...
    RETRIES = 40             # ... this many times

    def __init__(self):
        self.ok = bool(shutil.which("pw-dump") and shutil.which("pw-cli"))
        self.hide = set()        # (node id, serial) to hide
        self.clients = {}        # client id -> set of (node id, serial) already hidden from it
        self.mon = self.cli = None
        self.mon_watch = self.cli_watch = None
        self.reader = ChunkReader()
        self.cli_ready = False
        self.pending = []        # commands waiting for pw-cli to be ready
        self.retries = {}        # client id -> retries left
        self.stopped = False
        if self.ok:
            self._start_monitor()
            self._start_cli()

    # ---- what to hide
    def update(self, nodes):
        """Hide exactly these nodes, (id, serial) pairs, from every screen share app's client."""
        nodes = set(nodes)
        if nodes == self.hide or not self.ok:
            self.hide = nodes
            return
        self.hide = nodes
        for cid in list(self.clients):
            self._apply(cid)

    def _apply(self, cid):
        done = self.clients.get(cid)
        if done is None:
            return False
        # nodes that are gone reset by themselves; forget them so a reused id is handled anew
        done &= self.hide
        todo = sorted(self.hide - done)
        if todo:
            self._send([f"permissions {cid} {nid} 0" for nid, _serial in todo])
            done.update(todo)
        return False

    # ---- pw-cli
    def _start_cli(self):
        self.cli_ready = False
        try:
            self.cli = subprocess.Popen(["pw-cli"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, bufsize=1)
        except OSError:
            self.cli = None
            self.ok = False
            return False
        os.set_blocking(self.cli.stdout.fileno(), False)
        self.cli_watch = GLib.io_add_watch(self.cli.stdout.fileno(), GLib.PRIORITY_LOW,
                                           GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._on_cli)
        GLib.timeout_add(self.START_DELAY_MS, self._cli_up)
        return False

    def _cli_up(self):
        if self.cli and self.cli.poll() is None:
            self.cli_ready = True
            cmds, self.pending = self.pending, []
            self._send(cmds)
        return False

    def _send(self, cmds):
        if not cmds:
            return
        if not (self.cli_ready and self.cli and self.cli.poll() is None):
            self.pending.extend(cmds)
            return
        try:
            self.cli.stdin.write("".join(c + "\n" for c in cmds))
            self.cli.stdin.flush()
        except (OSError, ValueError):
            self.pending.extend(cmds)

    def _on_cli(self, fd, _cond):
        try:
            data = os.read(fd, 65536).decode(errors="replace")
        except BlockingIOError:
            return True
        except OSError:
            data = ""
        if not data:                          # pw-cli quit (the sound server restarted)
            self.cli_watch = None
            self._reap(self.cli)
            self.cli = None
            if not self.stopped:
                # the clients' permissions are gone with the server: start over
                for cid in self.clients:
                    self.clients[cid] = set()
                GLib.timeout_add(2000, self._restart_cli)
            return False
        # a client pw-cli didn't know yet (it raced the monitor): try that client again
        for ln in data.splitlines():
            if "unknown global" in ln:
                digits = "".join(ch for ch in ln.split("unknown global", 1)[1] if ch.isdigit())
                cid = int(digits) if digits else None
                if cid in self.clients and self.retries.get(cid, 0) > 0:
                    self.retries[cid] -= 1
                    self.clients[cid] = set()
                    GLib.timeout_add(self.RETRY_MS, self._apply, cid)
        return True

    def _restart_cli(self):
        if not self.stopped:
            self._start_cli()
            for cid in list(self.clients):
                self._apply(cid)
        return False

    # ---- client monitor
    def _start_monitor(self):
        self.mon_watch = None
        if self.stopped:
            return False
        self.reader = ChunkReader()
        try:
            self.mon = subprocess.Popen(["pw-dump", "--monitor", "--no-colors", "Client"],
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self.mon = None
            self.ok = False
            return False
        os.set_blocking(self.mon.stdout.fileno(), False)
        self.mon_watch = GLib.io_add_watch(self.mon.stdout.fileno(), GLib.PRIORITY_LOW,
                                           GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._on_mon)
        return False

    def _on_mon(self, fd, _cond):
        try:
            data = os.read(fd, 1 << 20)
        except BlockingIOError:
            return True
        except OSError:
            data = b""
        if not data:                          # the sound server went away: watch again later
            self.mon_watch = None
            self._reap(self.mon)
            self.mon = None
            self.clients.clear()
            GLib.timeout_add(2000, self._start_monitor)
            return False
        for chunk in self.reader.feed(data.decode(errors="replace")):
            self.on_clients(chunk)
        return True

    def on_clients(self, objs):
        """One change from `pw-dump --monitor Client`: objects with info (added/changed) or
        without (removed)."""
        for o in objs:
            cid = o.get("id")
            if not isinstance(cid, int):
                continue
            info = o.get("info")
            if info is None:
                self.clients.pop(cid, None)
                self.retries.pop(cid, None)
                continue
            if cid in self.clients or not is_picker(info.get("props") or {}):
                continue
            # right away: Vesktop lists the nodes as soon as it has connected
            self.clients[cid] = set()
            self.retries[cid] = self.RETRIES
            self._apply(cid)

    # ---- teardown
    @staticmethod
    def _reap(p):
        if p:
            try:
                p.kill()
                p.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass

    def stop(self):
        self.stopped = True
        for w in (self.mon_watch, self.cli_watch):
            if w:
                GLib.source_remove(w)
        self.mon_watch = self.cli_watch = None
        self._reap(self.mon)
        self._reap(self.cli)
        self.mon = self.cli = None

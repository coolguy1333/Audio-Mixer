"""Effect chains that lose their link to the PipeWire server are noticed and restarted.

When the PipeWire daemon runs out of file descriptors, every `pipewire -c fx-….conf` chain loses its
shared memory / activation with the server. The process keeps running and its nodes still look
linked, but they never pass audio again and stall every loopback they feed. The mixer reads each
chain's log, marks the chain broken on those errors, and the next sync restarts it.

Run: python3 -m unittest discover -s tests -p test_fx_health.py
"""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def have_gtk():
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from gi.repository import Adw, GLib, Gtk  # noqa: F401
        return True
    except (ImportError, ValueError):
        return False


GTK = have_gtk()


@unittest.skipUnless(GTK, "needs PyGObject with GTK 4")
class BrokenChain(unittest.TestCase):
    def setUp(self):
        import amx_effects
        from gi.repository import GLib
        self.fxm, self.GLib = amx_effects, GLib
        self.host = amx_effects.FxHost.__new__(amx_effects.FxHost)   # no build, no stale cleanup
        self.host.procs, self.host.old, self.host.gen, self.host.fails = {}, [], 0, {}
        self.host.on_broken, self.host._broken_timer = None, 0
        self.host.ok, self.host.msg = False, "test"
        self.fxm.BROKEN_RESTART_MS = 10

    def chain(self, script):
        """A fake chain process that writes `script`'s output to stderr, watched like a real one."""
        proc = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        p = {"proc": proc, "shape": ("s",), "target": "t", "tag": "c1-1", "conf": "/nonexistent",
             "sent": {}, "t": 0, "broken": False, "buf": b""}
        os.set_blocking(proc.stderr.fileno(), False)
        p["watch"] = self.GLib.io_add_watch(proc.stderr.fileno(), self.GLib.PRIORITY_DEFAULT,
                                            self.GLib.IO_IN | self.GLib.IO_HUP | self.GLib.IO_ERR,
                                            self.host._on_log, p)
        self.host.procs["c1"] = p
        return p

    def run_loop(self, until, ms=3000):
        ctx = self.GLib.MainContext.default()
        timer = {"out": False}
        tid = self.GLib.timeout_add(ms, lambda: timer.update(out=True) or False)
        while not until() and not timer["out"]:
            ctx.iteration(True)
        if not timer["out"]:
            self.GLib.source_remove(tid)

    def test_broken_log_marks_chain_and_calls_back_once(self):
        calls = []
        self.host.on_broken = lambda: calls.append(1)
        # split across writes, and two matching lines: still one callback
        p = self.chain("import sys,time\n"
                       "e=sys.stderr; e.write('[E] pw.core: invalid mem'); e.flush(); time.sleep(0.05)\n"
                       "e.write(' id 11, fd:20 expected 9\\n[E] mod.client-node: set activation 800: "
                       "No such file or directory\\n'); e.flush(); time.sleep(5)")
        self.run_loop(lambda: calls)
        self.assertTrue(p["broken"])
        self.assertEqual(calls, [1])
        self.assertTrue(self.host.broken())
        # the next sync stops it (counted as a failure of that shape), so a later one restarts it
        self.host.sync({"c1": {"shape": ("s",), "target": "t"}}, sources={"amx_fx_c1-1"})
        self.assertNotIn("c1", self.host.procs)
        self.assertEqual(self.host.fails["c1"], (("s",), 1))
        self.assertIsNotNone(p["proc"].poll())
        self.assertEqual(p["watch"], 0)

    def test_other_errors_leave_chain_alone(self):
        p = self.chain("import sys,time\n"
                       "sys.stderr.write('[E] some unrelated error\\n'); sys.stderr.flush(); time.sleep(0.2)")
        self.run_loop(lambda: p["watch"] == 0)          # read to the end of its output
        self.assertFalse(p["broken"])
        self.assertFalse(self.host.broken())
        self.host._stop("c1")

    def test_replaced_broken_chain_is_reaped(self):
        p = self.chain("import time; time.sleep(5)")
        self.host.old.append(self.host.procs.pop("c1"))
        p["broken"] = True
        self.host.reap({"amx_fx_c1-1"})                 # still in use, but broken: stop it anyway
        self.assertEqual(self.host.old, [])
        self.assertIsNotNone(p["proc"].poll())

    def test_nofile_check_runs(self):
        for name, pid, soft, used in self.fxm.pipewire_nofile_low():
            self.assertIn(name, ("pipewire", "pipewire-pulse"))
            self.assertLess(soft, self.fxm.NOFILE_LOW)
            self.assertGreater(used * 2, soft)


if __name__ == "__main__":
    unittest.main()

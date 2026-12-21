"""The deck's Claude usage key (amx_claude): reading the sign-in, the endpoint's answer, and what a key shows.
No network: a local server stands in for the endpoint.
    python3 -m unittest discover -s tests
"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import amx_claude  # noqa: E402

ANSWER = {"five_hour": {"utilization": 42.4, "resets_at": "2030-01-01T05:00:00+00:00"},
          "seven_day": {"utilization": 250, "resets_at": "2030-01-03T00:00:00Z"},
          "seven_day_opus": {"utilization": 7, "resets_at": None},
          "seven_day_newmodel": {"utilization": 12.0, "resets_at": "junk"},
          "seven_day_sonnet": None, "extra_usage": {"is_enabled": False}, "odd": {"utilization": "x"},
          "nan": {"utilization": float("nan")}, "flag": {"utilization": True}}


class _Endpoint(http.server.BaseHTTPRequestHandler):
    seen, code, body = [], 200, json.dumps(ANSWER)

    def log_message(self, *a):
        pass

    def do_GET(self):
        type(self).seen.append(dict(self.headers))
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/usage")
            self.end_headers()
            return
        data = type(self).body.encode()
        self.send_response(type(self).code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Parsing(unittest.TestCase):
    def test_limits_only_and_clamped(self):
        got = amx_claude.parse(json.dumps(ANSWER))
        self.assertEqual(sorted(got), ["five_hour", "seven_day", "seven_day_newmodel", "seven_day_opus"])
        self.assertEqual(got["seven_day"]["used"], 100.0)
        self.assertEqual(got["five_hour"]["resets"], 1893474000.0)
        self.assertIsNone(got["seven_day_opus"]["resets"])
        self.assertIsNone(got["seven_day_newmodel"]["resets"])
        for junk in ("", "[]", "3", "{", None, '{"five_hour": 5}'):
            self.assertEqual(amx_claude.parse(junk), {})

    def test_time_left(self):
        self.assertEqual([amx_claude.fmt_left(s) for s in (-5, 20, 2700, 3 * 3600 + 300, 2 * 86400 + 4 * 3600 + 9)],
                         ["1m", "1m", "45m", "3h 05m", "2d 4h"])

    def test_labels_fit_a_key(self):
        for _lab, lid, short in amx_claude.LIMITS:
            self.assertEqual(amx_claude.key_label(lid), short)
            self.assertLessEqual(len(short), 14)
        self.assertEqual(amx_claude.key_label("seven_day_newmodel"), "WEEK NEWMODEL")
        self.assertLessEqual(len(amx_claude.key_label("x" * 90)), 14)


class SignIn(unittest.TestCase):
    def cred(self, data):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = os.path.join(d.name, ".credentials.json")
        with open(p, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return p

    def test_token_and_reasons(self):
        ok = {"claudeAiOauth": {"accessToken": "tok-123", "expiresAt": (time.time() + 600) * 1000}}
        self.assertEqual(amx_claude.read_token(self.cred(ok)), ("tok-123", None))
        old = {"claudeAiOauth": {"accessToken": "tok-123", "expiresAt": (time.time() - 600) * 1000}}
        self.assertEqual(amx_claude.read_token(self.cred(old)), (None, "Open Claude"))
        for bad in ("{", "[]", {}, {"claudeAiOauth": None}, {"claudeAiOauth": {"accessToken": 5}},
                    {"claudeAiOauth": {"accessToken": "a\r\nX-Evil: 1"}}, {"claudeAiOauth": {"accessToken": ""}}):
            self.assertEqual(amx_claude.read_token(self.cred(bad)), (None, "No sign-in"), bad)
        self.assertEqual(amx_claude.read_token(os.path.join(tempfile.gettempdir(), "amx-none", "x")),
                         (None, "No sign-in"))

    def test_config_dir_is_followed(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/somewhere/else"}):
            self.assertEqual(amx_claude.credentials_path(), os.path.join("/somewhere/else", ".credentials.json"))


class Reading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Endpoint)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        _Endpoint.seen, _Endpoint.code, _Endpoint.body = [], 200, json.dumps(ANSWER)

    def usage(self, token=("tok-123", None), path="/usage"):
        u = amx_claude.Usage(self.base + path)
        p = mock.patch.object(amx_claude, "read_token", lambda: token)
        p.start()
        self.addCleanup(p.stop)
        return u

    def read(self, u, force=True):
        started = u.tick(force=force)
        for _ in range(200):
            if not u._busy:
                break
            time.sleep(0.02)
        return started

    def test_key_shows_percent_reset_and_graph(self):
        u = self.usage()
        self.assertEqual(u.view("five_hour")["value"], "…")                # nothing read yet
        self.assertTrue(self.read(u))
        self.assertEqual(_Endpoint.seen[0]["Authorization"], "Bearer tok-123")
        v = u.view("five_hour", now=1893474000.0 - 2 * 3600 - 600)
        self.assertEqual((v["value"], v["sub"], round(v["frac"], 3), v["hist"]), ("42%", "resets 2h 10m", 0.424, (42.4,)))
        self.assertEqual(u.view("seven_day")["value"], "100%")
        self.assertEqual(u.view("seven_day_opus")["sub"], "")
        self.assertEqual(u.view(None)["value"], "42%")                     # a key without a choice: 5-hour
        miss = u.view("seven_day_sonnet")
        self.assertEqual((miss["value"], miss["sub"], miss["frac"]), ("–", "Not on this plan", None))
        self.assertIn(("Weekly newmodel", "seven_day_newmodel"), u.options())
        self.assertEqual(u.options()[0], ("5-hour limit", "five_hour"))

    def test_reads_are_spaced_out(self):
        u = self.usage()
        self.assertTrue(self.read(u, force=False))
        self.assertFalse(self.read(u, force=False))                         # not again for a few minutes
        u.refresh_soon()                                                    # a key press right after: still no
        self.assertFalse(self.read(u, force=False))
        self.assertEqual(len(_Endpoint.seen), 1)
        u._last -= 30                                                       # ...but 20 s later it may
        u.refresh_soon()
        self.assertTrue(self.read(u, force=False))

    def test_problems_are_short_and_keep_old_numbers(self):
        u = self.usage()
        self.read(u)
        for code, text in ((401, "Open Claude"), (429, "Busy"), (500, "Error 500")):
            _Endpoint.code = code
            self.read(u)
            self.assertEqual(u.problem, text)
            self.assertEqual(u.view("five_hour")["value"], "42%")           # the last good numbers stay
        _Endpoint.code, _Endpoint.body = 200, "<html>"
        self.read(u)
        self.assertEqual(u.problem, "No data")
        fresh = self.usage(token=(None, "No sign-in"))
        self.read(fresh)
        self.assertEqual((fresh.view("five_hour")["value"], fresh.view("five_hour")["sub"]), ("–", "No sign-in"))
        self.assertEqual(len([h for h in _Endpoint.seen if h.get("Authorization") is None]), 0)

    def test_sign_in_is_not_sent_along_a_redirect(self):
        u = self.usage(path="/redirect")
        self.read(u)
        self.assertEqual(len(_Endpoint.seen), 1)
        self.assertEqual(u.limits, {})

    def test_offline(self):
        u = amx_claude.Usage("http://127.0.0.1:9/usage")
        with mock.patch.object(amx_claude, "read_token", lambda: ("tok-123", None)):
            self.read(u)
        self.assertEqual(u.problem, "Offline")


if __name__ == "__main__":
    unittest.main()

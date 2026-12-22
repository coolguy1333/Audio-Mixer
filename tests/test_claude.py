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

    def test_nested_and_listed_limits_are_found(self):
        got = amx_claude.parse(json.dumps({
            "five_hour": {"utilization": 10},
            "seven_day": {"utilization": 20, "by_model": {"fable": {"utilization": 30}}},
            "model_limits": [{"model": "Claude Fable 5.2", "utilization": 40}, {"utilization": 50}, "junk"],
            "deep": {"a": {"b": {"c": {"d": {"e": {"utilization": 9}}}}}}}))
        self.assertEqual(sorted(got), ["five_hour", "model_limits_1", "model_limits_claude_fable_5_2", "seven_day",
                                       "seven_day_by_model_fable"])
        self.assertEqual(got["model_limits_claude_fable_5_2"]["used"], 40.0)

    def test_fable_choice_finds_its_limit(self):
        r = amx_claude.resolve
        self.assertEqual(r("fable", {"five_hour": 1, "seven_day_fable": 1, "five_hour_fable": 1}), "seven_day_fable")
        self.assertEqual(r("fable", {"seven_day": 1, "model_limits_claude_mythos_5": 1}), "model_limits_claude_mythos_5")
        self.assertEqual(r("fable", {"seven_day": 1, "seven_day_opus": 1}), "fable")          # none: not on this plan
        self.assertEqual(r("seven_day", {"seven_day_fable": 1}), "seven_day")
        self.assertIn(("Weekly limit · Fable", "fable"), amx_claude.Usage().options())

    def test_limits_list_with_a_model_scope(self):
        """How an account reports the weekly Fable limit (layout seen with `ctl claude --shape`)."""
        body = {"five_hour": {"utilization": 6.0, "resets_at": "2030-01-01T05:00:00+00:00"},
                "seven_day": {"utilization": 10.0, "resets_at": None}, "seven_day_opus": None,
                "limits": [
                    {"kind": "session", "group": "session", "percent": 6, "resets_at": None, "scope": None},
                    {"kind": "weekly_all", "group": "weekly", "percent": 10, "resets_at": None, "scope": None},
                    {"kind": "weekly_scoped", "group": "weekly", "percent": 15, "percent_precise": 14.4,
                     "resets_at": "2030-01-03T00:00:00Z", "scope_key": "fable",
                     "scope": {"model": {"id": None, "display_name": "Fable"}, "surface": None}},
                    {"kind": "weekly_scoped", "percent": 3, "scope_key": "New Model", "scope": {"model": None}},
                    {"kind": "weekly_scoped", "percent": "x", "scope_key": "bad"}, "junk"]}
        got = amx_claude.parse(json.dumps(body))
        self.assertEqual(sorted(got), ["fable", "five_hour", "new_model", "seven_day"])
        self.assertEqual(got["fable"], {"used": 15.0, "resets": 1893628800.0, "name": "Fable"})
        self.assertEqual(got["five_hour"]["resets"], 1893474000.0)             # the top-level one is kept
        del body["five_hour"], body["seven_day"]                               # only the list: still all there
        self.assertEqual(sorted(amx_claude.parse(json.dumps(body))), ["fable", "five_hour", "new_model", "seven_day"])
        u = amx_claude.Usage()
        u.limits = got
        self.assertEqual(u.view("fable")["value"], "15%")
        self.assertEqual(u.report()["fable"], "fable")
        self.assertEqual(u.options()[-1], ("New model", "new_model"))
        self.assertEqual([v for _l, v in u.options()].count("fable"), 1)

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
        self.assertEqual((u.view("fable")["value"], u.view("fable")["sub"]), ("–", "Not on this plan"))
        rep = u.report(now=1893474000.0 - 600)
        self.assertEqual(rep["limits"]["five_hour"], {"used": 42.4, "resets_in": "10m"})
        self.assertEqual((rep["fable"], rep["problem"]), (None, None))

    def test_fable_key_and_report(self):
        _Endpoint.body = json.dumps(dict(ANSWER, seven_day_fable={"utilization": 61, "resets_at": None}))
        u = self.usage()
        self.read(u)
        self.assertEqual((u.view("fable")["value"], u.view("fable")["hist"]), ("61%", (61.0,)))
        self.assertEqual(u.report()["fable"], "seven_day_fable")
        self.assertNotIn("seven_day_fable", [v for _l, v in u.options()])          # not listed twice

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

    def test_too_many_requests_backs_off_longer_each_time(self):
        import time
        u = self.usage()
        _Endpoint.code = 429
        self.read(u)
        first = u._next - time.monotonic()
        self.assertTrue(amx_claude.BUSY - 5 < first <= amx_claude.BUSY, first)
        u.refresh_soon()                                                    # a key press does not cut it short
        self.assertFalse(self.read(u, force=False))
        self.read(u)
        self.assertTrue(u._next - time.monotonic() > amx_claude.BUSY * 2 - 5)
        _Endpoint.code = 200
        self.read(u)
        self.assertEqual((u.problem, u._busy_n, u._hold), (None, 0, 0.0))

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

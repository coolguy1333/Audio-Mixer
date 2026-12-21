"""Claude usage for the deck's "Claude usage" key: how much of the 5-hour and weekly limits of a Claude
subscription is used, and when each resets. No GTK here, so the tests can import it.

It reads the sign-in that Claude Code keeps on this computer (~/.claude/.credentials.json, or
$CLAUDE_CONFIG_DIR) and asks Anthropic's own usage endpoint, the one Claude Code's /usage screen uses.
The sign-in is sent to api.anthropic.com only, never stored, logged or shown, and nothing is read or sent
unless a Claude usage key is on a deck page that is showing. An expired sign-in is not renewed here
(Claude Code does that when it is next used): the key says so instead.
"""
import collections
import datetime
import json
import os
import threading
import time
import urllib.error
import urllib.request

URL = "https://api.anthropic.com/api/oauth/usage"
EVERY = 180            # seconds between reads while a key is showing
RETRY = 60             # after a failed read
MAX_BODY = 1 << 18

# What the key can show, in menu order: (label in the editor, limit id, label on the key)
LIMITS = [("5-hour limit", "five_hour", "CLAUDE 5H"), ("Weekly limit (all models)", "seven_day", "CLAUDE WEEK"),
          ("Weekly limit · Opus", "seven_day_opus", "WEEK OPUS"),
          ("Weekly limit · Sonnet", "seven_day_sonnet", "WEEK SONNET")]
DEFAULT = "five_hour"
_KNOWN = {lid for _l, lid, _s in LIMITS}


def _title(limit_id):
    """A readable name for a limit the endpoint reports that this file doesn't list (a newer model)."""
    words = str(limit_id).replace("seven_day", "weekly").replace("five_hour", "5-hour").split("_")
    return " ".join(w for w in words if w)[:28].capitalize() or "Limit"


def key_label(limit_id):
    known = next((s for _l, lid, s in LIMITS if lid == limit_id), None)
    return known or _title(limit_id).upper().replace("WEEKLY ", "WEEK ")[:13].strip()


def credentials_path():
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"),
                        ".credentials.json")


def read_token(path=None, now=None):
    """(token, problem): the Claude Code sign-in's access token, or None and a short reason for the key."""
    try:
        with open(path or credentials_path(), encoding="utf-8") as f:
            oauth = json.load(f).get("claudeAiOauth")
        token, exp = oauth.get("accessToken"), oauth.get("expiresAt")
    except (OSError, ValueError, AttributeError):
        return None, "No sign-in"
    if not isinstance(token, str) or not token or any(ch <= " " or ch > "~" for ch in token):
        return None, "No sign-in"
    if isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp / 1000 < (now or time.time()):
        return None, "Open Claude"            # expired: Claude Code renews it when it next runs
    return token, None


def parse(body):
    """{limit id: {"used": percent 0-100, "resets": unix time or None}} from the endpoint's JSON text.
    Anything that isn't a limit (other fields, wrong types) is left out."""
    try:
        d = json.loads(body)
    except (ValueError, TypeError):
        return {}
    out = {}
    for k, v in d.items() if isinstance(d, dict) else ():
        if not isinstance(k, str) or not isinstance(v, dict) or len(k) > 40:
            continue
        u = v.get("utilization")
        if isinstance(u, bool) or not isinstance(u, (int, float)) or u != u or abs(u) == float("inf"):
            continue
        resets = None
        if isinstance(v.get("resets_at"), str):
            try:
                t = datetime.datetime.fromisoformat(v["resets_at"].replace("Z", "+00:00"))
                resets = (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).timestamp()
            except (ValueError, OverflowError):
                pass
        out[k] = {"used": max(0.0, min(100.0, float(u))), "resets": resets}
    return out


def fmt_left(seconds):
    """How long until a reset, short enough for a key: 45m, 3h 05m, 2d 4h."""
    s = max(0, int(seconds))
    if s < 3600:
        return f"{max(1, s // 60)}m"
    if s < 86400:
        return f"{s // 3600}h {s % 3600 // 60:02d}m"
    return f"{s // 86400}d {s % 86400 // 3600}h"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):      # the sign-in goes to the address above and nowhere else
        return None


def fetch(token, url=URL, timeout=15):
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token, "anthropic-beta": "oauth-2025-04-20",
        "Accept": "application/json", "User-Agent": "audio-mixer"})
    with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
        return parse(r.read(MAX_BODY))


class Usage:
    """Keeps the latest limits. tick() is called about once a second while a Claude key shows; it starts
    a read in the background when one is due, so the window never waits for the network."""

    def __init__(self, url=URL):
        self.url = url
        self.limits = {}               # as parse() returns them
        self.problem = None            # short text for the key while there is nothing to show
        self.hist = collections.defaultdict(lambda: collections.deque(maxlen=36))
        self._next = self._last = 0.0
        self._busy = False
        self._lock = threading.Lock()

    def tick(self, force=False):
        now = time.monotonic()
        with self._lock:
            if self._busy or (now < self._next and not force):
                return False
            self._busy = True
            self._last = now
            self._next = now + EVERY
        threading.Thread(target=self._read, daemon=True).start()
        return True

    def refresh_soon(self):
        """A key press: read again now, but at most every 20 seconds."""
        with self._lock:
            self._next = min(self._next, self._last + 20)

    def _read(self):
        problem, limits = None, None
        try:
            token, problem = read_token()
            if token:
                limits = fetch(token, self.url)
                if not limits:
                    problem = "No data"
        except urllib.error.HTTPError as e:
            problem = "Open Claude" if e.code in (401, 403) else "Busy" if e.code == 429 else f"Error {e.code}"
            e.close()
        except Exception:                        # offline, timeout, TLS: try again later
            problem = "Offline"
        with self._lock:
            if limits:
                self.limits, self.problem = limits, None
                for k, v in limits.items():
                    self.hist[k].append(v["used"])
            else:
                self.problem = problem
                self._next = time.monotonic() + RETRY
            self._busy = False

    def options(self):
        """[(label, limit id)] for the key editor: the usual limits, then any other the account reports."""
        extra = sorted(k for k in self.limits if k not in _KNOWN)
        return [(lab, lid) for lab, lid, _s in LIMITS] + [(_title(k), k) for k in extra]

    def view(self, limit_id, now=None):
        """What a key shows for one limit: value, sub line, 0-1 fraction and the history for its graph."""
        lid = limit_id or DEFAULT
        v = self.limits.get(lid)
        if v is None:
            sub = self.problem or ("Not on this plan" if self.limits else "")
            return {"value": "–" if self.limits or self.problem else "…", "sub": sub, "frac": None, "hist": ()}
        left = None if v["resets"] is None else v["resets"] - (now or time.time())
        sub = "" if left is None else "resets now" if left <= 0 else "resets " + fmt_left(left)
        return {"value": f"{v['used']:.0f}%", "sub": sub, "frac": v["used"] / 100, "hist": tuple(self.hist[lid])}

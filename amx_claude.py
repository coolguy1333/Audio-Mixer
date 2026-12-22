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
BUSY = 300             # after "too many requests": this long, doubling each time, at most BUSY_MAX
BUSY_MAX = 1800
MAX_BODY = 1 << 18

# What the key can show, in menu order: (label in the editor, limit id, label on the key)
LIMITS = [("5-hour limit", "five_hour", "CLAUDE 5H"), ("Weekly limit (all models)", "seven_day", "CLAUDE WEEK"),
          ("Weekly limit · Fable", "fable", "WEEK FABLE"),
          ("Weekly limit · Opus", "seven_day_opus", "WEEK OPUS"),
          ("Weekly limit · Sonnet", "seven_day_sonnet", "WEEK SONNET")]
DEFAULT = "five_hour"
_KNOWN = {lid for _l, lid, _s in LIMITS}
# "fable" isn't a field of its own name in the answer: it stands for whichever limit is about that model
_FABLE_WORDS = ("fable", "mythos")


def resolve(limit_id, limits):
    """The id in `limits` a key's choice stands for. "fable" picks the limit named after that model,
    the weekly one first; every other choice is its own id."""
    if limit_id != "fable" or "fable" in limits:
        return limit_id
    hits = sorted((k for k in limits if any(w in k.lower() for w in _FABLE_WORDS)),
                  key=lambda k: (not ("seven_day" in k or "week" in k), len(k), k))
    return hits[0] if hits else limit_id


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


_NAME_FIELDS = ("model", "name", "id", "key", "type", "label", "display_name", "limit", "window")


def _slug(text):
    return "_".join("".join(ch if ch.isalnum() else " " for ch in str(text).lower()).split())[:40]


def _limit(v):
    """One {"utilization", "resets_at"} object as {"used", "resets"}, or None if it isn't one."""
    u = v.get("utilization")
    if isinstance(u, bool) or not isinstance(u, (int, float)) or u != u or abs(u) == float("inf"):
        return None
    resets = None
    if isinstance(v.get("resets_at"), str):
        try:
            t = datetime.datetime.fromisoformat(v["resets_at"].replace("Z", "+00:00"))
            resets = (t if t.tzinfo else t.replace(tzinfo=datetime.timezone.utc)).timestamp()
        except (ValueError, OverflowError):
            pass
    return {"used": max(0.0, min(100.0, float(u))), "resets": resets}


def parse(body):
    """{limit id: {"used": percent 0-100, "resets": unix time or None}} from the endpoint's JSON text.
    A limit is any object with a numeric "utilization". Most sit at the top ("five_hour", "seven_day");
    limits for single models may be nested or come as a list, so the whole answer is searched: a nested
    one is named after its path, a list entry after its model / name field. Everything else is left out."""
    try:
        d = json.loads(body)
    except (ValueError, TypeError):
        return {}
    out = {}

    def walk(v, path, depth):
        if depth > 4 or len(out) >= 40:
            return
        if isinstance(v, dict):
            lim = _limit(v)
            if lim and path and path not in out:
                out[path] = lim
            for k, x in v.items():
                if isinstance(k, str) and len(k) <= 40 and isinstance(x, (dict, list)):
                    walk(x, f"{path}_{_slug(k)}" if path else (k if k == _slug(k) else _slug(k)), depth + 1)
        elif isinstance(v, list):
            for i, x in enumerate(v[:20]):
                if isinstance(x, dict):
                    name = next((_slug(x[f]) for f in _NAME_FIELDS if isinstance(x.get(f), str) and _slug(x[f])), str(i))
                    walk(x, f"{path}_{name}" if path else name, depth + 1)
    walk(d, "", 0)
    # The newer form: a "limits" list of {kind, percent, resets_at}, where a limit for one model has a
    # scope_key ("fable") and the model's name. This is where the weekly Fable limit is reported.
    rows = d.get("limits") if isinstance(d, dict) else None
    for row in rows[:20] if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        lim = _limit({"utilization": row.get("percent"), "resets_at": row.get("resets_at")})
        scoped = _slug(row["scope_key"]) if isinstance(row.get("scope_key"), str) else ""
        lid = scoped or {"session": "five_hour", "weekly_all": "seven_day"}.get(row.get("kind"))
        if lim is None or not lid or (lid in out and not scoped):
            continue                              # the two general limits are already there from above
        try:
            name = row["scope"]["model"]["display_name"]
            if isinstance(name, str) and name.strip():
                lim["name"] = name.strip()[:24]
        except (KeyError, TypeError):
            pass
        out[lid] = lim
    return out


_SHAPE_NAMES = ("kind", "group", "display_name", "key", "scope_key", "severity")


def shape(v, depth=0):
    """The answer's layout without its text: field names, numbers, and "text" for every string. For
    `ctl claude --shape`, to see how an account's limits are reported when one is missing from the list."""
    if depth > 6:
        return "…"
    if isinstance(v, dict):         # names of limits and models are kept: they are what one looks for here
        return {str(k)[:40]: x[:60] if k in _SHAPE_NAMES and isinstance(x, str) else shape(x, depth + 1)
                for k, x in list(v.items())[:60]}
    if isinstance(v, list):
        return [shape(x, depth + 1) for x in v[:20]]
    return "text" if isinstance(v, str) else v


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
        return r.read(MAX_BODY)


class Usage:
    """Keeps the latest limits. tick() is called about once a second while a Claude key shows; it starts
    a read in the background when one is due, so the window never waits for the network."""

    def __init__(self, url=URL):
        self.url = url
        self.limits = {}               # as parse() returns them
        self.problem = None            # short text for the key while there is nothing to show
        self.shape = None              # layout of the last answer, see shape()
        self.hist = collections.defaultdict(lambda: collections.deque(maxlen=36))
        self._next = self._last = 0.0
        self._hold, self._busy_n = 0.0, 0      # no reads before _hold; 429s in a row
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
            self._next = max(self._hold, min(self._next, self._last + 20))   # (never inside a back-off)

    def _read(self):
        problem, limits, wait = None, None, RETRY
        try:
            token, problem = read_token()
            if token:
                body = fetch(token, self.url)
                limits = parse(body)
                try:
                    self.shape = shape(json.loads(body))
                except (ValueError, TypeError):
                    self.shape = None
                if not limits:
                    problem = "No data"
        except urllib.error.HTTPError as e:
            problem = "Open Claude" if e.code in (401, 403) else "Busy" if e.code == 429 else f"Error {e.code}"
            if e.code == 429:                    # asked too often: back off, as long as the server says
                try:
                    asked = float(e.headers.get("Retry-After") or 0)
                except (TypeError, ValueError):
                    asked = 0
                wait = min(BUSY_MAX, max(asked, BUSY * 2 ** min(self._busy_n, 8)))
            e.close()
        except Exception:                        # offline, timeout, TLS: try again later
            problem = "Offline"
        with self._lock:
            if limits:
                self.limits, self.problem = limits, None
                self._busy_n, self._hold = 0, 0.0
                for k, v in limits.items():
                    self.hist[k].append(v["used"])
            else:
                self.problem = problem
                self._next = time.monotonic() + wait
                if problem == "Busy":
                    self._busy_n, self._hold = self._busy_n + 1, self._next
                else:
                    self._busy_n, self._hold = 0, 0.0
            self._busy = False

    def report(self, now=None):
        """What `ctl claude` prints: every limit read so far, by its id (as used in a key's "limit")."""
        now = now or time.time()
        return {"limits": {k: {"used": round(v["used"], 1),
                               "resets_in": None if v["resets"] is None else fmt_left(v["resets"] - now)}
                           for k, v in sorted(self.limits.items())},
                "fable": resolve("fable", self.limits) if resolve("fable", self.limits) in self.limits else None,
                "problem": self.problem, "shape": self.shape}

    def options(self):
        """[(label, limit id)] for the key editor: the usual limits, then any other the account reports."""
        extra = sorted(k for k in self.limits if k not in _KNOWN and k != resolve("fable", self.limits))
        return [(lab, lid) for lab, lid, _s in LIMITS] + [
            ("Weekly limit · " + self.limits[k]["name"] if self.limits[k].get("name") else _title(k), k)
            for k in extra]

    def view(self, limit_id, now=None):
        """What a key shows for one limit: value, sub line, 0-1 fraction and the history for its graph."""
        lid = resolve(limit_id or DEFAULT, self.limits)
        v = self.limits.get(lid)
        if v is None:
            sub = self.problem or ("Not on this plan" if self.limits else "")
            return {"value": "–" if self.limits or self.problem else "…", "sub": sub, "frac": None, "hist": ()}
        left = None if v["resets"] is None else v["resets"] - (now or time.time())
        sub = "" if left is None else "resets now" if left <= 0 else "resets " + fmt_left(left)
        return {"value": f"{v['used']:.0f}%", "sub": sub, "frac": v["used"] / 100, "hist": tuple(self.hist[lid])}

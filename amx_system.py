"""Small system helpers that need no GTK, so the tests can import them: the per-user runtime folder, window
flags without KWin, and install hints per distro."""
import os
import re
import stat
import tempfile
import time


# --------------------------------------------------------------------------- runtime folder
def _private_dir(path):
    """Create path as a folder only this user can use (mode 700). Returns path, or None if it's unsafe:
    not a real folder (a symlink, a file) or owned by someone else."""
    try:
        os.makedirs(path, mode=0o700, exist_ok=True)
        st = os.lstat(path)
    except OSError:
        return None
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        return None
    if stat.S_IMODE(st.st_mode) & 0o077:
        try:
            os.chmod(path, 0o700)
        except OSError:
            return None
    return path


def runtime_dir():
    """Where the control socket and other run-time files go: $XDG_RUNTIME_DIR, as before. When that isn't set,
    a private per-user folder in the temp dir (mode 700) instead of the shared /tmp itself; if that folder
    can't be made safe (someone else created it), ~/.cache/audio-mixer/run."""
    xdg = os.environ.get("XDG_RUNTIME_DIR")
    if xdg:
        return xdg
    return (_private_dir(os.path.join(tempfile.gettempdir(), f"audio-mixer-{os.getuid()}"))
            or _private_dir(os.path.join(os.path.expanduser("~"), ".cache", "audio-mixer", "run"))
            or tempfile.mkdtemp(prefix="audio-mixer-"))


# --------------------------------------------------------------------------- sliders and the mouse wheel
NOFILE_UNITS = ("pipewire", "pipewire-pulse")


def _nofile_files(base=None):
    base = base or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"),
                                "systemd", "user")
    return [os.path.join(base, f"{unit}.service.d", "nofile.conf") for unit in NOFILE_UNITS]


def nofile_raised(base=None):
    """True once the drop-ins exist (running servers keep their old limit until the next login)."""
    return all(os.path.exists(p) for p in _nofile_files(base))


def raise_nofile(base=None, limit=65536):
    """Write systemd user drop-ins that let PipeWire open more files. Returns the files written.
    Nothing is restarted: the new limit applies the next time the services start (the next login)."""
    done = []
    for path in _nofile_files(base):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f"# written by Audio Mixer: PipeWire runs out of open files with many routes\n"
                    f"[Service]\nLimitNOFILE={int(limit)}\n")
        done.append(path)
    return done


ACCENT = (0.208, 0.682, 0.961)      # the theme's accent for cairo drawing; App.apply_theme keeps it current


def ink(widget):
    """(r, g, b) of the widget's text colour, so cairo drawings read on light and dark themes."""
    try:
        c = widget.get_color()                      # GTK 4.10+
        return c.red, c.green, c.blue
    except Exception:
        return 1.0, 1.0, 1.0


def quiet_wheel(scale):
    """The mouse wheel scrolls the page, not a slider it happens to pass over: scrolling through the
    mixes or a settings list used to change every level and setting under the pointer on the way.
    (No GTK import here: the slider's own scroll controller is found by its type name.)"""
    ctrls = scale.observe_controllers()
    for i in range(ctrls.get_n_items()):
        c = ctrls.get_item(i)
        if type(c).__name__ == "EventControllerScroll":
            c.set_propagation_phase(type(c.get_propagation_phase())(0))      # PropagationPhase.NONE
    return scale


# --------------------------------------------------------------------------- deck clock key
def clock_text(fmt=None, now=None):
    """The time on a deck clock key: "18:05", or "6:05 PM" when the key's format is "12". AM/PM is written out
    here because strftime's %p is empty in many locales."""
    t = now or time.localtime()
    if fmt == "12":
        return f"{t.tm_hour % 12 or 12}:{t.tm_min:02d} {'AM' if t.tm_hour < 12 else 'PM'}"
    return f"{t.tm_hour:02d}:{t.tm_min:02d}"


# --------------------------------------------------------------------------- deck keys on every page
# deck["pinned"] holds the keys that show on every page, by slot ("row,col"), next to each page's own
# keys. A pinned key covers whatever a page has in that slot; the covered key is kept and shows again
# when the pin is removed.
def deck_pinned(deck):
    """The deck's every-page keys (made, or repaired, when the stored value isn't usable)."""
    p = deck.get("pinned")
    if not isinstance(p, dict):
        p = deck["pinned"] = {}
    for pos in [k for k, v in p.items() if not isinstance(v, dict) or not isinstance(k, str)]:
        del p[pos]
    return p


def deck_key(deck, page, pos):
    """The key showing in a slot of a page: the every-page key there, else the page's own."""
    return deck_pinned(deck).get(pos) or deck["pages"][page]["keys"].get(pos)


def deck_set_key(deck, page, pos, key):
    """Store (or with None, empty) the key showing in a slot: an every-page key stays one."""
    pinned = deck_pinned(deck)
    keys = pinned if pos in pinned else deck["pages"][page]["keys"]
    if key:
        keys[pos] = key
    else:
        keys.pop(pos, None)


def deck_pin(deck, page, pos, on, slots=()):
    """Put the key in a slot on every page, or back on this page only. Taking it off every page puts it
    on `page`; a key of that page it was covering moves to the first free slot in `slots` (all the
    deck's slots, in order), so nothing is lost. False when there is no key to (un)pin."""
    pinned, keys = deck_pinned(deck), deck["pages"][page]["keys"]
    if on:
        if pos in pinned or pos not in keys:
            return False
        pinned[pos] = keys.pop(pos)
        return True
    if pos not in pinned:
        return False
    key, covered = pinned.pop(pos), keys.get(pos)
    keys[pos] = key
    free = next((s for s in slots if s not in keys and s not in pinned), None)
    if covered is not None and free is not None:
        keys[free] = covered
    return True


def deck_move_key(deck, sp, spos, dp, dpos):
    """Move the key showing in a slot; if the destination shows a key too, the two swap places. An
    every-page key moves on every page (its page number doesn't matter); it only swaps with another
    every-page key or an empty slot, and a page's key can't be dropped onto an every-page key."""
    pages, pinned = deck["pages"], deck_pinned(deck)
    if not (0 <= sp < len(pages) and 0 <= dp < len(pages)) or (sp, spos) == (dp, dpos):
        return False
    if spos in pinned:
        if dpos in pinned:
            pinned[spos], pinned[dpos] = pinned[dpos], pinned[spos]
        else:
            pinned[dpos] = pinned.pop(spos)
        return True
    if dpos in pinned:
        return False
    src, dst = pages[sp]["keys"], pages[dp]["keys"]
    a = src.pop(spos, None)
    if a is None:
        return False
    b = dst.pop(dpos, None)
    dst[dpos] = a
    if b is not None:
        src[spos] = b
    return True


# --------------------------------------------------------------------------- deck keys that run commands
def _deck_keys(cfg):
    deck = cfg.get("deck") if isinstance(cfg, dict) else None
    if not isinstance(deck, dict):
        return
    if isinstance(deck.get("pinned"), dict):     # the keys on every page
        yield from ((deck["pinned"], k) for k in list(deck["pinned"]))
    pages = deck.get("pages") if isinstance(deck.get("pages"), list) else []
    for page in pages:
        keys = page.get("keys") if isinstance(page, dict) else None
        if isinstance(keys, dict):
            yield from ((keys, k) for k in list(keys))
    old = deck.get("keys")                       # the older single-grid layout
    if isinstance(old, list):
        yield from ((old, i) for i in range(len(old)))


def deck_commands(cfg):
    """The shell commands that deck keys in a configuration would run, in deck order. An imported
    configuration is shown these before it is loaded: a key can carry any label and picture, so the
    command behind it isn't visible on the deck."""
    out = []
    for holder, k in _deck_keys(cfg):
        key = holder[k]
        if isinstance(key, dict) and key.get("action") == "command" and key.get("command"):
            out.append(str(key["command"]))
    return out


def strip_deck_commands(cfg):
    """Empty every deck key that runs a command. Returns how many were removed."""
    n = 0
    for holder, k in _deck_keys(cfg):
        key = holder[k]
        if isinstance(key, dict) and key.get("action") == "command":
            if isinstance(holder, dict):
                del holder[k]
            else:
                holder[k] = None
            n += 1
    return n


# --------------------------------------------------------------------------- window flags without KWin
def wmctrl_commands(caption, skip_taskbar=None, keep_above=None):
    """wmctrl commands that set these flags on the window titled caption (X11 desktops other than KDE)."""
    out = []
    if keep_above is not None:
        out.append(["wmctrl", "-F", "-r", caption, "-b", ("add" if keep_above else "remove") + ",above"])
    if skip_taskbar is not None:
        out.append(["wmctrl", "-F", "-r", caption, "-b",
                    ("add" if skip_taskbar else "remove") + ",skip_taskbar,skip_pager"])
    return out


def on_x11():
    return bool(os.environ.get("DISPLAY")) and os.environ.get("XDG_SESSION_TYPE", "x11") != "wayland"


# --------------------------------------------------------------------------- distros
_INSTALL = {"arch": "sudo pacman -S {}", "debian": "sudo apt install {}", "fedora": "sudo dnf install {}",
            "suse": "sudo zypper install {}"}


def distro_family(os_release="/etc/os-release"):
    """'arch', 'debian', 'fedora', 'suse', or None, from /etc/os-release (ID and ID_LIKE)."""
    try:
        with open(os_release, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    ids = []
    for key in ("ID", "ID_LIKE"):
        m = re.search(rf"^{key}=\"?([^\"\n]*)\"?$", text, re.M)
        if m:
            ids += m.group(1).lower().split()
    for i in ids:
        if i in ("arch", "manjaro", "endeavouros", "cachyos", "garuda"):
            return "arch"
        if i in ("debian", "ubuntu", "linuxmint", "pop", "elementary", "zorin"):
            return "debian"
        if i in ("fedora", "rhel", "centos", "nobara", "almalinux", "rocky"):
            return "fedora"
        if i.startswith("opensuse") or i in ("suse", "sles"):
            return "suse"
    return None


def install_hint(packages, family=None):
    """The command that installs packages on this distro, e.g. packages={"arch": "libpulse",
    "debian": "pulseaudio-utils", ...}. Falls back to naming the packages for every known distro."""
    fam = family if family is not None else distro_family()
    if fam in packages and fam in _INSTALL:
        return _INSTALL[fam].format(packages[fam])
    return "; ".join(f"{_INSTALL[f].format(p)}  ({f})" for f, p in packages.items() if f in _INSTALL)

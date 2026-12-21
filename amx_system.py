"""Small system helpers that need no GTK, so the tests can import them: the per-user runtime folder, window
flags without KWin, and install hints per distro."""
import os
import re
import stat
import tempfile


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


# --------------------------------------------------------------------------- deck keys that run commands
def _deck_keys(cfg):
    deck = cfg.get("deck") if isinstance(cfg, dict) else None
    if not isinstance(deck, dict):
        return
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

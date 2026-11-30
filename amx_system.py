"""Small system helpers that need no GTK, so the tests can import them: the per-user runtime folder, this
computer's LAN addresses, the Host-header check for the local web servers, and install hints per distro."""
import ipaddress
import os
import re
import socket
import stat
import subprocess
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


# --------------------------------------------------------------------------- network
def lan_ips():
    """This computer's IPv4 addresses other than loopback, best guess first."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))            # no packet is sent; this only picks the outgoing interface
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:                                      # every interface (iproute2; skipped where it's missing)
        r = subprocess.run(["ip", "-o", "-4", "addr", "show"], capture_output=True, text=True, timeout=2)
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4 and parts[1] != "lo":
                ips.append(parts[3].split("/")[0])
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.append(info[4][0])
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(ips) if not ip.startswith("127.")]


def host_ok(host_header, lan, names=()):
    """Whether a request's Host header names this computer. Loopback always; with LAN access on, also a
    private or link-local IP address, and the names in `names` (e.g. the hostname and hostname.local).
    Any other name is refused: a web page could otherwise point its own domain at this computer
    (DNS rebinding) and drive the server from the browser."""
    h = (host_header or "").strip().lower()
    if h.startswith("["):                     # [::1]:8787
        h = h[1:].split("]", 1)[0]
    elif h.count(":") == 1:
        h = h.rsplit(":", 1)[0]
    if h in ("localhost", "127.0.0.1", "::1"):
        return True
    if not lan:
        return False
    if h in {n.lower() for n in names if n}:
        return True
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_private or ip.is_link_local or ip.is_loopback


def this_host_names():
    """The names a phone may use for this computer: its hostname, and hostname.local (mDNS)."""
    n = socket.gethostname()
    return (n, f"{n}.local") if n else ()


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

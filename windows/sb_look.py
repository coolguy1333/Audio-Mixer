"""The Windows 11 look: the user's accent colours and light/dark mode from the registry, and the
window's dark title bar and Mica backdrop through DWM.

Everything here fails quietly: on Windows 10, on other systems (the phone page, tests) or with an
unexpected pywebview, the page simply keeps a solid background and the default accent.
"""
import ctypes
import sys

PERSONALIZE = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
ACCENT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"
DWM = r"Software\Microsoft\Windows\DWM"

# DwmSetWindowAttribute ids
DWMWA_USE_IMMERSIVE_DARK_MODE = 20           # 19 before Windows 10 20H1 (build 18985)
DWMWA_SYSTEMBACKDROP_TYPE = 38               # Windows 11 22H2+ (build 22621)
DWMWA_MICA_EFFECT = 1029                     # Windows 11 21H2 (build 22000), undocumented
DWMSBT_NONE, DWMSBT_MAINWINDOW = 1, 2        # MAINWINDOW = Mica

# Solid backgrounds behind the page while it loads (and whenever Mica is off).
BACKGROUND = {"classic": "#1d1d1f", "dark": "#202020", "light": "#f3f3f3"}


def _hex(r, g, b):
    return f"#{r:02x}{g:02x}{b:02x}"


def parse_palette(blob):
    """Explorer's AccentPalette (8 RGBA entries: light 3..1, base, dark 1..3, unused) -> the shades
    Windows 11 apps use: Light 2 on dark backgrounds, Dark 1 on light ones."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < 28:
        return None
    rgb = [_hex(*blob[i * 4:i * 4 + 3]) for i in range(7)]
    return {"base": rgb[3], "dark": rgb[1], "light": rgb[4]}


def parse_abgr(value):
    """DWM's AccentColor (0xAABBGGRR) -> '#rrggbb'."""
    if not isinstance(value, int):
        return None
    return _hex(value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF)


def _reg(path, name):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
        return winreg.QueryValueEx(k, name)[0]


def accent():
    """{'base', 'dark', 'light'} accent shades, or None (not Windows, or nothing set)."""
    if sys.platform != "win32":
        return None
    try:
        p = parse_palette(_reg(ACCENT, "AccentPalette"))
        if p:
            return p
    except OSError:
        pass
    try:
        c = parse_abgr(_reg(DWM, "AccentColor"))
        return {"base": c, "dark": c, "light": c} if c else None
    except OSError:
        return None


def light_mode():
    """True when Windows apps use light mode (False on other systems)."""
    if sys.platform != "win32":
        return False
    try:
        return bool(_reg(PERSONALIZE, "AppsUseLightTheme"))
    except OSError:
        return False


def transparency():
    """Windows' "Transparency effects" setting (Settings > Personalization > Colors). Mica needs it:
    with it off, Windows draws a plain colour instead. Missing means on (Windows' default)."""
    if sys.platform != "win32":
        return False
    try:
        return bool(_reg(PERSONALIZE, "EnableTransparency"))
    except OSError:
        return True


def build():
    try:
        return sys.getwindowsversion().build if sys.platform == "win32" else 0
    except AttributeError:
        return 0


def mica_supported():
    return build() >= 22000


def background(look, light):
    return BACKGROUND["classic"] if look == "classic" else BACKGROUND["light" if light else "dark"]


def _dwm_set(hwnd, attr, value):
    v = ctypes.c_int(value)
    return ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(v), 4)


def _extend_frame(hwnd, whole):
    class MARGINS(ctypes.Structure):
        _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]
    m = MARGINS(-1, -1, -1, -1) if whole else MARGINS(0, 0, 0, 0)
    ctypes.windll.dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(m))


def style_window(form, look, light, mica):
    """Title bar colour and backdrop for a pywebview (WinForms + WebView2) window. Runs on the
    window's UI thread. Mica needs the page, the WebView2 control and the form to be see-through,
    with DWM's frame extended over the whole window, so the backdrop shows behind the page."""
    if sys.platform != "win32" or form is None:
        return False
    try:
        from System import Func, Type                   # pythonnet, which pywebview's WinForms backend uses
        from System.Drawing import Color, ColorTranslator
    except Exception:
        return False
    b = build()
    dark = look == "classic" or not light
    mica = bool(mica) and look != "classic" and b >= 22000

    def apply():
        try:
            hwnd = form.Handle.ToInt64()                    # on the UI thread, like every other form access
            _dwm_set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE if b >= 18985 else 19, 1 if dark else 0)
            if b >= 22621:
                _dwm_set(hwnd, DWMWA_SYSTEMBACKDROP_TYPE, DWMSBT_MAINWINDOW if mica else DWMSBT_NONE)
            elif b >= 22000:
                _dwm_set(hwnd, DWMWA_MICA_EFFECT, 1 if mica else 0)
            _extend_frame(hwnd, mica)
            solid = ColorTranslator.FromHtml(background(look, light))
            form.BackColor = Color.Black if mica else solid       # black = "show the backdrop" once extended
            wv = getattr(form, "webview", None)
            if wv is not None:
                wv.DefaultBackgroundColor = Color.Transparent if mica else solid
        except Exception:
            import traceback
            traceback.print_exc()
        return None

    try:
        if form.InvokeRequired:
            form.Invoke(Func[Type](apply))
        else:
            apply()
        return True
    except Exception:
        return False

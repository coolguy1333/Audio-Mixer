"""Themes and accent colours for the mixer window.

Pure Python (no GTK import) so it can be unit-tested: it only knows palettes and turns a CSS
template with `$token` placeholders into the final stylesheet. audio_mixer.py applies the result.

A theme is one variant (dark or light) of a *family*, most of them modelled on a desktop
environment's own look, so the mixer can sit next to native apps without standing out.
"""
import os
import re
import string
import sys

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_THEME = "amx"
AUTO = "auto"          # pick the family from the running desktop, the variant from its dark/light setting
SYSTEM = "system"      # accent: the desktop's accent colour (libadwaita 1.6+), else the theme's own


def valid_hex(c):
    """True for a '#rrggbb' string. Anything else from the config is ignored: it ends up in CSS."""
    return isinstance(c, str) and bool(HEX_RE.match(c))


def hex_rgb(c):
    """'#rrggbb' -> (r, g, b) floats in 0..1."""
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))


def rgb_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in rgb)


def mix(a, b, t):
    """Blend hex colour a toward b by t (0 = a, 1 = b)."""
    ra, rb = hex_rgb(a), hex_rgb(b)
    return rgb_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def rgba(c, alpha):
    r, g, b = (round(v * 255) for v in hex_rgb(c))
    return f"rgba({r},{g},{b},{alpha:g})"


def luminance(c):
    def lin(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in hex_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def on_color(c):
    """Readable text colour on a background of colour c."""
    return "#000000" if luminance(c) > 0.4 else "#ffffff"


# Accent presets offered in Settings (the libadwaita set plus the mixer's own sky blue).
ACCENTS = [
    ("Sky", "#35aef5"), ("Blue", "#3584e4"), ("Teal", "#2190a4"), ("Green", "#3a944a"),
    ("Yellow", "#c88800"), ("Orange", "#ed5b00"), ("Red", "#e62d42"), ("Pink", "#d56199"),
    ("Purple", "#9141ac"), ("Slate", "#6f8396"),
]

# family id -> (label, desktop it comes from)
FAMILIES = {
    "amx": ("Audio Mixer", "The mixer's own studio look"),
    "adwaita": ("Adwaita", "GNOME"),
    "breeze": ("Breeze", "KDE Plasma"),
    "yaru": ("Yaru", "Ubuntu"),
    "mint": ("Mint-Y", "Cinnamon / Linux Mint"),
    "greybird": ("Greybird", "Xfce"),
    "elementary": ("elementary", "Pantheon"),
    "cosmic": ("COSMIC", "Pop!_OS"),
    "windows": ("Windows 11", "Windows"),
    "macos": ("macOS", "macOS"),
}


def _theme(family, scheme, *, bg, sidebar, view, cell, fg, accent, **over):
    """Derive a full palette from a handful of base colours; `over` pins any token exactly."""
    dark = scheme == "dark"
    ink = "#ffffff" if dark else "#000000"           # what hover/pressed overlays are made of
    t = {
        "family": family, "scheme": scheme, "accent": accent,
        "bg": bg, "fg": fg, "view": view, "sidebar": sidebar,
        "headerbar": bg, "popover": mix(view, cell, 0.5) if dark else view,
        "cell": cell, "cell_hover": mix(cell, ink, 0.05),
        "cell_empty": mix(cell, bg, 0.5), "cell_empty_hover": mix(cell, ink, 0.03),
        "tile": mix(cell, ink, 0.07), "tile_hover": mix(cell, ink, 0.13),
        "hover": rgba(ink, 0.05), "checked": rgba(ink, 0.09 if dark else 0.07),
        # The deck stays a dark piece of hardware in every theme: its keys are drawn dark.
        "deck_top": "#232326", "deck_bottom": "#141416", "deck_border": "#2c2c30", "deck_brand": "#55565c",
        "popout": mix(bg, "#000000", 0.45) if dark else mix(bg, "#000000", 0.04),
        "rack_top": mix(cell, ink, 0.03), "rack_bottom": cell, "rack_border": mix(cell, ink, 0.1),
        "danger": "#ff6b6b" if dark else "#e01b24",
        "adw": True,     # also restyle libadwaita's own widgets (window, sidebar, cards, popovers)
    }
    t.update(over)
    return t


THEMES = {
    # The original look: libadwaita dark with the mixer's charcoal panels.
    "amx": _theme("amx", "dark", bg="#242424", sidebar="#1a1a1a", view="#1e1e1e", cell="#2b2b2b",
                  fg="#ffffff", accent="#35aef5",
                  cell_hover="#313131", cell_empty="#262626", cell_empty_hover="#303030",
                  tile="#3a3a3a", tile_hover="#454545", popout="#111113",
                  rack_top="#2e2e33", rack_bottom="#232327", rack_border="#3a3a40", adw=False),
    "adwaita-dark": _theme("adwaita", "dark", bg="#222226", sidebar="#2e2e32", view="#1d1d20",
                           cell="#343438", fg="#ffffff", accent="#3584e4"),
    "adwaita-light": _theme("adwaita", "light", bg="#fafafb", sidebar="#ebebed", view="#ffffff",
                            cell="#ffffff", fg="#323233", accent="#3584e4", tile="#e8e8eb", tile_hover="#dcdce0"),
    "breeze-dark": _theme("breeze", "dark", bg="#202326", sidebar="#1b1e20", view="#141618",
                          cell="#292c30", fg="#fcfcfc", accent="#3daee9"),
    "breeze-light": _theme("breeze", "light", bg="#eff0f1", sidebar="#e3e5e7", view="#ffffff",
                           cell="#ffffff", fg="#232629", accent="#3daee9", tile="#e3e5e7", tile_hover="#d6d9dc"),
    "yaru-dark": _theme("yaru", "dark", bg="#2c2c2c", sidebar="#303030", view="#282828",
                        cell="#363636", fg="#f7f7f7", accent="#e95420"),
    "yaru-light": _theme("yaru", "light", bg="#fafafa", sidebar="#f0f0f0", view="#ffffff",
                         cell="#ffffff", fg="#3d3d3d", accent="#e95420", tile="#ebebeb", tile_hover="#dedede"),
    "mint-dark": _theme("mint", "dark", bg="#383838", sidebar="#2f2f2f", view="#404040",
                        cell="#424242", fg="#dadada", accent="#35a854"),
    "mint-light": _theme("mint", "light", bg="#f0f0f0", sidebar="#e4e4e4", view="#ffffff",
                         cell="#ffffff", fg="#303030", accent="#35a854", tile="#e6e6e6", tile_hover="#d9d9d9"),
    "greybird-dark": _theme("greybird", "dark", bg="#3b3e3f", sidebar="#333637", view="#393f3f",
                            cell="#45494a", fg="#f0f0f0", accent="#398ee7"),
    "greybird-light": _theme("greybird", "light", bg="#d8d8d8", sidebar="#cecece", view="#fcfcfc",
                             cell="#fcfcfc", fg="#3c3c3c", accent="#398ee7", tile="#e4e4e4", tile_hover="#d4d4d4"),
    "elementary-dark": _theme("elementary", "dark", bg="#333333", sidebar="#2b2b2b", view="#262626",
                              cell="#3c3c3c", fg="#fafafa", accent="#3689e6"),
    "elementary-light": _theme("elementary", "light", bg="#fafafa", sidebar="#f2f2f2", view="#ffffff",
                               cell="#ffffff", fg="#333333", accent="#3689e6", tile="#ebebeb", tile_hover="#dedede"),
    "cosmic-dark": _theme("cosmic", "dark", bg="#1b1b1b", sidebar="#272727", view="#1b1b1b",
                          cell="#2e2e2e", fg="#e4e4e4", accent="#63d0df"),
    "cosmic-light": _theme("cosmic", "light", bg="#f2f2f2", sidebar="#e5e5e5", view="#ffffff",
                           cell="#ffffff", fg="#262626", accent="#00838f", tile="#e6e6e6", tile_hover="#d9d9d9"),
    "windows-dark": _theme("windows", "dark", bg="#202020", sidebar="#1c1c1c", view="#1c1c1c",
                           cell="#2b2b2b", fg="#ffffff", accent="#4cc2ff"),
    "windows-light": _theme("windows", "light", bg="#f3f3f3", sidebar="#eeeeee", view="#ffffff",
                            cell="#fbfbfb", fg="#1b1b1b", accent="#005fb8", tile="#e9e9e9", tile_hover="#dddddd"),
    "macos-dark": _theme("macos", "dark", bg="#1e1e1e", sidebar="#2a2a2c", view="#1e1e1e",
                         cell="#2c2c2e", fg="#dfdfdf", accent="#0a84ff"),
    "macos-light": _theme("macos", "light", bg="#f5f5f7", sidebar="#e8e8ea", view="#ffffff",
                          cell="#ffffff", fg="#1d1d1f", accent="#007aff", tile="#e8e8ea", tile_hover="#dcdcde"),
}


def theme_label(tid):
    t = THEMES[tid]
    name, desk = FAMILIES[t["family"]]
    if t["family"] == "amx":
        return f"{name} (classic)"
    return f"{name} {t['scheme'].title()} — {desk}"


def desktop_family(env=None, platform=None):
    """The theme family that matches the running desktop, or the mixer's own look if unknown."""
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    if platform.startswith("win"):
        return "windows"
    if platform == "darwin":
        return "macos"
    desk = ":".join(env.get(k, "") for k in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP",
                                              "DESKTOP_SESSION")).lower()
    for key, fam in (("ubuntu", "yaru"), ("kde", "breeze"), ("plasma", "breeze"), ("cinnamon", "mint"),
                     ("xfce", "greybird"), ("pantheon", "elementary"), ("cosmic", "cosmic"),
                     ("pop", "cosmic"), ("gnome", "adwaita"), ("budgie", "adwaita"), ("unity", "yaru")):
        if key in desk:
            return fam
    return DEFAULT_THEME


def resolve(theme_id, prefer_dark=True, env=None, platform=None):
    """Theme setting from the config -> a concrete key of THEMES."""
    if theme_id in THEMES:
        return theme_id
    if theme_id == AUTO:
        fam = desktop_family(env, platform)
        if fam == "amx":
            return "amx"
        want = f"{fam}-{'dark' if prefer_dark else 'light'}"
        return want if want in THEMES else f"{fam}-dark"
    return DEFAULT_THEME


def accent_for(theme, accent, system_accent=None):
    """The accent colour to use: a chosen '#rrggbb', the desktop's, or the theme's own."""
    if accent == SYSTEM and valid_hex(system_accent):
        return system_accent
    if valid_hex(accent):
        return accent.lower()
    return theme["accent"]


def tokens(theme, accent):
    """All $placeholders for the CSS template."""
    t = {k: v for k, v in theme.items() if isinstance(v, str)}
    dark = theme["scheme"] == "dark"
    # Accent used as text/lines on the background: nudge it toward readable when it's too close.
    lum = luminance(accent)
    text = mix(accent, "#ffffff", 0.35) if dark and lum < 0.12 else \
        mix(accent, "#000000", 0.3) if not dark and lum > 0.45 else accent
    t.update(accent=accent, accent_text=text, accent_fg=on_color(accent),
             accent_soft=rgba(accent, 0.28), accent_faint=rgba(accent, 0.15))
    return t


ADW_COLORS = (("accent_color", "accent_text"), ("accent_bg_color", "accent"), ("accent_fg_color", "accent_fg"),
              ("window_bg_color", "bg"), ("window_fg_color", "fg"), ("view_bg_color", "view"),
              ("view_fg_color", "fg"), ("headerbar_bg_color", "headerbar"), ("headerbar_fg_color", "fg"),
              ("sidebar_bg_color", "sidebar"), ("sidebar_fg_color", "fg"), ("card_bg_color", "cell"),
              ("card_fg_color", "fg"), ("popover_bg_color", "popover"), ("popover_fg_color", "fg"),
              ("dialog_bg_color", "popover"), ("dialog_fg_color", "fg"))


def adw_css(theme, tok, css_vars):
    """libadwaita overrides: named colours (all versions) and CSS variables (libadwaita 1.6+)."""
    pairs = ADW_COLORS if theme.get("adw", True) else ADW_COLORS[:3]   # classic: only the accent
    out = "".join(f"@define-color {name} {tok[key]};\n" for name, key in pairs)
    if css_vars:
        out += ":root {" + "".join(f" --{name[:-6].replace('_', '-')}-color: {tok[key]};"
                                   for name, key in pairs) + " }\n"
    return out


def render(template, theme_id=DEFAULT_THEME, accent=None, *, prefer_dark=True, system_accent=None,
           css_vars=False, env=None, platform=None):
    """-> (css text, resolved theme id, accent hex)."""
    tid = resolve(theme_id, prefer_dark, env, platform)
    theme = THEMES[tid]
    acc = accent_for(theme, accent, system_accent)
    tok = tokens(theme, acc)
    # The classic look with no accent chosen leaves libadwaita's widgets exactly as they were (on
    # libadwaita 1.6+ they then keep following the desktop's accent by themselves).
    untouched = not theme.get("adw", True) and not valid_hex(accent) and \
        not (accent == SYSTEM and valid_hex(system_accent))
    css = ("" if untouched else adw_css(theme, tok, css_vars)) + string.Template(template).safe_substitute(tok)
    return css, tid, acc

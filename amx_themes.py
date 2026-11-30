"""Themes and accent colors for the mixer window.

Pure Python (no GTK import) so it can be unit-tested: it only knows palettes and turns a CSS
template with `$token` placeholders into the final stylesheet. audio_mixer.py applies the result.

A theme is one variant (dark or light) of a *family*, most of them modeled on a desktop
environment's own look, so the mixer can sit next to native apps without standing out.
"""
import os
import re
import string
import sys

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULT_THEME = "amx"
AUTO = "auto"          # pick the family from the running desktop, the variant from its dark/light setting
SYSTEM = "system"      # accent: the desktop's accent color (libadwaita 1.6+), else the theme's own


def valid_hex(c):
    """True for a '#rrggbb' string. Anything else from the config is ignored: it ends up in CSS."""
    return isinstance(c, str) and bool(HEX_RE.match(c))


def hex_rgb(c):
    """'#rrggbb' -> (r, g, b) floats in 0..1."""
    return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))


def rgb_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(v * 255))):02x}" for v in rgb)


def mix(a, b, t):
    """Blend hex color a toward b by t (0 = a, 1 = b)."""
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
    """Readable text color on a background of color c."""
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
    "material": ("Material You", "Android / Google"),
}

def _shape(radius, tile, nav, rack, *, button=None, nav_checked=None, card=None, lists=None, extra=""):
    """A family's shapes: corner radii plus a few rules for buttons, the sidebar and cards.
    Rule text may use $tokens (accent, border, ...); they are filled in with the colors."""
    css = ""
    if button:
        css += ("button.suggested-action, button.destructive-action, button.pill,\n"
                f"button.text-button:not(.flat) {{ border-radius: {button}; }}\n")
    if nav_checked:
        css += f".navbtn:checked {{ {nav_checked} }}\n"
    if card:
        css += f".cell, .mixhead, .rack-unit {{ {card} }}\n"
    if lists:                                     # libadwaita's boxed lists (the Settings groups)
        css += (f"list.boxed-list {{ border-radius: {lists}; }}\n"
                f"list.boxed-list > row:first-child {{ border-top-left-radius: {lists}; "
                f"border-top-right-radius: {lists}; }}\n"
                f"list.boxed-list > row:last-child {{ border-bottom-left-radius: {lists}; "
                f"border-bottom-right-radius: {lists}; }}\n")
    return dict(radius=radius, tile_radius=tile, nav_radius=nav, rack_radius=rack, extra_css=css + extra)


# Each desktop's shapes, approximated. The classic look ("amx") keeps the template's own.
SHAPES = {
    # GNOME: 12px cards, plain gray selection in the sidebar (no bar).
    "adwaita": _shape("12px", "12px", "6px", "12px", nav_checked="box-shadow: none;"),
    # KDE Plasma: small, crisp corners, outlined cards, selection tinted and outlined in the accent.
    "breeze": _shape("4px", "4px", "3px", "4px", button="3px", lists="4px",
                     nav_checked="background: $accent_faint; box-shadow: inset 0 0 0 1px $accent;",
                     card="box-shadow: inset 0 0 0 1px $border;"),
    # Ubuntu: medium corners, accent-tinted selection.
    "yaru": _shape("8px", "8px", "6px", "8px", button="6px", lists="8px",
                   nav_checked="background: $accent_faint; box-shadow: none;"),
    # Cinnamon: modest corners, selection filled with the accent.
    "mint": _shape("4px", "6px", "4px", "6px", button="4px", lists="6px",
                   nav_checked="background: $accent; color: $accent_fg; box-shadow: none;"),
    # Xfce: almost square, bordered, with Greybird's glossy accent gradient on the selection.
    "greybird": _shape("3px", "3px", "2px", "3px", button="3px", lists="3px",
                       nav_checked="background: linear-gradient(180deg, $accent_hi, $accent); color: $accent_fg; "
                                   "box-shadow: inset 0 0 0 1px $accent_lo;",
                       card="box-shadow: inset 0 0 0 1px $border;"),
    # Pantheon: soft cards that float on a light shadow.
    "elementary": _shape("8px", "10px", "6px", "8px", button="6px", lists="8px",
                         nav_checked="box-shadow: none;",
                         card="box-shadow: 0 1px 3px rgba(0,0,0,0.18), 0 0 0 1px $border;",
                         extra="button.suggested-action { box-shadow: 0 1px 2px rgba(0,0,0,0.25); }\n"),
    # COSMIC: generously rounded, pill buttons, accent-colored selection text.
    "cosmic": _shape("12px", "12px", "12px", "12px", button="999px", lists="12px",
                     nav_checked="background: $accent_faint; color: $accent_text; box-shadow: none;"),
    # Windows 11: 8px cards with a hairline border, 4px buttons, a short accent bar on the selection.
    "windows": _shape("8px", "8px", "4px", "8px", button="4px", lists="8px",
                      nav_checked="background: $checked; box-shadow: inset 3px 0 0 $accent;",
                      card="box-shadow: inset 0 0 0 1px $border;"),
    # macOS: soft 10px cards, rounded-rectangle sidebar selection, 6px buttons.
    "macos": _shape("10px", "10px", "6px", "10px", button="6px", lists="10px",
                    nav_checked="background: $checked; box-shadow: none;",
                    card="box-shadow: 0 0 0 1px $border;"),
    # Material 3: big rounded cards, pill-shaped navigation and buttons.
    "material": _shape("16px", "16px", "999px", "16px", button="999px", lists="16px",
                       nav_checked="background: $accent_faint; box-shadow: none;"),
}


# Title-bar window buttons per desktop: (CSS, button layout). A layout of None keeps the
# desktop's own order and side; "close,minimize,maximize:" puts them on the left like macOS.
_CTL = "windowcontrols > button"
CONTROLS = {
    "breeze": (f"{_CTL} > image {{ background-color: transparent; }}\n"
               f"{_CTL}:hover > image {{ background-color: $checked; }}\n"
               f"{_CTL}.close:hover > image {{ background-color: #da4453; color: #ffffff; }}\n", None),
    "yaru": (f"{_CTL}.close > image {{ background-color: $checked; }}\n"
             f"{_CTL}.close:hover > image {{ background-color: $accent; color: $accent_fg; }}\n", None),
    "mint": (f"{_CTL} > image {{ background-color: transparent; }}\n"
             f"{_CTL}:hover > image {{ background-color: $checked; }}\n"
             f"{_CTL}.close:hover > image {{ background-color: $accent; color: $accent_fg; }}\n", None),
    "greybird": (f"{_CTL} > image {{ border-radius: 3px; background-color: transparent; }}\n"
                 f"{_CTL}:hover > image {{ background-color: $checked; box-shadow: inset 0 0 0 1px $border; }}\n"
                 f"{_CTL}.close:hover > image {{ background-color: #c0392b; color: #ffffff; }}\n", None),
    "elementary": (f"{_CTL} > image {{ background-color: transparent; }}\n"
                   f"{_CTL}:hover > image {{ background-color: $hover; }}\n", None),
    "cosmic": (f"{_CTL} > image {{ background-color: $checked; }}\n"
               f"{_CTL}:hover > image {{ background-color: $accent_faint; color: $accent_text; }}\n", None),
    # Windows 11: wide square buttons flush with the top edge; close turns red.
    "windows": (f"{_CTL} {{ border-radius: 0; min-width: 46px; min-height: 32px; margin: 0; padding: 0; }}\n"
                f"{_CTL} > image {{ background-color: transparent; }}\n"
                f"{_CTL}:hover {{ background-color: $hover; }}\n"
                f"{_CTL}.close:hover {{ background-color: #c42b1c; color: #ffffff; }}\n"
                "windowcontrols { margin: 0; }\n", ":minimize,maximize,close"),
    # macOS: red / yellow / green "traffic lights" on the left; symbols show on hover.
    "macos": (f"{_CTL} {{ min-width: 20px; min-height: 20px; margin: 0 1px; padding: 0; }}\n"
              f"{_CTL} > image {{ min-width: 12px; min-height: 12px; padding: 0; -gtk-icon-size: 10px; "
              f"color: transparent; box-shadow: inset 0 0 0 1px rgba(0,0,0,0.12); }}\n"
              f"{_CTL}.close > image {{ background-color: #ff5f57; }}\n"
              f"{_CTL}.minimize > image {{ background-color: #febc2e; }}\n"
              f"{_CTL}.maximize > image {{ background-color: #28c840; }}\n"
              f"windowcontrols:hover > button > image {{ color: rgba(0,0,0,0.55); }}\n"
              f"{_CTL}:hover, {_CTL}:active {{ background-color: transparent; }}\n", "close,minimize,maximize:"),
    "material": (f"{_CTL}:hover > image {{ background-color: $accent_faint; }}\n", None),
}


# Title bar per desktop: height, the window-button icon set (assets/icons/.../amx-tb-<set>-*), and
# the title text. Desktops not listed keep libadwaita's title bar.
TITLEBAR = {
    "windows": dict(height=32, icons="win", title="font-size: 12px; font-weight: normal;"),
    "macos": dict(height=38, icons="mac", title="font-size: 13px; font-weight: 600;"),
    "breeze": dict(height=36, icons="breeze", title="font-size: 13px; font-weight: normal;"),
    "greybird": dict(height=32, icons="greybird", title="font-size: 12px; font-weight: bold;"),
    "elementary": dict(height=48, icons="elementary", title="font-weight: bold;"),
    "mint": dict(height=40, title="font-weight: bold;"),
    "cosmic": dict(height=40, title="font-size: 14px; font-weight: 600;"),
    "material": dict(height=56, title="font-size: 18px; font-weight: 500;"),
}


# Each desktop's interface font, then close stand-ins. Fonts that aren't installed are skipped,
# and the system font is the last resort, so a missing font never breaks anything.
FONTS = {
    "adwaita": ["Adwaita Sans", "Cantarell", "Inter"],
    "breeze": ["Noto Sans"],
    "yaru": ["Ubuntu Sans", "Ubuntu"],
    "mint": ["Ubuntu", "Ubuntu Sans", "Noto Sans"],
    "greybird": ["Noto Sans", "DejaVu Sans"],
    "elementary": ["Inter", "Open Sans"],
    "cosmic": ["Open Sans", "Fira Sans"],
    "windows": ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI", "Selawik", "Open Sans"],
    "macos": ["SF Pro Text", "SF Pro", ".AppleSystemUIFont", "Helvetica Neue", "Inter"],
    "material": ["Google Sans", "Google Sans Text", "Google Sans Flex", "Roboto Flex", "Roboto"],
}


# Fonts the mixer ships (assets/fonts) for when a desktop's font isn't installed.
BUNDLED_FONTS = {
    "Inter": ["Inter-Latin.ttf"], "Cantarell": ["Cantarell-Regular-Latin.ttf", "Cantarell-Bold-Latin.ttf"],
    "Noto Sans": ["NotoSans-Latin.ttf"], "Open Sans": ["OpenSans-Latin.ttf"], "Google Sans": ["GoogleSans-Latin.ttf"],
    "Ubuntu Sans": ["UbuntuSans[wdth,wght].ttf"], "Selawik": ["selawk.ttf", "selawksb.ttf", "selawkb.ttf"],
}

# The real font for themes whose font can't be bundled: (font, where to get it, license note).
FONT_DOWNLOADS = {
    "windows": ("Segoe UI Variable", "https://learn.microsoft.com/windows/apps/design/downloads/#fonts",
                "It's a free download from Microsoft; its license is meant for designing Windows apps. "
                "It comes as a .zip: unzip it, then open the .ttf files and choose Install."),
    "macos": ("SF Pro", "https://developer.apple.com/fonts/",
              "It's a free download from Apple; its license is meant for designing apps for Apple platforms. "
              "It comes as a Mac installer (.dmg): on Linux, extract the .otf files from it (7-Zip can), "
              "then open them and choose Install."),
    "adwaita": ("Adwaita Sans", "https://gitlab.gnome.org/GNOME/adwaita-fonts",
                "It's free (SIL Open Font License). Many distros package it as adwaita-fonts; "
                "otherwise open the downloaded .ttf files and choose Install."),
    "mint": ("Ubuntu", "https://design.ubuntu.com/font",
             "It's free (Ubuntu Font Licence). Many distros package it as fonts-ubuntu; "
             "otherwise unzip the download, open the .ttf files and choose Install."),
}


def font_to_download(family, installed):
    """(font, url, note) when the theme's real font is missing and a stand-in (or the system font)
    is being used instead; None when the real font is there or the theme has nothing to offer."""
    if family not in FONT_DOWNLOADS:
        return None
    used = font_in_use(family, installed)
    if used and used not in BUNDLED_FONTS:
        return None
    return FONT_DOWNLOADS[family]


def chosen_accent(cfg):
    """The saved accent: '#rrggbb', SYSTEM, or None for the theme's own (also for anything damaged)."""
    v = cfg.get("accent")
    return v if v == SYSTEM or valid_hex(v) else None


def theme_fonts_on(cfg):
    """The "Use the theme's font" setting as a real bool (a damaged config may hold anything)."""
    v = cfg.get("theme_fonts", True)
    return v if isinstance(v, bool) else True


def prompt_skips(cfg):
    """The theme families whose font popup was dismissed for good, as a list kept in the config;
    anything else there (a damaged config) is replaced by an empty list."""
    v = cfg.get("font_prompt_skip")
    if not (isinstance(v, list) and all(isinstance(x, str) for x in v)):
        v = cfg["font_prompt_skip"] = []
    return v


def font_css(family):
    fonts = FONTS.get(family)
    if not fonts:
        return ""
    names = ", ".join(f'"{f}"' for f in fonts)
    return f"window, popover, tooltip {{ font-family: {names}, sans-serif; }}\n"


def font_in_use(family, installed):
    """The first of the theme's fonts that is installed (from a list of family names), else None."""
    have = {f.lower() for f in installed or () if isinstance(f, str)}
    return next((f for f in FONTS.get(family, []) if f.lower() in have), None)


def titlebar_css(family):
    tb = TITLEBAR.get(family)
    if not tb:
        return ""
    h = tb["height"]
    css = (f"headerbar {{ min-height: {h}px; padding-top: 0; padding-bottom: 0; }}\n"
           "headerbar > windowhandle > box { padding-top: 0; padding-bottom: 0; }\n"
           f"headerbar .title {{ {tb['title']} }}\n")
    if h < 40:              # keep buttons inside a short bar
        css += f"headerbar button {{ min-height: {min(h - 8, 24)}px; margin-top: 0; margin-bottom: 0; }}\n"
    if tb.get("icons"):
        for kind, sel in (("close", "button.close"), ("minimize", "button.minimize"),
                          ("maximize", "button.maximize")):
            css += (f"windowcontrols > {sel} > image {{ background-image: -gtk-icontheme(\"amx-tb-{tb['icons']}-{kind}"
                    "-symbolic\"); background-repeat: no-repeat; background-position: center; "
                    "background-size: 16px 16px; -gtk-icon-transform: scale(0); }\n")
        css += (".maximized windowcontrols > button.maximize > image, .fullscreen windowcontrols > button.maximize"
                f" > image {{ background-image: -gtk-icontheme(\"amx-tb-{tb['icons']}-restore-symbolic\"); }}\n")
    return css


def _theme(family, scheme, *, bg, sidebar, view, cell, fg, accent, **over):
    """Derive a full palette from a handful of base colors; `over` pins any token exactly."""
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
        "trough": "#474747" if dark else mix(cell, "#000000", 0.14),
        "radius": "6px", "tile_radius": "8px", "nav_radius": "6px", "rack_radius": "10px", "extra_css": "",
        "border": rgba(ink, 0.1 if dark else 0.12),
        "adw": True,     # also restyle libadwaita's own widgets (window, sidebar, cards, popovers)
    }
    t.update(SHAPES.get(family, {}))
    css, t["layout"] = CONTROLS.get(family, ("", None))
    t["extra_css"] += titlebar_css(family) + css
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
    "breeze-dark": _theme("breeze", "dark", bg="#141618", sidebar="#0f1113", view="#0c0d0f",
                          cell="#1c1f22", fg="#fcfcfc", accent="#3daee9"),
    "breeze-light": _theme("breeze", "light", bg="#eff0f1", sidebar="#e3e5e7", view="#ffffff",
                           cell="#ffffff", fg="#232629", accent="#3daee9", tile="#e3e5e7", tile_hover="#d6d9dc"),
    "yaru-dark": _theme("yaru", "dark", bg="#1e1e1e", sidebar="#282828", view="#181818",
                        cell="#2b2b2b", fg="#f7f7f7", accent="#e95420"),
    "yaru-light": _theme("yaru", "light", bg="#fafafa", sidebar="#f0f0f0", view="#ffffff",
                         cell="#ffffff", fg="#3d3d3d", accent="#e95420", tile="#ebebeb", tile_hover="#dedede"),
    "mint-dark": _theme("mint", "dark", bg="#2b2b2b", sidebar="#242424", view="#202020",
                        cell="#333333", fg="#dadada", accent="#35a854"),
    "mint-light": _theme("mint", "light", bg="#f0f0f0", sidebar="#e4e4e4", view="#ffffff",
                         cell="#ffffff", fg="#303030", accent="#35a854", tile="#e6e6e6", tile_hover="#d9d9d9"),
    "greybird-dark": _theme("greybird", "dark", bg="#2b2e30", sidebar="#232628", view="#1f2122",
                            cell="#36393b", fg="#f0f0f0", accent="#398ee7"),
    "greybird-light": _theme("greybird", "light", bg="#d8d8d8", sidebar="#cecece", view="#fcfcfc",
                             cell="#fcfcfc", fg="#3c3c3c", accent="#398ee7", tile="#e4e4e4", tile_hover="#d4d4d4"),
    "elementary-dark": _theme("elementary", "dark", bg="#282828", sidebar="#222222", view="#1c1c1c",
                              cell="#333333", fg="#fafafa", accent="#3689e6"),
    "elementary-light": _theme("elementary", "light", bg="#fafafa", sidebar="#f2f2f2", view="#ffffff",
                               cell="#ffffff", fg="#333333", accent="#3689e6", tile="#ebebeb", tile_hover="#dedede"),
    "cosmic-dark": _theme("cosmic", "dark", bg="#1b1b1b", sidebar="#272727", view="#1b1b1b",
                          cell="#2e2e2e", fg="#e4e4e4", accent="#63d0df"),
    "cosmic-light": _theme("cosmic", "light", bg="#f2f2f2", sidebar="#e5e5e5", view="#ffffff",
                           cell="#ffffff", fg="#262626", accent="#00838f", tile="#e6e6e6", tile_hover="#d9d9d9"),
    "windows-dark": _theme("windows", "dark", bg="#1c1c1c", sidebar="#191919", view="#191919",
                           cell="#272727", fg="#ffffff", accent="#4cc2ff"),
    "windows-light": _theme("windows", "light", bg="#f3f3f3", sidebar="#eeeeee", view="#ffffff",
                            cell="#fbfbfb", fg="#1b1b1b", accent="#005fb8", tile="#e9e9e9", tile_hover="#dddddd"),
    "macos-dark": _theme("macos", "dark", bg="#1e1e1e", sidebar="#252527", view="#1a1a1a",
                         cell="#28282a", fg="#dfdfdf", accent="#0a84ff"),
    "macos-light": _theme("macos", "light", bg="#f5f5f7", sidebar="#e8e8ea", view="#ffffff",
                          cell="#ffffff", fg="#1d1d1f", accent="#007aff", tile="#e8e8ea", tile_hover="#dcdcde"),
    # Material 3 baseline scheme (surface / surface-container tones, primary #6750a4).
    "material-dark": _theme("material", "dark", bg="#141218", sidebar="#1d1b20", view="#141218",
                            cell="#211f26", fg="#e6e0e9", accent="#d0bcff", tile="#2b2930", tile_hover="#36343b",
                            checked="rgba(208,188,255,0.16)", danger="#f2b8b5",
                            tint_surfaces=True),
    "material-light": _theme("material", "light", bg="#fef7ff", sidebar="#f7f2fa", view="#fef7ff",
                             cell="#f3edf7", fg="#1d1b20", accent="#6750a4", tile="#ece6f0", tile_hover="#e6e0e9",
                             checked="rgba(103,80,164,0.12)", danger="#b3261e",
                             tint_surfaces=True),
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
    """Theme setting from the config -> a concrete key of THEMES. Anything unexpected (a hand-edited
    or damaged config: a number, a list) falls back to the classic look instead of crashing."""
    if not isinstance(theme_id, str):
        return DEFAULT_THEME
    if theme_id in THEMES:
        return theme_id
    if theme_id == AUTO:
        fam = desktop_family(env, platform)
        if fam == "amx":
            return "amx"
        want = f"{fam}-{'dark' if prefer_dark else 'light'}"
        return want if want in THEMES else f"{fam}-dark"
    return DEFAULT_THEME


MAX_RECENT = 6


def recent_custom(cfg):
    """The saved custom accents, newest first; anything that isn't a list of '#rrggbb' is ignored
    (the config file can be edited by hand)."""
    saved = cfg.get("custom_accents")
    return [c.lower() for c in saved if valid_hex(c)] if isinstance(saved, list) else []


def remember_custom(cfg, hx):
    """Keep the last few custom accents (newest first) so they can be picked again with one click."""
    if not valid_hex(hx):
        return
    hx = hx.lower()
    preset = {h for _n, h in ACCENTS}
    old = [c for c in recent_custom(cfg) if c != hx]
    if hx not in preset:
        cfg["custom_accents"] = ([hx] + old)[:MAX_RECENT]


def parse_hex(text):
    """'#abc', 'abc', '#aabbcc' or 'AABBCC' -> '#aabbcc', else None."""
    t = (text or "").strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{3}", t):
        t = "".join(ch * 2 for ch in t)
    return f"#{t.lower()}" if re.fullmatch(r"[0-9a-fA-F]{6}", t) else None


def portal_accent(value):
    """The XDG portal's org.freedesktop.appearance accent-color, (r, g, b) floats in 0..1, as
    '#rrggbb'. Values out of range mean "no accent set" (per the portal spec)."""
    try:
        r, g, b = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    if not all(0 <= v <= 1 for v in (r, g, b)):
        return None
    return rgb_hex((r, g, b))


def kde_accent(text):
    """The accent color from a KDE kdeglobals file: [General] AccentColor if set (Plasma 5.25+,
    also used for the wallpaper-based accent), else the color scheme's selection color."""
    section, found = None, {}
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif "=" in line and section in ("General", "Colors:Selection"):
            k, v = line.split("=", 1)
            found[(section, k.strip())] = v.strip()
    for key in (("General", "AccentColor"), ("Colors:Selection", "BackgroundNormal")):
        parts = found.get(key, "").split(",")
        if len(parts) in (3, 4) and all(p.strip().isdigit() and int(p) <= 255 for p in parts):
            return rgb_hex(tuple(int(p) / 255 for p in parts[:3]))
    return None


def accent_for(theme, accent, system_accent=None):
    """The accent color to use: a chosen '#rrggbb', the desktop's, or the theme's own."""
    if accent == SYSTEM and valid_hex(system_accent):
        return system_accent
    if valid_hex(accent):
        return accent.lower()
    return theme["accent"]


SURFACES = ("bg", "sidebar", "view", "headerbar", "popover", "cell", "cell_hover", "cell_empty",
            "cell_empty_hover", "tile", "tile_hover", "rack_top", "rack_bottom", "trough")


def retint(c, accent, base_accent):
    """Move a lightly tinted surface color from the theme's own accent hue to `accent`'s (how
    Material You derives its surfaces). The theme's default accent leaves it unchanged."""
    import colorsys
    if accent == base_accent:
        return c
    h, l, sat = colorsys.rgb_to_hls(*hex_rgb(c))
    ah, _al, asat = colorsys.rgb_to_hls(*hex_rgb(accent))
    _bh, _bl, bsat = colorsys.rgb_to_hls(*hex_rgb(base_accent))
    sat = sat * min(1.0, asat / bsat) if bsat else 0.0       # a gray accent gives gray surfaces
    return rgb_hex(colorsys.hls_to_rgb(ah, l, sat))


def tokens(theme, accent):
    """All $placeholders for the CSS template."""
    t = {k: v for k, v in theme.items() if isinstance(v, str)}
    if theme.get("tint_surfaces"):
        for k in SURFACES:
            t[k] = retint(t[k], accent, theme["accent"])
    dark = theme["scheme"] == "dark"
    # Accent used as text/lines on the background: nudge it toward readable when it's too close.
    lum = luminance(accent)
    text = mix(accent, "#ffffff", 0.35) if dark and lum < 0.12 else \
        mix(accent, "#000000", 0.3) if not dark and lum > 0.45 else accent
    t.update(accent=accent, accent_text=text, accent_fg=on_color(accent),
             accent_soft=rgba(accent, 0.28), accent_faint=rgba(accent, 0.15),
             accent_hi=mix(accent, "#ffffff", 0.18), accent_lo=mix(accent, "#000000", 0.2))
    t["extra_css"] = string.Template(t["extra_css"]).safe_substitute(t)    # extras may use tokens too
    return t


ADW_COLORS = (("accent_color", "accent_text"), ("accent_bg_color", "accent"), ("accent_fg_color", "accent_fg"),
              ("window_bg_color", "bg"), ("window_fg_color", "fg"), ("view_bg_color", "view"),
              ("view_fg_color", "fg"), ("headerbar_bg_color", "headerbar"), ("headerbar_fg_color", "fg"),
              ("sidebar_bg_color", "sidebar"), ("sidebar_fg_color", "fg"), ("card_bg_color", "cell"),
              ("card_fg_color", "fg"), ("popover_bg_color", "popover"), ("popover_fg_color", "fg"),
              ("dialog_bg_color", "popover"), ("dialog_fg_color", "fg"))


def adw_css(theme, tok, css_vars):
    """libadwaita overrides: named colors (all versions) and CSS variables (libadwaita 1.6+)."""
    pairs = ADW_COLORS if theme.get("adw", True) else ADW_COLORS[:3]   # classic: only the accent
    out = "".join(f"@define-color {name} {tok[key]};\n" for name, key in pairs)
    if css_vars:
        out += ":root {" + "".join(f" --{name[:-6].replace('_', '-')}-color: {tok[key]};"
                                   for name, key in pairs) + " }\n"
    return out


def leaves_desktop_alone(theme, accent, system_accent=None):
    """True for the classic look with no accent chosen: libadwaita's widgets stay exactly as they
    were (on libadwaita 1.6+ they keep following the desktop's accent by themselves), and the
    stylesheet doesn't outrank the desktop's GTK colors. Any chosen accent must win, though."""
    return (not theme.get("adw", True) and not valid_hex(accent)
            and not (accent == SYSTEM and valid_hex(system_accent)))


def render(template, theme_id=DEFAULT_THEME, accent=None, *, prefer_dark=True, system_accent=None,
           css_vars=False, env=None, platform=None, fonts=True):
    """-> (css text, resolved theme id, accent hex)."""
    tid = resolve(theme_id, prefer_dark, env, platform)
    theme = THEMES[tid]
    acc = accent_for(theme, accent, system_accent)
    tok = tokens(theme, acc)
    untouched = leaves_desktop_alone(theme, accent, system_accent)
    css = ("" if untouched else adw_css(theme, tok, css_vars)) + string.Template(template).safe_substitute(tok)
    if fonts:
        css += font_css(theme["family"])
    return css, tid, acc

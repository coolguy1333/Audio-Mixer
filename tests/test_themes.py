import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import amx_themes as th  # noqa: E402

# Read the real templates without importing the GTK modules.
ROOT = os.path.join(os.path.dirname(__file__), "..")


def _template(path, name):
    src = open(os.path.join(ROOT, path), encoding="utf-8").read()     # Windows defaults to cp1252
    start = src.index(f'{name} = """') + len(f'{name} = """')
    return src[start:src.index('"""', start)]


TEMPLATE = _template("audio_mixer.py", "CSS") + _template("amx_effects.py", "RACK_CSS")


class Themes(unittest.TestCase):
    def test_every_theme_fills_every_placeholder(self):
        for tid in th.THEMES:
            for css_vars in (False, True):
                css, got, acc = th.render(TEMPLATE, tid, css_vars=css_vars)
                self.assertEqual(got, tid)
                self.assertNotIn("$", css, tid)
                self.assertTrue(th.valid_hex(acc))

    def test_classic_keeps_the_original_colors(self):
        css, _t, acc = th.render(TEMPLATE)
        self.assertEqual(acc, "#35aef5")
        for frag in (".sidebar-pane { background: #1a1a1a; }", ".tile { background: #3a3a3a;",
                     ".deck-popout { background: #111113; }", "rgba(53,174,245,0.28)"):
            self.assertIn(frag, css)
        self.assertNotIn("@define-color", css)         # classic leaves libadwaita's widgets alone, like before
        css, _t, _a = th.render(TEMPLATE, "amx", "#9141ac", css_vars=True)
        self.assertIn("@define-color accent_bg_color #9141ac;", css)   # unless an accent is chosen
        self.assertNotIn("window_bg_color", css)

    def test_desktop_themes_restyle_libadwaita(self):
        css, _t, _a = th.render(TEMPLATE, "breeze-light", css_vars=True)
        self.assertIn("@define-color window_bg_color #eff0f1;", css)
        self.assertIn("--window-bg-color: #eff0f1;", css)
        self.assertIn("--accent-bg-color: #3daee9;", css)

    def test_variants_and_labels(self):
        for tid, t in self.items():
            self.assertIn(t["scheme"], ("dark", "light"))
            self.assertIn(t["family"], th.FAMILIES)
            self.assertTrue(th.theme_label(tid))
            for k, v in t.items():
                if k.startswith(("bg", "cell", "tile", "view", "sidebar", "accent", "fg")) and not k.endswith("radius"):
                    self.assertTrue(th.valid_hex(v), f"{tid}.{k}={v}")

    def items(self):
        return th.THEMES.items()

    def test_accent_choice(self):
        t = th.THEMES["yaru-dark"]
        self.assertEqual(th.accent_for(t, None), "#e95420")
        self.assertEqual(th.accent_for(t, "#ABCDEF"), "#abcdef")
        self.assertEqual(th.accent_for(t, th.SYSTEM, "#112233"), "#112233")
        self.assertEqual(th.accent_for(t, th.SYSTEM, None), "#e95420")   # no desktop accent: theme's own

    def test_bad_accent_never_reaches_css(self):
        for bad in ("red; } * { color: red", "#12345", "#1234567", "url(x)", 5, ["#ffffff"]):
            css, _t, acc = th.render(TEMPLATE, "amx", bad)
            self.assertEqual(acc, "#35aef5")
            self.assertNotIn("url(", css)
        css, _t, _a = th.render(TEMPLATE, "not-a-theme; }")
        self.assertNotIn("not-a-theme", css)

    def test_accent_text_color_contrasts(self):
        self.assertEqual(th.on_color("#ffffff"), "#000000")
        self.assertEqual(th.on_color("#1a1a1a"), "#ffffff")
        tok = th.tokens(th.THEMES["adwaita-light"], "#f6d32d")      # yellow on white: darkened for text
        self.assertLess(th.luminance(tok["accent_text"]), th.luminance("#f6d32d"))

    def test_match_my_desktop(self):
        cases = {"KDE": "breeze", "GNOME": "adwaita", "ubuntu:GNOME": "yaru", "X-Cinnamon": "mint",
                 "XFCE": "greybird", "Pantheon": "elementary", "COSMIC": "cosmic", "": "amx", "Sway": "amx"}
        for desk, fam in cases.items():
            self.assertEqual(th.desktop_family({"XDG_CURRENT_DESKTOP": desk}, "linux"), fam, desk)
        self.assertEqual(th.desktop_family({}, "win32"), "windows")
        self.assertEqual(th.desktop_family({}, "darwin"), "macos")
        env = {"XDG_CURRENT_DESKTOP": "KDE"}
        self.assertEqual(th.resolve(th.AUTO, True, env, "linux"), "breeze-dark")
        self.assertEqual(th.resolve(th.AUTO, False, env, "linux"), "breeze-light")
        self.assertEqual(th.resolve(th.AUTO, False, {}, "linux"), "amx")

    def test_material_is_rounder(self):
        css, _t, acc = th.render(TEMPLATE, "material-light")
        self.assertEqual(acc, "#6750a4")
        self.assertIn(".cell, .mixhead { background: #f3edf7; border-radius: 16px;", css)
        self.assertIn("border-radius: 999px; }", css)
        classic, _t, _a = th.render(TEMPLATE)
        self.assertIn(".cell, .mixhead { background: #2b2b2b; border-radius: 6px;", classic)

    def test_each_desktop_has_its_own_shapes(self):
        looks = {}
        for tid, t in th.THEMES.items():
            if t["family"] == "amx":
                continue
            looks.setdefault(t["family"], (t["radius"], t["nav_radius"], t["extra_css"]))
        classic = (th.THEMES["amx"]["radius"], th.THEMES["amx"]["nav_radius"], th.THEMES["amx"]["extra_css"])
        self.assertNotIn(classic, looks.values())
        self.assertEqual(len(set(looks.values())), len(looks))      # no two families look alike

    def test_desktop_accent_is_exact(self):
        self.assertEqual(th.portal_accent((0.2, 0.4, 0.8)), "#3366cc")
        for unset in ((-1, -1, -1), (2, 0, 0), None, "x", (0.1, 0.2)):
            self.assertIsNone(th.portal_accent(unset))
        kde = "[General]\nAccentColor=29,63,140\n[Colors:Selection]\nBackgroundNormal=61,174,233\n"
        self.assertEqual(th.kde_accent(kde), "#1d3f8c")
        self.assertEqual(th.kde_accent("[Colors:Selection]\nBackgroundNormal=61,174,233,255\n"), "#3daee9")
        self.assertIsNone(th.kde_accent("[General]\nAccentColor=red\n"))
        self.assertIsNone(th.kde_accent(""))

    def test_material_surfaces_follow_the_accent(self):
        m = th.THEMES["material-light"]
        self.assertEqual(th.tokens(m, m["accent"])["cell"], m["cell"])        # default accent: as designed
        green = th.tokens(m, "#3a944a")
        r, g, b = th.hex_rgb(green["cell"])
        self.assertGreater(g, r)                                              # tinted green now, not purple
        gray = th.tokens(m, "#808080")["cell"]
        self.assertEqual(len({gray[1:3], gray[3:5], gray[5:7]}), 1)          # gray accent: neutral gray
        self.assertEqual(th.tokens(th.THEMES["breeze-dark"], "#3a944a")["cell"], th.THEMES["breeze-dark"]["cell"])

    def test_title_bar_buttons(self):
        self.assertEqual(th.THEMES["macos-dark"]["layout"], "close,minimize,maximize:")
        self.assertEqual(th.THEMES["windows-light"]["layout"], ":minimize,maximize,close")
        self.assertIsNone(th.THEMES["breeze-dark"]["layout"])                # keeps the desktop's own order
        self.assertNotIn("windowcontrols", th.render(TEMPLATE)[0])           # classic untouched

    def test_title_bar_sizes_and_icons(self):
        icons = os.path.join(ROOT, "assets", "icons", "hicolor", "scalable", "actions")
        heights = set()
        for fam, tb in th.TITLEBAR.items():
            heights.add(tb["height"])
            css = th.titlebar_css(fam)
            self.assertIn(f"min-height: {tb['height']}px", css)
            for name in re.findall(r'-gtk-icontheme\("([^"]+)"\)', css):
                self.assertTrue(os.path.exists(os.path.join(icons, name + ".svg")), name)
        self.assertGreater(len(heights), 4)
        self.assertNotIn("headerbar", th.render(TEMPLATE)[0])               # classic keeps its title bar
        self.assertNotIn("background: ", "".join(c for c, _l in th.CONTROLS.values()))   # would hide the icons

    def test_theme_fonts(self):
        css = th.render(TEMPLATE, "yaru-dark")[0]
        self.assertIn('font-family: "Ubuntu Sans", "Ubuntu", sans-serif;', css)
        self.assertNotIn("font-family", th.render(TEMPLATE, "yaru-dark", fonts=False)[0])
        self.assertNotIn("font-family", th.render(TEMPLATE)[0])               # classic keeps the system font
        self.assertEqual(th.font_in_use("windows", ["Noto Sans", "open sans"]), "Open Sans")
        self.assertIsNone(th.font_in_use("macos", ["Noto Sans"]))
        self.assertEqual(set(th.FONTS), set(th.FAMILIES) - {"amx"})

    def test_font_download_offer(self):
        self.assertEqual(th.font_to_download("windows", ["Selawik"])[0], "Segoe UI Variable")    # stand-in in use
        self.assertEqual(th.font_to_download("macos", [])[0], "SF Pro")                         # system font in use
        self.assertIsNone(th.font_to_download("windows", ["Segoe UI", "Selawik"]))              # real one installed
        self.assertIsNone(th.font_to_download("breeze", []))           # its font ships with the mixer
        self.assertIsNone(th.font_to_download("material", ["Google Sans"]))
        for fam, (font, url, _n) in th.FONT_DOWNLOADS.items():
            self.assertIn(font, th.FONTS[fam])
            self.assertTrue(url.startswith("https://"))
        fonts = os.path.join(ROOT, "assets", "fonts")
        for fam, files in th.BUNDLED_FONTS.items():
            for f in files:
                self.assertTrue(os.path.isfile(os.path.join(fonts, f)), f)

    def test_chosen_accent_outranks_the_desktop(self):
        amx = th.THEMES["amx"]
        self.assertTrue(th.leaves_desktop_alone(amx, None))                  # classic + theme default: as on main
        self.assertFalse(th.leaves_desktop_alone(amx, "#3a944a"))            # a chosen accent must win
        self.assertFalse(th.leaves_desktop_alone(amx, th.SYSTEM, "#1d3f8c"))
        self.assertTrue(th.leaves_desktop_alone(amx, th.SYSTEM, None))       # no desktop accent known
        self.assertFalse(th.leaves_desktop_alone(th.THEMES["breeze-dark"], None))

    def test_damaged_config_values(self):
        for theme in (None, 5, ["x"], {"a": 1}, "", "nope"):
            css, tid, _a = th.render(TEMPLATE, theme)                     # never crashes: classic look
            self.assertEqual(tid, th.DEFAULT_THEME)
        self.assertIs(th.theme_fonts_on({"theme_fonts": "no"}), True)
        self.assertIs(th.theme_fonts_on({"theme_fonts": False}), False)
        self.assertIs(th.theme_fonts_on({}), True)
        for bad in ("macos", 5, {"x": 1}, ["windows", 5]):
            cfg = {"font_prompt_skip": bad}
            self.assertEqual(th.prompt_skips(cfg), [])
            self.assertEqual(cfg["font_prompt_skip"], [])
        cfg = {"font_prompt_skip": ["macos"]}
        th.prompt_skips(cfg).append("windows")
        self.assertEqual(cfg["font_prompt_skip"], ["macos", "windows"])  # the same list, kept in the config
        for bad in ({"x": 1}, ["#ffffff"], 5, "#12345", "red"):
            self.assertIsNone(th.chosen_accent({"accent": bad}))
        self.assertEqual(th.chosen_accent({"accent": "#ABCDEF"}), "#ABCDEF")
        self.assertEqual(th.chosen_accent({"accent": th.SYSTEM}), th.SYSTEM)
        self.assertIsNone(th.font_in_use("windows", None))
        self.assertEqual(th.font_in_use("windows", [None, 5, "Selawik"]), "Selawik")

    def test_custom_color_codes(self):
        self.assertEqual(th.parse_hex(" #FF8800 "), "#ff8800")
        self.assertEqual(th.parse_hex("f80"), "#ff8800")
        for bad in ("", None, "#ff880", "orange", "#ff8800;}", "#gg0000"):
            self.assertIsNone(th.parse_hex(bad))

    def test_recent_custom_colors(self):
        cfg = {}
        for c in ("#111111", "#222222", "#111111", "#35aef5", "bad"):
            th.remember_custom(cfg, c)
        self.assertEqual(cfg["custom_accents"], ["#111111", "#222222"])   # newest first, no presets/dupes
        for i in range(10):
            th.remember_custom(cfg, f"#0000{i:02d}")
        self.assertEqual(len(cfg["custom_accents"]), th.MAX_RECENT)
        self.assertEqual(cfg["custom_accents"][0], "#000009")

    def test_recent_custom_colors_bad_config(self):
        # a hand-edited config must not break Settings
        for bad in (5, "#ff8800", None, {"a": 1}, ["#ff8800", 3, None, "x", "#AABBCC"]):
            cfg = {"custom_accents": bad}
            got = th.recent_custom(cfg)
            self.assertTrue(all(th.valid_hex(c) for c in got))
            th.remember_custom(cfg, "#123456")
            self.assertEqual(cfg["custom_accents"][0], "#123456")
        self.assertEqual(th.recent_custom({"custom_accents": ["#ff8800", 3, "#AABBCC"]}), ["#ff8800", "#aabbcc"])

    def test_hex_round_trip(self):
        for c in ("#000000", "#ffffff", "#35aef5"):
            self.assertEqual(th.rgb_hex(th.hex_rgb(c)), c)
        self.assertEqual(th.mix("#000000", "#ffffff", 0.5), "#808080")
        self.assertTrue(re.match(r"rgba\(\d+,\d+,\d+,0\.5\)", th.rgba("#35aef5", 0.5)))


if __name__ == "__main__":
    unittest.main()

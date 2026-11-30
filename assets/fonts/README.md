# Bundled fonts

The desktop themes use these when the desktop's own font isn't installed. They are only loaded
by the mixer (never installed system-wide), and a font you already have installed always wins.

| File | Family | Used by | Licence | Source |
|---|---|---|---|---|
| `Inter-Latin.ttf` | Inter | elementary, macOS, Adwaita | SIL OFL 1.1 | google/fonts `ofl/inter` |
| `Cantarell-*-Latin.ttf` | Cantarell | Adwaita | SIL OFL 1.1 | google/fonts `ofl/cantarell` |
| `NotoSans-Latin.ttf` | Noto Sans | Breeze, Greybird, Mint-Y | SIL OFL 1.1 | google/fonts `ofl/notosans` |
| `OpenSans-Latin.ttf` | Open Sans | COSMIC, Windows 11 | SIL OFL 1.1 | google/fonts `ofl/opensans` |
| `GoogleSans-Latin.ttf` | Google Sans | Material You | SIL OFL 1.1 | google/fonts `ofl/googlesans` |
| `UbuntuSans[wdth,wght].ttf` | Ubuntu Sans | Yaru, Mint-Y | Ubuntu Font Licence 1.0 | google/fonts `ufl/ubuntusans` |
| `selawk*.ttf` | Selawik | Windows 11 | SIL OFL 1.1, Reserved Font Name "Selawik" | microsoft/Selawik release 1.01 |

Licence texts are in `licenses/`.

**Latin-only copies.** The `-Latin` files are subsets made with fontTools, keeping Basic Latin,
Latin-1, Latin Extended A/B and Additional, IPA, combining marks, general punctuation, currency,
letterlike symbols, arrows, geometric shapes, ✓ and ✕; characters outside that are drawn by the
system font. These fonts have no Reserved Font Name, so the OFL lets the subsets keep their names.
Ubuntu Sans (its licence requires modified copies to be renamed) and Selawik (Reserved Font Name)
are shipped unmodified.

To rebuild a subset:

```sh
pyftsubset 'Inter[opsz,wght].ttf' --layout-features='*' --output-file=Inter-Latin.ttf \
  --unicodes='U+0000-024F,U+0259,U+02B0-02FF,U+0300-036F,U+1E00-1EFF,U+2000-206F,U+20A0-20CF,U+2100-214F,U+2190-21FF,U+2212,U+2215,U+25A0-25FF,U+2713,U+2715'
```

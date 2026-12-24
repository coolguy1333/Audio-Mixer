# Audio Mixer

A Wave Link–style software audio mixer for Linux (PipeWire / PulseAudio), built with GTK4 and libadwaita.
No special hardware needed.

- **Channels** (rows): virtual channels that apps are routed into (Games, Voice, Music, …), plus hardware inputs such as microphones.
- **Mixes** (columns): independent buses with their own level for every channel. Each mix can be sent to any number of output devices, and it can also be exposed as a **virtual microphone**, so Discord or OBS can record it.
- **System channel**: catches every sound that isn't assigned to another channel.
- **Apps**: add apps to a channel on the channel's **Apps** tab (remembered). **Settings ▸ Recording apps** chooses the input each recording app uses.
- **Input devices**: add a microphone or capture device as a channel from **Create channel** on the Mixes page.
- **Soundboard** can be turned off in **Settings ▸ Soundboard**: the page and its pop-out are hidden and nothing plays.
- **Screen share audio** (Vesktop, Vencord): the mixer leaves the share's own capture where it is. In Vesktop's screen share audio settings, keep **Microphone Workaround** off: it points your microphone at the share's audio too. A mix with a virtual microphone is listed there as "<mix> (mic)". The mixer's internal loopbacks are hidden from Vesktop, Vencord and the Discord app, so the picker lists your apps, inputs and mix microphones, not dozens of "loopback-…" entries (this needs `pw-dump` and `pw-cli`, which come with PipeWire).
- **Virtual Stream Deck**: pages of keys for mute, volume, routing, system stats (CPU/GPU/RAM/network/disk), media control, launching apps, websites and commands. Icons, images and colors are customizable. It can pop out into a resizable, lockable, always-on-top window.
- **System tray**: closing the window keeps the mixer running in the tray.
- **OpenDeck plugin** (`opendeck/`): control the mixer from a real Stream Deck through [OpenDeck](https://github.com/nekename/OpenDeck).
- **Windows:** the soundboard also comes as a standalone Windows app (`windows/`, see [windows/README.md](windows/README.md)). The rest of the mixer needs PipeWire and is Linux-only.

Audio passes through untouched. At 100% faders with no effects on, the signal is bit-identical; the graph stays at the server's sample rate in 32-bit float. The added delay is about 9 ms (5 ms loopback buffers). Change it under **Settings ▸ Latency** (3 ms buffers give about 4 ms but run PipeWire at a 1 ms period).

### Effects

Every channel has an effect chain (the **Effects** tab when you click a channel). Every mix has one too, for its device outputs:

| Effect | Channels | Mixes | |
|---|---|---|---|
| Noise suppression | ✓ | | RNNoise, at full strength (adds 10 ms while on) |
| Noise gate | ✓ | | threshold, reduction, attack, hold, release |
| Low cut | ✓ | | 24 dB/octave high-pass |
| Equalizer | ✓ | ✓ | **Simple** (bass / mid / treble) or **Advanced**: 10 parametric bands on a draggable response curve, with presets |
| De-esser | ✓ | | split-band, so only the sibilant band is turned down |
| Compressor | ✓ | ✓ | ratio, knee, attack/release, automatic makeup gain |
| Creative Rack | ✓ | | see below |
| Limiter | ✓ | ✓ | 5 ms look-ahead, adjustable ceiling |
| Ear protection | app channels | ✓ | BS.1770 (LUFS) loudness limiter: a sudden loud video can't blast your ears |

The **Creative** tab is a pedalboard of twenty-six effects: Creative EQ (an amp-style Gain / Bass / Middle / Treble / Presence / Master stack), Overdrive, Tape Saturator, Bitcrusher, Chorus, Flanger, Phaser, Tremolo, Ring Modulator, Envelope Filter (auto-wah), Pitch Shifter, Delay (damping, ping-pong), Reverse Delay and Reverb (size, damping, predelay), plus the EasyEffects line-up: Auto Gain, Expander, Multiband Compressor, Multiband Gate, Maximizer, Filter, Bass Enhancer, Bass Loudness, Exciter, Crystalizer, Stereo Tools and Crossfeed. They are all built into `fx/amx_fx.c`, so EasyEffects and its plugin packages are not needed. Every unit is optional: a channel carries only the units you add. Drag a unit by its grip to change the order the audio takes through them. Each unit has its own power switch and RESET. Save a whole rack as a preset and load it onto any other channel. Presets live in `~/.config/audio-mixer/rack-presets.json` and import/export as files. "Open the rack in its own window" gives you a window to keep next to whatever you play into.

How it works: the effects are a small C plugin (`fx/amx_fx.c`, built automatically into `fx/amx_fx.so` on first start; needs `gcc`). Each channel with effects runs it in its own PipeWire filter-chain, which publishes the processed audio as a source named `amx_fx_…`. Knob moves are applied live. Only adding, removing or reordering units (or switching a channel's first / last effect on or off) rebuilds that channel's chain.

### Ducking

In a channel's **Channel settings**, turn on Ducking and choose which channels trigger it (e.g. duck *Music* while *Mic* or *Chat* is active). You can set how far it turns down, the trigger level and the hold time.

### Voice leveler

Every mix has a **Voice leveler** tab: it brings everyone in a call to the same loudness in that mix, so a quiet friend is easy to hear and a loud one isn't too loud. Discord, Vesktop and other call apps play the whole call as one stream, so the leveler tells the voices apart itself: by how loud each one is and how their voice and microphone sound. It remembers up to eight voices and their levels. A voice it already knows gets its own level within a moment of starting to talk, even when people hand over without a pause. A new voice is learned within about half a second, and a shout is turned down at once. It only measures while someone is speaking, so silence, breathing and background noise are never boosted. When nobody is talking, a boost goes back to normal. Two people who sound alike at the same level count as one voice, which does no harm: they need the same gain.

Turn it on for a mix, then choose the channels it levels in that mix. It starts with your voice chat channel (the one Discord or Vesktop plays into, or a channel named Chat or Voice). Each mix has its own settings, so you can level the call in your headphones but leave a recording mix untouched. Your own microphone isn't part of it.

| Setting | Default | |
|---|---|---|
| Target loudness | -18 LUFS | how loud every voice should be (up to -14; louder would distort) |
| Max boost | 15 dB | how far a quiet voice may be raised |
| Max cut | 15 dB | how far a loud voice may be lowered |
| Reaction time | 2 s | how quickly it follows one voice getting louder or quieter (switching between people is always quick) |
| Speech threshold | -55 dB | anything quieter is never treated as speech |

It works after the channel's own effects and before the mix's fader. A deck key (**Audio · Effect on / off**, choose the mix and **Voice leveler**) or `ctl fx Headphones level toggle` switches it on and off, and `ctl fx-set Headphones level Target -18` changes a setting.

### Soundboard

The **Soundboard** page holds pads with a name, a waveform, play/stop and a stable 4-digit id. Right-click a pad (or ⋯) to trim it on the waveform and set its own volume. Pressing a pad again layers another copy instead of cutting the first one off. **Pop out** opens just the pads in a small window that, like the deck's, can be pinned on top, locked (right-click to unlock) and reopened from the tray; there a click plays a pad, and a right-click stops it. **Esc** stops every sound, on the Soundboard page and in the pop-out. For a key that works anywhere, bind `python3 audio_mixer.py ctl stop-all` as a custom shortcut in your desktop's settings. The whole board plays into one channel you choose (or a new "Soundboard" channel), so the mixer decides who hears it: your headphones, the stream, or the microphone mix your friends hear. Sounds are copied into `~/.config/audio-mixer/sounds/` (decoded copies are kept in `~/.cache/audio-mixer/pcm/` rather than in memory; safe to delete), and the whole board exports and imports as one `.zip` from **Settings ▸ Backups**. Needs `ffmpeg` for anything other than 16-bit WAV. The same audio can't go on the board twice: adding, downloading or importing a sound that is already there (same file contents) is skipped with a note.

Drag audio files from your file manager onto the page to add them.

**Find sounds online** is opt-in: the first click on the button asks before anything is sent to any site, and **Settings ▸ Soundboard ▸ Online sound search** turns it off again. Pick a source, type, then ▶ to preview (on the System channel) and + to add the sound to the board under its title. Each source keeps its own search text.

| Source | What's there | Needs |
|---|---|---|
| [MyInstants](https://www.myinstants.com/) | meme and sound-button clips; an empty search shows popular ones | nothing (the site has no API, so its pages are read) |
| [Freesound](https://freesound.org/) | 600,000+ sound effects; an empty search shows the most downloaded | a free API key from [freesound.org/apiv2/apply](https://freesound.org/apiv2/apply), pasted once in the search window |
| [Openverse](https://openverse.org/) | Creative Commons audio from Freesound, Wikimedia, Jamendo, ccMixter and more | nothing |
| [Wikimedia Commons](https://commons.wikimedia.org/) | free audio files | nothing |
| Link (any site) | paste a link to an audio file or to a page with a sound on it (for example a MyInstants page). With [`yt-dlp`](https://github.com/yt-dlp/yt-dlp) installed, also the audio of a video (YouTube, TikTok, SoundCloud, …, up to 20 minutes) | `yt-dlp` for video sites |

Downloads are cached in `~/.cache/audio-mixer/web/` (safe to delete). Freesound, Openverse and Commons sounds carry the license shown in the result: credit the creator where it asks for it.

### Profiles

A profile is a whole mixer setup: channels, levels, mutes, routing and effects. Save, rename, switch, delete, import and export them in **Settings ▸ Profiles**. Switching keeps the edits you made to the profile you leave.

### Themes and accent color

**Settings ▸ Appearance** picks the window's look. Besides the mixer's own classic dark look there are dark and light themes modeled on desktop environments: Adwaita (GNOME), Breeze (KDE Plasma), Yaru (Ubuntu), Mint-Y (Cinnamon), Greybird (Xfce), elementary (Pantheon), COSMIC (Pop!_OS), Windows 11, macOS, and Material You (Google's Material 3, with its rounder cards and pill-shaped buttons). Each theme also borrows its desktop's shapes: corner sizes, how the selected sidebar item looks, button corners and card borders. **Match my desktop** picks the theme for the desktop you're running and follows its dark/light setting. The **accent color** (sliders, highlights, switches, buttons and the deck's lit keys) can follow the theme, follow your desktop's accent (libadwaita 1.6+), be one of the presets, or a custom color: click the color wheel at the end of the swatches to pick one, or type a code like `#ff8800` into **Custom color code**. Your last six custom colors stay in the row as swatches (the clear button forgets them). Themes also style the title bar: its height and title text follow the desktop, and so do the window buttons and their icons (macOS puts red/yellow/green buttons on the left that show ×, − and + on hover; Windows 11 uses wide square buttons with thin icons and a red close; Breeze uses chevrons; elementary uses expand arrows), and a chosen theme takes priority over the colors KDE writes for GTK apps. The classic look keeps following them, as before. Each desktop theme also uses that desktop's font when it's installed (Adwaita Sans/Cantarell, Noto Sans, Ubuntu, Inter, Open Sans, Segoe UI, SF Pro, Google Sans), else the closest one you have (the mixer ships free Latin-only copies of Inter, Cantarell, Noto Sans, Open Sans, Google Sans, Ubuntu Sans and Selawik for this, used only by the mixer and only when you don't have them installed; see `assets/fonts/README.md`), else your system font; **Use the theme's font** turns that off and shows which font is in use. For the fonts that can't ship with the mixer (Segoe UI, SF Pro, Adwaita Sans and Ubuntu) choosing the theme offers a link to download it, once; **Get the font** next to that switch offers it again. A font installed while the mixer runs is picked up when you return to Settings. The deck keeps its dark hardware look in every theme.

### More

- **Pan**: place any channel left or right (Channel settings ▸ Pan, double-click the value to center). It applies in every mix. The near side stays at full level, so a centered channel is untouched.
- **Start at login** (Settings ▸ Startup): adds an autostart entry; by default it starts in the tray without opening the window. `audio-mixer --hidden` does the same by hand. If the mixer starts before PipeWire is ready, it waits for it instead of starting empty.
- **Muting a microphone** channel mutes the microphone itself, so apps that record it directly (Discord, OBS, a browser) go silent too, not only the mixes. Unmuting it from the desktop (e.g. the mic-mute key) unmutes the channel, and quitting the mixer gives the microphone back unmuted. The mute next to a mix's level only affects that mix.
- **Per-output levels**: each output device of a mix has its own volume and mute (headphones and speakers at once, at different levels).
- **Deck keys** for all of this: play / stop a sound, switch an effect on or off, toggle ducking, switch profile.
- **Keys on every page**: in a deck key's editor, **Every page** keeps that key in its slot on all pages (a page key, a mute, the clock). It covers whatever a page has in that slot without deleting it; switch it off and the key goes back to the page you are on. In edit mode these keys carry a small dot.
- **Claude usage key** (System · Claude usage): shows how much of a Claude plan's limit is used, with a bar (red from 90%) and the time until it resets. One key, and **Show** picks which limit: the 5-hour limit, the weekly limit, or a weekly per-model limit (Fable, Opus, Sonnet) (any other limit your account reports is added to the list). It uses the sign-in Claude Code keeps on this computer (`~/.claude/.credentials.json`) and asks only Anthropic's usage endpoint, every three minutes while the key is on screen; press the key to refresh sooner. Without Claude Code signed in, the key says so.
- **Command line** for keybinds and scripts, talking to the running mixer (`audio-mixer ctl …` when installed from the AUR):

  ```sh
  python3 audio_mixer.py ctl play 4821          # soundboard (also: stop, toggle, stop-all)
  python3 audio_mixer.py ctl fx Mic denoise     # toggle (or: on / off); rack units by name: fx Mic reverb
  python3 audio_mixer.py ctl fx-set Mic gate Threshold -50
  python3 audio_mixer.py ctl profile Streaming
  python3 audio_mixer.py ctl pan Music L30      # also R30, C, or -100..100
  python3 audio_mixer.py ctl vol Music -5       # also: mute, mix-vol, mix-mute, duck, state
  ```

The feature set follows [Waveline](https://github.com/Nakildias/Waveline). This is an independent implementation; no Waveline code is used.

## Requirements

- PipeWire with `pipewire-pulse`, or PulseAudio; plus `pactl` and `parec`
- Python 3.10+, PyGObject, GTK 4, libadwaita 1.5+, pycairo
- For effects: PipeWire (each effect chain runs as a `pipewire` process; with PulseAudio alone everything else works), `gcc`, and `rnnoise` (without it everything except noise suppression works)
- Optional: `ffmpeg` (soundboard formats and online-sound previews), `yt-dlp` (soundboard sounds from video sites), `nvidia-smi` for NVIDIA GPU stats
- Always-on-top and hide-from-taskbar for the deck and soundboard pop-outs: KDE Plasma (KWin), or `wmctrl` on other X11 desktops. GNOME and other Wayland desktops don't let apps do this.

| Distro | Install |
|---|---|
| Arch / CachyOS / Manjaro | `sudo pacman -S python-gobject gtk4 libadwaita python-cairo libpulse gcc rnnoise ffmpeg` |
| Ubuntu 24.04+ / Debian 13 | `sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-adw-1 pipewire-pulse pulseaudio-utils gcc ffmpeg` (no rnnoise package: noise suppression is off) |
| Fedora | `sudo dnf install python3-gobject python3-cairo gtk4 libadwaita pulseaudio-utils gcc ffmpeg-free` |
| openSUSE | `sudo zypper install python3-gobject python3-gobject-cairo typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 pulseaudio-utils gcc` |

Then run `python3 audio_mixer.py`, or use the install script below. If `pactl` is missing, the mixer tells you the install command for your distro.

**Windows:** the full mixer needs PipeWire, so on Windows there is the soundboard as its own app: download `AudioMixerSoundboard.exe` from the [latest release](https://github.com/coolguy1333/Audio-Mixer/releases/latest). Setup (VB-Cable for Discord / OBS, hotkeys, Stream Deck links) is in [windows/README.md](windows/README.md).

## Ports and files

| What | Default | Change it in |
|---|---|---|
| Windows soundboard (its window, phones, Stream Deck links) | port 8788 | **⚙ ▸ Phone companion ▸ Port**, then restart the app (or `"port"` in `%APPDATA%\AudioMixerSoundboard\config.json`) |
| Control socket (`audio-mixer ctl`, OpenDeck) | `$XDG_RUNTIME_DIR/audio-mixer.sock` | When `XDG_RUNTIME_DIR` isn't set: a private folder, `/tmp/audio-mixer-<your user id>/` (only you can open it) |
| Settings | `~/.config/audio-mixer/config.json` | |

## Install (any distro)

Download `audio-mixer-<version>-linux.tar.gz` from the [latest release](https://github.com/coolguy1333/Audio-Mixer/releases/latest), then:

```sh
tar xzf audio-mixer-*-linux.tar.gz
```

```sh
./audio-mixer-*-linux/install.sh
```

It installs for your user only (no root): the app in `~/.local/share/audio-mixer`, the `audio-mixer` command in `~/.local/bin`, a menu entry and the icon. If something from **Requirements** is missing, it says what to install. `uninstall.sh` removes it again and keeps your settings and sounds. On Windows, download `AudioMixerSoundboard.exe` from the same release (see [windows/README.md](windows/README.md)).

## Install (Arch / CachyOS)

From the AUR (`audio-mixer-git`):

```sh
paru -S audio-mixer-git     # or: yay -S audio-mixer-git
```

Or build it from this repo: `cd packaging/aur && makepkg -si`. That installs the `audio-mixer` command, a menu entry and the icon, and builds the effects plugin at package time. The OpenDeck plugin is at `/usr/share/audio-mixer/opendeck/install.sh`.

## Run

```sh
python3 audio_mixer.py
```

Optional desktop launcher (replace the path):

```ini
# ~/.local/share/applications/io.github.coolguy1333.AudioMixer.desktop
[Desktop Entry]
Type=Application
Name=Audio Mixer
Exec=python3 /path/to/audio_mixer.py
Icon=io.github.coolguy1333.AudioMixer
Categories=AudioVideo;Audio;Mixer;
```

Then copy `assets/io.github.coolguy1333.AudioMixer.svg` to `~/.local/share/icons/hicolor/scalable/apps/`.

Older versions used a different app ID. If you made a launcher like this by hand, rename it and its icon to the names above (a **start at login** entry is renamed by the mixer itself).

Settings are saved in `~/.config/audio-mixer/config.json`. If that file is ever damaged, the mixer keeps it as `config.json.broken-<date>`, starts with a fresh setup and tells you. Quitting from the tray or sidebar removes all virtual devices and restores your default output and microphone.

Closing the window keeps the mixer running so your audio stays routed. Without a system tray, open it again from the app menu.

## OpenDeck plugin

```sh
sh opendeck/install.sh
```

Restart OpenDeck afterwards. If an older copy of the plugin (installed under a different ID) is there, quit OpenDeck before running the script: it then moves the buttons on your decks to the new plugin, keeps a copy of your profiles in `~/.config/opendeck/profiles.bak-<date>` and removes the older copy. The plugin talks to the mixer through its local control socket (see **Ports and files**), which takes JSON lines. The protocol is documented in `ControlServer` in `audio_mixer.py`.

## Releases

Versions are `vMAJOR.MINOR.PATCH` and are made by [release-please](https://github.com/googleapis/release-please) from commit messages:

- Start every commit message and PR title with `fix:` (raises PATCH) or `feat:` (raises MINOR); use `feat!:` or a `BREAKING CHANGE:` footer for breaking changes (raises MAJOR). `docs:`, `chore:`, `refactor:`, `test:`, `ci:`, `perf:` and `build:` are allowed too and don't make a release on their own. A check on every PR enforces this.
- Merge PRs with a **merge commit**, not squash, so every commit on the branch reaches `main` as written.
- release-please keeps one release PR open with the next version and `CHANGELOG.md`. Merge it when you want to ship: that updates `VERSION`, tags `vX.Y.Z`, publishes the release, and the **Release** workflow attaches the Linux download and the Windows `.exe` to it.

Don't edit `VERSION` or `CHANGELOG.md` by hand.

The release PR shows no checks: a workflow opens it with `GITHUB_TOKEN`, and GitHub doesn't run workflows for that, so CI and the commit-message check skip it (it only changes `VERSION`, `CHANGELOG.md` and `.release-please-manifest.json`). The release commit is tested when it lands on `main`, and the **Release** workflow tests both downloads before attaching them.

GitHub puts the PR's title in its merge commit's message, and release-please reads a `feat:`/`fix:` line there as one more change, so the changelog would list the PR twice. To avoid that, give merge commits a blank message (the web settings don't offer this; the API does): `gh api -X PATCH repos/coolguy1333/Audio-Mixer -f merge_commit_title=MERGE_MESSAGE -f merge_commit_message=BLANK -F allow_squash_merge=false -F allow_merge_commit=true`. That setting can drift back: `gh api repos/coolguy1333/Audio-Mixer --jq .merge_commit_message` should print `BLANK`. Until it does, change the merge commit's description when merging so it doesn't start with a conventional-commit type.

## Development

```sh
python3 -m unittest discover -s tests
```

The tests need no GTK, sound server or network. CI (`.github/workflows/ci.yml`) also lints, byte-compiles and builds the effects plugin.

## License

PolyForm Noncommercial 1.0.0, see [LICENSE](LICENSE). Free for personal, educational and other noncommercial use. Selling it or using it for profit requires written permission from the copyright holder (code@webmgr.dev).

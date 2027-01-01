#!/bin/sh
# Remove what install.sh installed. Your settings and sounds in ~/.config/audio-mixer stay.
set -eu
data=${XDG_DATA_HOME:-$HOME/.local/share}
rm -rf "$data/audio-mixer"
rm -f "$HOME/.local/bin/audio-mixer" "$data/applications/io.github.coolguy1333.AudioMixer.desktop" \
      "$data/icons/hicolor/scalable/apps/io.github.coolguy1333.AudioMixer.svg" \
      "$data/icons/hicolor/scalable/apps/amx-tray-symbolic.svg"
# menu entries and icons installed by earlier versions under another io.github.<name>.AudioMixer ID
for f in "$data"/applications/io.github.*.AudioMixer.desktop; do
    [ -f "$f" ] || continue
    old=$(basename "$f" .desktop)
    [ "$old" = io.github.coolguy1333.AudioMixer ] && continue
    grep -Eq '^Exec=.*audio[-_]mixer' "$f" || continue      # only this mixer's own entries
    rm -f "$f" "$data/icons/hicolor/scalable/apps/$old.svg"
done
echo "Audio Mixer removed. Settings and sounds are still in ${XDG_CONFIG_HOME:-$HOME/.config}/audio-mixer."

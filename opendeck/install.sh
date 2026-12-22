#!/bin/sh
# Copies the plugin into OpenDeck's plugin folder. Restart OpenDeck (or use its Plugins tab) afterwards.
#
# Earlier versions of the plugin had another ID (io.github.<name>.audiomixer). OpenDeck stores the ID in
# every button of a profile and drops buttons whose plugin folder is gone, so when an earlier copy is
# found this switches the buttons in OpenDeck's profiles over to the new ID (a backup of the profiles
# is kept next to them) and then removes the old copy. OpenDeck must be closed for that, because it
# writes its profiles back when it quits.
set -e
here=$(cd "$(dirname "$0")" && pwd)
id=io.github.coolguy1333.audiomixer
config="${XDG_CONFIG_HOME:-$HOME/.config}/opendeck"
dest="$config/plugins"
mkdir -p "$dest"
rm -rf "${dest:?}/$id.sdPlugin"
cp -r "$here/$id.sdPlugin" "$dest/"
rm -rf "$dest/$id.sdPlugin/__pycache__"
chmod +x "$dest/$id.sdPlugin/plugin.py"
echo "Installed to $dest/$id.sdPlugin"

old_ids=""
for d in "$dest"/io.github.*.audiomixer.sdPlugin; do
    [ -d "$d" ] || continue
    old=$(basename "$d" .sdPlugin)
    [ "$old" = "$id" ] && continue
    # only plain IDs: they go into a sed expression below
    printf '%s\n' "$old" | grep -Eq '^io\.github\.[A-Za-z0-9_-]+\.audiomixer$' || continue
    old_ids="$old_ids $old"
done
[ -n "$old_ids" ] || exit 0

if pgrep -x opendeck >/dev/null 2>&1 || pgrep -x OpenDeck >/dev/null 2>&1; then
    echo "An earlier copy of this plugin is installed ($old_ids )."
    echo "Quit OpenDeck and run this script again to move your buttons over to the new one."
    exit 0
fi

if [ -d "$config/profiles" ]; then
    backup="$config/profiles.bak-$(date +%Y%m%d-%H%M%S)"
    cp -a "$config/profiles" "$backup"
    for old in $old_ids; do
        pattern=$(printf '%s' "$old" | sed 's/\./\\./g')
        find "$config/profiles" -type f -name '*.json' -exec grep -l -F "$old" {} + 2>/dev/null |
            while IFS= read -r f; do
                sed -i "s/$pattern/$id/g" "$f"
                echo "Moved buttons in ${f#"$config/"} to the new plugin"
            done
    done
    echo "Your profiles as they were are in $backup"
fi
for old in $old_ids; do
    rm -rf "${dest:?}/$old.sdPlugin"
    echo "Removed the earlier copy $old.sdPlugin"
done

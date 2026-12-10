#!/bin/bash
# Unpack the Omarchy pieces AIWS ships into DEST (/usr/lib/aiws/omarchy, OMARCHY_PATH):
#   packaging/omarchy-tree.sh OMARCHY_TARBALL DEST [REPO]
# Omarchy's own files go in unchanged (MIT, LICENSE.omarchy); then AIWS's replacements
# (data/omarchy-overrides: stand-ins for Arch-only and Omarchy-shell-only commands) are laid
# over them. Used by aiws.spec, vm/deploy.sh and the tests, so all three see one tree.
set -euo pipefail
tarball=$1 dest=$2 repo=${3:-$(cd "$(dirname "$0")/.." && pwd)}
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
tar -xzf "$tarball" -C "$tmp"
src=$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -1)
mkdir -p "$dest"
for part in shell config default themes bin applications version; do
  [[ -e $src/$part ]] && cp -a "$src/$part" "$dest/"
done
cp "$src/LICENSE" "$dest/LICENSE.omarchy"
# Omarchy's Hyprland config: AIWS has its own (data/hypr), ported from it. Its initramfs
# hooks and boot-splash scripts are for Arch's mkinitcpio (openSUSE boots its own way) and
# run under busybox's ash; the splash's QML (the shell's startup cover uses it) stays.
rm -rf "$dest/default/hypr" "$dest/default/initcpio"
grep -rlE '^#![[:space:]]*/usr/bin/(env[[:space:]]+)?ash([[:space:]]|$)' "$dest" | xargs -r rm -f
# Quickshell as Omarchy patches it pins QtQuick through this pragma; Tumbleweed's
# Quickshell (noctalia-qs) refuses unknown pragmas, and the shell runs without it
sed -i '1{/^\/\/@ pragma OmarchyLoadPatch$/d}' "$dest/shell/shell.qml"
cp -a "$repo/data/omarchy-overrides/." "$dest/"
# Omarchy's shell hosting plugins next to Plasma (aiws plugins): inert unless started so
python3 "$repo/packaging/omarchy-hosted.py" "$dest" >/dev/null
chmod -R u+w,go-w "$dest"

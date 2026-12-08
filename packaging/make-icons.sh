#!/bin/bash
# Regenerate data/icons/aiws-terminal/<size>.png: the icon of every AIWS terminal window
# and of kitty (the user's start-menu chameleon inside the AIWS hexagon).
# Needs rsvg-convert and ImageMagick. Run from anywhere; output is committed.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SRC=$REPO/data/branding/start-icon.png
OUT=$REPO/data/icons/aiws-terminal
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$OUT"
magick "$SRC" -trim +repage "$T/cham.png"
for n in 16 22 24 32 48 64 128 256 512; do
  # small sizes: a heavier frame and a larger chameleon so both still read in a title bar
  if (( n <= 24 )); then stroke=11; frac=64; elif (( n <= 48 )); then stroke=9; frac=61; else stroke=7; frac=59; fi
  sed "s/STROKE/$stroke/" "$REPO/packaging/icons/aiws-terminal-frame.svg" > "$T/frame.svg"
  rsvg-convert -w "$n" -h "$n" "$T/frame.svg" -o "$T/frame.png"
  c=$(( n * frac / 100 ))
  magick "$T/cham.png" -filter Lanczos -resize "${c}x${c}" "$T/c.png"
  (( n <= 32 )) && magick "$T/c.png" -unsharp 0x0.6+0.8+0 "$T/c.png"
  magick "$T/frame.png" "$T/c.png" -gravity center -composite -strip "$OUT/$n.png"
done
echo "wrote $(ls "$OUT" | wc -l) sizes to $OUT"

#!/usr/bin/env bash
# Build the Live hybrid ISO and publish it as a GitHub Release asset.
# GitHub files must be < 2 GiB; larger ISOs are split and a cat script is attached.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PROFILE="${1:-Live}"
TAG="${RELEASE_TAG:-v0.1.0}"
"$ROOT/scripts/build-image.sh" "$PROFILE"
ISO=$(ls -1t "$ROOT/out"/*.iso 2>/dev/null | head -1 || true)
if [ -z "$ISO" ]; then
  echo "no ISO in $ROOT/out" >&2
  exit 1
fi
NAME="aiws-${TAG#v}-live-x86_64.iso"
DEST="$ROOT/out/$NAME"
cp -f "$ISO" "$DEST"
sha256sum "$DEST" | tee "$DEST.sha256"
SIZE=$(stat -c%s "$DEST")
LIMIT=$((1900 * 1024 * 1024))
gh release view "$TAG" >/dev/null 2>&1 || gh release create "$TAG" --title "AIWS $TAG" --notes-file - <<EOF
Bootable openSUSE AIWS image.

## Live USB
1. Download the \`.iso\` (or the \`.iso.part-*\` pieces).
2. \`sha256sum -c aiws-*-live-x86_64.iso.sha256\`
3. Write the ISO: \`sudo dd if=aiws-*-live-x86_64.iso of=/dev/sdX bs=4M status=progress conv=fsync\`
   or use [Fedora Media Writer](https://getfedora.org/en/workstation/download/) / \`usbimager\`.

The **Install** image (when published) runs the openSUSE first-boot dialogs and asks for your username. There is no baked-in account.

Live USB session user is \`linux\`.
EOF
if [ "$SIZE" -gt "$LIMIT" ]; then
  echo "ISO is $SIZE bytes; splitting for GitHub's 2 GiB file cap"
  split -b 1900M -d -a 2 "$DEST" "$DEST.part-"
  rm -f "$DEST"
  gh release upload "$TAG" "$DEST.part-"* "$DEST.sha256" --clobber
  echo "Reassemble: cat $NAME.part-* > $NAME"
else
  gh release upload "$TAG" "$DEST" "$DEST.sha256" --clobber
fi
echo "published $TAG"
gh release view "$TAG"

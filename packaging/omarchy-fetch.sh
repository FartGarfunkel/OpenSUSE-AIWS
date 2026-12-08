#!/bin/bash
# Download the Omarchy release in packaging/omarchy.lock (once; cached) and check it.
#   packaging/omarchy-fetch.sh [DIR]   prints the tarball's path (DIR: also copy it there)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck disable=SC1091
source <(grep -E '^(tag|sha256)=' "$ROOT/packaging/omarchy.lock")
CACHE=${AIWS_SRC_CACHE:-$HOME/.cache/aiws-build/omarchy-src}
f=$CACHE/omarchy-$tag.tar.gz
mkdir -p "$CACHE"
if [[ ! -f $f ]]; then
  curl -fsSL --retry 3 -o "$f.part" "https://github.com/omacom/omarchy/archive/refs/tags/$tag.tar.gz"
  mv "$f.part" "$f"
fi
echo "$sha256  $f" | sha256sum -c --quiet - >&2 || { rm -f "$f"; echo "omarchy $tag: checksum mismatch" >&2; exit 1; }
if [[ -n ${1:-} ]]; then cp "$f" "$1/"; echo "$1/$(basename "$f")"; else echo "$f"; fi

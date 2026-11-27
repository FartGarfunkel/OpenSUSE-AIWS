#!/usr/bin/env bash
# Clone the four trees we actually need. Kernel-source is large; kernel is shallow.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENDOR="$ROOT/vendor"
mkdir -p "$VENDOR"
clone() {
  local dest="$1" url="$2"; shift 2
  if [[ -d "$dest/.git" ]]; then
    echo "exists $dest"
    return 0
  fi
  echo "clone $url -> $dest"
  git clone "$@" "$url" "$dest"
}
clone "$VENDOR/kernel-source" https://github.com/SUSE/kernel-source --single-branch -b stable
clone "$VENDOR/kernel" https://github.com/openSUSE/kernel --depth 1
# Official Tumbleweed/Leap KIWI descriptions live on Pagure, not github.com/openSUSE
clone "$VENDOR/kiwi-descriptions" https://code.opensuse.org/project/kiwi-descriptions.git
clone "$VENDOR/kiwi-examples" https://github.com/OSInside/kiwi-descriptions
clone "$VENDOR/Strata" https://github.com/Niko1221/Strata
echo "clones ok under $VENDOR"
du -sh "$VENDOR"/* 2>/dev/null || true

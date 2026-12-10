#!/bin/bash
# Download the ai-usagebar release in packaging/ai-usagebar.lock (once; cached) and check it:
# its sha256 must be the pinned one and its signature good from the pinned release key.
#   packaging/ai-usagebar-fetch.sh [DIR]    prints the tarball's path (DIR: also copy it there)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck disable=SC1091
source <(grep -E '^(version|sha256_x86_64|signing_key)=' "$ROOT/packaging/ai-usagebar.lock")
CACHE=${AIWS_SRC_CACHE:-$HOME/.cache/aiws-build/ai-usagebar-src}/$version
URL=https://github.com/akitaonrails/ai-usagebar/releases/download/v$version
t=ai-usagebar-linux-x86_64.tar.gz
mkdir -p "$CACHE"
for f in "$t" "$t.sig" ai-usagebar-signing-key.asc; do
  [[ -f $CACHE/$f ]] || { curl -fsSL --retry 3 -o "$CACHE/$f.part" "$URL/$f" && mv "$CACHE/$f.part" "$CACHE/$f"; }
done
echo "$sha256_x86_64  $CACHE/$t" | sha256sum -c --quiet - >&2 || { rm -f "$CACHE/$t"; echo "ai-usagebar $version: checksum mismatch" >&2; exit 1; }
G=$(mktemp -d); trap 'rm -rf "$G"' EXIT
GNUPGHOME=$G gpg --batch --quiet --import "$CACHE/ai-usagebar-signing-key.asc" 2>/dev/null
fpr=$(GNUPGHOME=$G gpg --batch --with-colons --fingerprint 2>/dev/null | awk -F: '/^fpr/ {print $10; exit}')
[[ $fpr == "$signing_key" ]] || { echo "ai-usagebar: the release key is $fpr, not the pinned $signing_key" >&2; exit 1; }
GNUPGHOME=$G gpg --batch --quiet --verify "$CACHE/$t.sig" "$CACHE/$t" 2>/dev/null || { echo "ai-usagebar $version: bad signature" >&2; exit 1; }
if [[ -n ${1:-} ]]; then cp "$CACHE/$t" "$1/"; echo "$1/$t"; else echo "$CACHE/$t"; fi

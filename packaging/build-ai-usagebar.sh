#!/bin/bash
# Build the ai-usagebar RPM (packaging/ai-usagebar.spec) from the checked upstream release
# into the build cache's extra packages (~/.cache/aiws-build/extra-rpms), where
# iso/publish-repo.sh and the ISO take it from. Nothing to do when it is there already.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
W=${AIWS_BUILD:-$HOME/.cache/aiws-build}
version=$(sed -n 's/^version=//p' "$ROOT/packaging/ai-usagebar.lock")
out=$W/extra-rpms/ai-usagebar-$version-0.x86_64.rpm
[[ -f $out ]] && { echo "$out"; exit 0; }
B=$(mktemp -d); trap 'rm -rf "$B"' EXIT
mkdir -p "$B/SOURCES" "$W/extra-rpms"
"$ROOT/packaging/ai-usagebar-fetch.sh" "$B/SOURCES" >/dev/null
rpmbuild -bb --quiet --define "_topdir $B" --define "ai_usagebar_version $version" \
  "$ROOT/packaging/ai-usagebar.spec" >"$B/build.log" 2>&1 || { tail -20 "$B/build.log" >&2; exit 1; }
rm -f "$W"/extra-rpms/ai-usagebar-*.rpm
cp "$B"/RPMS/x86_64/ai-usagebar-"$version"-0.x86_64.rpm "$out"
echo "$out"

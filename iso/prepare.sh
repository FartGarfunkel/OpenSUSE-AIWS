#!/bin/bash
# Turn upstream Agama's live ISO description into the AIWS installer ISO.
#
#   iso/prepare.sh <path-to-agama-checkout> [outdir]
#
# Output (default iso/build/) is ready for OBS (package "aiws-installer" in
# home:FartGarfunkel:AIWS) or a local `osc build` / kiwi-ng run.
# What changes vs. the official Tumbleweed installer:
#   * image name / ISO label: OpenSUSE-AIWS
#   * agama-products-opensuse -> agama-products-aiws (product: aiws.yaml)
#   * the AIWS pattern's tools are on the live medium, so `aiws` works in
#     the installer shell too (handy for hardware checks before installing)
# Everything else (kernel, firmware, bootloader, Agama itself) stays upstream.
set -euo pipefail
AGAMA=${1:?usage: iso/prepare.sh <agama-checkout> [outdir]}
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${2:-$HERE/build}
SRC=$AGAMA/live/src
[[ -f $SRC/agama-installer.kiwi ]] || { echo "no live/src/agama-installer.kiwi in $AGAMA" >&2; exit 1; }

rm -rf "$OUT"; mkdir -p "$OUT"
cp -a "$SRC"/. "$OUT"/
# Same tarballs Agama's live/Makefile makes (live-root.tar.xz, config-cdroot.tar.xz)
for d in live-root config-cdroot; do
  [[ -d $AGAMA/live/$d ]] || { echo "missing $AGAMA/live/$d" >&2; exit 1; }
  (cd "$AGAMA/live/$d" && find . -type f,l -not -name README.md | LC_ALL=C sort |
     tar -c -f - --format=gnu --owner=0 --group=0 --files-from -) | xz -c -9 -e >"$OUT/$d.tar.xz"
done

K=$OUT/aiws-installer.kiwi
mv "$OUT/agama-installer.kiwi" "$K"
[[ -f $OUT/agama-installer.changes ]] && mv "$OUT/agama-installer.changes" "$OUT/aiws-installer.changes"

sed -i \
  -e 's|<image schemaversion="\([0-9.]*\)" name="agama-installer">|<image schemaversion="\1" name="OpenSUSE-AIWS">|' \
  -e 's|<specification>Agama Live ISO</specification>|<specification>OpenSUSE AIWS installer (Agama, Tumbleweed)</specification>|' \
  -e 's|<package name="agama-products-opensuse"/>|<package name="agama-products-aiws"/>\n        <package name="aiws"/>\n        <package name="aiws-tui"/>|' \
  "$K"
# ISO volume label shown by firmware boot menus
sed -i -E 's|volid="[^"]*"|volid="OpenSUSE-AIWS"|' "$K"
# Only build the openSUSE flavor
printf '<multibuild>\n  <flavor>openSUSE</flavor>\n</multibuild>\n' >"$OUT/_multibuild"
rm -f "$OUT"/_multibuild_sles*

grep -q 'agama-products-aiws' "$K" || { echo "prepare: failed to patch products package" >&2; exit 1; }
grep -q 'name="OpenSUSE-AIWS"' "$K" || { echo "prepare: failed to rename image" >&2; exit 1; }
echo "AIWS installer description ready in $OUT"

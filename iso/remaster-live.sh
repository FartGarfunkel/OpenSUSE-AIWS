#!/bin/bash
# Build "OpenSUSE AIWS Live" from the official Tumbleweed KDE Live ISO:
# boots straight into the AIWS desktop (no install), with the normal
# "Install" option inside.
#
#   iso/remaster-live.sh <openSUSE-Tumbleweed-KDE-Live-x86_64-*.iso> [out.iso]
#
# Needs root (passwordless sudo): unpacks the live root with ownership,
# installs the AIWS pattern into it with zypper (package scripts run
# normally), repacks with mksusecd keeping the official boot setup.
set -euo pipefail
LIVE=$(readlink -f "${1:?usage: iso/remaster-live.sh <tumbleweed-kde-live.iso> [out.iso]}")
REPO=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/src/aiws/__init__.py")
OUT_ARG=${2:-}
W=${AIWS_BUILD:-$HOME/.cache/aiws-build}/live
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
# never starve the desktop: guard + capped scope (iso/guard.sh)
. "$(dirname "$(readlink -f "$0")")/guard.sh"
aiws_capped "$(readlink -f "$0")" "$@"
aiws_guard 5
OSS=$(oss_url)/ || die "openSUSE's package repository is unreachable right now; try again later"
sudo -n true 2>/dev/null || die "needs passwordless sudo (aiws security password off)"
for t in rpmbuild createrepo_c xorriso unsquashfs mksquashfs mksusecd; do command -v $t >/dev/null || die "missing $t"; done
S=$ROOT
R=$W/root

cleanup() {
  for m in dev/pts dev proc sys run; do mountpoint -q "$R/$m" 2>/dev/null && $S umount -l "$R/$m"; done
  true
}
on_exit() {
  local rc=$?
  cleanup
  # a failed build must not leave gigabytes behind (mounts are gone first)
  if (( rc != 0 )) && [[ -d $R ]] && ! findmnt -rn -o TARGET | grep -qF "$R/"; then $S rm -rf "$R"; fi
}
trap on_exit EXIT

# 1. AIWS RPMs (git HEAD) -----------------------------------------------------------
say "building AIWS $VERSION RPMs"
$S rm -rf "$W/rpm" "$W/repo"; mkdir -p "$W/rpm/SOURCES" "$W/rpm/SPECS" "$W/repo"
git -C "$REPO" archive --format=tar.gz --prefix="aiws-$VERSION/" -o "$W/rpm/SOURCES/aiws-$VERSION.tar.gz" HEAD
cp "$REPO/packaging/aiws-rpmlintrc" "$W/rpm/SOURCES/"; cp "$REPO/packaging/aiws.spec" "$W/rpm/SPECS/"
rpmbuild -bb --nodeps --define "_topdir $W/rpm" "$W/rpm/SPECS/aiws.spec" >"$W/rpm.log" 2>&1 || { tail "$W/rpm.log"; die rpmbuild; }
cp "$W"/rpm/RPMS/noarch/{aiws-[0-9],aiws-tui-,aiws-control-center-,aiws-hyprland-,patterns-aiws-}*.rpm "$W/repo/"
createrepo_c -q "$W/repo"

# 2. Unpack the live root -------------------------------------------------------------
say "unpacking the live system"
cleanup; $S rm -rf "$R" "$W/squashfs.img"
xorriso -osirrox on -indev "$LIVE" -extract /LiveOS/squashfs.img "$W/squashfs.img" >/dev/null 2>&1
$S unsquashfs -q -d "$R" "$W/squashfs.img" >/dev/null
SNAP=$(sed -n 's/^VERSION_ID="\{0,1\}\([0-9]*\)"\{0,1\}$/\1/p' "$R/usr/lib/os-release")
OUT=$(readlink -f "${OUT_ARG:-$REPO/iso/OpenSUSE-AIWS-$VERSION-Live-KDE-$SNAP-x86_64.iso}")

# 3. Install AIWS inside it --------------------------------------------------------------
say "installing the AIWS pattern into the live system (downloads deps from openSUSE)"
for m in dev proc sys run; do $S mkdir -p "$R/$m"; $S mount --bind "/$m" "$R/$m"; done
$S mount --bind /dev/pts "$R/dev/pts"
# keep the image's own resolv.conf exactly as shipped (usually absent: NetworkManager makes it)
RESOLV_BAK=""; if $S test -e "$R/etc/resolv.conf" -o -L "$R/etc/resolv.conf"; then RESOLV_BAK=$W/resolv.orig; $S cp -a "$R/etc/resolv.conf" "$RESOLV_BAK"; fi
$S cp --remove-destination /etc/resolv.conf "$R/etc/resolv.conf"
$S mkdir -p "$R/tmp/aiws-repo" && $S cp -a "$W/repo/." "$R/tmp/aiws-repo/"
$S chroot "$R" zypper --non-interactive --gpg-auto-import-keys --no-gpg-checks \
  --plus-repo dir:///tmp/aiws-repo --plus-repo "$OSS" install --no-recommends \
  patterns-aiws aiws aiws-tui aiws-control-center >"$W/zypper.log" 2>&1 && zrc=0 || zrc=$?
# 106 = "some repositories were skipped" (Tumbleweed mirrors mid-sync); the
# install itself succeeded. Every other non-zero code is a real failure.
case $zrc in
  0) ;;
  106) grep -q 'Installing: patterns-aiws' "$W/zypper.log" || { tail -30 "$W/zypper.log"; die "zypper failed (106)"; }
       echo "  note: some of the image's repositories were skipped (mirror sync); install completed" ;;
  *) tail -30 "$W/zypper.log"; die "zypper failed ($zrc)" ;;
esac
grep -E '^(The following|[0-9]+ new packages)' "$W/zypper.log" | tail -3 || true
$S chroot "$R" zypper --non-interactive clean --all >/dev/null
$S rm -rf "$R/tmp/aiws-repo" "$R/var/log/zypper.log"
$S rm -f "$R/etc/resolv.conf"
[[ -n $RESOLV_BAK ]] && $S cp -a "$RESOLV_BAK" "$R/etc/resolv.conf" && $S rm -f "$RESOLV_BAK"
cleanup

# 4. Repack -------------------------------------------------------------------------------
say "compressing the live system (a few minutes)"
mkdir -p "$W/overlay/LiveOS"; $S rm -f "$W/overlay/LiveOS/squashfs.img"
$S mksquashfs "$R" "$W/overlay/LiveOS/squashfs.img" -comp zstd -Xcompression-level 15 -b 1M -processors "$HEAVY_THREADS" -mem 768M -noappend -quiet -no-progress
$S chown "$(id -u):$(id -g)" "$W/overlay/LiveOS/squashfs.img"
say "writing $(basename "$OUT")"
ln -sfn "$LIVE" "$W/source.iso"; rm -f "$W/out.iso"
$S mksusecd --create "$W/out.iso" --application "OpenSUSE AIWS $VERSION Live" "$W/source.iso" "$W/overlay" \
  >"$W/mksusecd.log" 2>&1 || { tail -20 "$W/mksusecd.log"; die "mksusecd failed"; }
$S chown "$(id -u):$(id -g)" "$W/out.iso"; mv -f "$W/out.iso" "$OUT"
(cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" >"$(basename "$OUT").sha256")
$S rm -rf "$R"
say "done: $OUT ($(du -h "$OUT" | cut -f1))"

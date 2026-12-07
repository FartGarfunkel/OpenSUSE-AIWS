#!/bin/bash
# Build the OpenSUSE AIWS installer ISO from the official Tumbleweed DVD.
#
#   iso/remaster-dvd.sh <openSUSE-Tumbleweed-DVD-x86_64-*.iso> [out.iso]
#
# Result: the stock graphical Tumbleweed installer (YaST), fully offline.
# You pick language, disks, desktop (KDE, GNOME, Xfce, ...) and create your
# user as usual. AIWS rides along as a signed add-on repository on the same
# medium; its pattern is selected automatically with any desktop.
#
# Needs: rpm-build createrepo_c xorriso gpg zstd curl (no root).
set -euo pipefail
DVD=$(readlink -f "${1:?usage: iso/remaster-dvd.sh <tumbleweed-dvd.iso> [out.iso]}")
REPO=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$REPO/src/aiws/__init__.py")
_p=$(mktemp); rm -f "$_p"
xorriso -osirrox on -indev "$DVD" -extract /media.1/products "$_p" >/dev/null 2>&1 || true
SNAP=$(awk '{print $3}' "$_p" 2>/dev/null | sed 's/-0$//'); rm -f "$_p"
[[ -n $SNAP ]] || SNAP=unknown
OUT=$(readlink -f "${2:-$REPO/iso/OpenSUSE-AIWS-$VERSION-Tumbleweed-$SNAP-x86_64.iso}")
W=${AIWS_BUILD:-$HOME/.cache/aiws-build}          # no spaces: rpmbuild needs that
GNUPGHOME=${AIWS_GNUPGHOME:-$HOME/.local/share/aiws-build/gnupg}
OSS=https://download.opensuse.org/tumbleweed/repo/oss
EXTRA_PKGS="ollama python313-textual python313-pyside6 kitty nvtop btop fastfetch jetbrains-mono-fonts
  rsvg-convert zram-generator nodejs-default npm-default ripgrep fd fzf git-lfs podman"
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
for t in rpmbuild createrepo_c xorriso gpg zstd curl; do command -v $t >/dev/null || die "missing $t"; done
export GNUPGHOME
mkdir -p "$W" && rm -rf "$W/addon" "$W/media" "$W/rpm" && mkdir -p "$W/addon" "$W/media"

# 1. AIWS RPMs from the current git HEAD ----------------------------------------
say "building AIWS $VERSION RPMs"
mkdir -p "$W/rpm/SOURCES" "$W/rpm/SPECS"
git -C "$REPO" archive --format=tar.gz --prefix="aiws-$VERSION/" -o "$W/rpm/SOURCES/aiws-$VERSION.tar.gz" HEAD
[[ -z $(git -C "$REPO" status --porcelain -- src data system packaging bin) ]] ||
  echo "  note: uncommitted changes are NOT included (git HEAD is packaged)"
cp "$REPO/packaging/aiws-rpmlintrc" "$W/rpm/SOURCES/"; cp "$REPO/packaging/aiws.spec" "$W/rpm/SPECS/"
rpmbuild -bb --nodeps --define "_topdir $W/rpm" "$W/rpm/SPECS/aiws.spec" >"$W/rpm/build.log" 2>&1 ||
  { tail -20 "$W/rpm/build.log"; die "rpmbuild failed"; }
mkdir -p "$W/addon/noarch" "$W/addon/x86_64"
cp "$W"/rpm/RPMS/noarch/*.rpm "$W/addon/noarch/"
rm -f "$W/addon/noarch/agama-products-aiws-"*.rpm   # Agama product: not for the YaST DVD

# 2. Dependencies the DVD lacks, from the official OSS repo ----------------------
say "resolving packages the DVD does not carry"
M=$W/meta; mkdir -p "$M"
xorriso -osirrox on -indev "$DVD" -extract /repodata "$M/dvd-repodata" >/dev/null 2>&1
zstd -dqfc "$M"/dvd-repodata/*-primary.xml.zst >"$M/dvd-primary.xml"
curl -fsSL "$OSS/repodata/repomd.xml" -o "$M/oss-repomd.xml"
P=$(grep -oE 'repodata/[^"]+-primary\.xml\.zst' "$M/oss-repomd.xml" | head -1)
curl -fsSL "$OSS/$P" | zstd -dqc >"$M/oss-primary.xml"
# shellcheck disable=SC2086
python3 -I "$REPO/iso/resolve_deps.py" "$M/dvd-primary.xml" "$M/oss-primary.xml" $EXTRA_PKGS >"$M/extra.tsv" 2>"$M/unresolved.txt"
grep -v 'kmod(' "$M/unresolved.txt" | grep -q UNRESOLVED && die "unresolved: $(cat "$M/unresolved.txt")"
n=0
while IFS=$'\t' read -r name arch loc; do
  dest="$W/addon/$arch/$(basename "$loc")"
  mkdir -p "$(dirname "$dest")"
  cache="$W/cache/$(basename "$loc")"; mkdir -p "$W/cache"
  [[ -s $cache ]] || curl -fsSL --retry 3 -o "$cache" "$OSS/$loc"
  cp "$cache" "$dest"; n=$((n + 1))
done <"$M/extra.tsv"
say "verifying openSUSE signatures on $n packages"
rpm -K --quiet "$W"/addon/x86_64/*.rpm $(ls "$W"/addon/noarch/*.rpm | grep -v -e '/aiws' -e '/patterns-aiws') ||
  die "signature check failed"

# 3. Signed add-on repository ----------------------------------------------------
say "creating the signed AIWS add-on repository"
if ! gpg --list-secret-keys "OpenSUSE AIWS" >/dev/null 2>&1; then
  mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"
  gpg --batch --pinentry-mode loopback --passphrase '' --quick-gen-key \
    "OpenSUSE AIWS <aiws@localhost>" rsa4096 sign 5y
fi
createrepo_c -q --general-compress-type zstd "$W/addon"
gpg --batch --yes --armor --detach-sign -u "OpenSUSE AIWS" "$W/addon/repodata/repomd.xml"
gpg --batch --yes --armor --export "OpenSUSE AIWS" >"$W/addon/repodata/repomd.xml.key"
KEYID=$(gpg --with-colons --list-keys "OpenSUSE AIWS" | awk -F: '/^pub/{print tolower(substr($5,9))}')
cp "$W/addon/repodata/repomd.xml.key" "$W/media/gpg-pubkey-$KEYID.asc"
mkdir -p "$W/media/aiws/media.1"
printf 'OpenSUSE AIWS\n%s\n1\n' "$(date -u +%Y%m%d%H%M%S)" >"$W/media/aiws/media.1/media"

# 4. Tell YaST about it --------------------------------------------------------------
cat >"$W/media/add_on_products.xml" <<'EOF'
<?xml version="1.0"?>
<add_on_products xmlns="http://www.suse.com/1.0/yast2ns" xmlns:config="http://www.suse.com/1.0/configns">
  <product_items config:type="list">
    <product_item>
      <name>OpenSUSE AIWS</name>
      <url>relurl://aiws</url>
      <path>/</path>
      <ask_user config:type="boolean">false</ask_user>
      <selected config:type="boolean">true</selected>
      <check_name>OpenSUSE AIWS</check_name>
    </product_item>
  </product_items>
</add_on_products>
EOF

# 5. Boot menu title (GRUB/isolinux read these directly) ---------------------------
xorriso -osirrox on -indev "$DVD" -extract /EFI/BOOT/grub.cfg "$W/media/grub.cfg" \
  -extract /boot/x86_64/loader/isolinux.cfg "$W/media/isolinux.cfg" >/dev/null 2>&1
chmod u+w "$W/media/grub.cfg" "$W/media/isolinux.cfg"
sed -i "s/menuentry 'Installation'/menuentry 'Install OpenSUSE AIWS (Tumbleweed $SNAP)'/" "$W/media/grub.cfg"
sed -i 's/^\(\s*menu label\s*\)\^*Installation/\1^Install OpenSUSE AIWS/' "$W/media/isolinux.cfg"

# 6. Repack, keeping the original BIOS + UEFI boot setup ----------------------------
say "writing $(basename "$OUT")"
rm -f "$OUT"
xorriso -indev "$DVD" -outdev "$OUT" -boot_image any replay \
  -volid "openSUSE-Tumbleweed-DVD-x86_64" \
  -map "$W/addon" /aiws \
  -map "$W/media/aiws/media.1" /aiws/media.1 \
  -map "$W/media/add_on_products.xml" /add_on_products.xml \
  -map "$W/media/gpg-pubkey-$KEYID.asc" "/gpg-pubkey-$KEYID.asc" \
  -map "$W/media/grub.cfg" /EFI/BOOT/grub.cfg \
  -map "$W/media/isolinux.cfg" /boot/x86_64/loader/isolinux.cfg \
  -commit >"$W/xorriso.log" 2>&1 || { tail -20 "$W/xorriso.log"; die "xorriso failed"; }
(cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" >"$(basename "$OUT").sha256")
say "done: $OUT ($(du -h "$OUT" | cut -f1))"
say "write to USB: sudo dd if=\"$OUT\" of=/dev/sdX bs=4M status=progress conv=fsync"

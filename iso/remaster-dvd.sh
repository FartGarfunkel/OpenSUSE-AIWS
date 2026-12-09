#!/bin/bash
# Build the OpenSUSE AIWS installer ISO from the official Tumbleweed DVD.
#
#   iso/remaster-dvd.sh <openSUSE-Tumbleweed-DVD-x86_64-*.iso> [out.iso]
#
# Result: the stock graphical Tumbleweed installer (YaST), fully offline.
# You pick language, disks, desktop (KDE, GNOME, Xfce, ...) and create your
# user as usual. AIWS rides along as an add-on repository on the same medium
# (built and signed by openSUSE's own mksusecd), and every desktop choice
# includes the AIWS pattern.
#
# Needs: rpm-build xorriso zstd curl mksusecd (no root).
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
EXTRA_PKGS="ollama python313-textual python313-pyside6 kitty nvtop btop fastfetch jetbrains-mono-fonts
  rsvg-convert zram-generator nodejs-default npm-default ripgrep fd fzf git-lfs podman krohnkite yakuake
  hyprland hyprland-guiutils xdg-desktop-portal-hyprland xdg-desktop-portal-gtk uwsm waybar mako
  libnotify-tools fuzzel hyprlock swaylock hypridle hyprland-plugin-hyprbars tmux hyprpicker hyprpolkitagent swaybg wl-clipboard cliphist
  grim slurp swappy brightnessctl playerctl wireplumber nerdfonts-symbolsonly-fonts xdg-utils
  xdg-user-dirs glib2-tools pavucontrol NetworkManager-connection-editor
  zed blender godot krita gimp inkscape kdenlive obs-studio audacity tiled pixelorama distrobox gpg2
  discover6 discover6-backend-flatpak discover6-backend-packagekit discover6-notifier PackageKit-backend-zypp
  flatpak flatpak-remote-flathub myrlyn opi gearlever yast2-packager
  python313-mcp python313-gobject python313-atspi typelib-1_0-Atspi-2_0 python313-Pillow python313-websockets
  ydotool tesseract-ocr tesseract-ocr-traineddata-eng spectacle
  openSUSE-repos-Tumbleweed-NVIDIA"
# (openSUSE-repos-Tumbleweed-NVIDIA: the installer adds it by itself on NVIDIA PCs, as an
#  online install does; aiws-gpu-driver.service then installs NVIDIA's driver once online)
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
# never starve the desktop: guard + capped scope (iso/guard.sh)
. "$(dirname "$(readlink -f "$0")")/guard.sh"
aiws_capped "$(readlink -f "$0")" "$@"
aiws_guard 5
OSS=$(oss_url) || die "openSUSE's package repository is unreachable right now; try again later"
for t in rpmbuild xorriso zstd curl mksusecd; do command -v $t >/dev/null || die "missing $t"; done
# (a fresh cache has none of these yet: chmod failing there must not end the build under set -e)
mkdir -p "$W"; chmod -R u+w "$W/addon" "$W/media" "$W/rpm" 2>/dev/null || true
rm -rf "$W/addon" "$W/media" "$W/rpm" && mkdir -p "$W/addon" "$W/media"

# 1. AIWS RPMs from the current git HEAD ----------------------------------------
say "building AIWS $VERSION RPMs"
mkdir -p "$W/rpm/SOURCES" "$W/rpm/SPECS"
git -C "$REPO" archive --format=tar.gz --prefix="aiws-$VERSION/" -o "$W/rpm/SOURCES/aiws-$VERSION.tar.gz" HEAD
[[ -z $(git -C "$REPO" status --porcelain -- src data system packaging bin) ]] ||
  echo "  note: uncommitted changes are NOT included (git HEAD is packaged)"
"$REPO/packaging/omarchy-fetch.sh" "$W/rpm/SOURCES" >/dev/null || die "could not fetch Omarchy (packaging/omarchy.lock)"
cp "$REPO/packaging/aiws-rpmlintrc" "$W/rpm/SOURCES/"; cp "$REPO/packaging/aiws.spec" "$W/rpm/SPECS/"
rpmbuild -bb --nodeps --define "_topdir $W/rpm" --define "omarchy_tag $(sed -n 's/^tag=//p' "$REPO/packaging/omarchy.lock")" --define "aiws_release $(git -C "$REPO" rev-list --count HEAD)" "$W/rpm/SPECS/aiws.spec" >"$W/rpm/build.log" 2>&1 ||
  { tail -20 "$W/rpm/build.log"; die "rpmbuild failed"; }
# Sign our RPMs (the installer rejects unsigned packages: "integrity check
# failed"). A persistent AIWS build key lives outside the repo; mksusecd signs
# the add-on with the same key and puts it in the installer's trusted keyring.
export GNUPGHOME=${AIWS_GNUPGHOME:-$HOME/.local/share/aiws-build/gnupg}
SIGN_UID="OpenSUSE AIWS Build <aiws-build@localhost>"
if ! gpg --batch --list-secret-keys "$SIGN_UID" >/dev/null 2>&1; then
  say "creating the AIWS build signing key ($GNUPGHOME)"
  mkdir -p "$GNUPGHOME" && chmod 700 "$GNUPGHOME"
  gpg --batch --pinentry-mode loopback --passphrase '' --quick-gen-key "$SIGN_UID" rsa4096 sign 5y >/dev/null 2>&1
fi
SIGN_ID=$(gpg --batch --with-colons --list-secret-keys "$SIGN_UID" | awk -F: '/^sec/ {print $5; exit}')
# Prebuilt AIWS add-on packages that need compiling against the exact Tumbleweed
# snapshot (e.g. kwin6-effect-better-blur-dx, built in the VM from
# packaging/kwin6-effect-better-blur-dx.spec): signed and shipped like ours.
EXTRA_RPMS=${AIWS_EXTRA_RPMS:-$W/extra-rpms}
mkdir -p "$W/rpm/EXTRA"
for f in "$EXTRA_RPMS"/*.rpm; do [[ -f $f ]] && cp "$f" "$W/rpm/EXTRA/"; done
rpmsign --addsign --define "_gpg_name $SIGN_ID" --define "_gpg_path $GNUPGHOME" \
  --define "__gpg_sign_cmd %{__gpg} gpg --batch --no-verbose --no-armor --pinentry-mode loopback --passphrase '' -u %{_gpg_name} -sbo %{__signature_filename} %{__plaintext_filename}" \
  "$W"/rpm/RPMS/noarch/*.rpm $(ls "$W"/rpm/EXTRA/*.rpm 2>/dev/null) >/dev/null || die "rpmsign failed"
gpg --batch --armor --export-secret-keys "$SIGN_ID" >"$W/sign.key"; chmod 600 "$W/sign.key"
mkdir -p "$W/addon/noarch" "$W/addon/x86_64"
cp "$W"/rpm/RPMS/noarch/*.rpm "$W/addon/noarch/"
rm -f "$W/addon/noarch/agama-products-aiws-"*.rpm   # Agama product: not for the YaST DVD

# 2. Dependencies the DVD lacks, from the official OSS repo ----------------------
say "resolving packages the DVD does not carry"
M=$W/meta; [[ -d $M/dvd-repodata ]] && chmod -R u+w "$M/dvd-repodata" && rm -rf "$M/dvd-repodata"; mkdir -p "$M"
xorriso -osirrox on -indev "$DVD" -extract /repodata "$M/dvd-repodata" >/dev/null 2>&1
zstd -dqfc "$M"/dvd-repodata/*-primary.xml.zst >"$M/dvd-primary.xml"
# Tumbleweed republishes often: if the primary file rotates between the two
# downloads, fetch the index again (up to 4 tries).
for try in 1 2 3 4; do
  curl -fsSL "$OSS/repodata/repomd.xml" -o "$M/oss-repomd.xml" &&
    P=$(grep -oE 'repodata/[^"]+-primary\.xml\.zst' "$M/oss-repomd.xml" | head -1) &&
    curl -fsSL --retry 2 "$OSS/$P" -o "$M/oss-primary.zst" &&
    zstd -dqfc "$M/oss-primary.zst" >"$M/oss-primary.xml" && break
  (( try == 4 )) && die "could not download the openSUSE package index"
  echo "  index changed while downloading, retrying ($try)"; sleep $(( try * 15 ))
done
# non-oss: Steam (aiws-gaming) and its bootstrap; same openSUSE signing key
NONOSS=${OSS%/oss}/non-oss
for try in 1 2 3 4; do
  curl -fsSL "$NONOSS/repodata/repomd.xml" -o "$M/nonoss-repomd.xml" &&
    P=$(grep -oE 'repodata/[^"]+-primary\.xml\.zst' "$M/nonoss-repomd.xml" | head -1) &&
    curl -fsSL --retry 2 "$NONOSS/$P" -o "$M/nonoss-primary.zst" &&
    zstd -dqfc "$M/nonoss-primary.zst" >"$M/nonoss-primary.xml" && break
  (( try == 4 )) && die "could not download the openSUSE non-oss package index"
  echo "  non-oss index changed while downloading, retrying ($try)"; sleep $(( try * 15 ))
done
# shellcheck disable=SC2086
# What must ride along = everything our built RPMs Require or Recommend (read
# from the packages themselves, so it can never drift) + EXTRA_PKGS.
# (names our prebuilt extras provide are on the medium already: not wanted from OSS)
OURS=$(rpm -qp --provides $(ls "$W"/rpm/EXTRA/*.rpm 2>/dev/null) 2>/dev/null | awk '{print $1}' | sort -u)
rpm -qp --requires --recommends "$W"/rpm/RPMS/noarch/*.rpm 2>/dev/null |
  grep -vE '^(rpmlib\(|/|config\(|aiws|patterns-aiws|agama-products)' | sed -E 's/ (<|>|=|<=|>=) [^ )]+$//' |
  grep -vxF -f <(printf '%s\n' $OURS "__none__") | sort -u >"$M/wanted.txt"
# their own dependencies must ride along too
# (minus what they provide each other: fantasi needs omarchy-local-ai, which is one of them)
rpm -qp --requires $(ls "$W"/rpm/EXTRA/*.rpm 2>/dev/null) 2>/dev/null |
  grep -vE '^(rpmlib\(|/|config\()' | sed -E 's/ (<|>|=|<=|>=) [^ )]+$//' |
  grep -vxF -f <(printf '%s\n' $OURS "__none__") | sort -u >>"$M/wanted.txt"
# shellcheck disable=SC2086
python3 -I "$REPO/iso/resolve_deps.py" "$M/dvd-primary.xml" "$M/oss-primary.xml" --also "$M/nonoss-primary.xml=$NONOSS" \
  "@$M/wanted.txt" $EXTRA_PKGS >"$M/extra.tsv" 2>"$M/unresolved.txt"
# Judge each unresolved item on its own. Harmless: kernel-module rich deps,
# python-version conditionals, build-env markers. Anything else means a package
# on the medium would be uninstallable (e.g. Tumbleweed mid-rebuild); those
# packages are dropped from the medium and reported, never shipped broken.
BAD=$(sed -n 's/^UNRESOLVED: //p' "$M/unresolved.txt" | tr ',' '\n' | sed 's/^ *//' |
      grep -vE '^\(kmod\(|if python3[0-9]*-base|this-is-only-for-build-envs|^$' || true)
if [[ -n $BAD ]]; then
  echo "  warning: not installable from Tumbleweed right now, left off the medium:"
  echo "$BAD" | sed 's/^/    /'
fi
n=0
while IFS=$'\t' read -r name arch loc; do
  dest="$W/addon/$arch/$(basename "$loc")"
  mkdir -p "$(dirname "$dest")"
  cache="$W/cache/$(basename "$loc")"; mkdir -p "$W/cache"
  url=$OSS/$loc; [[ $loc == http* ]] && url=$loc     # non-oss entries come as full URLs
  [[ -s $cache ]] || curl -fsSL --retry 3 -o "$cache" "$url"
  cp "$cache" "$dest"; n=$((n + 1))
done <"$M/extra.tsv"
say "verifying openSUSE signatures on $n packages"
rpm -K --quiet "$W"/addon/x86_64/*.rpm $(ls "$W"/addon/noarch/*.rpm | grep -v -e '/aiws' -e '/patterns-aiws') ||
  die "signature check failed"
for f in "$W"/rpm/EXTRA/*.rpm; do   # ours (signed above with the AIWS key)
  [[ -f $f ]] || continue
  a=$(rpm -qp --qf '%{ARCH}' "$f"); mkdir -p "$W/addon/$a"; cp "$f" "$W/addon/$a/"
  echo "  + $(basename "$f") (AIWS build)"
done

# 3. Installer tweaks (overlay merged over the DVD) ---------------------------------
say "preparing installer overlay"
OV=$W/media/overlay; [[ -d $OV ]] && chmod -R u+w "$OV" && rm -rf "$OV"; mkdir -p "$OV/boot/x86_64" "$OV/EFI/BOOT" "$OV/boot/x86_64/loader"
xorriso -osirrox on -indev "$DVD" -extract /boot/x86_64/control.xml "$OV/boot/x86_64/control.xml" \
  -extract /EFI/BOOT/grub.cfg "$OV/EFI/BOOT/grub.cfg" \
  -extract /boot/x86_64/loader/isolinux.cfg "$OV/boot/x86_64/loader/isolinux.cfg" >/dev/null 2>&1
chmod -R u+w "$OV"
# every desktop role installs the AIWS pattern (still untickable in Software)
python3 -I - "$OV/boot/x86_64/control.xml" <<'PY'
import re, sys
f = sys.argv[1]; x = open(f).read(); n = 0
def add(m):
    global n
    role, pats = m.group(1), m.group(2)
    if role in ("kde", "gnome", "xfce", "generic_desktop") and "aiws" not in pats.split():
        n += 1
        return m.group(0).replace(pats, pats + " aiws")
    return m.group(0)
x = re.sub(r"<id>(\w+)</id>(?:(?!</system_role>).)*?<default_patterns>([^<]*)</default_patterns>", add, x, flags=re.S)
# KDE Plasma is the AIWS default: openSUSE marks its first role <no_default> (nothing
# preselected, the user must pick); without it the installer preselects KDE Plasma
x, nd = re.subn(r"(<id>kde</id>(?:(?!</system_role>).)*?)\s*<no_default[^>]*>true</no_default>", r"\1", x, flags=re.S)
open(f, "w").write(x)
print(f"  control.xml: aiws added to {n} desktop roles" + ("; KDE Plasma preselected" if nd else
      "; warning: could not preselect KDE Plasma (control.xml changed)"))
PY
sed -i "s/menuentry 'Installation'/menuentry 'Install OpenSUSE AIWS (Tumbleweed $SNAP)'/" "$OV/EFI/BOOT/grub.cfg"
sed -i '/^label linux/{n;s/menu label .*/menu label ^Install OpenSUSE AIWS/}' "$OV/boot/x86_64/loader/isolinux.cfg"

# 3b. Dark installer: dark version of YaST's own stylesheet, added to the
#     installation system (the moon button still offers the other themes)
say "dark installer theme"
DK=$W/media/instsys; Q=usr/share/YaST2/theme/current/wizard
[[ -d $DK ]] && chmod -R u+w "$DK" && rm -rf "$DK"; mkdir -p "$DK/$Q" "$W/media/instsys-src"
xorriso -osirrox on -indev "$DVD" -extract /boot/x86_64/root "$W/media/instsys-src/root.img" >/dev/null 2>&1
chmod u+w "$W/media/instsys-src/root.img"
rm -rf "$W/media/instsys-src/x"
unsquashfs -q -d "$W/media/instsys-src/x" "$W/media/instsys-src/root.img" "$Q/installation.qss" "$Q/installation_richtext.css" >/dev/null
python3 -I "$REPO/iso/installer-dark.py" "$W/media/instsys-src/x/$Q/installation.qss" \
  "$W/media/instsys-src/x/$Q/installation_richtext.css" "$DK/$Q"
# the first user may have no password (AIWS passwordless mode; set one later in Control Center)
unsquashfs -q -d "$W/media/instsys-src/y" "$W/media/instsys-src/root.img" \
  usr/share/YaST2/lib/users/dialogs/inst_user_first.rb usr/share/YaST2/lib/y2users/clients/inst_root_first.rb >/dev/null
python3 -I "$REPO/iso/installer-nopass.py" "$W/media/instsys-src/y" "$DK" ||
  echo "  warning: installer still requires a user password (YaST changed); everything else is unaffected"
rm -rf "$W/media/instsys-src"

# 4. mksusecd mounts the ISO itself when it has root; otherwise unpack it ------
# mksusecd cannot handle spaces in paths: stage everything under $W
ln -sfn "$DVD" "$W/source.iso"
SRC=$W/source.iso; RUN=()
if sudo -n true 2>/dev/null; then
  RUN=(sudo -n nice -n 15 ionice -c3)
else
  SRC=$W/dvd-tree
  if [[ ! -f $SRC/.from || $(cat "$SRC/.from") != "$(stat -c %s-%Y "$DVD")" ]]; then
    say "no root: unpacking the DVD instead of mounting it"
    [[ -d $SRC ]] && chmod -R u+w "$SRC" && rm -rf "$SRC"
    xorriso -osirrox on -indev "$DVD" -extract / "$SRC" >/dev/null 2>&1 || die "could not unpack $DVD"
    chmod -R u+w "$SRC"; stat -c %s-%Y "$DVD" >"$SRC/.from"
  fi
fi

# 5. Build with mksusecd: add-on repo, re-signed CHECKSUMS (key trusted by the
#    installer), original BIOS/UEFI/USB layout preserved ------------------------
command -v mksusecd >/dev/null || die "missing mksusecd (zypper in mksusecd)"
say "writing $(basename "$OUT") with mksusecd"
rm -f "$OUT"
# shellcheck disable=SC2046
"${RUN[@]}" mksusecd --create "$W/out.iso" --addon-name "OpenSUSE AIWS" --addon-alias aiws --addon-prio 90 \
  --sign-key "$W/sign.key" \
  --addon $(find "$W/addon" -name '*.rpm' | sort) \
  --volume "AIWS-TW-x86_64" --application "OpenSUSE AIWS $VERSION" \
  --instsys "$DK" "$SRC" "$OV" >"$W/mksusecd.log" 2>&1 || { tail -30 "$W/mksusecd.log"; die "mksusecd failed"; }
[[ ${#RUN[@]} -gt 0 ]] && sudo -n chown "$(id -u):$(id -g)" "$W/out.iso"
mv -f "$W/out.iso" "$OUT"; rm -f "$W/sign.key"
(cd "$(dirname "$OUT")" && sha256sum "$(basename "$OUT")" >"$(basename "$OUT").sha256")
# 6. Gate: install KDE + AIWS (and GNOME + AIWS) from this medium alone, as
#    the offline installer would. If the solver can't, the ISO is not shipped.
say "verifying an offline install from the new ISO (dry run)"
GM=$W/gate-mnt GR=$W/gate-root
sudo -n umount "$GM" 2>/dev/null || true; sudo -n rm -rf "$GR"; mkdir -p "$GM"
sudo -n mount -o loop,ro "$OUT" "$GM"
gate_ok=1
for role in "kde x11 base enhanced_base x11_yast yast2_basis aiws" "gnome base enhanced_base x11_yast yast2_basis aiws"; do
  sudo -n rm -rf "$GR"; sudo -n mkdir -p "$GR"
  Z=(sudo -n zypper --root "$GR" -n --gpg-auto-import-keys --no-gpg-checks)
  "${Z[@]}" ar "dir:$GM" dvd >/dev/null && "${Z[@]}" ar "dir:$GM/addons/aiws" aiws >/dev/null &&
    "${Z[@]}" ref >/dev/null 2>&1
  # shellcheck disable=SC2086
  if ! "${Z[@]}" install --dry-run -t pattern $role >"$W/gate.log" 2>&1; then
    gate_ok=0; echo "  FAILED for: $role"; grep -A8 'Problem' "$W/gate.log" | head -20
  else
    echo "  ok: ${role%% *} + aiws ($(grep -oE '[0-9]+ new packages' "$W/gate.log" | head -1))"
    # Recommended apps the solver would quietly leave out (a dependency the medium lacks:
    # Lutris once needed GnomeDesktop 3.0 next to the DVD's 4.0). Named, so they get fixed.
    if [[ $role == kde* ]]; then
      new=" $(sed -n '/NEW packages\? \(is\|are\) going to be installed/,/^$/p' "$W/gate.log" | tr '\n' ' ') "
      skipped=$(rpm -qp --recommends "$W"/rpm/RPMS/noarch/*.rpm 2>/dev/null | grep -v '^(' | sed 's/ .*//' | sort -u |
        grep -vx 'hyprlock' |      # known: Tumbleweed's hyprlock lags its library (swaylock stands in)
        while read -r n; do [[ $new == *" $n "* ]] || echo "$n"; done | tr '\n' ' ')
      if [[ -n ${skipped// } ]]; then
        gate_ok=0; echo "  FAILED: recommended but left out by the offline installer: $skipped"
      fi
    fi
    # GNOME (or any other desktop) must not drag Plasma in (Spectacle, the KWin blur effect once did)
    if [[ $role == gnome* ]] && grep -qw plasma6-workspace "$W/gate.log"; then
      gate_ok=0; echo "  FAILED: the GNOME install pulls in Plasma (plasma6-workspace)"
    fi
  fi
done
sudo -n umount "$GM"; sudo -n rm -rf "$GR"
(( gate_ok )) || { mv -f "$OUT" "$OUT.broken"; die "the ISO failed the install check (kept as $OUT.broken)"; }

say "done: $OUT ($(du -h "$OUT" | cut -f1))"
say "write to USB: sudo dd if=\"$OUT\" of=/dev/sdX bs=4M status=progress conv=fsync"

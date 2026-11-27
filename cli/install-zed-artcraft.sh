#!/bin/bash
# Zed + ArtCraft on AIWS.
#
# ArtCraft Launcher is the updater. It sits in the Plasma tray, checks the
# Craft suite feed, and installs new GitHub RPMs through zypper. This script
# only seeds the latest launcher (and any missing official apps) so the ISO
# ships with the suite. Do not pin RPM versions here.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin
export LANG=C
ARCH=x86_64
UA="AIWS-artcraft/1.0"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
cd "$TMP"

MATT_HOME=${SUDO_USER:+$(getent passwd "$SUDO_USER" | awk -F: '{print $6}')}
MATT_HOME=${MATT_HOME:-/etc/skel}
OWNER=root
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ]; then OWNER=$SUDO_USER
elif [ "$(id -u)" -ne 0 ]; then OWNER=$(id -un); MATT_HOME=$HOME
fi
LAUNCHER_BIN=/usr/bin/artcraft-launcher
AUTOSTART_ID=ai.storyteller.artcraft-launcher
AUTOSTART_NAME="${AUTOSTART_ID}.desktop"

# Resolve latest linux-x86_64.rpm the same way ArtCraft Launcher does:
# follow /releases/latest → tag, then SHA256SUMS.txt. Avoids the GitHub API quota.
github_latest_rpm() {
  # $1 = owner/repo   $2 = asset stem (photocraft, artcraft-launcher, …)
  local repo="$1" stem="$2" tag sums file
  tag=$(curl -sSI --retry 3 -A "$UA" "https://github.com/${repo}/releases/latest")
  tag=$(printf '%s\n' "$tag" | awk 'BEGIN{IGNORECASE=1} /^location:/ {gsub("\r",""); print $2; exit}' | sed 's|.*/||')
  [ -n "$tag" ] || return 1
  sums=$(curl -fsSL --retry 3 -A "$UA" \
    "https://github.com/${repo}/releases/download/${tag}/SHA256SUMS.txt") || return 1
  file=$(printf '%s\n' "$sums" | awk -v stem="$stem" '
    $2 ~ ("^" stem "-.*-linux-x86_64\\.rpm$") { print $2; exit }
  ')
  [ -n "$file" ] || return 1
  printf '%s\n' "https://github.com/${repo}/releases/download/${tag}/${file}"
}

install_rpm() {
  local url="$1" f
  f="$TMP/rpms/$(basename "${url%%\?*}")"
  mkdir -p "$TMP/rpms"
  echo "GET $url"
  if curl -fL --retry 3 -A "$UA" -o "$f" "$url"; then
    echo "  ok $(du -h "$f" | awk '{print $1}')"
    rpm -Uvh --force --nodeps "$f" || rpm -ivh --force --nodeps "$f"
    return 0
  fi
  echo "  FAIL $url" >&2
  rm -f "$f"
  return 1
}

have_bin() {
  command -v "$1" >/dev/null 2>&1
}

echo "== Zed =="
if ! have_bin zed && ! [ -x /usr/local/bin/zed ]; then
  curl -fL --retry 3 -A "$UA" -o zed.tar.gz \
    "https://github.com/zed-industries/zed/releases/latest/download/zed-linux-${ARCH}.tar.gz"
  mkdir -p /opt/zed
  tar -xzf zed.tar.gz -C /opt/zed --strip-components=1
  ln -sfn /opt/zed/bin/zed /usr/local/bin/zed
  if [ -f /opt/zed/share/applications/zed.desktop ]; then
    sed -i 's|^Exec=.*|Exec=/usr/local/bin/zed %U|' /opt/zed/share/applications/zed.desktop || true
    install -m 0644 /opt/zed/share/applications/zed.desktop /usr/share/applications/zed.desktop
  fi
  mkdir -p /usr/share/icons/hicolor/512x512/apps
  find /opt/zed -name 'zed.png' | head -1 | xargs -I{} cp {} /usr/share/icons/hicolor/512x512/apps/zed.png 2>/dev/null || true
fi
if [ -x /usr/local/bin/zed ]; then
  /usr/local/bin/zed --version 2>/dev/null || true
fi

echo "== ArtCraft Launcher (updater) =="
# Always refresh the launcher to GitHub latest. It then keeps the rest of the suite current.
if url=$(github_latest_rpm storytold/craft-launcher artcraft-launcher); then
  install_rpm "$url" || true
else
  echo "  WARN could not resolve latest launcher RPM" >&2
fi

echo "== Seed official Craft apps (missing only; launcher updates them later) =="
# Official catalog from storytold/craft-launcher crates/core catalog.rs.
# Tuple: binary  github-repo  rpm-stem
official=(
  "artcraft storytold/artcraft artcraft"
  "photocraft storytold/photocraft photocraft"
  "vectorcraft storytold/vectorcraft vectorcraft"
  "filmcraft storytold/filmcraft filmcraft"
  "lightcraft storytold/lightcraft lightcraft"
  "pdfcraft storytold/pdfcraft pdfcraft"
  "effectcraft storytold/effectcraft effectcraft"
  "anicraft storytold/anicraft anicraft"
  "designcraft storytold/designcraft designcraft"
  "figcraft storytold/figcraft figcraft"
  "wordcraft storytold/wordcraft wordcraft"
  "soundcraft storytold/soundcraft soundcraft"
  "deckcraft storytold/deckcraft deckcraft"
  "cadcraft storytold/cadcraft cadcraft"
  "gridcraft storytold/gridcraft gridcraft"
  "texturecraft storytold/texturecraft texturecraft"
  "materialcraft storytold/materialcraft materialcraft"
  "craft-anything storytold/craft-anything craft-anything"
)
community=(
  "solidcraft tangency-labs/solidcraft solidcraft"
  "mailcraft UCSLabs/mailcraft mailcraft"
)

failed=0
for row in "${official[@]}" "${community[@]}"; do
  set -- $row
  bin=$1 repo=$2 stem=$3
  if have_bin "$bin"; then
    echo "  HAVE $bin"
    continue
  fi
  if url=$(github_latest_rpm "$repo" "$stem"); then
    install_rpm "$url" || failed=$((failed + 1))
  else
    echo "  SKIP $bin (no linux-x86_64.rpm on latest release)"
  fi
done

write_autostart() {
  local dest=$1
  install -d "$(dirname "$dest")"
  cat >"$dest" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=ArtCraft Launcher
Comment=Install and update the Craft App Suite
Exec="/usr/bin/artcraft-launcher" --hidden
Icon=ai.storyteller.artcraft-launcher
Terminal=false
X-GNOME-Autostart-enabled=true
X-KDE-autostart-after=panel
X-KDE-startup-notify=false
DESKTOP
}

echo "== Autostart ArtCraft Launcher (tray, --hidden) =="
if [ -x "$LAUNCHER_BIN" ]; then
  write_autostart "/etc/xdg/autostart/${AUTOSTART_NAME}"
  if [ -d "$MATT_HOME" ]; then
    write_autostart "$MATT_HOME/.config/autostart/${AUTOSTART_NAME}"
    chown "$OWNER:" "$MATT_HOME/.config/autostart/${AUTOSTART_NAME}" 2>/dev/null || true
  fi
fi

# eframe storage for this launcher is ~/.local/share/<app-id>/app.ron
# (older egui builds used ~/.local/share/egui/<app-id>/). Default check_every is
# Hour (every 12 min). auto_update is off upstream; turn it on so the tray copy
# actually installs RPMs instead of only notifying.
seed_launcher_settings() {
  [ -d "$MATT_HOME" ] || return 0
  python3 - "$MATT_HOME" "$AUTOSTART_ID" <<'PY'
import pathlib, re, sys
home = pathlib.Path(sys.argv[1])
app_id = sys.argv[2]
wanted = '(auto_update:true,notify:true,check_every:Hour,close_to_tray:true)'
files = [
    home / ".local/share" / app_id / "app.ron",
    home / ".local/share/egui" / app_id / "app.ron",
]
for path in files:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        path.write_text('{\n    "settings": "%s",\n}\n' % wanted)
        continue
    text = path.read_text()
    if "auto_update:true" in text:
        continue
    if "auto_update:false" in text:
        path.write_text(text.replace("auto_update:false", "auto_update:true"))
        continue
    new, n = re.subn(r'("settings":\s*")\(', r'\1(auto_update:true,', text, count=1)
    if n:
        path.write_text(new)
PY
  chown -R "$OWNER:" "$MATT_HOME/.local/share/${AUTOSTART_ID}" \
    "$MATT_HOME/.local/share/egui" 2>/dev/null || true
}
seed_launcher_settings

echo "== installed =="
for b in zed artcraft-launcher artcraft photocraft vectorcraft filmcraft lightcraft pdfcraft \
         effectcraft anicraft designcraft figcraft wordcraft soundcraft deckcraft cadcraft \
         gridcraft texturecraft materialcraft craft-anything solidcraft mailcraft; do
  if have_bin "$b"; then
    echo "  HAVE $b -> $(command -v "$b")"
  else
    echo "  MISS $b"
  fi
done
echo "failed_downloads=$failed"
echo "updater=artcraft-launcher (autostart --hidden, auto_update on)"
kbuildsycoca6 --noincremental >/dev/null 2>&1 || true

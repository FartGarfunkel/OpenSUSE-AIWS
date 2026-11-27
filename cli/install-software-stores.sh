#!/bin/bash
# Ship the software stores and put them on the Plasma Start menu.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin
SRC=${SRC:-/usr/share/aiws}
CLI=${CLI:-$SRC/cli}
STORES=${STORES:-$SRC/plasma/stores}
MATT_HOME=/etc/skel

echo "== store packages =="
zypper -n in --no-recommends \
  discover6 discover6-backend-flatpak discover6-backend-packagekit \
  discover6-notifier \
  PackageKit PackageKit-backend-zypp \
  flatpak flatpak-remote-flathub \
  opi gearlever kdialog \
  yast2-control-center-qt yast2-packager libyui-qt-pkg16 yast2-qt-branding-openSUSE \
  || true

if ! rpm -q snapd >/dev/null 2>&1; then
  zypper -n ar -f https://download.opensuse.org/repositories/system:/snappy/openSUSE_Tumbleweed/ snappy || true
  zypper -n --gpg-auto-import-keys ref snappy || true
  zypper -n in snapd || true
fi
systemctl enable --now snapd.socket 2>/dev/null || true
systemctl enable snapd.service 2>/dev/null || true
ln -sfn /var/lib/snapd/snap /snap 2>/dev/null || true

echo "== store launchers =="
install -d /usr/local/share/applications /usr/local/share/desktop-directories \
  /etc/xdg/menus/applications-merged /usr/local/bin
if [ -f "$CLI/aiws-opi" ]; then
  install -m 0755 "$CLI/aiws-opi" /usr/local/bin/aiws-opi
fi
if [ -f "$CLI/aiws-snap-store" ]; then
  install -m 0755 "$CLI/aiws-snap-store" /usr/local/bin/aiws-snap-store
fi
if [ -d "$STORES" ]; then
  for f in "$STORES"/*.desktop; do
    [ -f "$f" ] || continue
    install -m 0644 "$f" "/usr/local/share/applications/$(basename "$f")"
  done
  if [ -f "$STORES/aiws-software.directory" ]; then
    install -m 0644 "$STORES/aiws-software.directory" \
      /usr/local/share/desktop-directories/aiws-software.directory
    install -m 0644 "$STORES/aiws-software.directory" \
      /usr/share/desktop-directories/aiws-software.directory
  fi
  if [ -f "$STORES/aiws-software.menu" ]; then
    install -m 0644 "$STORES/aiws-software.menu" \
      /etc/xdg/menus/applications-merged/aiws-software.menu
  fi
fi

# Keep a copy under /usr/share too so Kickoff finds them even if XDG_DATA_DIRS is trimmed.
install -d /usr/share/applications
for f in /usr/local/share/applications/aiws-*.desktop; do
  [ -f "$f" ] || continue
  install -m 0644 "$f" "/usr/share/applications/$(basename "$f")"
done

echo "== snap store (optional) =="
if command -v snap >/dev/null 2>&1; then
  timeout 180 snap install snap-store >/tmp/aiws-snap-store.log 2>&1 || \
    echo "  snap-store skipped ($(tail -1 /tmp/aiws-snap-store.log 2>/dev/null || echo timeout))"
fi

echo "== Kickoff favorites =="
FAVES='preferred://browser,applications:org.kde.discover.desktop,applications:aiws-flathub.desktop,applications:org.opensuse.YaST.desktop,applications:aiws-yast-software.desktop,applications:it.mijorus.gearlever.desktop,applications:aiws-opi.desktop,applications:aiws-snap-store.desktop,applications:org.kde.dolphin.desktop,applications:systemsettings.desktop'
if [ -f "$MATT_HOME/.config/plasma-org.kde.plasma.desktop-appletsrc" ]; then
  python3 - "$MATT_HOME/.config/plasma-org.kde.plasma.desktop-appletsrc" "$FAVES" <<'PY' || true
import pathlib, re, sys
path = pathlib.Path(sys.argv[1])
faves = sys.argv[2]
text = path.read_text()
# Kickoff General group
pat = re.compile(r'(\[Containments\]\[\d+\]\[Applets\]\[\d+\]\[Configuration\]\[General\]\n)(.*?)(?=\n\[|\Z)', re.S)
def add(block):
    head, body = block.group(1), block.group(2)
    lines = [ln for ln in body.splitlines() if not ln.startswith("favorites=") and not ln.startswith("favoritesPortedToKAstats=")]
    lines = ["favoritesPortedToKAstats=false", "favorites=" + faves] + lines
    return head + "\n".join(lines) + ("\n" if not body.endswith("\n") else "")
new, n = pat.subn(lambda m: add(m) if "icon=" in m.group(2) or "favorites" in m.group(2) or m.group(0).count("\n") < 8 else m.group(0), text)
# If the Kickoff General group only has icon=..., still match it
if n == 0:
    pat2 = re.compile(r'(plugin=org\.kde\.plasma\.kickoff\n\n\[Containments\]\[\d+\]\[Applets\]\[\d+\]\[Configuration\]\n.*?\n\[Containments\]\[\d+\]\[Applets\]\[\d+\]\[Configuration\]\[General\]\n)(.*?)(?=\n\[|\Z)', re.S)
    new, n = pat2.subn(lambda m: m.group(1) + "favoritesPortedToKAstats=false\nfavorites=" + faves + "\n" + m.group(2), text)
path.write_text(new if n else text)
print("kickoff_groups_updated", n)
PY
  chown root:root "$MATT_HOME/.config/plasma-org.kde.plasma.desktop-appletsrc" 2>/dev/null || true
fi

rebuild_menu() {
  local u home uid runtime
  u=${SUDO_USER:-}
  [ -n "$u" ] && [ "$u" != root ] || return 0
  home=$(getent passwd "$u" | awk -F: '{print $6}')
  uid=$(getent passwd "$u" | awk -F: '{print $3}')
  runtime=/run/user/$uid
  [ -S "$runtime/bus" ] || return 0
  runuser -u "$u" -- env \
    HOME="$home" USER="$u" \
    XDG_RUNTIME_DIR="$runtime" \
    XDG_DATA_HOME="$home/.local/share" \
    XDG_CONFIG_HOME="$home/.config" \
    XDG_CACHE_HOME="$home/.cache" \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    XDG_CURRENT_DESKTOP=KDE \
    XDG_MENU_PREFIX=plasma- \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    WAYLAND_DISPLAY=wayland-1 \
    DISPLAY=:0 \
    kbuildsycoca6 --noincremental 2>/dev/null || true
  runuser -u "$u" -- env \
    XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    qdbus6 org.kde.KSycoca /kbuildsycoca org.kde.KSycoca.recreate >/dev/null 2>&1 || true
  runuser -u "$u" -- env \
    XDG_RUNTIME_DIR="$runtime" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime/bus" \
    qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript '
var faves = [
  "preferred://browser",
  "applications:org.kde.discover.desktop",
  "applications:aiws-flathub.desktop",
  "applications:org.opensuse.YaST.desktop",
  "applications:aiws-yast-software.desktop",
  "applications:it.mijorus.gearlever.desktop",
  "applications:aiws-opi.desktop",
  "applications:aiws-snap-store.desktop",
  "applications:org.kde.dolphin.desktop",
  "applications:systemsettings.desktop"
];
var panels = panels();
for (var j = 0; j < panels.length; j++) {
  var widgets = panels[j].widgets();
  for (var k = 0; k < widgets.length; k++) {
    var w = widgets[k];
    if (w.type === "org.kde.plasma.kickoff") {
      w.currentConfigGroup = ["General"];
      w.writeConfig("favoritesPortedToKAstats", false);
      w.writeConfig("favorites", faves);
      w.reloadConfig();
    }
  }
}
' 2>/dev/null || true
  # KActivities favorites (Plasma 6 Kickoff default path)
  for app in org.kde.discover.desktop aiws-flathub.desktop org.opensuse.YaST.desktop \
             aiws-yast-software.desktop it.mijorus.gearlever.desktop aiws-opi.desktop \
             aiws-snap-store.desktop; do
    busctl --user --machine="${u}@.host" call \
      org.kde.ActivityManager /ActivityManager/Resources/Linking \
      org.kde.ActivityManager.ResourcesLinking.LinkResourceToActivity sss \
      org.kde.plasma.favorites.applications "applications:$app" :global \
      >/dev/null 2>&1 || true
  done
}

rebuild_menu || true

echo "== store launchers installed =="
ls -1 /usr/local/share/applications/*.desktop /usr/share/applications/aiws-*.desktop 2>/dev/null
echo "done"

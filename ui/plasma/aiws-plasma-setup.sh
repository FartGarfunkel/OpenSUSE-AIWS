#!/bin/bash
# Apply AIWS branding on a stock Tumbleweed Plasma desktop.
# Panel stays unlocked and fully editable (Edit Panel / Add Widgets).
set -euo pipefail
ICON=/usr/share/pixmaps/aiws-start.png
WALL=/usr/share/wallpapers/aiws/default.png
export DISPLAY="${DISPLAY:-:0}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"

if command -v plasma-apply-wallpaperimage >/dev/null && [ -f "$WALL" ]; then
  plasma-apply-wallpaperimage "$WALL" || true
fi
if command -v plasma-apply-colorscheme >/dev/null; then
  plasma-apply-colorscheme AIWS || plasma-apply-colorscheme BreezeDark || true
fi
if command -v kwriteconfig6 >/dev/null; then
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key library org.kde.kwin.aurorae
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key theme kwin4_decoration_qml_aiws
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnLeft ""
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnRight IAX
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key BorderSize Tiny
fi
if command -v plasma-apply-desktoptheme >/dev/null; then
  plasma-apply-desktoptheme breeze-dark || true
fi
# Do not run plasma-apply-lookandfeel here: it resets the panel layout.

QDBUS=""
for c in qdbus6 qdbus-qt6 qdbus; do
  if command -v "$c" >/dev/null; then QDBUS="$c"; break; fi
done
[ -n "$QDBUS" ] || exit 0
[ -f "$ICON" ] || exit 0

# Wait until plasmashell is actually on DBus.
for _ in $(seq 1 30); do
  "$QDBUS" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "print('ok')" >/dev/null 2>&1 && break
  sleep 1
done

"$QDBUS" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "
var icon = '$ICON';
var all = panels();
for (var i = 0; i < all.length; i++) {
  var p = all[i];
  p.location = 'bottom';
  p.hiding = 'none';
  var widgets = p.widgets();
  var hasKickoff = false;
  var hasIconTasks = false;
  for (var j = 0; j < widgets.length; j++) {
    var w = widgets[j];
    if (w.type === 'org.kde.plasma.kickoff' || w.type === 'org.kde.plasma.kicker') {
      hasKickoff = true;
      w.currentConfigGroup = ['General'];
      w.writeConfig('icon', icon);
      w.reloadConfig();
    }
    if (w.type === 'org.kde.plasma.icontasks') {
      hasIconTasks = true;
    }
  }
  if (!hasKickoff) {
    var k = p.addWidget('org.kde.plasma.kickoff');
    k.currentConfigGroup = ['General'];
    k.writeConfig('icon', icon);
  }
  if (!hasIconTasks) {
    p.addWidget('org.kde.plasma.icontasks');
  }
}
" || true

echo "aiws plasma setup: kickoff=$ICON"

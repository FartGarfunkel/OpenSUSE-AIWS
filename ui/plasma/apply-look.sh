#!/bin/bash
# Apply AIWS look on a running Plasma 6 session.
set -euo pipefail
export DISPLAY="${DISPLAY:-:0}"
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"

if command -v plasma-apply-colorscheme >/dev/null; then
  plasma-apply-colorscheme AIWS || plasma-apply-colorscheme BreezeDark || true
fi
if command -v plasma-apply-desktoptheme >/dev/null; then
  plasma-apply-desktoptheme breeze-dark || true
fi
if command -v plasma-apply-wallpaperimage >/dev/null; then
  plasma-apply-wallpaperimage /usr/share/wallpapers/aiws/default.png || true
fi

# Native KWin decoration: 1px geeko frames, compact dark titlebars (not an HTML overlay).
if command -v kwriteconfig6 >/dev/null; then
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key library org.kde.kwin.aurorae
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key theme kwin4_decoration_qml_aiws
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnLeft ""
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key ButtonsOnRight IAX
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key BorderSize Tiny
  kwriteconfig6 --file kwinrc --group org.kde.kdecoration2 --key BorderSizeAuto false
  kwriteconfig6 --file kdeglobals --group WM --key activeForeground "140,224,50"
  kwriteconfig6 --file kdeglobals --group WM --key activeBackground "43,54,47"
  kwriteconfig6 --file kdeglobals --group WM --key inactiveForeground "147,161,151"
  kwriteconfig6 --file kdeglobals --group WM --key inactiveBackground "20,26,22"
  kwriteconfig6 --file kdeglobals --group WM --key frame "94,163,28"
fi

QDBUS=$(command -v qdbus6 || command -v qdbus || true)
if [ -n "$QDBUS" ]; then
  "$QDBUS" org.kde.KWin /KWin reconfigure || true
  "$QDBUS" org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript '
var ds = desktops();
for (var i = 0; i < ds.length; i++) {
  var d = ds[i];
  d.currentConfigGroup = ["General"];
  d.writeConfig("filterType", 2);
  d.writeConfig("filterFiles", "*");
  d.writeConfig("showToolbox", false);
  d.reloadConfig();
}
var panels = panels();
for (var j = 0; j < panels.length; j++) {
  var p = panels[j];
  p.location = "bottom";
  var widgets = p.widgets();
  for (var k = 0; k < widgets.length; k++) {
    var w = widgets[k];
    if (w.type === "org.kde.plasma.kickoff") {
      w.currentConfigGroup = ["General"];
      w.writeConfig("icon", "/usr/share/pixmaps/aiws-start.png");
      w.reloadConfig();
    }
  }
}
' || true
fi
echo "aiws look applied"

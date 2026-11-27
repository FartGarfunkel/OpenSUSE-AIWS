#!/bin/bash
# Point the Plasma Start (Kickoff) button at the Geeko AI icon.
# Run as the logged-in user after plasmashell is up. Panel stays fully editable.
set -e
ICON=/usr/share/pixmaps/aiws-start.png
WALL=/usr/share/wallpapers/aiws/default.png
export DISPLAY="${DISPLAY:-:0}"
if command -v plasma-apply-wallpaperimage >/dev/null && [ -f "$WALL" ]; then
  plasma-apply-wallpaperimage "$WALL" || true
fi
# Kickoff icon via Plasma script
if command -v qdbus >/dev/null || command -v qdbus6 >/dev/null; then
  QDBUS=$(command -v qdbus6 || command -v qdbus)
  $QDBUS org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript "
var icon = '$ICON';
var all = panels();
for (var i = 0; i < all.length; i++) {
  var p = all[i];
  p.location = 'bottom';
  var widgets = p.widgets();
  for (var j = 0; j < widgets.length; j++) {
    var w = widgets[j];
    if (w.type === 'org.kde.plasma.kickoff' || w.type === 'org.kde.plasma.kicker') {
      w.currentConfigGroup = ['General'];
      w.writeConfig('icon', icon);
      w.reloadConfig();
    }
  }
}
" || true
fi
echo "kickoff icon -> $ICON"

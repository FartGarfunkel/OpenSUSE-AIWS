#!/bin/bash
# Push the working tree's AIWS code into the running VM (/usr/lib/aiws) without rebuilding the ISO.
#   vm/deploy.sh            code + data
#   vm/deploy.sh --session  also re-run per-user setup in the live session
H=$(cd "$(dirname "$0")" && pwd); REPO=$(dirname "$H")
tar -C "$REPO" --exclude=__pycache__ -cf - bin src data system packaging | "$H/vmssh.sh" '
  set -e; d=/usr/lib/aiws; st=/var/tmp/aiws-deploy; rm -rf $st; mkdir -p $st; tar -C $st -xf -
  # only changed files, each swapped in atomically: rewriting a file in place
  # (e.g. the wallpaper) makes Plasma reload a half-written image
  rsync -rlc --delay-updates $st/ $d/; rm -rf $st
  install -m0755 $d/system/libexec/aiws-privileged /usr/libexec/aiws/aiws-privileged
  install -m0755 $d/system/libexec/aiws-core /usr/libexec/aiws/aiws-core
  install -m0755 $d/system/libexec/aiws-notifications /usr/libexec/aiws/aiws-notifications
  install -m0755 $d/system/libexec/aiws-better-blur /usr/libexec/aiws/aiws-better-blur
  install -m0755 $d/system/libexec/aiws-hyprbars /usr/libexec/aiws/aiws-hyprbars
  install -m0644 $d/system/systemd/aiws-hyprbars*.service /usr/lib/systemd/system/
  install -m0644 $d/system/systemd/user/aiws-* /usr/lib/systemd/user/
  install -m0644 $d/system/systemd/aiws-better-blur*.service /usr/lib/systemd/system/
  cp -a $d/data/kwin/aiws-desk $d/data/kwin/aiws-glass /usr/share/kwin/scripts/ 2>/dev/null || true
  install -Dm0644 $d/data/menus/aiws-artcraft.menu /etc/xdg/menus/applications-merged/aiws-artcraft.menu
  install -Dm0644 $d/data/menus/aiws-artcraft.directory /usr/share/desktop-directories/aiws-artcraft.directory
  install -Dm0644 -t /usr/share/kio/servicemenus $d/data/kio/servicemenus/*.desktop
  install -m0644 $d/data/applications/*.desktop /usr/share/applications/
  install -Dm0644 $d/data/shell/aiws.fish /usr/share/fish/vendor_conf.d/aiws.fish
  # AIWS Hyprland session (aiws-hyprland package layout)
  install -m0755 $d/bin/aiws-hypr $d/bin/start-aiws-hyprland /usr/bin/
  rm -f /etc/systemd/system/aiws-desktop2@.service
  install -Dm0644 $d/system/systemd/aiws-desktop2@.service /usr/lib/systemd/system/aiws-desktop2@.service
  install -Dm0644 $d/system/polkit/45-aiws-session.rules /usr/share/polkit-1/rules.d/45-aiws-session.rules
  # changed files only, each swapped in atomically: a running Hyprland reloads its
  # config on every change and must never see a half-copied tree
  mkdir -p /usr/share/aiws/hypr && rsync -rlc --delay-updates $d/data/hypr/default $d/data/hypr/user \
    $d/data/hypr/LICENSE.omarchy /usr/share/aiws/hypr/
  install -Dm0644 $d/data/icons/aiws.svg /usr/share/icons/hicolor/scalable/apps/aiws.svg
  for n in 16 22 24 32 48 64 128 256 512; do
    install -Dm0644 $d/data/icons/aiws-terminal/$n.png /usr/share/icons/hicolor/${n}x${n}/apps/aiws-terminal.png
  done
  gtk-update-icon-cache -qf /usr/share/icons/hicolor 2>/dev/null || true
  [ -d $d/data/plasma ] && { mkdir -p /usr/share/plasma/plasmoids; for p in $d/data/plasma/plasmoids/*/; do [ -d "$p" ] && cp -a "$p" /usr/share/plasma/plasmoids/; done; } || true
  systemctl daemon-reload
  echo deployed'
# Omarchy's pieces (aiws-omarchy): the pinned release + data/omarchy-overrides + the hosting
# patch (packaging/omarchy-hosted.py), sent only when one changed (a stamp in the tree)
stamp=$({ cat "$REPO/packaging/omarchy.lock" "$REPO/packaging/omarchy-tree.sh" "$REPO/packaging/omarchy-hosted.py"
          find "$REPO/data/omarchy-overrides" -type f -print0 | sort -z | xargs -0 cat; } | sha256sum | cut -c1-16)
if [[ $("$H/vmssh.sh" "cat /usr/lib/aiws/omarchy/.aiws-stamp 2>/dev/null") != "$stamp" ]]; then
  t=$(mktemp -d); "$REPO/packaging/omarchy-tree.sh" "$("$REPO/packaging/omarchy-fetch.sh")" "$t/omarchy" "$REPO"
  echo "$stamp" >"$t/omarchy/.aiws-stamp"
  tar -C "$t" -cf - omarchy | "$H/vmssh.sh" 'set -e; st=/var/tmp/aiws-omarchy; rm -rf $st; mkdir -p $st; tar -C $st -xf -
    rsync -rlc --delete --delay-updates $st/omarchy/ /usr/lib/aiws/omarchy/; rm -rf $st
    ln -sf /usr/lib/aiws/bin/aiws-omarchy /usr/bin/aiws-omarchy
    ln -sf /usr/lib/aiws/bin/omarchy-notification-send /usr/bin/omarchy-notification-send
    echo "omarchy tree updated"'
  rm -rf "$t"
fi
if [[ ${1:-} == --session ]]; then
  "$H/vmssh.sh" -u "${VM_USER:-admin}" 'export XDG_RUNTIME_DIR=/run/user/$(id -u) DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE; aiws setup' 2>&1 | tail -15
fi

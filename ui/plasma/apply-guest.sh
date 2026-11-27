#!/bin/bash
# Run as root on the AIWS image after Plasma is installed.
# System-wide look + /etc/skel. The installer (or Live user) creates the account.
set -euo pipefail

ICON_SRC=${ICON_SRC:-/usr/share/pixmaps/aiws-start.png}
WALL_SRC=${WALL_SRC:-/usr/share/wallpapers/aiws/default.png}
LAYOUT_PANEL=${LAYOUT_PANEL:-/usr/share/aiws/plasma/defaultPanel-layout.js}
LAYOUT_DESK=${LAYOUT_DESK:-/usr/share/aiws/plasma/desktop-layout.js}
SKEL=${SKEL:-/etc/skel}

install -d /usr/share/pixmaps /usr/share/wallpapers/aiws
install -d /usr/share/wallpapers/AIWS/contents/images
install -d /usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents
install -d /usr/share/plasma/shells/org.kde.plasma.desktop/contents
install -d /etc/sddm.conf.d /etc/xdg/autostart
install -d "$SKEL/.config/autostart" "$SKEL/.config"
install -d /usr/share/icons/hicolor/256x256/apps /usr/share/icons/hicolor/48x48/apps
install -d /usr/local/bin /usr/share/aiws/plasma

if [ -f "$LAYOUT_PANEL" ]; then
  install -m 0644 "$LAYOUT_PANEL" \
    /usr/share/plasma/layout-templates/org.kde.plasma.desktop.defaultPanel/contents/layout.js
fi
if [ -f "$LAYOUT_DESK" ]; then
  install -m 0644 "$LAYOUT_DESK" \
    /usr/share/plasma/shells/org.kde.plasma.desktop/contents/main.js
fi

if [ -f "$ICON_SRC" ]; then
  if [ "$ICON_SRC" != /usr/share/pixmaps/aiws-start.png ]; then
    install -m 0644 "$ICON_SRC" /usr/share/pixmaps/aiws-start.png
  fi
  install -m 0644 "$ICON_SRC" /usr/share/icons/hicolor/256x256/apps/start-here-kde.png
  install -m 0644 "$ICON_SRC" /usr/share/icons/hicolor/256x256/apps/start-here.png
  install -m 0644 "$ICON_SRC" /usr/share/icons/hicolor/48x48/apps/start-here-kde.png
  gtk-update-icon-cache -f /usr/share/icons/hicolor >/dev/null 2>&1 || true
fi

if [ -f "$WALL_SRC" ]; then
  if [ "$WALL_SRC" != /usr/share/wallpapers/aiws/default.png ]; then
    install -m 0644 "$WALL_SRC" /usr/share/wallpapers/aiws/default.png
  fi
  install -m 0644 "$WALL_SRC" /usr/share/wallpapers/AIWS/contents/images/1920x1080.png
  cat > /usr/share/wallpapers/AIWS/metadata.json << 'JSON'
{
    "KPlugin": {
        "Authors": [ { "Name": "openSUSE" } ],
        "Id": "AIWS",
        "License": "CC-BY-SA",
        "Name": "AIWS Geeko"
    }
}
JSON
fi

install -m 0755 /usr/share/aiws/plasma/aiws-plasma-setup.sh /usr/local/bin/aiws-plasma-setup.sh
sddm_src=/usr/share/aiws/plasma/sddm.conf
[ -f "$sddm_src" ] || sddm_src=/usr/share/aiws/plasma/sddm.conf.d
install -m 0644 "$sddm_src" /etc/sddm.conf.d/aiws.conf

if [ -f /usr/share/wayland-sessions/plasmawayland.desktop ]; then
  sed -i 's/^Session=.*/Session=plasmawayland/' /etc/sddm.conf.d/aiws.conf
elif [ -f /usr/share/wayland-sessions/plasma.desktop ]; then
  sed -i 's/^Session=.*/Session=plasma/' /etc/sddm.conf.d/aiws.conf
elif [ -f /usr/share/xsessions/plasmax11.desktop ]; then
  sed -i 's/^Session=.*/Session=plasmax11/' /etc/sddm.conf.d/aiws.conf
  sed -i 's/^DisplayServer=.*/DisplayServer=x11/' /etc/sddm.conf.d/aiws.conf
fi

for desk in autostart-term.desktop autostart-btop.desktop autostart-gpu.desktop autostart-proc.desktop autostart-setup.desktop; do
  [ -f "/usr/share/aiws/plasma/$desk" ] || continue
  install -m 0644 "/usr/share/aiws/plasma/$desk" "/etc/xdg/autostart/${desk}"
  install -m 0644 "/usr/share/aiws/plasma/$desk" "$SKEL/.config/autostart/${desk}"
done
install -m 0644 /usr/share/aiws/plasma/autostart-term.desktop /etc/xdg/autostart/aiws-term.desktop 2>/dev/null || true
install -m 0644 /usr/share/aiws/plasma/autostart-btop.desktop /etc/xdg/autostart/aiws-cpu.desktop 2>/dev/null || true
install -m 0644 /usr/share/aiws/plasma/autostart-gpu.desktop /etc/xdg/autostart/aiws-gpu.desktop 2>/dev/null || true
install -m 0644 /usr/share/aiws/plasma/autostart-proc.desktop /etc/xdg/autostart/aiws-proc.desktop 2>/dev/null || true
install -m 0644 /usr/share/aiws/plasma/autostart-setup.desktop /etc/xdg/autostart/aiws-plasma-setup.desktop 2>/dev/null || true
if [ -f /usr/share/aiws/plasma/autostart-artcraft-launcher.desktop ]; then
  install -m 0644 /usr/share/aiws/plasma/autostart-artcraft-launcher.desktop \
    /etc/xdg/autostart/ai.storyteller.artcraft-launcher.desktop
fi
if [ -x /usr/share/aiws/cli/install-software-stores.sh ]; then
  /usr/share/aiws/cli/install-software-stores.sh || true
fi
install -m 0644 /usr/share/aiws/plasma/kwinrulesrc "$SKEL/.config/kwinrulesrc"
install -m 0644 /usr/share/aiws/plasma/kwinrulesrc /etc/xdg/kwinrulesrc
rm -f /etc/xdg/autostart/aiws-overlay.desktop

install -d /usr/share/color-schemes "$SKEL/.local/share/color-schemes"
if [ -f /usr/share/aiws/plasma/AIWS.colors ]; then
  install -m 0644 /usr/share/aiws/plasma/AIWS.colors /usr/share/color-schemes/AIWS.colors
  install -m 0644 /usr/share/aiws/plasma/AIWS.colors "$SKEL/.local/share/color-schemes/AIWS.colors"
fi
if [ -d /usr/share/aiws/plasma/aurorae/kwin4_decoration_qml_aiws ]; then
  install -d /usr/share/kwin/decorations "$SKEL/.local/share/kwin/decorations"
  rm -rf /usr/share/kwin/decorations/kwin4_decoration_qml_aiws
  cp -a /usr/share/aiws/plasma/aurorae/kwin4_decoration_qml_aiws /usr/share/kwin/decorations/
  cp -a /usr/share/aiws/plasma/aurorae/kwin4_decoration_qml_aiws "$SKEL/.local/share/kwin/decorations/"
fi
if [ -f /usr/share/aiws/plasma/kwinrc-deco ]; then
  python3 - << PY
from pathlib import Path
src = Path("/usr/share/aiws/plasma/kwinrc-deco").read_text()
for dstp in (Path("$SKEL/.config/kwinrc"), Path("/etc/xdg/kwinrc")):
    dstp.parent.mkdir(parents=True, exist_ok=True)
    text = dstp.read_text() if dstp.exists() else ""
    start = text.find("[org.kde.kdecoration2]")
    if start >= 0:
        end = text.find("\\n[", start + 1)
        if end < 0:
            end = len(text)
        text = text[:start].rstrip() + "\\n\\n" + src.strip() + "\\n" + (text[end:].lstrip("\\n") if end < len(text) else "")
    else:
        text = text.rstrip() + "\\n\\n" + src.strip() + "\\n"
    dstp.write_text(text)
PY
fi
install -d /etc/xdg/kitty "$SKEL/.config/kitty"
if [ -f /usr/share/aiws/kitty/kitty.conf ]; then
  install -m 0644 /usr/share/aiws/kitty/kitty.conf /etc/xdg/kitty/kitty.conf
  install -m 0644 /usr/share/aiws/kitty/kitty.conf "$SKEL/.config/kitty/kitty.conf"
fi
if [ -f /usr/share/aiws/kitty/hud.conf ]; then
  install -m 0644 /usr/share/aiws/kitty/hud.conf /etc/xdg/kitty/hud.conf
  install -m 0644 /usr/share/aiws/kitty/hud.conf "$SKEL/.config/kitty/hud.conf"
fi
if [ -f /usr/share/aiws/kitty/desktop-shell.session ]; then
  install -m 0644 /usr/share/aiws/kitty/desktop-shell.session /etc/xdg/kitty/desktop-shell.session
  install -m 0644 /usr/share/aiws/kitty/desktop-shell.session "$SKEL/.config/kitty/desktop-shell.session"
fi
if [ -f /usr/share/aiws/kitty/aiws_keep_splits.py ]; then
  install -m 0644 /usr/share/aiws/kitty/aiws_keep_splits.py /etc/xdg/kitty/aiws_keep_splits.py
  install -m 0644 /usr/share/aiws/kitty/aiws_keep_splits.py "$SKEL/.config/kitty/aiws_keep_splits.py"
fi
if [ -f /usr/share/aiws/cli/aiws-strata-monitor ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-strata-monitor /usr/local/bin/aiws-strata-monitor
fi
if [ -d /usr/share/aiws/konsole ]; then
  install -d "$SKEL/.local/share/konsole" "$SKEL/.config"
  cp -a /usr/share/aiws/konsole/. "$SKEL/.local/share/konsole/"
  if [ -f /usr/share/aiws/konsole/konsolerc ]; then
    install -m 0644 /usr/share/aiws/konsole/konsolerc "$SKEL/.config/konsolerc"
  fi
fi
if [ -f /usr/share/aiws/watchdog/aiws-core-monitor ]; then
  install -m 0755 /usr/share/aiws/watchdog/aiws-core-monitor /usr/local/bin/aiws-core-monitor
fi
if [ -f /usr/share/aiws/hud/aiws-hud ]; then
  install -m 0755 /usr/share/aiws/hud/aiws-hud /usr/local/bin/aiws-hud
fi

cat > "$SKEL/.xinitrc" << 'XINIT'
#!/bin/sh
exec /usr/local/bin/aiws-startplasma
XINIT
chmod 0755 "$SKEL/.xinitrc"

install -d "$SKEL/.config/gtk-3.0" "$SKEL/.config/gtk-4.0" /etc/environment.d
if [ -f /usr/share/aiws/plasma/kdeglobals ]; then
  install -m 0644 /usr/share/aiws/plasma/kdeglobals /etc/xdg/kdeglobals
  install -m 0644 /usr/share/aiws/plasma/kdeglobals "$SKEL/.config/kdeglobals"
fi
if [ -f /usr/share/aiws/plasma/gtk3-settings.ini ]; then
  install -m 0644 /usr/share/aiws/plasma/gtk3-settings.ini "$SKEL/.config/gtk-3.0/settings.ini"
  install -m 0644 /usr/share/aiws/plasma/gtk3-settings.ini "$SKEL/.config/gtk-4.0/settings.ini"
fi
if [ -f /usr/share/aiws/plasma/environment.d ]; then
  install -m 0644 /usr/share/aiws/plasma/environment.d /etc/environment.d/10-aiws-dark.conf
fi

rm -f /etc/systemd/system/getty@tty1.service.d/autologin.conf 2>/dev/null || true
mkdir -p /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/noclear.conf << 'UNIT'
[Service]
TTYVTDisallocate=no
UNIT

install -d /etc/X11/xorg.conf.d
if [ -f /usr/share/aiws/plasma/20-libinput.conf ]; then
  install -m 0644 /usr/share/aiws/plasma/20-libinput.conf /etc/X11/xorg.conf.d/20-libinput.conf
fi

if [ -f /usr/share/aiws/cli/aiws-provision ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-provision /usr/libexec/aiws-provision
  install -m 0644 /usr/share/aiws/cli/aiws-provision.service /etc/systemd/system/aiws-provision.service
  systemctl enable aiws-provision.service || true
fi

systemctl set-default graphical.target
systemctl disable --now display-manager-legacy.service 2>/dev/null || true
systemctl enable --force sddm.service

echo "apply-guest: sessions:"
ls -1 /usr/share/xsessions /usr/share/wayland-sessions 2>/dev/null || true
echo "apply-guest done"

#!/bin/bash
# Runs inside the image at build time (KIWI config.sh).
set -eux
groupadd -f ai-ops
groupadd -f wheel 2>/dev/null || true
CLI=/usr/share/aiws/cli
[ -d "$CLI" ] || CLI=/image/cli
if [ -f "$CLI/00-aiws-open" ]; then
  install -m 0440 "$CLI/00-aiws-open" /etc/sudoers.d/00-aiws-open
fi
if [ -f "$CLI/10-aiws-nopasswd.rules" ]; then
  install -m 0644 "$CLI/10-aiws-nopasswd.rules" /etc/polkit-1/rules.d/10-aiws-nopasswd.rules
fi
if [ -f /usr/local/bin/ai ] || [ -f "$CLI/ai" ]; then
  install -m 0755 "${CLI}/ai" /usr/local/bin/ai 2>/dev/null || true
fi
install -d /usr/share/aiws/cli /usr/share/aiws/strata /opt/aiws/strata /etc/aiws/keys.d /var/lib/aiws
if [ -d /image/cli ] && [ /image/cli != "$CLI" ]; then
  cp -a /image/cli/. /usr/share/aiws/cli/
fi
if [ -d /image/scripts ]; then
  install -d /usr/share/aiws/scripts
  install -m 0755 /image/scripts/update-strata.sh /usr/share/aiws/scripts/update-strata.sh 2>/dev/null || true
  install -m 0755 /image/scripts/check-strata-keep.sh /usr/share/aiws/scripts/check-strata-keep.sh 2>/dev/null || true
fi
if [ -d /image/watchdog ]; then
  install -d /usr/share/aiws/watchdog
  cp -a /image/watchdog/. /usr/share/aiws/watchdog/
fi
if [ -f /image/docs/AI-CORE.md ]; then
  install -d /usr/share/aiws/docs
  install -m 0644 /image/docs/AI-CORE.md /usr/share/aiws/docs/AI-CORE.md
fi
STRATA_SRC=""
for d in /usr/share/aiws/vendor/Strata/terminal /image/vendor/Strata/terminal; do
  [ -d "$d/strata_cli" ] && STRATA_SRC=$d && break
done
if [ -n "$STRATA_SRC" ]; then
  install -d /usr/share/aiws/strata
  cp -a "$STRATA_SRC/strata_cli" /usr/share/aiws/strata/
  [ -d "$STRATA_SRC/strata_control" ] && cp -a "$STRATA_SRC/strata_control" /usr/share/aiws/strata/
  if [ -f "$STRATA_SRC/tools/gguf_reader.py" ]; then
    install -d /usr/share/aiws/strata/tools
    install -m 0644 "$STRATA_SRC/tools/gguf_reader.py" /usr/share/aiws/strata/tools/gguf_reader.py
    : >/usr/share/aiws/strata/tools/__init__.py
  fi
  if [ -f "$STRATA_SRC/bin/strata" ]; then
    install -d /usr/share/aiws/strata/bin
    install -m 0755 "$STRATA_SRC/bin/strata" /usr/share/aiws/strata/bin/strata
  fi
  if [ -d "$STRATA_SRC/data/experimental-speed-projection" ]; then
    install -d /usr/share/aiws/strata/data
    cp -a "$STRATA_SRC/data/experimental-speed-projection" /usr/share/aiws/strata/data/
  fi
fi
if [ -x /usr/share/aiws/cli/install-ai-stack.sh ]; then
  /usr/share/aiws/cli/install-ai-stack.sh || true
fi
if [ -x /usr/share/aiws/cli/install-zed-artcraft.sh ]; then
  /usr/share/aiws/cli/install-zed-artcraft.sh || true
fi
if [ -x /usr/share/aiws/cli/install-software-stores.sh ]; then
  /usr/share/aiws/cli/install-software-stores.sh || true
fi
if [ -x /usr/local/libexec/aiws-root ]; then
  :
elif [ -f /usr/share/aiws/cli/aiws-root ]; then
  install -m 0755 /usr/share/aiws/cli/aiws-root /usr/local/libexec/aiws-root
  for cmd in zypper rpm snapper systemctl; do
    ln -sf /usr/local/libexec/aiws-root "/usr/local/bin/$cmd"
  done
fi
install -d /usr/share/wallpapers/aiws /usr/share/pixmaps /etc/xdg/aiws /etc/polkit-1/rules.d
install -d /usr/local/bin /etc/systemd/system /var/log/ai-cli
chmod 0750 /var/log/ai-cli
chgrp ai-ops /var/log/ai-cli 2>/dev/null || true

if [ -f /image/assets/wallpaper.jpg ]; then
  install -m 0644 /image/assets/wallpaper.jpg /usr/share/wallpapers/aiws/default.jpg
fi
if [ -f /image/assets/start-icon.png ]; then
  install -m 0644 /image/assets/start-icon.png /usr/share/pixmaps/aiws-start.png
fi
if [ -f /image/assets/wallpaper.png ]; then
  install -m 0644 /image/assets/wallpaper.png /usr/share/wallpapers/aiws/default.png
fi

install -d /usr/share/aiws/plasma /usr/share/aiws/kitty /usr/share/aiws/hud /etc/sddm.conf.d
UI=/usr/share/aiws/ui
[ -d "$UI" ] || UI=/image/ui
if [ -d "$UI/plasma" ]; then
  cp -a "$UI/plasma/." /usr/share/aiws/plasma/
fi
if [ -d "$UI/kitty" ]; then
  cp -a "$UI/kitty/." /usr/share/aiws/kitty/
fi
if [ -d "$UI/konsole" ]; then
  install -d /usr/share/aiws/konsole
  cp -a "$UI/konsole/." /usr/share/aiws/konsole/
fi
if [ -d "$UI/hud" ]; then
  cp -a "$UI/hud/." /usr/share/aiws/hud/
fi
if [ -d "$UI/fish" ]; then
  install -d /etc/skel/.config/fish /etc/fish
  install -m 0644 "$UI/fish/config.fish" /etc/skel/.config/fish/config.fish
  install -m 0644 "$UI/fish/config.fish" /etc/fish/config.fish
fi
if [ -d "$UI/fastfetch" ]; then
  install -d /usr/share/aiws/fastfetch /etc/skel/.config/fastfetch
  install -m 0644 "$UI/fastfetch/config.jsonc" /usr/share/aiws/fastfetch/config.jsonc
  install -m 0644 "$UI/fastfetch/config.jsonc" /etc/skel/.config/fastfetch/config.jsonc
fi
if [ -f "$CLI/aiws-provision" ]; then
  install -m 0755 "$CLI/aiws-provision" /usr/libexec/aiws-provision
  install -m 0644 "$CLI/aiws-provision.service" /etc/systemd/system/aiws-provision.service
  systemctl enable aiws-provision.service || true
fi
# Live USB: greeter can autologin the live user. Install ISO leaves the greeter.
if echo "${kiwi_profiles:-}" | grep -q Live && getent passwd linux >/dev/null; then
  if [ -f /etc/sddm.conf.d/aiws.conf ]; then
    grep -q '^User=' /etc/sddm.conf.d/aiws.conf || sed -i '/^\[Autologin\]/a User=linux' /etc/sddm.conf.d/aiws.conf
  fi
fi
if [ -x /usr/share/aiws/plasma/apply-guest.sh ]; then
  /usr/share/aiws/plasma/apply-guest.sh || true
fi

systemctl set-default graphical.target || true
rm -f /etc/systemd/system/display-manager.service
systemctl enable sddm.service || ln -sfn /usr/lib/systemd/system/sddm.service /etc/systemd/system/display-manager.service
if echo "${kiwi_profiles:-}" | grep -q Install; then
  systemctl enable YaST2-Firstboot.service 2>/dev/null || true
fi

true
exit 0

#!/bin/bash
# OpenSUSE AIWS installer for an existing openSUSE Tumbleweed system.
#
#   sudo ./install.sh                 # install + passwordless mode for you
#   sudo ./install.sh --keep-passwords
#   sudo ./install.sh --uninstall
#   sudo ./install.sh --no-hyprland     # skip the extra "AIWS Hyprland" login session
#   sudo ./install.sh --no-apps         # skip the default apps (aiws apps)
#
# Re-runnable. It installs the same files the aiws RPM ships (see
# packaging/aiws.spec): fresh installs from the AIWS ISO get them as packages.
set -euo pipefail

SRC=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
PREFIX=/usr/lib/aiws
GREEN=$'\033[38;2;115;186;37m'; RESET=$'\033[0m'; RED=$'\033[31m'
say() { echo "${GREEN}▸${RESET} $*"; }
die() { echo "${RED}✗${RESET} $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run with sudo: sudo $0 $*"
grep -q 'opensuse-tumbleweed\|opensuse-slowroll' /etc/os-release || die "this is for openSUSE Tumbleweed"

USER_NAME=${SUDO_USER:-}
PASSWORDLESS=1
UNINSTALL=0
WITH_OLLAMA=1
WITH_HYPRLAND=1
WITH_APPS=1
while (( $# )); do
  case "$1" in
    --keep-passwords) PASSWORDLESS=0 ;;
    --user) USER_NAME=$2; shift ;;
    --no-ollama) WITH_OLLAMA=0 ;;
    --no-hyprland) WITH_HYPRLAND=0 ;;
    --no-apps) WITH_APPS=0 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
  shift
done

if (( UNINSTALL )); then
  systemctl disable --now aiws-core.service aiws-core-boot.service aiws-core-boot-ok.service aiws-apps-firstboot.service 2>/dev/null || true
  systemctl disable --now 'aiws-ydotoold@*.service' 2>/dev/null || true
  say "Removing AIWS system files (your ~/.config/aiws, agents and models stay)"
  [[ -n $USER_NAME ]] && "$PREFIX/system/libexec/aiws-privileged" nopass-disable "$USER_NAME" 2>/dev/null || true
  rm -rf "$PREFIX" /usr/bin/aiws /usr/libexec/aiws /usr/lib/zypp/plugins/commit/aiws \
    /usr/lib/systemd/user/aiws-*.{service,timer} /usr/lib/systemd/system/aiws-core*.service /usr/lib/systemd/system/aiws-inference.slice /usr/share/kwin/scripts/aiws-desk /usr/share/kwin/scripts/aiws-keys /etc/systemd/zram-generator.conf /usr/share/polkit-1/actions/org.opensuse.aiws.policy \
    /usr/share/applications/aiws-*.desktop /usr/share/icons/hicolor/scalable/apps/aiws.svg \
    /usr/share/plasma/plasmoids/org.opensuse.aiws /usr/share/icons/hicolor/256x256/apps/aiws-start.png /usr/share/wallpapers/AIWS \
    /usr/share/fish/vendor_conf.d/aiws.fish /usr/share/fish/vendor_completions.d/aiws.fish /etc/sudoers.d/50-aiws-nopass /etc/xdg/autostart/aiws-setup.desktop \
    /etc/polkit-1/rules.d/40-aiws-nopass.rules /etc/systemd/system/ollama.service.d/50-aiws.conf \
    /usr/share/aiws /usr/bin/start-aiws-hyprland /usr/bin/aiws-hypr \
    /usr/share/wayland-sessions/aiws-hyprland.desktop /usr/share/uwsm/plugins/start_aiws_hyprland.sh \
    /usr/lib/systemd/system/aiws-apps-firstboot.service /usr/lib/tmpfiles.d/aiws.conf \
    /usr/lib/systemd/system/aiws-ydotoold@.service
  # Apps installed through `aiws apps` stay (they are normal packages/flatpaks); see aiws apps remove.
  sed -i '/^# >>> aiws >>>$/,/^# <<< aiws <<<$/d' /etc/bash.bashrc.local 2>/dev/null || true
  useradd -D 2>/dev/null | grep -qx 'SHELL=/usr/bin/fish' && useradd -D -s /bin/bash >/dev/null 2>&1 || true
  say "Done. sudo is back to the Tumbleweed default."
  exit 0
fi

PY=$(python3 -c 'import sys; print(f"python3{sys.version_info.minor}")')
PKGS=(curl git nodejs-default npm-default "$PY-textual" "$PY-pyside6" "$PY-psutil" "$PY-rich"
      btop nvtop fastfetch libnotify-tools
      kitty jetbrains-mono-fonts rsvg-convert zram-generator power-profiles-daemon
      fish fzf w3m poppler-tools)   # the AIWS Shell (fish) + its pickers, URL and PDF viewers
(( WITH_OLLAMA )) && PKGS+=(ollama)
# AIWS Hands (aiws hands): MCP server that lets agents see and use the desktop (same list as the aiws-hands RPM)
PKGS+=("$PY-mcp" "$PY-gobject" "$PY-atspi" typelib-1_0-Atspi-2_0 "$PY-Pillow" "$PY-websockets"
       ydotool wl-clipboard tesseract-ocr tesseract-ocr-traineddata-eng glib2-tools xdg-utils)
rpm -q --quiet plasma6-workspace && PKGS+=(spectacle)
# Omarchy's keys on Plasma (aiws keys): auto-tiling + the drop-down agent console
rpm -q --quiet plasma6-workspace && PKGS+=(krohnkite yakuake)
# The "AIWS Hyprland" session (same list as the aiws-hyprland RPM, docs/HYPRLAND.md)
(( WITH_HYPRLAND )) && PKGS+=(hyprland hyprland-guiutils xdg-desktop-portal-hyprland xdg-desktop-portal-gtk
      uwsm waybar mako fuzzel hyprlock hypridle hyprpicker hyprpolkitagent swaybg wl-clipboard cliphist
      grim slurp swappy brightnessctl playerctl wireplumber nerdfonts-symbolsonly-fonts xdg-utils
      xdg-user-dirs glib2-tools pavucontrol)
# Default apps from Tumbleweed OSS (data/catalog/apps.json, source zypper, default true);
# Discover only where Plasma is. Vendor apps (Vivaldi, VS Code, Claude, ...) follow
# through aiws-apps-firstboot.service below.
if (( WITH_APPS )); then
  mapfile -t APP_PKGS < <(python3 -I - "$SRC/data/catalog/apps.json" <<'PY'
import json, sys
for a in json.load(open(sys.argv[1], encoding="utf-8"))["apps"]:
    if a["source"] == "zypper" and a.get("default"):
        print("\n".join(a["packages"]))
PY
)
  rpm -q --quiet plasma6-workspace || APP_PKGS=("${APP_PKGS[@]/discover6*/}")
  for p in "${APP_PKGS[@]}"; do [[ -n $p ]] && PKGS+=("$p"); done
  PKGS+=(gpg2)
fi
say "Installing packages: ${PKGS[*]}"
zypper -n --quiet install --no-recommends "${PKGS[@]}"

say "Installing AIWS to $PREFIX"
rm -rf "$PREFIX.new"
mkdir -p "$PREFIX.new"
cp -a "$SRC/bin" "$SRC/src" "$SRC/data" "$SRC/system" "$PREFIX.new/"
find "$PREFIX.new" -name '__pycache__' -prune -exec rm -rf {} +
chown -R root:root "$PREFIX.new"; chmod -R go-w "$PREFIX.new"
rm -rf "$PREFIX"; mv "$PREFIX.new" "$PREFIX"
ln -sf "$PREFIX/bin/aiws" /usr/bin/aiws

install -Dm0755 "$PREFIX/system/libexec/aiws-privileged" /usr/libexec/aiws/aiws-privileged
install -Dm0755 "$PREFIX/system/libexec/aiws-core" /usr/libexec/aiws/aiws-core
install -Dm0755 "$PREFIX/system/libexec/aiws-firstboot" /usr/libexec/aiws/aiws-firstboot
install -Dm0755 "$PREFIX/system/zypp/aiws-commit-plugin" /usr/lib/zypp/plugins/commit/aiws
install -Dm0644 -t /usr/lib/systemd/system "$PREFIX"/system/systemd/aiws-core*.service "$PREFIX"/system/systemd/aiws-inference.slice \
  "$PREFIX"/system/systemd/aiws-apps-firstboot.service
install -Dm0644 "$PREFIX/system/systemd/aiws-ydotoold@.service" /usr/lib/systemd/system/aiws-ydotoold@.service  # AIWS Hands input
install -Dm0644 "$PREFIX/system/tmpfiles/aiws.conf" /usr/lib/tmpfiles.d/aiws.conf
systemd-tmpfiles --create /usr/lib/tmpfiles.d/aiws.conf
install -Dm0644 "$PREFIX/system/zram-generator.conf" /etc/systemd/zram-generator.conf
install -d /usr/share/wallpapers && rm -rf /usr/share/wallpapers/AIWS && cp -aL "$PREFIX/data/wallpapers/AIWS" /usr/share/wallpapers/
cp -a "$PREFIX/data/kwin/aiws-desk" /usr/share/kwin/scripts/ 2>/dev/null || { install -d /usr/share/kwin/scripts && cp -a "$PREFIX/data/kwin/aiws-desk" /usr/share/kwin/scripts/; }
cp -a "$PREFIX/data/kwin/aiws-keys" /usr/share/kwin/scripts/
install -d /usr/share/plasma/plasmoids && rm -rf /usr/share/plasma/plasmoids/org.opensuse.aiws \
  && cp -a "$PREFIX/data/plasma/plasmoids/org.opensuse.aiws" /usr/share/plasma/plasmoids/
install -Dm0644 "$PREFIX/data/branding/start-icon-256.png" /usr/share/icons/hicolor/256x256/apps/aiws-start.png
install -Dm0644 -t /usr/lib/systemd/user "$PREFIX"/system/systemd/user/*
install -Dm0644 "$PREFIX/system/polkit/org.opensuse.aiws.policy" /usr/share/polkit-1/actions/org.opensuse.aiws.policy
install -Dm0644 -t /usr/share/applications "$PREFIX"/data/applications/*.desktop
install -Dm0644 "$PREFIX/data/icons/aiws.svg" /usr/share/icons/hicolor/scalable/apps/aiws.svg
install -Dm0644 "$PREFIX/data/shell/aiws.fish" /usr/share/fish/vendor_conf.d/aiws.fish
install -d /usr/share/fish/vendor_completions.d   # completions from this exact tree (falls back to the shipped copy)
PYTHONPATH="$PREFIX/src" AIWS_HOME="$PREFIX" python3 -m aiws shell completions >/usr/share/fish/vendor_completions.d/aiws.fish 2>/dev/null \
  || install -m0644 "$PREFIX/data/shell/completions/aiws.fish" /usr/share/fish/vendor_completions.d/aiws.fish
# AIWS Shell: new accounts get fish (like the RPM). Existing accounts keep theirs: `aiws shell fish`
useradd -D -s /usr/bin/fish >/dev/null 2>&1 || true
install -Dm0644 "$PREFIX/data/autostart/aiws-setup.desktop" /etc/xdg/autostart/aiws-setup.desktop
if (( WITH_HYPRLAND )); then
  say "Adding the \"AIWS Hyprland\" login session (your current desktop stays the default)"
  rm -rf /usr/share/aiws/hypr && install -d /usr/share/aiws/hypr
  cp -a "$PREFIX/data/hypr/default" "$PREFIX/data/hypr/user" "$PREFIX/data/hypr/LICENSE.omarchy" /usr/share/aiws/hypr/
  install -Dm0755 "$PREFIX/bin/start-aiws-hyprland" /usr/bin/start-aiws-hyprland
  install -Dm0755 "$PREFIX/bin/aiws-hypr" /usr/bin/aiws-hypr
  install -Dm0644 "$PREFIX/data/hypr/session/aiws-hyprland.desktop" /usr/share/wayland-sessions/aiws-hyprland.desktop
  install -Dm0644 "$PREFIX/data/hypr/session/start_aiws_hyprland.sh" /usr/share/uwsm/plugins/start_aiws_hyprland.sh
fi
# like the RPM: the session files live in /usr/share/aiws/hypr, not in $PREFIX
rm -rf "$PREFIX/data/hypr" "$PREFIX/bin/aiws-hypr" "$PREFIX/bin/start-aiws-hyprland"
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
systemctl daemon-reload
say "Enabling AIWS Core (memory guard, self-healing, automatic rollback) and zram"
systemctl enable --now aiws-core.service
systemctl enable aiws-core-boot.service aiws-core-boot-ok.service
systemctl start systemd-zram-setup@zram0.service 2>/dev/null || true
/usr/libexec/aiws/aiws-core boot-ok >/dev/null 2>&1 || true   # this running system is known-good
systemctl --global enable aiws-core-notify.service aiws-agents-update.timer aiws-update-check.timer 2>/dev/null || true
if (( WITH_APPS )); then
  say "Default apps from vendors (Vivaldi, VS Code, Claude, Grok, Flathub, ...) install in the background"
  say "  progress: aiws apps status · log: /var/log/aiws-apps.log"
  systemctl enable aiws-apps-firstboot.service
  systemctl start --no-block aiws-apps-firstboot.service
fi

if (( WITH_OLLAMA )); then
  say "Configuring Ollama (local only, 127.0.0.1:11434)"
  /usr/libexec/aiws/aiws-privileged ollama-enable
fi

if [[ -n $USER_NAME && $USER_NAME != root ]]; then
  if (( PASSWORDLESS )); then
    say "Passwordless mode for $USER_NAME (switch back any time: Control Center > Account)"
    SUDO_USER=$USER_NAME /usr/libexec/aiws/aiws-privileged nopass-enable "$USER_NAME"
    SUDO_USER=$USER_NAME /usr/libexec/aiws/aiws-privileged autologin-enable "$USER_NAME"
  fi
  uid=$(id -u "$USER_NAME")
  say "Per-user setup for $USER_NAME (shared AGENTS.md, skills, hotkeys, update timers)"
  # Run inside the user's session so desktop tools and systemctl --user work.
  env_vars=(HOME="$(getent passwd "$USER_NAME" | cut -d: -f6)" XDG_RUNTIME_DIR="/run/user/$uid"
            DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$uid/bus")
  for v in WAYLAND_DISPLAY DISPLAY XDG_CURRENT_DESKTOP; do
    val=$(tr '\0' '\n' </proc/"$(pgrep -u "$uid" -n -x 'kwin_wayland|gnome-shell|Hyprland|sway|xfce4-session|lxqt-session|plasmashell' || echo self)"/environ 2>/dev/null \
          | sed -n "s/^$v=//p" | head -1)
    [[ -n $val ]] && env_vars+=("$v=$val")
  done
  sudo -u "$USER_NAME" env "${env_vars[@]}" /usr/bin/aiws setup || echo "  (run 'aiws setup' yourself after logging in)"
fi

say "AIWS installed. Try: aiws status · aiws control · aiws models list · aiws monitor"
(( PASSWORDLESS )) && say "Open a new terminal: zypper/systemctl/snapper now work without sudo or passwords."
exit 0

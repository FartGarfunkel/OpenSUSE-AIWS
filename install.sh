#!/bin/bash
# OpenSUSE AIWS installer for an existing openSUSE Tumbleweed system.
#
#   sudo ./install.sh                 # install + passwordless mode for you
#   sudo ./install.sh --keep-passwords
#   sudo ./install.sh --uninstall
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
while (( $# )); do
  case "$1" in
    --keep-passwords) PASSWORDLESS=0 ;;
    --user) USER_NAME=$2; shift ;;
    --no-ollama) WITH_OLLAMA=0 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) die "unknown option $1" ;;
  esac
  shift
done

if (( UNINSTALL )); then
  systemctl disable --now aiws-core.service aiws-core-boot.service aiws-core-boot-ok.service 2>/dev/null || true
  say "Removing AIWS system files (your ~/.config/aiws, agents and models stay)"
  [[ -n $USER_NAME ]] && "$PREFIX/system/libexec/aiws-privileged" nopass-disable "$USER_NAME" 2>/dev/null || true
  rm -rf "$PREFIX" /usr/bin/aiws /usr/libexec/aiws /usr/lib/zypp/plugins/commit/aiws \
    /usr/lib/systemd/user/aiws-*.{service,timer} /usr/lib/systemd/system/aiws-core*.service /usr/lib/systemd/system/aiws-inference.slice /usr/share/kwin/scripts/aiws-desk /etc/systemd/zram-generator.conf /usr/share/polkit-1/actions/org.opensuse.aiws.policy \
    /usr/share/applications/aiws-*.desktop /usr/share/icons/hicolor/scalable/apps/aiws.svg \
    /usr/share/fish/vendor_conf.d/aiws.fish /etc/sudoers.d/50-aiws-nopass /etc/xdg/autostart/aiws-setup.desktop \
    /etc/polkit-1/rules.d/40-aiws-nopass.rules /etc/systemd/system/ollama.service.d/50-aiws.conf
  sed -i '/^# >>> aiws >>>$/,/^# <<< aiws <<<$/d' /etc/bash.bashrc.local 2>/dev/null || true
  say "Done. sudo is back to the Tumbleweed default."
  exit 0
fi

PY=$(python3 -c 'import sys; print(f"python3{sys.version_info.minor}")')
PKGS=(curl git nodejs-default npm-default "$PY-textual" "$PY-pyside6" "$PY-psutil" "$PY-rich"
      btop nvtop fastfetch libnotify-tools
      kitty jetbrains-mono-fonts rsvg-convert zram-generator power-profiles-daemon)
(( WITH_OLLAMA )) && PKGS+=(ollama)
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
install -Dm0644 -t /usr/lib/systemd/system "$PREFIX"/system/systemd/aiws-core*.service "$PREFIX"/system/systemd/aiws-inference.slice
install -Dm0644 "$PREFIX/system/zram-generator.conf" /etc/systemd/zram-generator.conf
cp -a "$PREFIX/data/kwin/aiws-desk" /usr/share/kwin/scripts/ 2>/dev/null || { install -d /usr/share/kwin/scripts && cp -a "$PREFIX/data/kwin/aiws-desk" /usr/share/kwin/scripts/; }
install -Dm0644 -t /usr/lib/systemd/user "$PREFIX"/system/systemd/user/*
install -Dm0644 "$PREFIX/system/polkit/org.opensuse.aiws.policy" /usr/share/polkit-1/actions/org.opensuse.aiws.policy
install -Dm0644 -t /usr/share/applications "$PREFIX"/data/applications/*.desktop
install -Dm0644 "$PREFIX/data/icons/aiws.svg" /usr/share/icons/hicolor/scalable/apps/aiws.svg
install -Dm0644 "$PREFIX/data/shell/aiws.fish" /usr/share/fish/vendor_conf.d/aiws.fish
install -Dm0644 "$PREFIX/data/autostart/aiws-setup.desktop" /etc/xdg/autostart/aiws-setup.desktop
gtk-update-icon-cache -q /usr/share/icons/hicolor 2>/dev/null || true
update-desktop-database -q /usr/share/applications 2>/dev/null || true
systemctl daemon-reload
say "Enabling AIWS Core (memory guard, self-healing, automatic rollback) and zram"
systemctl enable --now aiws-core.service
systemctl enable aiws-core-boot.service aiws-core-boot-ok.service
systemctl start systemd-zram-setup@zram0.service 2>/dev/null || true
/usr/libexec/aiws/aiws-core boot-ok >/dev/null 2>&1 || true   # this running system is known-good
systemctl --global enable aiws-core-notify.service aiws-agents-update.timer aiws-update-check.timer 2>/dev/null || true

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

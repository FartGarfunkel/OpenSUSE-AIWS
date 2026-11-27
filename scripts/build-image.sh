#!/usr/bin/env bash
# Build the AIWS qcow2 with the official KIWI container. Needs docker + privileged.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/out"
mkdir -p "$OUT"
# Overlay assets into the description dir KIWI sees
DESC="$ROOT/kiwi"
# KIWI copies description/root/ onto the image. config.sh is chrooted and
# does not see extra dirs next to aiws.kiwi unless they live under root/.
OVL="$DESC/root"
rm -rf "$OVL/usr/share/aiws" "$OVL/usr/local/bin/ai"
install -d "$OVL/usr/share/aiws" "$OVL/usr/share/wallpapers/aiws" "$OVL/usr/share/pixmaps" \
  "$OVL/etc/polkit-1/rules.d" "$OVL/etc/xdg/aiws" "$OVL/usr/local/bin"
cp -a "$ROOT/cli" "$OVL/usr/share/aiws/cli"
cp -a "$ROOT/watchdog" "$OVL/usr/share/aiws/watchdog"
cp -a "$ROOT/ui" "$OVL/usr/share/aiws/ui"
install -d "$OVL/usr/share/aiws/scripts" "$OVL/usr/share/aiws/docs"
install -m 0755 "$ROOT/scripts/update-strata.sh" "$OVL/usr/share/aiws/scripts/update-strata.sh"
install -m 0755 "$ROOT/scripts/check-strata-keep.sh" "$OVL/usr/share/aiws/scripts/check-strata-keep.sh"
install -m 0644 "$ROOT/docs/AI-CORE.md" "$OVL/usr/share/aiws/docs/AI-CORE.md"
install -m 0644 "$ROOT/assets/wallpaper.jpg" "$OVL/usr/share/wallpapers/aiws/default.jpg"
install -m 0644 "$ROOT/assets/start-icon.png" "$OVL/usr/share/pixmaps/aiws-start.png"
[ -f "$ROOT/assets/wallpaper.png" ] && install -m 0644 "$ROOT/assets/wallpaper.png" "$OVL/usr/share/wallpapers/aiws/default.png"
install -m 0755 "$ROOT/cli/ai" "$OVL/usr/local/bin/ai"
install -m 0644 "$ROOT/cli/50-ai-ops.rules" "$OVL/etc/polkit-1/rules.d/50-ai-ops.rules"
install -m 0644 "$ROOT/ui/hyprland.conf" "$OVL/etc/xdg/aiws/hyprland.conf"
if [ -d "$ROOT/vendor/Strata/terminal" ]; then
  mkdir -p "$OVL/usr/share/aiws/vendor/Strata"
  cp -a "$ROOT/vendor/Strata/terminal" "$OVL/usr/share/aiws/vendor/Strata/"
fi
# Keep copies next to the kiwi file for older config.sh paths.
rm -rf "$DESC/cli" "$DESC/watchdog" "$DESC/ui" "$DESC/docs" "$DESC/scripts" "$DESC/assets" "$DESC/vendor"
cp -a "$ROOT/cli" "$DESC/cli"
cp -a "$ROOT/watchdog" "$DESC/watchdog"
cp -a "$ROOT/ui" "$DESC/ui"
install -D -m 0755 "$ROOT/scripts/update-strata.sh" "$DESC/scripts/update-strata.sh"
install -D -m 0755 "$ROOT/scripts/check-strata-keep.sh" "$DESC/scripts/check-strata-keep.sh"
install -D -m 0644 "$ROOT/docs/AI-CORE.md" "$DESC/docs/AI-CORE.md"
mkdir -p "$DESC/assets"
cp -a "$ROOT/assets/." "$DESC/assets/" 2>/dev/null || true
PROFILE="${1:-Virtual}"
case "$PROFILE" in
  --iso|Live) PROFILE=Live ;;
  --usb|Install) PROFILE=Install ;;
  --vm|Virtual) PROFILE=Virtual ;;
esac
echo "KIWI profile=$PROFILE  (Virtual=qcow2 lab, Live=USB live ISO, Install=USB installer ISO)"
echo "Image: $DESC/aiws.kiwi"
echo "Output: $OUT"
docker run --rm --privileged --network host \
  --entrypoint kiwi-ng \
  -v "$DESC:/image:Z" \
  -v "$OUT:/output:Z" \
  registry.opensuse.org/opensuse/bci/kiwi:latest \
  --debug --profile="$PROFILE" --kiwi-file=aiws.kiwi \
  system build --description=/image --target-dir=/output --allow-existing-root

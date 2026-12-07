#!/bin/bash
# Live preview of OpenSUSE AIWS in your browser (like WinBoat).
#
#   vm/preview.sh            build (first run, ~20-30 min) then boot and open the browser
#   vm/preview.sh --rebuild  throw the preview disk away and build again
#   vm/preview.sh --stop     power the VM off
#
# How: the official openSUSE Tumbleweed cloud image + cloud-init installs
# KDE Plasma and runs this repo's real install.sh inside. QEMU (KVM)
# shows the screen over VNC; noVNC turns that into a web page.
# Needs once: sudo zypper in qemu-x86 qemu-tools
set -euo pipefail
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
REPO=$(dirname "$HERE")
IMG=$HERE/images
RUN=$HERE/run
TOOLS=$HERE/.tools
BASE=$IMG/tw-cloud.qcow2
DISK=$IMG/aiws-preview.qcow2
HTTP_PORT=8765 VNC_DISPLAY=1 WEB_PORT=6080 SSH_PORT=2222
MEM=${AIWS_VM_MEM:-4G} CPUS=${AIWS_VM_CPUS:-2} RES=${AIWS_VM_RES:-1600x900}
BASE_URL=https://download.opensuse.org/tumbleweed/appliances/openSUSE-Tumbleweed-Minimal-VM.x86_64-Cloud.qcow2
URL="http://127.0.0.1:$WEB_PORT/vnc.html?autoconnect=1&resize=scale&reconnect=1&show_dot=1"
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

stop() {
  for f in qemu websockify http; do
    [[ -f $RUN/$f.pid ]] && kill "$(cat "$RUN/$f.pid")" 2>/dev/null || true
    rm -f "$RUN/$f.pid"
  done
}
case "${1:-}" in
  --stop) stop; say "preview stopped"; exit 0 ;;
  --rebuild) stop; rm -f "$DISK" "$RUN/built" ;;
esac

command -v qemu-system-x86_64 >/dev/null && command -v qemu-img >/dev/null ||
  die "QEMU is missing. Run once:  sudo zypper in qemu-x86 qemu-tools"
[[ -r /dev/kvm && -w /dev/kvm ]] || die "no access to /dev/kvm (enable virtualization in the BIOS)"
mkdir -p "$IMG" "$RUN" "$TOOLS"

# --- noVNC + websockify in user space (no root) ---------------------------------
if [[ ! -d $TOOLS/noVNC ]]; then
  say "fetching noVNC"
  git clone -q --depth 1 https://github.com/novnc/noVNC.git "$TOOLS/noVNC"
fi
if [[ ! -x $TOOLS/venv/bin/websockify ]]; then
  say "installing websockify (user venv)"
  python3 -m venv "$TOOLS/venv" && "$TOOLS/venv/bin/pip" install -q websockify
fi

# --- base image ------------------------------------------------------------------
if [[ ! -f $BASE ]]; then
  say "downloading the official Tumbleweed cloud image"
  curl -fL --retry 3 -o "$BASE.part" "$BASE_URL"
  curl -fsL -o "$BASE.sha256" "$BASE_URL.sha256"
  echo "$(awk '{print $1}' "$BASE.sha256")  $BASE.part" | sha256sum -c --quiet && mv "$BASE.part" "$BASE"
fi

# --- first build: seed served over HTTP to cloud-init (NoCloud via SMBIOS) -------
FIRST=0
if [[ ! -f $DISK ]]; then
  FIRST=1
  say "creating the preview disk (40 GB thin overlay on the official image)"
  qemu-img create -q -f qcow2 -b "$BASE" -F qcow2 "$DISK" 40G
  [[ -f $HERE/ssh/id_ed25519 ]] || { mkdir -p "$HERE/ssh"; ssh-keygen -q -t ed25519 -N '' -C aiws-preview -f "$HERE/ssh/id_ed25519"; }
  SEED=$RUN/seed; rm -rf "$SEED"; mkdir -p "$SEED"
  say "packing this repo for the VM"
  tar -C "$REPO" --exclude=./vm/images --exclude=./vm/run --exclude=./vm/.tools --exclude=./.git \
      --exclude='__pycache__' -czf "$SEED/aiws.tar.gz" .
  printf 'instance-id: aiws-preview-%s\nlocal-hostname: aiws\n' "$(date +%s)" >"$SEED/meta-data"
  sed "s|@SSH_KEY@|$(cat "$HERE/ssh/id_ed25519.pub")|" "$HERE/cloud-init/user-data" >"$SEED/user-data"
  : >"$SEED/vendor-data"
fi

if [[ ! -f $RUN/http.pid ]] || ! kill -0 "$(cat "$RUN/http.pid")" 2>/dev/null; then
  mkdir -p "$RUN/seed"
  (cd "$RUN/seed" && exec python3 -m http.server --bind 127.0.0.1 "$HTTP_PORT" >"$RUN/http.log" 2>&1) &
  echo $! >"$RUN/http.pid"
fi

# --- boot --------------------------------------------------------------------------
if [[ -f $RUN/qemu.pid ]] && kill -0 "$(cat "$RUN/qemu.pid")" 2>/dev/null; then
  say "VM already running"
else
  XRES=${RES%x*} YRES=${RES#*x}
  say "booting Tumbleweed (KVM, $MEM RAM, $CPUS CPUs, ${RES})"
  qemu-system-x86_64 -name aiws-preview -enable-kvm -machine q35 -cpu host -smp "$CPUS" -m "$MEM" \
    -drive file="$DISK",if=virtio,discard=unmap \
    -device virtio-vga,xres="$XRES",yres="$YRES" -display none -vnc "127.0.0.1:$VNC_DISPLAY" \
    -device virtio-tablet-pci -device virtio-keyboard-pci \
    -nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$SSH_PORT-:22 \
    -smbios "type=1,serial=ds=nocloud;s=http://10.0.2.2:$HTTP_PORT/" \
    -device virtio-rng-pci -audiodev none,id=snd0 \
    -serial "file:$RUN/serial.log" -daemonize -pidfile "$RUN/qemu.pid"
fi

if [[ ! -f $RUN/websockify.pid ]] || ! kill -0 "$(cat "$RUN/websockify.pid")" 2>/dev/null; then
  setsid "$TOOLS/venv/bin/websockify" --web "$TOOLS/noVNC" "127.0.0.1:$WEB_PORT" "127.0.0.1:$((5900 + VNC_DISPLAY))" \
    >"$RUN/websockify.log" 2>&1 &
  echo $! >"$RUN/websockify.pid"
fi

say "screen: $URL"
command -v xdg-open >/dev/null && xdg-open "$URL" >/dev/null 2>&1 &
if (( FIRST )); then
  say "first boot installs KDE Plasma + AIWS inside the VM (~20-30 min). You can watch it in the browser."
  say "progress: tail -f $RUN/serial.log   (the VM reboots into the AIWS desktop when done)"
fi
say "shell: ssh -i $HERE/ssh/id_ed25519 -p $SSH_PORT geeko@127.0.0.1    stop: vm/preview.sh --stop"

#!/bin/bash
# Boot an OpenSUSE AIWS ISO in a VM exactly like a USB stick on a real PC:
# UEFI firmware, blank disk, graphical installer. Screen opens in the browser.
#
#   vm/try-iso.sh [path/to.iso]   install / run (the disk is kept between runs)
#   vm/try-iso.sh --fresh [iso]   start over with a blank disk
#   AIWS_VM_DISK=vm/images/test.qcow2 vm/try-iso.sh --fresh [iso]
#                                 the same on another disk (the usual one is left alone)
#   vm/try-iso.sh --stop
set -euo pipefail
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
REPO=$(dirname "$HERE")
RUN=$HERE/run-iso TOOLS=$HERE/.tools
# AIWS_VM_DISK: another disk (e.g. a fresh-install test next to the dev VM's disk);
# its UEFI boot entries are kept beside it, so the two never mix
DISK=${AIWS_VM_DISK:-$HERE/images/aiws-install.qcow2}
VARS=$RUN/OVMF_VARS.fd
[[ -n ${AIWS_VM_DISK:-} ]] && VARS=${DISK%.qcow2}.OVMF_VARS.fd
WEB_PORT=6081 VNC_DISPLAY=2
MEM=${AIWS_VM_MEM:-4G} CPUS=${AIWS_VM_CPUS:-2} RES=${AIWS_VM_RES:-1600x900}
# AIWS_VM_HEADS=2: two monitors (the browser view shows the first; screendump -p 1 the second)
URL="http://127.0.0.1:$WEB_PORT/vnc.html?autoconnect=1&resize=scale&reconnect=1"
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
stop() {
  local f pid i
  for f in qemu websockify; do
    [[ -f $RUN/$f.pid ]] || continue
    pid=$(cat "$RUN/$f.pid"); kill "$pid" 2>/dev/null || true
    for i in $(seq 50); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done   # wait for it to exit
    rm -f "$RUN/$f.pid"
  done
}

FRESH=0
case "${1:-}" in
  --stop) stop; say "stopped"; exit 0 ;;
  --fresh) FRESH=1; shift ;;
esac
ISO=${1:-$(ls -t "$REPO"/iso/OpenSUSE-AIWS-*.iso 2>/dev/null | head -1)}
{ pgrep -x 'mksquashfs|mksusecd|rpmbuild' || pgrep -f '^(/usr)?/bin/bash /.*/iso/remaster-(dvd|live)\.sh'; } >/dev/null &&
  die "an ISO build is running. Wait for it to finish: running both at once can freeze this PC."
avail=$(awk '/^MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)
need=$(( ${MEM%G} + 3 ))
(( avail >= need )) || die "only ${avail} GiB RAM available; the VM needs ${MEM} plus room for your desktop (${need} GiB). Close some apps or set AIWS_VM_MEM=3G."
[[ -f $ISO ]] || die "no ISO. Build one: iso/remaster-dvd.sh <tumbleweed-dvd.iso>"
CODE=$(ls /usr/share/qemu/ovmf-x86_64-4m-code.bin /usr/share/qemu/ovmf-x86_64-code.bin 2>/dev/null | head -1 || true)
[[ -n $CODE ]] || die "UEFI firmware missing: sudo zypper in qemu-ovmf-x86_64"
mkdir -p "$RUN" "$(dirname "$DISK")"
stop
if (( FRESH )) || [[ ! -f $DISK ]]; then
  rm -f "$DISK" "$VARS"
  qemu-img create -q -f qcow2 "$DISK" 40G
  say "blank 40 GB disk created"
fi
[[ -f $VARS ]] || cp "${CODE/-code.bin/-vars.bin}" "$VARS"

XRES=${RES%x*} YRES=${RES#*x}
# a second monitor needs something showing it, or the guest sees it unplugged: a
# second VNC view (127.0.0.1:5903) on head 1
HEAD2=""
[[ ${AIWS_VM_HEADS:-1} -ge 2 ]] && HEAD2="-vnc 127.0.0.1:$((VNC_DISPLAY + 1)),id=vnc1,display=vga0,head=1"
# AIWS_VM_NET=none: no network at all, like installing from a USB stick on a PC offline
NIC="-nic user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:2223-:22"
[[ ${AIWS_VM_NET:-} == none ]] && NIC="-nic none"
say "booting $(basename "$ISO") (UEFI, KVM, $MEM RAM, $CPUS CPUs)"
qemu-system-x86_64 -name "AIWS install test" -enable-kvm -machine q35 -cpu host -smp "$CPUS" -m "$MEM" \
  -drive if=pflash,format=raw,readonly=on,file="$CODE" -drive if=pflash,format=raw,file="$VARS" \
  -drive file="$DISK",if=virtio,discard=unmap \
  -drive file="$ISO",media=cdrom,readonly=on \
  -boot menu=on,order=dc \
  -device virtio-vga,id=vga0,max_outputs="${AIWS_VM_HEADS:-1}",xres="$XRES",yres="$YRES" -display none \
  -vnc "127.0.0.1:$VNC_DISPLAY,id=vnc0,display=vga0,head=0" $HEAD2 \
  -device qemu-xhci -device usb-tablet -device usb-kbd \
  $NIC -device virtio-rng-pci \
  -monitor "unix:$RUN/monitor.sock,server,nowait" \
  -serial "file:$RUN/serial.log" -daemonize -pidfile "$RUN/qemu.pid"

[[ -x $TOOLS/venv/bin/websockify ]] || { python3 -m venv "$TOOLS/venv" && "$TOOLS/venv/bin/pip" install -q websockify; }
[[ -d $TOOLS/noVNC ]] || git clone -q --depth 1 https://github.com/novnc/noVNC.git "$TOOLS/noVNC"
setsid "$TOOLS/venv/bin/websockify" --web "$TOOLS/noVNC" "127.0.0.1:$WEB_PORT" "127.0.0.1:$((5900 + VNC_DISPLAY))" \
  >"$RUN/websockify.log" 2>&1 &
echo $! >"$RUN/websockify.pid"
say "screen: $URL"
command -v xdg-open >/dev/null && (xdg-open "$URL" >/dev/null 2>&1 &)
say "To test offline like a USB install, untick networking in the installer (or add AIWS_VM_NET=none)."

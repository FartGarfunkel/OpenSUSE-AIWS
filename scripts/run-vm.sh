#!/usr/bin/env bash
# Boot the AIWS Tumbleweed VM via the privileged qemu container (no host qemu needed).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
if ! docker inspect aiws-qemu >/dev/null 2>&1; then
  echo "aiws-qemu container missing. Recreate with the privileged Tumbleweed+qemu image." >&2
  exit 1
fi
docker start aiws-qemu >/dev/null
if docker exec aiws-qemu bash -lc 'pgrep -f qemu-system-x86_64' >/dev/null; then
  echo "VM already running."
else
  docker exec -d aiws-qemu bash -lc 'qemu-system-x86_64 \
    -name aiws -enable-kvm -machine q35,accel=kvm -cpu host -m 8192 -smp 4 \
    -drive if=pflash,format=raw,readonly=on,file=/usr/share/qemu/ovmf-x86_64-4m-code.bin \
    -drive if=pflash,format=raw,file=/aiws/vm/ovmf-vars.bin \
    -drive file=/aiws/vm/aiws.qcow2,if=none,id=hd0 \
    -device virtio-blk-pci,drive=hd0,bootindex=1 \
    -device virtio-vga,xres=1920,yres=1080,edid=on,max_outputs=1 \
    -device virtio-tablet-pci \
    -fsdev local,id=aiws,path=/aiws,security_model=none \
    -device virtio-9p-pci,fsdev=aiws,mount_tag=aiws \
    -netdev user,id=n0,hostfwd=tcp::2222-:22 \
    -device virtio-net-pci,netdev=n0 \
    -display vnc=0.0.0.0:1 \
    -serial file:/aiws/vm/logs/serial.log \
    -monitor telnet:127.0.0.1:4444,server,nowait'
  echo "QEMU starting..."
  sleep 8
fi
echo "SSH: ssh -i $ROOT/vm/ssh/id_ed25519 -p 2222 root@127.0.0.1"
echo "Lab user aiws (password aiws). SSH key for root is in vm/ssh/."

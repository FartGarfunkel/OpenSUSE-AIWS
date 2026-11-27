#!/bin/sh
# Point KWin at virtio-gpu when QEMU exposes it (std VGA efi-fb has no real outputs).
for c in /sys/class/drm/card[0-9]; do
  [ -e "$c/device/driver" ] || continue
  drv=$(basename "$(readlink -f "$c/device/driver")")
  case "$drv" in
    virtio-pci|virtio_gpu)
      export KWIN_DRM_DEVICES="/dev/dri/$(basename "$c")"
      break
      ;;
  esac
done

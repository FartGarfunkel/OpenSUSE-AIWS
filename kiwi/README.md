# KIWI image

This is the real OS image. The QEMU VM is the lab. USB install uses the same description.

```
./scripts/build-image.sh Virtual   # qcow2 for QEMU (default)
./scripts/build-image.sh --iso     # Live hybrid ISO — dd to USB, boot it
./scripts/build-image.sh --usb     # OEM installer ISO — USB, then install to disk like Tumbleweed
```

Write a Live/Install ISO to a stick:

```
sudo dd if=out/*.iso of=/dev/sdX bs=4M status=progress conv=fsync
```

Stock Tumbleweed kernel in the first image. Plasma 6 + our branding, agent CLIs, passwordless local sudo.

Target:

- Btrfs root with snapper
- Autologin workstation user, group `ai-ops`
- Wallpaper: `/usr/share/wallpapers/aiws/default.jpg` (from `../assets/wallpaper.jpg`)
- Icon: `/usr/share/pixmaps/aiws-start.png` (from `../assets/start-icon.png`)
- Packages: Hyprland or Plasma, kitty, btop, snapper, polkit, Mesa, firmware

Do not add a custom kernel package in the first ISO.

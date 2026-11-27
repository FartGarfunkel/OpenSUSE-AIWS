# This machine

The factory host is **CachyOS**, not Tumbleweed. `zypper` is not on the host. `sudo` needs a password, so pacman installs were not run from the agent.

## What is already running

- Docker images: `opensuse/tumbleweed:latest`, `registry.opensuse.org/opensuse/bci/kiwi:latest`
- Lab container: `aiws-tw` (`docker exec -it aiws-tw bash`)
  - Python 3.13, snapper, KIWI 10.3.11
  - `/usr/local/bin/ai` smoke-tested (`ai echo hello-from-lab`)
  - `strata_cli` imports
- Appliance: `vendor/isos/openSUSE-Tumbleweed-Minimal-VM.x86_64-kvm-and-xen.qcow2` (293 MB, 24 G virtual)

## You need to type sudo once

```bash
~/Documents/OpenSUSE-AI/scripts/bootstrap-cachyos.sh
# installs qemu-desktop so scripts/run-vm.sh can boot the qcow2
```

Then:

```bash
~/Documents/OpenSUSE-AI/scripts/run-vm.sh
```

## KIWI ISO

```bash
~/Documents/OpenSUSE-AI/scripts/build-image.sh
```

Needs Docker privileged and several GB. First bootable custom image; stock Tumbleweed kernel.

## VM is running

SSH as root (key, no password):

```bash
ssh -i ~/Documents/OpenSUSE-AI/vm/ssh/id_ed25519 -p 2222 root@127.0.0.1
```

- Host: `aiws` — openSUSE Tumbleweed 20261124, kernel `7.3.5-1-default` (stock)
- Disk: `vm/aiws.qcow2` (overlay on the official Minimal VM)
- Lab user `aiws` (groups wheel, ai-ops). The public ISO has no baked-in account.
- Wallpaper and start icon are on the guest under `/usr/share/wallpapers/` and `/usr/share/pixmaps/`
- `/usr/local/bin/ai` is installed
- Snapper is on Btrfs with snapshot 1 = first root filesystem
- Restart: `~/Documents/OpenSUSE-AI/scripts/run-vm.sh`

QEMU lives in Docker container `aiws-qemu` with KVM (`/dev/kvm` is world-writable on this host). Host `sudo` is not required to boot it.

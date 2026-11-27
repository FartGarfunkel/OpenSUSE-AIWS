#!/usr/bin/env bash
# This workstation is CachyOS, not Tumbleweed. Needs your sudo password.
set -euo pipefail
sudo pacman -S --needed --noconfirm \
  qemu-desktop qemu-img git git-lfs python python-pip \
  base-devel cmake ninja flex bison bc \
  docker
echo "QEMU: $(command -v qemu-system-x86_64 || echo missing until this script is run with sudo)"
echo "Then: $HOME/Documents/OpenSUSE-AI/scripts/run-vm.sh"

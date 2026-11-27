#!/usr/bin/env bash
# Host packages for image builds, kernel RPMs, and QEMU. Run on openSUSE.
set -euo pipefail
if [[ -f /etc/os-release ]]; then
  # shellcheck disable=SC1091
  . /etc/os-release
fi
echo "Host: ${PRETTY_NAME:-unknown}"
if ! command -v zypper >/dev/null; then
  echo "This script expects zypper (openSUSE). Install git, qemu, gcc, kiwi by hand on this distro."
  exit 1
fi
sudo zypper -n in \
  git git-lfs osc python3-kiwi kiwi-systemdeps \
  gcc make flex bison bc dwarves \
  libelf-devel libopenssl-devel ncurses-devel \
  rpm-build qemu qemu-x86 qemu-tools \
  python3-pip
echo "bootstrap ok"

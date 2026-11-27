#!/usr/bin/env bash
# Apply Tumbleweed patches and optionally build kernel-default RPMs.
# Host is CachyOS; builds run in the aiws-tw Tumbleweed container when zypper is missing.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
KS="$ROOT/vendor/kernel-source"
cd "$KS"

usage() {
  cat <<EOF
kernel-build.sh
  --patch     run sequence-patch (expand linux tree under tmp/)
  --rpm       tar-up + rpmbuild kernel-default (long)
  --status    show tree and running guest kernel if SSH is up
EOF
}

status() {
  echo "kernel-source: $KS"
  git -C "$KS" rev-parse --short HEAD 2>/dev/null || true
  echo "config: $KS/config/x86_64/default"
  ssh -i "$ROOT/vm/ssh/id_ed25519" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o ConnectTimeout=5 -p 2222 root@127.0.0.1 'uname -r; ls /boot/vmlinuz-* 2>/dev/null' 2>/dev/null || echo "guest not reachable"
}

in_tw() {
  local cmd="$1"
  if command -v zypper >/dev/null; then
    bash -lc "$cmd"
    return
  fi
  if docker inspect aiws-tw >/dev/null 2>&1; then
    docker exec -w /aiws/vendor/kernel-source aiws-tw bash -lc "$cmd"
    return
  fi
  echo "Need zypper or docker container aiws-tw." >&2
  exit 1
}

cmd="${1:---status}"
case "$cmd" in
  -h|--help) usage ;;
  --status) status ;;
  --patch)
    in_tw './scripts/sequence-patch'
    echo "expanded tree is under vendor/kernel-source/tmp/"
    ;;
  --rpm)
    in_tw './scripts/tar-up && ls -l kernel-source/*.spec 2>/dev/null || ls -l ./*.spec'
    echo "next: osc_wrapper or rpmbuild of kernel-default.spec (hours, needs ~20G)"
    ;;
  *) usage; exit 1 ;;
esac

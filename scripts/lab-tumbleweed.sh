#!/usr/bin/env bash
# Tumbleweed lab in Docker (this host is CachyOS; no passwordless sudo for pacman/qemu).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAME=aiws-tw
if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  docker start "$NAME" >/dev/null
  exec docker exec -it "$NAME" bash
fi
# --network host: this kernel/docker pair failed to create veth pairs.
docker run -d --name "$NAME" --hostname aiws-tw --network host \
  -v "$ROOT:/aiws:rw" \
  opensuse/tumbleweed:latest sleep infinity
docker exec "$NAME" zypper -n ref
docker exec "$NAME" zypper -n in --no-recommends \
  git python3 python3-pip python3-venv snapper rpm sudo \
  curl tar gzip which btop less vim
echo "lab container $NAME is up. re-run this script to get a shell."
exec docker exec -it "$NAME" bash

#!/usr/bin/env bash
# Open the running AIWS VM on this desktop (TigerVNC in Docker).
set -euo pipefail
export DISPLAY="${DISPLAY:-:0}"
docker start aiws-vncview >/dev/null 2>&1 || true
docker exec -d aiws-vncview bash -lc "export DISPLAY=:0 XAUTHORITY=/tmp/xauth; vncviewer -SecurityTypes None 127.0.0.1:5901"
echo "TigerVNC -> 127.0.0.1:5901"

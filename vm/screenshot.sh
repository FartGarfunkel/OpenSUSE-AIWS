#!/bin/bash
# vm/screenshot.sh [out.png]: grab the try-iso VM screen
RUN=$(cd "$(dirname "$0")" && pwd)/run-iso
OUT=${1:-$RUN/screen.png}
printf 'screendump %s\n' "${XDG_RUNTIME_DIR:-/tmp}/aiws-screen-$$.ppm" | python3 -c '
import socket,sys,time; s=socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); time.sleep(.2); s.recv(4096)
s.sendall(sys.stdin.read().encode()); time.sleep(1); s.close()' "$RUN/monitor.sock"
magick "${XDG_RUNTIME_DIR:-/tmp}/aiws-screen-$$.ppm" "$OUT" && echo "$OUT"
rm -f "${XDG_RUNTIME_DIR:-/tmp}/aiws-screen-$$.ppm"

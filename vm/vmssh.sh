#!/bin/bash
# Run a command in the try-iso VM:  vm/vmssh.sh [-u linux] 'command'
H=$(cd "$(dirname "$0")" && pwd); U=root
[[ ${1:-} == -u ]] && { U=$2; shift 2; }
exec ssh -q -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 \
  -i "$H/ssh/id_ed25519" -p 2223 "$U@127.0.0.1" "$@"

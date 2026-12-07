#!/bin/bash
# Run a command in the VM (always through bash, whatever the login shell is):
#   vm/vmssh.sh [-u user] 'command'
H=$(cd "$(dirname "$0")" && pwd); U=root
[[ ${1:-} == -u ]] && { U=$2; shift 2; }
exec ssh -q -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 \
  -o BatchMode=yes -i "$H/ssh/id_ed25519" -p 2223 "$U@127.0.0.1" "bash -c \"\$(echo $(printf %s "$*" | base64 -w0) | base64 -d)\""

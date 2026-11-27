#!/usr/bin/env bash
# Deep integrity pass. The live watchdog is aiws-core; this is the slow scan.
set -euo pipefail
LOG=/var/log/ai-cli/heal.log
mkdir -p "$(dirname "$LOG")"
{
  echo "=== $(date -Iseconds) deep heal ==="
  if command -v snapper >/dev/null; then
    snapper create --description "heal $(date -Iseconds)" || true
  fi
  if [ -x /usr/local/libexec/aiws-core ]; then
    /usr/local/libexec/aiws-core heal || true
  fi
  if command -v rpm >/dev/null; then
    rpm -Va --nofiledigest 2>/dev/null | head -n 80 || true
  fi
} >>"$LOG" 2>&1

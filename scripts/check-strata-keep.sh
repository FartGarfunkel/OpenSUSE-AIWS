#!/usr/bin/env bash
# Fail if an upstream merge would drop Mixtral / generic GGUF.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LLAMA="$ROOT/vendor/Strata/engine/third_party/strata-llama"
RUN="$ROOT/cli/strata-run"

fail() { echo "KEEP FAIL: $*" >&2; exit 1; }

[ -d "$LLAMA/src" ] || fail "strata-llama tree missing (Mixtral runner)"
[ -f "$LLAMA/src/llama-arch.cpp" ] || fail "llama-arch.cpp missing"
[ -f "$LLAMA/src/models/llama.cpp" ] || fail "models/llama.cpp missing (Mixtral 8x7B GGUF uses this architecture)"
[ -f "$LLAMA/src/models/qwen2moe.cpp" ] || fail "qwen2moe.cpp missing"
[ -f "$RUN" ] || fail "cli/strata-run missing"

# Mixtral must never be claimed as a native Flash-Next family.
if grep -E '^[[:space:]]*"mixtral"' "$RUN"; then
  fail "strata-run lists mixtral as NATIVE — Mixtral stays on llama.cpp"
fi

echo "KEEP OK: strata-llama present (llama + qwen2moe + arch)"
echo "KEEP OK: Mixtral not in native gate (generic GGUF / Ollama path)"

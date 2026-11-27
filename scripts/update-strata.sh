#!/usr/bin/env bash
# Pull Niko1221/Strata bugfixes into vendor/Strata without losing Mixtral.
#
#   ./scripts/update-strata.sh           # fetch + merge origin/main
#   ./scripts/update-strata.sh --check   # fetch only, show what would merge
#
# If upstream deletes third_party/strata-llama (their phase 3), we put that
# folder back from the pre-merge commit. Mixtral GGUF stays on llama.cpp.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TREE="$ROOT/vendor/Strata"
REMOTE="${STRATA_UPSTREAM:-https://github.com/Niko1221/Strata}"
LLAMA_DIR="engine/third_party/strata-llama"

[ -d "$TREE/.git" ] || { echo "no git tree at $TREE" >&2; exit 1; }

git -C "$TREE" remote get-url origin >/dev/null 2>&1 || git -C "$TREE" remote add origin "$REMOTE"
git -C "$TREE" fetch origin

if [[ "${1:-}" == "--check" ]]; then
  echo "HEAD   $(git -C "$TREE" rev-parse --short HEAD)"
  echo "origin $(git -C "$TREE" rev-parse --short origin/main 2>/dev/null || echo '?')"
  git -C "$TREE" log --oneline HEAD..origin/main 2>/dev/null | head -20
  exit 0
fi

if [[ -n "$(git -C "$TREE" status --porcelain)" ]]; then
  echo "vendor/Strata has local changes. Commit or stash them first." >&2
  git -C "$TREE" status -sb
  exit 1
fi

BEFORE=$(git -C "$TREE" rev-parse HEAD)
echo "merge origin/main onto $BEFORE"
if ! git -C "$TREE" merge --no-edit origin/main; then
  echo "merge conflict. Resolve in $TREE, then run $ROOT/scripts/check-strata-keep.sh" >&2
  exit 1
fi

restore_llama() {
  echo "restoring $LLAMA_DIR from $BEFORE (upstream dropped Mixtral/generic runner)"
  git -C "$TREE" checkout "$BEFORE" -- "$LLAMA_DIR"
  git -C "$TREE" add "$LLAMA_DIR"
  git -C "$TREE" commit -m "AIWS: keep strata-llama (Mixtral / generic GGUF) after upstream merge" || true
}

if [[ ! -f "$TREE/$LLAMA_DIR/src/llama-arch.cpp" ]]; then
  restore_llama
fi
if [[ ! -f "$TREE/$LLAMA_DIR/src/models/llama.cpp" ]]; then
  restore_llama
fi

"$ROOT/scripts/check-strata-keep.sh"
echo "Strata updated. Mixtral still on llama.cpp. Rebuild the engine on the GPU box when you want the new native kernels."

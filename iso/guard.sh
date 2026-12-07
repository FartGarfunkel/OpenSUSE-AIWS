# Resource guard for the ISO builds (sourced). Builds compress gigabytes and
# run package managers; on a laptop they must never starve the desktop.
#  * refuse to start while the preview VM runs, or when RAM is short
#  * re-run the whole build in a capped systemd scope (half the CPUs, 4 GiB RAM,
#    idle I/O priority); root steps use $ROOT, which keeps nice/ionice too
#  * HEAVY_THREADS: thread count for compressors (half the CPUs, at least 1)

aiws_guard() {
  local need_gib=${1:-5}
  if pgrep -f 'qemu-system-x86_64 .*-name (AIWS|aiws)' >/dev/null; then
    die "the AIWS preview VM is running. Stop it first (vm/try-iso.sh --stop): building next to it can freeze this PC."
  fi
  local avail
  avail=$(awk '/^MemAvailable/ {print int($2 / 1048576)}' /proc/meminfo)
  (( avail >= need_gib )) ||
    die "only ${avail} GiB RAM available, the build needs ${need_gib} GiB. Close some apps and try again."
}

aiws_capped() {   # usage: aiws_capped "$0" "$@"  (re-execs once inside a scope)
  [[ -n ${AIWS_CAPPED:-} ]] && return 0
  export AIWS_CAPPED=1
  local cpus=$(( $(getconf _NPROCESSORS_ONLN) / 2 )); (( cpus < 1 )) && cpus=1
  local props=(-p MemoryHigh=3G -p MemoryMax=4G -p "CPUQuota=$((cpus * 100))%" -p CPUWeight=10 -p IOWeight=10)
  # The system manager owns the memory/cpu controllers (user managers often only
  # get "pids", so a --user scope would silently enforce nothing). runuser
  # drops back to you with your groups; sudo children stay in the same scope.
  if sudo -n true 2>/dev/null; then
    exec sudo -n systemd-run --scope --quiet --collect "${props[@]}" \
      runuser -u "$(id -un)" -- env AIWS_CAPPED=1 "PATH=$PATH" nice -n 15 ionice -c3 "$@"
  fi
  echo "note: no passwordless sudo; running with low priority only (no hard memory cap)" >&2
  exec nice -n 15 ionice -c3 "$@"
}

HEAVY_THREADS=$(( $(getconf _NPROCESSORS_ONLN) / 2 )); (( HEAVY_THREADS < 1 )) && HEAVY_THREADS=1
ROOT="sudo -n nice -n 15 ionice -c3"

# Tumbleweed's package repo. Mirrors lag behind each publish (index updated,
# package list still 404), so check consistency and fall back to openSUSE's
# origin server for this build when the mirror network is mid-sync.
oss_url() {
  local u p
  for u in https://download.opensuse.org/tumbleweed/repo/oss https://downloadcontent.opensuse.org/tumbleweed/repo/oss; do
    p=$(curl -fsSL --max-time 30 "$u/repodata/repomd.xml" 2>/dev/null | grep -oE 'repodata/[^"]+-primary\.xml\.zst' | head -1)
    [[ -n $p ]] && curl -fsSL --max-time 30 -o /dev/null -r 0-0 "$u/$p" 2>/dev/null && { echo "$u"; return 0; }
  done
  return 1
}

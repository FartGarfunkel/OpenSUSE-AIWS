#!/bin/bash
# Build Omarchy's apps as RPMs inside the test VM (packaging/omarchy-apps/), never on
# the host: the host gets no build packages. One app at a time, one compiler job, at
# idle priority, so the small VM (and the host running it) stay usable.
#
#   vm/build-omarchy-apps.sh [app ...]     default: every app in specgen.py
#
# The tarballs are downloaded on the host and checked against specgen.py's SHA256.
# Finished packages go to ~/.cache/aiws-build/extra-rpms/ (the ISO's extras and the
# signed repo's input, see iso/remaster-dvd.sh and iso/publish-repo.sh).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VM="$ROOT/vm/vmssh.sh"
OUT=${AIWS_EXTRA_RPMS:-$HOME/.cache/aiws-build/extra-rpms}
SRC=${AIWS_SRC_CACHE:-$HOME/.cache/aiws-build/omarchy-src}
TOP=/var/tmp/aiws-omarchy-build            # in the VM, owned by admin
mkdir -p "$OUT" "$SRC"

python3 "$ROOT/packaging/omarchy-apps/specgen.py" >/dev/null
mapfile -t ROWS < <(cd "$ROOT" && python3 -c '
import sys; sys.path.insert(0, "packaging/omarchy-apps")
from specgen import APPS
want = sys.argv[1:] or list(APPS)
for n in want:
    a = APPS[n]
    print(n, a["version"], a["sha256"], a.get("repo", n))
' "$@")

# 1. sources, checked
for row in "${ROWS[@]}"; do
  read -r n v sha repo <<<"$row"
  f="$SRC/$repo-$v.tar.gz"
  if [[ ! -f $f ]]; then
    curl -sfL -o "$f.part" "https://github.com/omacom/$repo/archive/refs/tags/v$v.tar.gz" && mv "$f.part" "$f"
  fi
  echo "$sha  $f" | sha256sum -c --quiet - || { echo "checksum mismatch: $f" >&2; rm -f "$f"; exit 1; }
done

# 2. specs + sources into the VM
"$VM" "install -d -o admin -g users $TOP $TOP/SPECS $TOP/SOURCES $TOP/BUILD $TOP/RPMS $TOP/SRPMS $TOP/BUILDROOT"
tar -C "$ROOT/packaging/omarchy-apps/specs" -cf - . | "$VM" -u admin "tar -C $TOP/SPECS -xf -"
tar -C "$ROOT/packaging/omarchy-apps/sources" -cf - . | "$VM" -u admin "tar -C $TOP/SOURCES -xf -"
for row in "${ROWS[@]}"; do
  read -r n v _ repo <<<"$row"
  "$VM" -u admin "test -f $TOP/SOURCES/$repo-$v.tar.gz" || "$VM" -u admin "cat > $TOP/SOURCES/$repo-$v.tar.gz" <"$SRC/$repo-$v.tar.gz"
done

# 3. build dependencies (from the VM's current package lists, so nothing installed gets
#    half-upgraded; the AIWS repo is paused while it isn't published). A conflicting
#    development package may be swapped (libjpeg62-devel -> libjpeg8-devel); anything
#    else the solver would remove stops the build. 4. One build after another.
for row in "${ROWS[@]}"; do
  read -r n v _ <<<"$row"
  spec=$TOP/SPECS/omarchy-$n.spec
  echo "=== omarchy-$n $v"
  # (ZYPP_LOCK_TIMEOUT: wait for PackageKit or an update check instead of failing)
  "$VM" "export ZYPP_LOCK_TIMEOUT=300; caps=\$(rpmspec -q --buildrequires $spec 2>/dev/null | sed 's/ >= .*//'); \
    missing=\$(for c in \$caps; do rpm -q --whatprovides \"\$c\" >/dev/null 2>&1 || echo \"\$c\"; done); \
    [ -z \"\$missing\" ] && exit 0; \
    paused=\$(zypper -q --no-refresh lr -E 2>/dev/null | awk -F'|' 'NR>2 {gsub(/ /,\"\",\$2); print \$2}' | grep -x aiws || true); \
    [ -n \"\$paused\" ] && zypper -q mr -d aiws >/dev/null; \
    plan=\$(zypper --non-interactive --no-refresh in --no-recommends --force-resolution --dry-run \$missing 2>&1); \
    gone=\$(printf '%s\\n' \"\$plan\" | sed -n '/going to be REMOVED/,/^\$/p' | tail -n +2 | tr ' ' '\\n' | grep -v '^\$' | grep -v -- '-devel\$'); \
    if [ -n \"\$gone\" ]; then echo \"refusing: the build packages would remove \$gone\" >&2; rc=1; \
    else zypper --non-interactive --no-refresh in --no-recommends --force-resolution \$missing >/dev/null; rc=\$?; fi; \
    [ -n \"\$paused\" ] && zypper -q mr -e aiws >/dev/null; exit \$rc"
  "$VM" -u admin "cd $TOP && nice -n 19 ionice -c3 rpmbuild -bb --define '_topdir $TOP' --define '_smp_mflags -j1' \
    SPECS/omarchy-$n.spec > $TOP/omarchy-$n.log 2>&1; rc=\$?; tail -3 $TOP/omarchy-$n.log; exit \$rc" \
    || { echo "build failed: omarchy-$n (log in the VM: $TOP/omarchy-$n.log)" >&2; exit 1; }
  rpm=$("$VM" -u admin "ls $TOP/RPMS/*/omarchy-$n-$v-*.rpm | head -1")
  "$VM" -u admin "cat $rpm" >"$OUT/$(basename "$rpm")"
  echo "  -> $OUT/$(basename "$rpm")"
done

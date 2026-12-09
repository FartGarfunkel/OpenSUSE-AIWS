#!/bin/bash
# Write the AIWS installer to a USB stick, verified, and (with --work) put your AIWS work on
# the same stick: a separate "AIWS-WORK" partition after the ISO (the ISO's bytes and its
# boot layout stay exactly as built and tested).
#
#   iso/write-stick.sh ISO /dev/sdX [--work]
#
# --work copies: this checkout with its git history (without built ISOs and VM disks), the
# prebuilt packages ISO builds use (~/.cache/aiws-build/extra-rpms), the Tumbleweed DVD the
# ISO is built from (vm/images/tw-dvd.iso), the AIWS build signing key and your git name.
# After installing from the stick, the first login with the stick plugged in restores it all
# (aiws work restore, src/aiws/workstick.py): ~/Documents/AI Projects/OpenSUSE-AIWS, build
# cache, key, and the build tools.
set -euo pipefail
say() { printf '\033[38;2;115;186;37m▸\033[0m %s\n' "$*"; }
die() { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
ISO=$(readlink -f "${1:?usage: iso/write-stick.sh ISO /dev/sdX [--work]}")
DEV=${2:?usage: iso/write-stick.sh ISO /dev/sdX [--work]}
WORK=0; [[ ${3:-} == --work ]] && WORK=1
REPO=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
[[ -f $ISO && -b $DEV ]] || die "need an ISO file and a block device"
# only a removable USB disk, never a mounted or system disk
[[ $(lsblk -dno TRAN "$DEV") == usb ]] || die "$DEV is not a USB disk"
[[ $(lsblk -dno TYPE "$DEV") == disk ]] || die "$DEV is not a whole disk"
if lsblk -no MOUNTPOINTS "$DEV" | grep -q .; then die "$DEV has mounted partitions: unmount them first"; fi
size=$(stat -c %s "$ISO"); disk=$(lsblk -bdno SIZE "$DEV")
(( disk > size + 2 * 2**30 || WORK == 0 )) || die "the stick is too small for the ISO and the work partition"
want=$(cut -d' ' -f1 "$ISO.sha256" 2>/dev/null || sha256sum "$ISO" | cut -d' ' -f1)

say "writing $(basename "$ISO") to $DEV ($(lsblk -dno MODEL "$DEV" | xargs))"
sudo -n dd if="$ISO" of="$DEV" bs=4M conv=fsync oflag=direct status=none
sync
sudo -n blockdev --flushbufs "$DEV"
echo 3 | sudo -n tee /proc/sys/vm/drop_caches >/dev/null
got=$(sudo -n head -c "$size" "$DEV" | sha256sum | cut -d' ' -f1)
[[ $got == "$want" ]] || die "readback does not match the ISO ($got)"
say "verified: the stick holds the ISO exactly ($want)"
(( WORK )) || exit 0

say "adding the AIWS-WORK partition"
end=$(sudo -n sfdisk -d "$DEV" | awk -F'[=, ]+' '/start=/ {for (i=1;i<=NF;i++) {if ($i=="start") s=$(i+1); if ($i=="size") z=$(i+1)}; e=s+z; if (e>m) m=e} END {print m}')
start=$(( (end + 2047) / 2048 * 2048 ))               # 1 MiB aligned, right after the ISO
echo "start=$start, type=83" | sudo -n sfdisk --append --no-reread "$DEV" >/dev/null
sudo -n partprobe "$DEV" 2>/dev/null || sudo -n blockdev --rereadpt "$DEV" || true
sleep 2
PART=$(lsblk -lnpo NAME "$DEV" | tail -1)
[[ $PART != "$DEV" ]] || die "the new partition did not show up"
sudo -n mkfs.ext4 -q -F -L AIWS-WORK -m 0 "$PART"
MNT=$(mktemp -d)
sudo -n mount "$PART" "$MNT"
# The copies below go through the page cache, and a USB stick takes them far slower than the
# cache fills: GBs of the stick's unwritten data fill the system-wide dirty-page pool, and then
# every program that writes to any disk waits - the desktop stutters, and a stalled OpenCode
# background service misses its 2 s health check, so `opencode` typed meanwhile tries to start
# a second server ("port ... already in use"). Cap this stick's share of the pool while
# copying (only the copy waits).
BDI=/sys/class/bdi/$(lsblk -dno MAJ:MIN "$DEV" | tr -d ' ')
bdi_old=""
if [[ -f $BDI/max_bytes && -f $BDI/strict_limit ]]; then
  bdi_old="$(cat "$BDI/strict_limit") $(cat "$BDI/max_ratio")"
  echo 1 | sudo -n tee "$BDI/strict_limit" >/dev/null
  echo $(( 128 * 2**20 )) | sudo -n tee "$BDI/max_bytes" >/dev/null
fi
bdi_restore() {
  [[ -n $bdi_old && -d $BDI ]] || return 0
  echo "${bdi_old#* }" | sudo -n tee "$BDI/max_ratio" >/dev/null
  echo "${bdi_old%% *}" | sudo -n tee "$BDI/strict_limit" >/dev/null
}
trap 'bdi_restore; sudo -n umount "$MNT" 2>/dev/null; rmdir "$MNT" 2>/dev/null' EXIT
sudo -n chown "$(id -u):$(id -g)" "$MNT"

say "copying the project (git history included; no built ISOs or VM disks)"
rsync -a --exclude '/iso/*.iso' --exclude '/iso/*.iso.*' --exclude '/vm/images/' --exclude '/vm/run-iso/' \
  --exclude '/vm/.tools/' --exclude '__pycache__/' "$REPO/" "$MNT/OpenSUSE-AIWS/"
# your git identity, in the copy's own config (commits on the desktop look like these)
for k in user.name user.email; do
  v=$(git -C "$REPO" config "$k" || true)
  [[ -n $v ]] && git -C "$MNT/OpenSUSE-AIWS" config "$k" "$v"
done
W=${AIWS_BUILD:-$HOME/.cache/aiws-build}
if [[ -d $W/extra-rpms ]]; then
  say "prebuilt packages for ISO builds"
  mkdir -p "$MNT/build-cache" && rsync -a "$W/extra-rpms/" "$MNT/build-cache/extra-rpms/"
fi
if [[ -f $REPO/vm/images/tw-dvd.iso ]]; then
  say "the Tumbleweed DVD the ISO is built from"
  mkdir -p "$MNT/dvd" && cp "$REPO/vm/images/tw-dvd.iso" "$MNT/dvd/"
fi
G=${AIWS_GNUPGHOME:-$HOME/.local/share/aiws-build/gnupg}
if [[ -d $G ]]; then
  say "the AIWS build signing key"
  mkdir -p "$MNT/keys" && tar -C "$G" -czf "$MNT/keys/aiws-build-gnupg.tar.gz" . && chmod 600 "$MNT/keys/aiws-build-gnupg.tar.gz"
fi
cat >"$MNT/aiws-work.json" <<EOF
{"version": 1, "created": "$(date -Is)", "commit": "$(git -C "$REPO" rev-parse --short HEAD)",
 "project": "OpenSUSE-AIWS", "dest": "Documents/AI Projects/OpenSUSE-AIWS"}
EOF
cat >"$MNT/README.txt" <<'EOF'
AIWS work: the OpenSUSE AIWS project, its build cache, the Tumbleweed DVD and the build key.
On a PC installed from this stick: the first login with the stick plugged in puts it in place
by itself. By hand: aiws work restore
EOF
sync
say "done: $(du -sh --exclude=lost+found "$MNT" 2>/dev/null | cut -f1) of AIWS work on $PART (label AIWS-WORK)"

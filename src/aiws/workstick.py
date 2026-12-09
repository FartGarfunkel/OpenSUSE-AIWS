"""Carry your AIWS work on the install stick (iso/write-stick.sh --work).

  aiws work                 is an AIWS-WORK stick plugged in, what is on it, what is restored
  aiws work restore         put it in place now

The stick's "AIWS-WORK" partition holds the OpenSUSE AIWS project (git history included),
the prebuilt packages ISO builds use, the Tumbleweed DVD and the build signing key. At the
first login with such a stick plugged in, AIWS restores it by itself (once):
  * the project   -> ~/Documents/AI Projects/OpenSUSE-AIWS (never over an existing folder)
  * build cache   -> ~/.cache/aiws-build/extra-rpms
  * the DVD       -> the project's vm/images/tw-dvd.iso
  * signing key   -> ~/.local/share/aiws-build/gnupg (only when there is none)
  * build tools   -> rpm-build, mksusecd, xorriso, createrepo_c, gh, QEMU... (needs the
                     internet; retried at the next login until done)
Without such a stick nothing happens.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

from . import paths, util

LABEL = "AIWS-WORK"
DONE = paths.STATE / "work-restored"
TOOLS = ("rpm-build", "mksusecd", "xorriso", "createrepo_c", "gh", "git-core", "zstd", "squashfs", "rsync",
         "qemu-x86", "qemu-ovmf-x86_64", "ImageMagick", "python313-websockets")


def _run(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout + r.stderr
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def find() -> dict | None:
    """The AIWS-WORK partition: {"dev", "mount"} (mounted through udisks if it is not)."""
    rc, out = _run(["lsblk", "-J", "-p", "-o", "NAME,LABEL,MOUNTPOINT,FSTYPE"])
    if rc != 0:
        return None
    try:
        tree = json.loads(out)["blockdevices"]
    except (ValueError, KeyError):
        return None
    stack, hit = list(tree), None
    while stack:
        d = stack.pop()
        stack += d.get("children") or []
        if d.get("label") == LABEL:
            hit = d
            break
    if not hit:
        return None
    mnt = hit.get("mountpoint")
    if not mnt and shutil.which("udisksctl"):
        rc, out = _run(["udisksctl", "mount", "--no-user-interaction", "-b", hit["name"]])
        if rc == 0 and " at " in out:
            mnt = out.split(" at ", 1)[1].strip().rstrip(".")
    if not mnt or not (Path(mnt) / "aiws-work.json").is_file():
        return None
    return {"dev": hit["name"], "mount": mnt}


def manifest(mnt: str) -> dict:
    try:
        return json.loads((Path(mnt) / "aiws-work.json").read_text())
    except (OSError, ValueError):
        return {}


def restore(auto: bool = False) -> int:
    st = find()
    if not st:
        if not auto:
            print(f"No {LABEL} stick plugged in (iso/write-stick.sh ISO /dev/sdX --work makes one).")
        return 0
    m, src = manifest(st["mount"]), Path(st["mount"])
    notes, pending = [], False
    dest = paths.USER_HOME / m.get("dest", "Documents/AI Projects/OpenSUSE-AIWS")
    proj = src / m.get("project", "OpenSUSE-AIWS")
    if proj.is_dir():
        if dest.exists():
            notes.append(f"project: {dest} exists, left as it is")
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            rc, out = _run(["rsync", "-a", f"{proj}/", f"{dest}/"], timeout=3600)
            notes.append(f"project -> {dest}" if rc == 0 else f"project: copy failed ({out.strip()[-200:]})")
    cache = src / "build-cache" / "extra-rpms"
    if cache.is_dir():
        to = Path(os.environ.get("XDG_CACHE_HOME", paths.USER_HOME / ".cache")) / "aiws-build" / "extra-rpms"
        to.mkdir(parents=True, exist_ok=True)
        _run(["rsync", "-a", "--ignore-existing", f"{cache}/", f"{to}/"], timeout=1800)
        notes.append(f"build cache -> {to}")
    dvd = src / "dvd" / "tw-dvd.iso"
    if dvd.is_file() and dest.is_dir() and not (dest / "vm" / "images" / "tw-dvd.iso").exists():
        (dest / "vm" / "images").mkdir(parents=True, exist_ok=True)
        rc, _ = _run(["cp", str(dvd), str(dest / "vm" / "images" / "tw-dvd.iso")], timeout=3600)
        notes.append("Tumbleweed DVD -> vm/images/tw-dvd.iso" if rc == 0 else "Tumbleweed DVD: copy failed")
    key = src / "keys" / "aiws-build-gnupg.tar.gz"
    gh = Path(os.environ.get("AIWS_GNUPGHOME") or paths.USER_HOME / ".local/share/aiws-build/gnupg")
    if key.is_file() and not gh.exists():
        gh.mkdir(parents=True, mode=0o700)
        with tarfile.open(key) as t:
            t.extractall(gh, filter="data")
        os.chmod(gh, 0o700)
        notes.append("build signing key -> ~/.local/share/aiws-build/gnupg")
    missing = [p for p in TOOLS if _run(["rpm", "-q", p])[0] != 0]
    if missing:
        rc = util.privileged("pkg-install", *missing, check=False)
        if rc == 0:
            notes.append("build tools installed: " + " ".join(missing))
        else:
            pending = True
            notes.append("build tools: not installed yet (no internet?), retried at the next login")
    if not pending:
        DONE.parent.mkdir(parents=True, exist_ok=True)
        DONE.write_text(json.dumps({"t": int(time.time()), "commit": m.get("commit"), "notes": notes}))
    for n in notes:
        util.say(f"work: {n}")
    util.notify("AIWS work restored" if not pending else "AIWS work restored (build tools later)",
                "\n".join(notes[:4]))
    return 0


def status() -> int:
    st = find()
    if DONE.exists():
        print(f"restored: {DONE.read_text()[:300]}")
    if not st:
        print(f"no {LABEL} stick plugged in")
        return 0
    m = manifest(st["mount"])
    print(f"{LABEL} on {st['dev']} at {st['mount']}: project {m.get('project')} @ {m.get('commit')} "
          f"(made {m.get('created', '?')})")
    return 0


def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub == "restore":
        return restore(auto="--auto" in argv)
    return status()

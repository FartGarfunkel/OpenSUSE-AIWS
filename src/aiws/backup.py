"""Home folder backups (restic). OFF by default: they can take a lot of space.

  aiws backup on PATH     back up to PATH (best: a folder on another disk)
  aiws backup off         stop (existing backups stay where they are)
  aiws backup now         run one now
  aiws backup status      last run, size, versions kept
  aiws backup list        the versions (snapshots)
  aiws backup restore [SNAPSHOT] [PATH]   copy files back into ~/Restored-<date>
                                          (never over your current files)

Daily (aiws-backup.timer), incremental and deduplicated, at idle priority; skipped
quietly when the target drive is not plugged in. Leaves out what can be
re-downloaded or rebuilt: caches, trash, AI models, VM images, build folders.
Keeps 7 daily, 4 weekly and 6 monthly versions. No backup password by default
(like the rest of passwordless mode), so a restore never depends on one.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import paths, settings, util

STAMP = paths.STATE / "backup.json"
EXCLUDES = [
    "~/.cache", "~/.local/share/Trash", "~/.ollama/models", "~/.local/share/aiws/whisper",
    "~/.local/share/containers", "~/.local/share/libvirt", "~/.local/share/gnome-boxes", "~/VirtualBox VMs",
    "~/.local/share/Steam/steamapps", "~/.var/app/*/cache", "~/.npm/_cacache", "~/.cargo/registry",
    "~/.rustup/toolchains", "~/go/pkg/mod", "*/node_modules", "*/.venv", "*/__pycache__", "*/target/debug",
    "~/Restored-*",
]


def enabled() -> bool:
    return bool(settings.get("backup.enabled", False))


def target() -> Path | None:
    t = str(settings.get("backup.target", "") or "")
    return Path(t).expanduser() if t else None


def _restic() -> str:
    r = shutil.which("restic")
    if r:
        return r
    util.say("installing restic (openSUSE package)…")
    util.privileged("pkg-install", "restic", check=False)
    return shutil.which("restic") or util.die("restic is not installed (sudo zypper in restic)")


def _env(repo: Path) -> dict:
    return {**os.environ, "RESTIC_REPOSITORY": str(repo), "RESTIC_CACHE_DIR": str(paths.USER_HOME / ".cache" / "restic")}


def _run(args: list[str], repo: Path, *, quiet: bool = False, capture: bool = False) -> subprocess.CompletedProcess:
    argv = ["nice", "-n", "19", "ionice", "-c", "3", _restic(), *args]
    if quiet and not capture:
        argv.insert(-len(args), "--quiet")
    return subprocess.run(argv, env=_env(repo), text=True,
                          capture_output=capture, stdout=None if not quiet or capture else subprocess.DEVNULL)


def _is_repo(repo: Path) -> bool:
    return (repo / "config").is_file() and (repo / "keys").is_dir()


def turn_on(path: str) -> int:
    repo = Path(path).expanduser().resolve()
    home = paths.USER_HOME.resolve()
    if repo == home or home in repo.parents:
        util.die("pick a folder outside your home folder (ideally on another disk), or it would back itself up")
    repo.mkdir(parents=True, exist_ok=True)
    if not _is_repo(repo):
        r = _run(["init", "--insecure-no-password"], repo, capture=True)
        if r.returncode != 0:
            util.die(f"could not create the backup there: {(r.stderr or r.stdout).strip()[-300:]}")
    settings.set("backup.target", str(repo))
    settings.set("backup.enabled", True)
    subprocess.call(["systemctl", "--user", "enable", "--now", "aiws-backup.timer"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    util.say(f"backups ON: daily to {repo} (first run now)")
    return run_now()


def turn_off() -> int:
    settings.set("backup.enabled", False)
    subprocess.call(["systemctl", "--user", "disable", "--now", "aiws-backup.timer"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    util.say("backups OFF (the existing backups stay in place)")
    return 0


def run_now(scheduled: bool = False) -> int:
    repo = target()
    if not enabled() or repo is None:
        if not scheduled:
            util.die("backups are off: aiws backup on /path/to/folder")
        return 0
    if not _is_repo(repo):
        if scheduled:
            return 0          # drive not plugged in: try again next time, silently
        util.die(f"the backup folder is not available: {repo} (is the drive plugged in?)")
    excl = [x for e in EXCLUDES for x in ("--exclude", os.path.expanduser(e))]
    extra = [x for e in (settings.get("backup.exclude") or []) for x in ("--exclude", os.path.expanduser(e))]
    t0 = time.time()
    r = _run(["backup", "--insecure-no-password", "--exclude-caches", "--one-file-system", "--tag", "aiws",
              *excl, *extra, str(paths.USER_HOME)], repo, quiet=scheduled)
    ok = r.returncode in (0, 3)          # 3 = some files could not be read (in use); the rest is saved
    if ok:
        _run(["forget", "--insecure-no-password", "--tag", "aiws", "--keep-daily", "7", "--keep-weekly", "4",
              "--keep-monthly", "6", "--prune"], repo, quiet=True)
    STAMP.parent.mkdir(parents=True, exist_ok=True)
    STAMP.write_text(json.dumps({"t": int(time.time()), "ok": ok, "seconds": int(time.time() - t0),
                                 "target": str(repo)}))
    if not ok:
        util.notify("Backup failed", f"See: aiws backup status ({repo})", icon="dialog-warning")
    elif not scheduled:
        util.say("backup done")
    return 0 if ok else 1


def status() -> dict:
    try:
        last = json.loads(STAMP.read_text())
    except (OSError, ValueError):
        last = {}
    repo = target()
    return {"enabled": enabled(), "target": str(repo) if repo else "", "available": bool(repo and _is_repo(repo)),
            "last": last}


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "status"
    if sub == "on":
        if len(argv) < 2:
            util.die("aiws backup on /path/to/folder")
        return turn_on(argv[1])
    if sub == "off":
        return turn_off()
    if sub in ("now", "run"):
        return run_now(scheduled="--scheduled" in argv)
    repo = target()
    if sub == "list":
        if not repo or not _is_repo(repo):
            util.die("no backups yet")
        return _run(["snapshots", "--insecure-no-password", "--tag", "aiws"], repo).returncode
    if sub == "restore":
        if not repo or not _is_repo(repo):
            util.die("no backups to restore from")
        snap = argv[1] if len(argv) > 1 else "latest"
        dest = paths.USER_HOME / time.strftime("Restored-%Y%m%d-%H%M")
        # snapshot:/home/you -> files land directly in ~/Restored-<date>/Documents/...
        inc = ["--include", "/" + argv[2].lstrip("/")] if len(argv) > 2 else []
        r = _run(["restore", "--insecure-no-password", f"{snap}:{paths.USER_HOME}", "--target", str(dest), *inc], repo)
        if r.returncode == 0:
            util.say(f"restored into {dest} (copy back what you need)")
        return r.returncode
    st = status()
    if not st["enabled"]:
        print("Backups are off. Turn on: aiws backup on /path/to/folder (best on another disk)")
        return 0
    last = st["last"]
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(last["t"])) if last.get("t") else "never"
    print(f"Backups ON → {st['target']} ({'available' if st['available'] else 'not plugged in'}); "
          f"last: {when}{'' if last.get('ok', True) else ' (FAILED)'}")
    return 0

"""Commands, files, apps and the aiws CLI: the 'system' side of Hands.

Root goes through `sudo -n` (never prompts): it works in AIWS passwordless
mode and fails cleanly otherwise. Gate: hands.root.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from .. import paths, util
from . import guard

MAX_OUT = 30_000


def _clip(s: str, n: int = MAX_OUT) -> str:
    if len(s) <= n:
        return s
    half = n // 2
    return s[:half] + f"\n…[{len(s) - n} characters cut]…\n" + s[-half:]


def _sudo() -> list[str]:
    guard.check("root")
    if os.geteuid() == 0:
        return []
    if not shutil.which("sudo"):
        raise RuntimeError("sudo is not installed")
    return ["sudo", "-n"]


def run(command: str, as_root: bool = False, timeout: float = 120, cwd: str = "") -> str:
    timeout = max(1, min(float(timeout), 3600))
    argv = [*(_sudo() if as_root else []), "bash", "-c", command]
    wd = os.path.expanduser(cwd) if cwd else str(paths.USER_HOME)
    rc, out, err = guard.run(argv, timeout=timeout, cwd=wd)
    if as_root and rc == 1 and "a password is required" in (err or ""):
        return ("exit=1: sudo needs a password, so root commands are unavailable. The user can turn on "
                "passwordless mode (aiws security password off) or run the command themselves.")
    parts = [f"exit={rc}"]
    if out:
        parts.append("--- stdout ---\n" + _clip(out))
    if err:
        parts.append("--- stderr ---\n" + _clip(err, 8000))
    return "\n".join(parts)


def read_file(path: str, as_root: bool = False, max_bytes: int = 200_000, offset: int = 0) -> str:
    p = os.path.expanduser(path)
    max_bytes = max(1, min(int(max_bytes), 2_000_000))
    if as_root:
        rc, out, err = guard.run([*_sudo(), "tail", "-c", f"+{int(offset) + 1}", "--", p], timeout=30, text=False)
        if rc != 0:
            raise RuntimeError((err or b"").decode(errors="replace").strip() or f"cannot read {p}")
        data = out[:max_bytes + 1]
    else:
        with open(p, "rb") as f:
            f.seek(int(offset))
            data = f.read(max_bytes + 1)
    more = len(data) > max_bytes
    data = data[:max_bytes]
    if b"\0" in data[:8192]:
        return f"{p}: binary file ({len(data)} bytes read); use run with xxd/file/strings instead"
    text = data.decode("utf-8", errors="replace")
    if more:
        text += f"\n…[truncated at {max_bytes} bytes; read on with offset={int(offset) + max_bytes}]"
    return text


def write_file(path: str, content: str, as_root: bool = False, append: bool = False) -> str:
    p = os.path.expanduser(path)
    if as_root:
        rc, _out, err = guard.run([*_sudo(), "tee", *(["-a"] if append else []), "--", p], input=content, timeout=30)
        if rc != 0:
            raise RuntimeError((err or "").strip() or f"cannot write {p}")
    else:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a" if append else "w", encoding="utf-8") as f:
            f.write(content)
    return f"{'appended' if append else 'wrote'} {len(content.encode())} bytes to {p}"


def system_status() -> str:
    from .. import status
    data = status.collect()
    return json.dumps(data, ensure_ascii=False)


# `aiws` subcommands that need a terminal or never return
_INTERACTIVE = {"monitor", "top", "control", "cc", "settings-gui", "console", "banner"}


def aiws(args: str, timeout: float = 900) -> str:
    argv = shlex.split(args)
    if not argv:
        argv = ["status"]
    if argv[0] in _INTERACTIVE or (argv[0] in ("models", "model", "m") and argv[1:2] in (["ui"], ["run"])) \
            or argv[:2] in (["settings", "edit"], ["config", "edit"], ["hands", "serve"]) \
            or (argv[0] in ("agent", "agents") and (len(argv) == 1 or argv[1] in ("run",)
                                                     or argv[1] not in _agent_subs())):
        return (f"`aiws {args}` is interactive (it opens a TUI, a chat or an agent). Use `--window` to open "
                "it in a terminal for the user, or the non-interactive form.")
    src = str(Path(__file__).resolve().parents[2])
    env = {"PYTHONPATH": src + os.pathsep + os.environ.get("PYTHONPATH", ""), "NO_COLOR": "1"}
    rc, out, err = guard.run([sys.executable, "-m", "aiws", *argv], timeout=max(5, min(float(timeout), 7200)),
                             env=env)
    parts = [f"exit={rc}"]
    if out:
        parts.append(_clip(out))
    if err:
        parts.append("--- stderr ---\n" + _clip(err, 8000))
    return "\n".join(parts)


def _agent_subs() -> set[str]:
    from .. import cli
    return set(cli.AGENT_SUBS)


# ---- open things, notify ---------------------------------------------------------------

def _desktop_file(name: str) -> Path | None:
    dirs = [Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local/share"))] + \
        [Path(d) for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d] + \
        [paths.USER_HOME / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share")]
    want = name if name.endswith(".desktop") else name + ".desktop"
    files = []
    for d in dirs:
        a = d / "applications"
        if (a / want).exists():
            return a / want
        if a.is_dir():
            files += list(a.glob("*.desktop"))
    low = name.lower().removesuffix(".desktop")
    for f in files:                                   # by Name= (e.g. "Zen Browser", "Dolphin")
        try:
            for ln in f.read_text(errors="replace").splitlines():
                if ln.startswith("Name=") and ln[5:].strip().lower() == low:
                    return f
        except OSError:
            continue
    for f in files:
        if low in f.stem.lower():
            return f
    return None


def _spawn(argv: list[str]) -> None:
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def open_target(target: str) -> str:
    """URL, file/folder, or app (desktop id like 'org.kde.dolphin', or its menu name)."""
    t = target.strip()
    if not t:
        raise ValueError("nothing to open")
    if "://" in t or t.startswith(("mailto:", "about:")):
        _spawn(["xdg-open", t])
        return f"opened {t} in the default handler"
    p = os.path.expanduser(t)
    if os.path.exists(p) and not p.endswith(".desktop"):
        _spawn(["xdg-open", p])
        return f"opened {p}"
    df = Path(p) if p.endswith(".desktop") and os.path.exists(p) else _desktop_file(t)
    if df:
        for argv in (["kioclient", "exec", str(df)], ["gio", "launch", str(df)], ["gtk-launch", df.stem]):
            if shutil.which(argv[0]):
                _spawn(argv)
                return f"launched {df.stem} ({df})"
    exe = shutil.which(t.split()[0]) if t.split() else None
    if exe:
        _spawn(shlex.split(t))
        return f"started {t}"
    raise LookupError(f"could not find an app, file or URL called {t!r}")


def notify(title: str, body: str = "") -> str:
    util.notify(title, body)
    return "notification sent"

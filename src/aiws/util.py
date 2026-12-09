"""Small shared helpers: colours, running commands, root, notifications."""
from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Sequence

from . import paths

_tty = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
GREEN = "\033[38;2;115;186;37m" if _tty else ""   # geeko green #73ba25
TEAL = "\033[38;2;53;185;171m" if _tty else ""    # #35b9ab
DIM = "\033[2m" if _tty else ""
BOLD = "\033[1m" if _tty else ""
RED = "\033[31m" if _tty else ""
YELLOW = "\033[33m" if _tty else ""
RESET = "\033[0m" if _tty else ""


def say(msg: str) -> None:
    print(f"{GREEN}▸{RESET} {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"{YELLOW}!{RESET} {msg}", file=sys.stderr, flush=True)


def die(msg: str, code: int = 1) -> "NoReturn":  # type: ignore[name-defined]
    print(f"{RED}✗{RESET} {msg}", file=sys.stderr, flush=True)
    raise SystemExit(code)


def which(cmd: str) -> str | None:
    """shutil.which plus the per-user bins agents install into."""
    extra = [str(paths.USER_BIN), str(paths.USER_HOME / ".opencode" / "bin"),
             str(paths.USER_HOME / ".grok" / "bin"), str(paths.USER_HOME / ".bun" / "bin")]
    path = os.pathsep.join([os.environ.get("PATH", "")] + extra)
    return shutil.which(cmd, path=path)


def run(cmd: Sequence[str] | str, *, check: bool = True, quiet: bool = False,
        env: dict | None = None, shell: bool = False) -> int:
    if not quiet:
        shown = cmd if isinstance(cmd, str) else " ".join(shlex.quote(c) for c in cmd)
        print(f"{DIM}$ {shown}{RESET}", flush=True)
    full_env = {**os.environ, **(env or {})}
    rc = subprocess.call(cmd, env=full_env, shell=shell)
    if check and rc != 0:
        die(f"command failed ({rc})", rc)
    return rc


def capture(cmd: Sequence[str], timeout: float = 15) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def can_sudo_silently() -> bool:
    return bool(shutil.which("sudo")) and subprocess.call(
        ["sudo", "-n", "true"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def as_root(cmd: Sequence[str], *, check: bool = True, quiet: bool = False, gui: bool = False) -> int:
    """Run a command as root the least-annoying way available.

    Passwordless mode on: sudo -n (no prompt). Off: sudo in a terminal, or
    pkexec when called from a GUI (polkit shows its own dialog).
    """
    if os.geteuid() == 0:
        return run(list(cmd), check=check, quiet=quiet)
    if can_sudo_silently():
        return run(["sudo", "-n", *cmd], check=check, quiet=quiet)
    if gui or not sys.stdin.isatty():
        if shutil.which("pkexec"):
            return run(["pkexec", *cmd], check=check, quiet=quiet)
    return run(["sudo", *cmd], check=check, quiet=quiet)


def aiws_argv(*args: str) -> list[str]:
    """argv that runs this aiws CLI again (in a terminal window, a detached process...).
    Not sys.argv[0]: /usr/bin/aiws runs `python3 -m aiws`, so that is __main__.py."""
    exe = which("aiws")
    if exe:
        return [exe, *args]
    root = str(Path(__file__).resolve().parent.parent)          # development checkout
    pp = os.environ.get("PYTHONPATH", "")
    if root not in pp.split(os.pathsep):
        os.environ["PYTHONPATH"] = os.pathsep.join(x for x in (root, pp) if x)
    return [sys.executable, "-m", "aiws", *args]


def privileged(*args: str, gui: bool = False, check: bool = True) -> int:
    """Call the single audited root helper (system/libexec/aiws-privileged)."""
    return as_root([str(paths.PRIVILEGED), *args], gui=gui, check=check, quiet=True)


def notify(title: str, body: str = "", icon: str = "aiws") -> None:
    if shutil.which("notify-send") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        subprocess.call(["notify-send", "-a", "AIWS", "-i", icon, title, body],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# Variables that belong to the terminal or agent a command was typed in, never to a window
# it opens on the desktop. A desk restarted from an agent's shell carried that agent's
# session (OPENCODE=1, its session id, OPENCODE_TERMINAL, AGENT, AI_AGENT) into every
# terminal of the desk, so every tool there took itself for that agent's subprocess; tmux's
# and kitty's own ids pointed at the agent's pane and window.
PRIVATE_ENV = ("OPENCODE", "CLAUDECODE", "CLAUDE_CODE_", "CODEX_", "GEMINI_CLI", "TMUX", "KITTY_WINDOW_ID",
               "KITTY_PID", "KITTY_LISTEN_ON", "KITTY_PUBLIC_KEY", "WINDOWID", "TERM_PROGRAM",
               "AIWS_DESK_FRESH", "AIWS_CAPPED")
PRIVATE_NAMES = {"AGENT", "AI_AGENT"}    # exact names only (agents set them in their shells)


def desktop_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for a window opened on the desktop: this process's, minus what
    belongs to the terminal or agent it runs in (PRIVATE_ENV: those names, and any name
    starting with one of them; PRIVATE_NAMES)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE_ENV) and k not in PRIVATE_NAMES}
    env.update(extra or {})
    return env


def human_bytes(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(n) < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TiB"

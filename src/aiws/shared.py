"""Terminals shared live between the two AIWS desktops (aiws session).

The Desktop Shell's shell and the agent console run on one tmux server ("aiws"); each
desktop's window attaches to it, so the same shell and the same running agent are on
both desktops at once, and they also survive a desk restart. The tmux is invisible:
no status bar, no prefix key, mouse on, copying goes to the clipboard
(data/tmux/aiws.conf). Setting: desktop.share_terminals (default on).

Apps started from a shared shell open on the desktop you are typing on: every attach
records its desktop's display variables per terminal; tmux marks the focused one as
current (focus hook), and aiws.fish exports them before each command.
"""
from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from . import paths, settings

SOCKET = "aiws"
CONF = paths.DATA / "tmux" / "aiws.conf"
VARS = ("WAYLAND_DISPLAY", "DISPLAY", "XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "XDG_SESSION_ID",
        "HYPRLAND_INSTANCE_SIGNATURE", "DBUS_SESSION_BUS_ADDRESS", "KITTY_LISTEN_ON")


def enabled() -> bool:
    return bool(settings.get("desktop.share_terminals", True)) and shutil.which("tmux") is not None


def env_dir() -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "aiws-shared"


def command(name: str, inner: str) -> str:
    """Command line (for kitty sessions / terminals) that shows shared session NAME,
    starting it with INNER (a shell command) if it is not running yet."""
    if not enabled():
        return inner
    aiws = shutil.which("aiws") or "aiws"
    return f"{shlex.quote(aiws)} term-attach {shlex.quote(name)} {shlex.quote(inner)}"


def attach(name: str, inner: str) -> int:
    """Record this desktop's display variables for this terminal, then attach."""
    d = env_dir()
    d.mkdir(parents=True, exist_ok=True)
    text = "".join(f"{v}={os.environ[v]}\n" for v in VARS if os.environ.get(v) and "\n" not in os.environ[v])
    try:
        tty = os.path.basename(os.ttyname(0))
        (d / f"{tty}.env").write_text(text)
    except OSError:
        pass
    (d / "current").write_text(text)            # the one attaching now is the one in use
    argv = ["tmux", "-L", SOCKET, "-f", str(CONF), "new-session", "-A", "-s", name, inner]
    try:
        os.execvp("tmux", argv)
    except OSError as e:
        print(f"aiws: tmux: {e}; starting without sharing", file=sys.stderr)
        os.execvp("sh", ["sh", "-c", inner])
    return 1

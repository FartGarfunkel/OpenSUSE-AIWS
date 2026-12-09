"""kitty remote control for the AIWS Shell (Wave-style panels, views, workspaces).

kitty stays the terminal; these helpers talk to the running kitty over its
remote-control socket, the way Wave's `wsh` talks to Wave. The kitty file
written by `aiws theme apply` (theme.apply_terminals) turns that on with
``allow_remote_control socket-only`` and a per-instance socket in the user's
private runtime dir, and adds the AIWS keys below.

Everything here degrades quietly: outside kitty (or with remote control off)
``available()`` is False and callers fall back to running in the current
terminal.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from typing import Any, Sequence

# Appended to the managed kitty file (theme.apply_terminals).
# * socket-only: only the listen_on socket is accepted, never escape codes from
#   programs (a remote host or a `cat`ed file can't drive kitty).
# * The socket lives in $XDG_RUNTIME_DIR (mode 0700, this user only) rather than
#   an abstract @socket, which any local user could connect to.
CONF = """
# AIWS Shell: Wave-style AI panel, viewer, workspaces, connections (see `aiws keys list`)
allow_remote_control socket-only
listen_on unix:${XDG_RUNTIME_DIR}/kitty-{kitty_pid}
shell_integration enabled
map ctrl+shift+a launch --location=vsplit --bias=38 --cwd=current --title "AIWS AI" --var aiws=ai aiws ai chat --from-window @active-kitty-window-id
map ctrl+shift+y kitten hints --type path --program "launch --location=vsplit --var aiws=view aiws view --here"
map ctrl+shift+w launch --type=overlay --cwd=current aiws ws pick
map ctrl+shift+s launch --type=overlay --cwd=current aiws ssh --pick
"""


def socket() -> str:
    return os.environ.get("KITTY_LISTEN_ON", "")


def window_id() -> str:
    return os.environ.get("KITTY_WINDOW_ID", "")


def inside() -> bool:
    """Running in a kitty window (TERM or KITTY_WINDOW_ID)."""
    return bool(window_id()) or os.environ.get("TERM") == "xterm-kitty"


def binary() -> str | None:
    return shutil.which("kitty") or shutil.which("kitten")


def available() -> bool:
    """Remote control usable from here: in kitty, with a socket and the binary."""
    return bool(socket() and binary())


def _base() -> list[str]:
    exe = shutil.which("kitten") or shutil.which("kitty") or "kitty"
    argv = [exe, "@"]
    if socket():
        argv += ["--to", socket()]
    return argv


def rc(args: Sequence[str], *, input: str | None = None, timeout: float = 5) -> subprocess.CompletedProcess:
    """Run one `kitty @` command. Never raises; returncode 127 when kitty is missing."""
    try:
        return subprocess.run(_base() + list(args), input=input, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(list(args), 127, "", str(e))


def ls(*, match: str | None = None, all_env: bool = False) -> list[dict[str, Any]]:
    """`kitty @ ls` as data: [os_window{tabs[{windows[...]}]}]. [] on any failure."""
    args = ["ls"]
    if match:
        args += ["--match", match]
    if all_env:
        args.append("--all-env-vars")
    r = rc(args)
    if r.returncode != 0:
        return []
    try:
        data = json.loads(r.stdout or "[]")
        return data if isinstance(data, list) else []
    except ValueError:
        return []


def get_text(*, extent: str = "last_cmd_output", match: str | None = None, ansi: bool = False) -> str:
    """Text of a window. extent: screen | all | selection | first_cmd_output_on_screen |
    last_cmd_output | last_visited_cmd_output | last_non_empty_output."""
    args = ["get-text", f"--extent={extent}"]
    if match:
        args += ["--match", match]
    elif window_id():
        args += ["--match", f"id:{window_id()}"]
    if ansi:
        args.append("--ansi")
    r = rc(args)
    return r.stdout if r.returncode == 0 else ""


def launch(argv: Sequence[str], *, location: str = "vsplit", cwd: str | None = None, title: str | None = None,
           bias: int | None = None, keep_focus: bool = False, type_: str = "window",
           var: dict[str, str] | None = None, match: str | None = None, hold: bool = False) -> int:
    """Open a new kitty window (split/tab/overlay) running argv. Returns 0 on success.
    location "tab" / "os-window" is shorthand for that --type."""
    if location in ("tab", "os-window", "overlay"):
        type_, location = location, ""
    args = ["launch", f"--type={type_}"]
    if type_ == "window":
        args.append(f"--location={location}")
    if match:                       # a *tab* match expression (kitty @ launch --match)
        args += ["--match", match]
    elif window_id():               # this window's tab, split next to this window
        args += ["--self", f"--next-to=id:{window_id()}"]
    if cwd:
        args.append(f"--cwd={cwd}")
    if title:
        args.append(f"--title={title}")
    if bias:
        args.append(f"--bias={bias}")
    if keep_focus:
        args.append("--keep-focus")
    if hold:
        args.append("--hold")
    for k, v in (var or {}).items():
        args.append(f"--var={k}={v}")
    r = rc(args + ["--"] + list(argv) if argv else args)
    return r.returncode


def action(name: str, *args: str) -> int:
    """Run a kitty action (map-able action) remotely, e.g. goto_session PATH."""
    return rc(["action", name, *args]).returncode


def focus_window(match: str) -> int:
    return rc(["focus-window", "--match", match]).returncode


def current_os_window(data: list[dict] | None = None) -> dict | None:
    """The OS window that contains this shell's window (else the focused one)."""
    data = ls() if data is None else data
    wid = window_id()
    for osw in data:
        for tab in osw.get("tabs", []):
            for w in tab.get("windows", []):
                if wid and str(w.get("id")) == wid:
                    return osw
    return next((o for o in data if o.get("is_focused")), data[0] if data else None)


def find_window(wid: str | int, data: list[dict] | None = None) -> dict | None:
    data = ls() if data is None else data
    for osw in data:
        for tab in osw.get("tabs", []):
            for w in tab.get("windows", []):
                if str(w.get("id")) == str(wid):
                    return w
    return None


def shell_join(argv: Sequence[str]) -> str:
    return shlex.join(list(argv))

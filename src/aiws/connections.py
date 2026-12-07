"""`aiws ssh`: Wave-style connections for kitty.

    aiws ssh              pick a host (fzf, or a Textual list without fzf): ~/.ssh/config
                          hosts plus the ones you used recently; type a new user@host too
    aiws ssh HOST         connect in a new kitty tab
    aiws ssh --list       the hosts, one per line (completions use this)

Connections open with `kitten ssh`, so kitty's shell integration, the cwd
and the AIWS keys keep working on the remote host. `--durable` (or setting
shell.ssh_durable) attaches a tmux session on the host, `aiws`, so the
remote shell survives network drops and sleep like Wave's durable sessions;
reconnecting re-attaches it.
"""
from __future__ import annotations

import glob
import json
import os
import re
import shlex
import shutil
import time
from pathlib import Path

from . import kitty, paths, picker, settings, util

RECENT_MAX = 30
HOST_RE = re.compile(r"^[A-Za-z0-9_.@:\[\]%+-]{1,255}$")


def recent_file() -> Path:
    return paths.SHARE / "connections.json"


def _config_hosts(path: Path, seen: set[Path], depth: int = 0) -> list[str]:
    if depth > 8 or path in seen or not path.is_file():
        return []
    seen.add(path)
    out: list[str] = []
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return out
    for ln in lines:
        ln = ln.split("#", 1)[0].strip()
        if not ln:
            continue
        parts = re.split(r"[\s=]+", ln, maxsplit=1)
        key, val = parts[0].lower(), (parts[1] if len(parts) > 1 else "")
        if key == "include":
            for pat in shlex.split(val):
                pat = os.path.expanduser(pat)
                if not os.path.isabs(pat):
                    pat = str(paths.USER_HOME / ".ssh" / pat)
                for f in sorted(glob.glob(pat)):
                    out += _config_hosts(Path(f), seen, depth + 1)
        elif key == "host":
            for h in shlex.split(val) if val else []:
                if not any(c in h for c in "*?!") and h not in out:
                    out.append(h)
    return out


def config_hosts() -> list[str]:
    return _config_hosts(paths.USER_HOME / ".ssh" / "config", set())


def recent() -> list[str]:
    try:
        d = json.loads(recent_file().read_text())
        return [r["host"] for r in sorted(d.get("recent", []), key=lambda r: -r.get("t", 0)) if r.get("host")]
    except (OSError, ValueError, AttributeError):
        return []


def remember(host: str) -> None:
    f = recent_file()
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        d = {}
    rows = [r for r in d.get("recent", []) if r.get("host") != host]
    rows.insert(0, {"host": host, "t": int(time.time())})
    d["recent"] = rows[:RECENT_MAX]
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f".{f.name}.{os.getpid()}")
        tmp.write_text(json.dumps(d, indent=1))
        os.replace(tmp, f)
    except OSError:
        pass


def hosts() -> list[str]:
    """Recent first, then ~/.ssh/config order, no duplicates."""
    out: list[str] = []
    for h in recent() + config_hosts():
        if h not in out:
            out.append(h)
    return out


def ssh_argv(host: str, durable: bool = False) -> list[str]:
    kit = shutil.which("kitten")
    if kit and kitty.inside():
        argv = [kit, "ssh"]
    elif shutil.which("kitty") and kitty.inside():
        argv = ["kitty", "+kitten", "ssh"]
    else:
        argv = ["ssh"]
    if durable:
        # tmux on the host keeps the shell alive across drops; plain login shell if tmux is missing.
        # ssh options go before the destination, the remote command after it.
        return argv + ["-t", host, "tmux new-session -A -s aiws 2>/dev/null || exec \"$SHELL\" -l"]
    return argv + [host]


def connect(host: str, *, durable: bool | None = None, here: bool = False) -> int:
    host = host.strip()
    if not HOST_RE.match(host):
        util.die(f"not a host name: {host!r}")
    if durable is None:
        durable = bool(settings.get("shell.ssh_durable", False))
    remember(host)
    argv = ssh_argv(host, durable)
    if not here and kitty.available():
        if kitty.launch(argv, location="tab", title=host, var={"aiws": "ssh", "aiws_host": host}) == 0:
            return 0
    os.execvp(argv[0], argv)


def pick(durable: bool | None = None) -> int:
    hs = hosts()
    head = "Enter connects in a new tab · type user@host for a new one · Esc cancels"
    sel = picker.choose(hs, "ssh › ", allow_new=True, header=head)
    if not sel:
        return 0
    return connect(sel, durable=durable)


def register(sp) -> None:
    s = sp.add_parser("ssh", aliases=["conn"], help="connections: pick an SSH host, open it in a kitty tab")
    s.add_argument("host", nargs="?", help="host from ~/.ssh/config or user@host")
    s.add_argument("--pick", action="store_true", help="always show the picker")
    s.add_argument("--list", action="store_true", help="print the known hosts")
    s.add_argument("--durable", action="store_true", default=None, help="keep the remote shell in tmux (survives drops)")
    s.add_argument("--here", action="store_true", help="connect in this terminal, no new tab")
    s.set_defaults(fn=main)


def main(a) -> int:
    if a.list:
        print("\n".join(hosts()))
        return 0
    if a.host and not a.pick:
        return connect(a.host, durable=a.durable, here=a.here)
    return pick(a.durable)

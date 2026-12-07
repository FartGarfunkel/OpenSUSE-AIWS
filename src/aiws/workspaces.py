"""`aiws ws`: Wave-style workspaces on kitty sessions.

    aiws ws save NAME     capture this kitty OS window: tabs, splits, cwds, running commands
    aiws ws open NAME     restore it (switches to it if it is already open)
    aiws ws list | rm NAME | pick (Ctrl+Shift+W)
    aiws ws autosave      what the fish prompt runs every few minutes and on exit

Workspaces are plain kitty session files in ~/.local/share/aiws/workspaces/
(NAME.kitty-session), written from `kitty @ ls` in the format kitty's own
save_as_session uses: a `set_layout_state` line per tab plus launch lines
tagged with the old window ids, so kitty rebuilds the exact split tree.
Restoring uses kitty's goto_session, which focuses the workspace if it is
already open in some OS window, like Wave's workspace switcher.

Running commands: a window that was started with a program (aiws monitor,
kitten ssh host, an editor split) gets that program again. A shell that was
busy running something it was given at the prompt re-runs it at shell
startup, except commands that change things (rm, mv, sudo, zypper, ...).
Set `shell.ws_restore_commands` to false to never re-run anything.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from . import kitty, paths, settings, util

EXT = ".kitty-session"
AUTOSAVE = "autosave"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
UNSERIALIZE_FLAG = "kitty-unserialize-data="     # kitty/constants.py unserialize_launch_flag
SHELLS = {"fish", "bash", "zsh", "sh", "dash", "ksh", "tcsh", "csh", "nu", "xonsh", "elvish"}
# OS windows never saved: the AIWS Desk, drop-down console, cheat sheet
SKIP_CLASSES = {"aiws-desktop-shell", "aiws-hud", "aiws-hud-cpu", "aiws-hud-gpu", "aiws-hud-mem",
                "aiws-console", "aiws-keys"}
# Never re-run these when restoring (first word of the command line)
UNSAFE = {"rm", "mv", "cp", "dd", "mkfs", "shred", "truncate", "chmod", "chown", "sudo", "su", "doas",
          "pkexec", "run0", "zypper", "rpm", "snapper", "systemctl", "kill", "pkill", "killall", "reboot",
          "shutdown", "poweroff", "git", "make", "ninja", "cargo", "npm", "pnpm", "yarn", "pip", "pip3",
          "docker", "podman", "curl", "wget", "scp", "rsync", "ln", "tee", "install", "mount", "umount",
          "parted", "fdisk", "transactional-update", "flatpak", "ollama", "aiws", "a", "c", "cx", "cy", "cg",
          "up", "exec", "eval", "source", "."}


def ws_dir() -> Path:
    return paths.SHARE / "workspaces"


def path_for(name: str) -> Path:
    if not NAME_RE.match(name):
        util.die(f"bad workspace name {name!r}: use letters, digits, . _ -")
    return ws_dir() / f"{name}{EXT}"


def names() -> list[str]:
    d = ws_dir()
    if not d.is_dir():
        return []
    return sorted(p.name[:-len(EXT)] for p in d.glob(f"*{EXT}"))


# ---- kitty ls -> session file ------------------------------------------------------

def _base(argv: list[str]) -> str:
    return os.path.basename(argv[0]) if argv else ""


def is_shell(argv: list[str]) -> bool:
    b = _base(argv).lstrip("-")
    return b in SHELLS


def _is_transient(argv: list[str]) -> bool:
    """UI kittens and AIWS pickers: never part of a workspace."""
    s = " ".join(argv)
    if _base(argv) in ("kitten", "kitty") and any(k in argv for k in ("hints", "ask", "unicode_input",
                                                                         "themes", "choose-files", "+kitten")):
        return True
    return bool(re.search(r"\baiws (ws pick|ssh --pick|keys list)", s))


def _restorable_program(argv: list[str]) -> list[str]:
    """A window created with a program: what to launch again."""
    argv = list(argv)
    if _base(argv) == "aiws" and argv[1:3] == ["ai", "chat"]:   # the AI panel: drop the stale window id
        out, skip = [], False
        for x in argv:
            if skip:
                skip = False
                continue
            if x == "--from-window":
                skip = True
                continue
            if x.startswith("--from-window="):
                continue
            out.append(x)
        return out
    return argv


def safe_to_rerun(cmdline: str) -> bool:
    if not cmdline.strip():
        return False
    if re.search(r"[;&|`>]|\$\(", cmdline):      # pipelines, redirections, chains: never
        return False
    try:
        words = shlex.split(cmdline)
    except ValueError:
        return False
    if not words:
        return False
    first = os.path.basename(words[0])
    if first in UNSAFE and not (first == "aiws" and words[1:2] and words[1] in ("monitor", "view", "models")):
        return False
    return True


def _cwd(w: dict) -> str:
    fg = w.get("foreground_processes") or []
    return w.get("cwd") or (fg[0].get("cwd") if fg else "") or str(paths.USER_HOME)


def window_launch(w: dict, tab_cwd: str, restore_commands: bool = True) -> str | None:
    """One `launch` line for a kitty ls window, or None to skip it."""
    argv = [str(x) for x in (w.get("cmdline") or [])]
    if _is_transient(argv):
        return None
    data: dict = {"id": w.get("id", 0)}
    opts: list[str] = []
    cwd = _cwd(w)
    if cwd and cwd != tab_cwd:
        opts.append(f"--cwd={cwd.replace('$', '$$')}")
    if w.get("title_overridden") and w.get("title"):
        opts.append(f"--title={w['title']}")
    for k, v in (w.get("user_vars") or {}).items():
        opts.append(f"--var={k}={v}")
    cmd: list[str] = []
    if argv and not is_shell(argv):
        cmd = _restorable_program(argv)
    elif restore_commands and not w.get("at_prompt", True):
        last = (w.get("last_reported_cmdline") or "").strip()
        if last and safe_to_rerun(last):
            data["cmd_at_shell_startup"] = last
    return shlex.join(["launch", UNSERIALIZE_FLAG + json.dumps(data), *opts, *cmd])


def tab_lines(tab: dict, restore_commands: bool = True) -> list[str]:
    wins = tab.get("windows") or []
    # overlays: every window after the first in a group is an overlay over it (transient)
    overlay_ids: set = set()
    for g in tab.get("groups") or []:
        overlay_ids.update((g.get("windows") or [])[1:])
    wins = [w for w in wins if w.get("id") not in overlay_ids]
    cwds = [_cwd(w) for w in wins]
    tab_cwd = Counter(c for c in cwds if c and "\n" not in c).most_common(1)[0][0] if cwds else ""
    launches: list[str] = []
    for w in wins:
        line = window_launch(w, tab_cwd, restore_commands)
        if line:
            launches.append(line)
            if w.get("is_active") or w.get("is_focused"):
                launches.append("focus")
    if not launches:
        return []
    layout = tab.get("layout") or "splits"
    enabled = list(tab.get("enabled_layouts") or [layout])
    if layout not in enabled:
        enabled.append(layout)
    title = (tab.get("title") or "").replace("\n", " ").strip() if tab.get("title_overridden") else ""
    out = ["", f"new_tab {title}".rstrip(), f"layout {layout}", f"enabled_layouts {','.join(enabled)}"]
    if tab.get("layout_state"):
        out.append(f"set_layout_state {json.dumps(tab['layout_state'])}")
    if tab_cwd:
        out.append(f"cd {tab_cwd.replace('$', '$$')}")
    return out + launches


def session_text(os_windows: list[dict], *, restore_commands: bool | None = None) -> str:
    if restore_commands is None:
        restore_commands = bool(settings.get("shell.ws_restore_commands", True))
    body: list[str] = []
    for osw in os_windows:
        tabs: list[str] = []
        focus_tab = None
        for i, tab in enumerate(osw.get("tabs") or []):
            lines = tab_lines(tab, restore_commands)
            if lines:
                if tab.get("is_active") or tab.get("is_focused"):
                    focus_tab = sum(1 for x in tabs if x.startswith("new_tab"))
                tabs += lines
        if not tabs:
            continue
        if body:
            body += ["", "new_os_window"]
        body += tabs
        if focus_tab is not None:
            body.append(f"focus_tab {focus_tab}")
    if not body:
        return ""
    head = f"# AIWS workspace, saved {time.strftime('%Y-%m-%d %H:%M')} by `aiws ws` (a kitty session file)"
    return head + "\n" + "\n".join(body).lstrip("\n") + "\n"


def count_windows(text: str) -> int:
    return sum(1 for ln in text.splitlines() if ln.startswith("launch "))


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(text)
    os.replace(tmp, path)


# ---- commands -------------------------------------------------------------------------

def _need_kitty() -> None:
    if not kitty.available():
        util.die("workspaces need kitty with remote control: run this in kitty after `aiws theme apply terminals` "
                 "(then open a new kitty window)")


def save(name: str, *, all_windows: bool = False, data: list[dict] | None = None, quiet: bool = False) -> int:
    path = path_for(name)
    if data is None:
        _need_kitty()
        data = kitty.ls()
    if not all_windows:
        cur = kitty.current_os_window(data)
        data = [cur] if cur else []
    text = session_text(data)
    if not text:
        util.die("nothing to save (no kitty windows found)")
    _write(path, text)
    if not quiet:
        util.say(f"saved workspace {name}: {count_windows(text)} windows → {path}")
    return 0


def autosave(*, quiet: bool = True, data: list[dict] | None = None) -> int:
    """Every kitty OS window of this instance except the Desk/console. Never writes
    an empty file; a save with fewer windows than the last keeps the fuller one
    as autosave-1."""
    # the fish prompt throttles on this stamp: touch it first, even when nothing gets saved
    try:
        ws_dir().mkdir(parents=True, exist_ok=True)
        (ws_dir() / ".autosave-stamp").touch()
    except OSError:
        pass
    if not settings.get("shell.ws_autosave", True):
        return 0
    if data is None:
        if not kitty.available():
            return 0
        data = kitty.ls()
    data = [o for o in data if (o.get("wm_class") or "") not in SKIP_CLASSES]
    text = session_text(data)
    if not text:
        return 0
    path = ws_dir() / f"{AUTOSAVE}{EXT}"
    try:
        old = path.read_text()
    except OSError:
        old = ""
    if old and count_windows(text) < count_windows(old):
        _write(ws_dir() / f"{AUTOSAVE}-1{EXT}", old)
    _write(path, text)
    if not quiet:
        util.say(f"autosaved {count_windows(text)} windows → {path}")
    return 0


def open_(name: str, *, new_instance: bool = False) -> int:
    path = path_for(name)
    if not path.exists():
        util.die(f"no workspace {name}. Saved: {', '.join(names()) or 'none yet (aiws ws save NAME)'}")
    if kitty.available() and not new_instance:
        if kitty.action("goto_session", str(path)) == 0:
            return 0
        util.warn("kitty could not switch session (kitty ≥ 0.43 needed); opening a new kitty window")
    exe = shutil.which("kitty") or util.die("kitty is not installed")
    subprocess.Popen([exe, "--detach", "--session", str(path)], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def remove(name: str) -> int:
    p = path_for(name)
    if not p.exists():
        util.die(f"no workspace {name}")
    p.unlink()
    util.say(f"removed workspace {name}")
    return 0


def list_(as_json: bool = False) -> int:
    rows = []
    for n in names():
        p = path_for(n)
        st = p.stat()
        text = p.read_text(errors="replace")
        rows.append({"name": n, "windows": count_windows(text),
                     "tabs": sum(1 for ln in text.splitlines() if ln.startswith("new_tab")),
                     "saved": int(st.st_mtime), "path": str(p)})
    if as_json:
        print(json.dumps(rows))
        return 0
    if not rows:
        print("no workspaces yet: aiws ws save NAME (or Ctrl+Shift+W in kitty)")
        return 0
    for r in rows:
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["saved"]))
        print(f"  {util.GREEN}{r['name']:24}{util.RESET} {r['tabs']} tabs · {r['windows']} windows  {util.DIM}{when}{util.RESET}")
    return 0


# ---- picker (Ctrl+Shift+W) ---------------------------------------------------------------

SAVE_NEW = "+ save this window as a workspace…"


def pick() -> int:
    from . import picker
    items = [SAVE_NEW] + names()
    sel = picker.choose(items, "workspace › ", header="Enter opens (or switches to) a workspace · Esc cancels")
    if not sel:
        return 0
    if sel == SAVE_NEW:
        try:
            name = input("name for this workspace: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        return save(name) if name else 0
    return open_(sel)


def register(sp) -> None:
    import argparse
    s = sp.add_parser("ws", aliases=["workspace"], help="kitty workspaces: save|open|list|rm|pick NAME")
    s.add_argument("--all", action="store_true", help="save: every OS window, not just this one")
    s.add_argument("--new", action="store_true", help="open: always in a new kitty instance")
    s.add_argument("--json", action="store_true", help="list: JSON")
    s.add_argument("--quiet", "-q", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s.set_defaults(fn=main)


def main(a) -> int:
    rest = [x for x in (a.rest or [])]
    for flag, attr in (("--all", "all"), ("--new", "new"), ("--json", "json"), ("--quiet", "quiet"), ("-q", "quiet")):
        if flag in rest:
            rest.remove(flag)
            setattr(a, attr, True)
    sub = rest[0] if rest else "list"
    arg = rest[1] if len(rest) > 1 else ""
    if sub in ("list", "ls"):
        return list_(a.json)
    if sub == "save":
        return save(arg or util.die("aiws ws save NAME"), all_windows=a.all, quiet=a.quiet)
    if sub in ("open", "go"):
        return open_(arg or util.die("aiws ws open NAME"), new_instance=a.new)
    if sub in ("rm", "remove", "delete"):
        return remove(arg or util.die("aiws ws rm NAME"))
    if sub == "pick":
        return pick()
    if sub == "autosave":
        return autosave(quiet=a.quiet)
    if sub in names():
        return open_(sub, new_instance=a.new)
    util.die("aiws ws save|open|list|rm|pick NAME")

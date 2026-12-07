"""AIWS Desk: the user's pre-divided workstation layout.

  ┌──────────── Desktop Shell (one kitty window, pre-split) ───────┐ ┌ [1] CPU / CORES ┐
  │                              │  STRATA · local inference (ai)  │ ├ [2] GPU COMPUTE ┤
  │  shell / default agent       ├─────────────────────────────────┤ ├ [3] MEM / I/O & ┤
  │                              │  AIWS CORE · system provider    │ │  TOP PROCESSES  │
  └──────────────────────────────┴─────────────────────────────────┘ └─────────────────┘

KDE: the aiws-desk KWin script pins these windows to the desktop layer
(below other windows, every virtual desktop) and sizes them from the real
screen. Hyprland/Sway: they tile on workspace 1. Everything runs as you.
The panes are ordinary kitty splits: Alt+Return / Alt+Shift+Return split
more, Alt+Escape closes one, Ctrl+Alt+arrows move between them.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import desktop, paths, settings, util

SHELL_CLASS = "aiws-desktop-shell"
HUD_CLASS = "aiws-hud"            # legacy single-column HUD (desk_layout = "hud")
PANELS = [("aiws-hud-cpu", "[1] CPU / CORES", "cpu"),
          ("aiws-hud-gpu", "[2] GPU COMPUTE", "gpu"),
          ("aiws-hud-mem", "[3] MEM / I/O & TOP PROCESSES", "mem")]
ALL_CLASSES = [SHELL_CLASS, HUD_CLASS] + [c for c, _, _ in PANELS]
KWIN_ID = "aiws-desk"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "autostart" / "aiws-desk.desktop"
SESSION = paths.STATE / "desk.kitty-session"


def _term() -> str | None:
    return "kitty" if shutil.which("kitty") else None


def terminal_available() -> str | None:
    return _term()


def _running(cls: str) -> bool:
    return subprocess.call(["pgrep", "-u", str(os.getuid()), "-f", f"kitty .*--class[ =]{cls}( |$)"],
                           stdout=subprocess.DEVNULL) == 0


def running() -> dict:
    return {"shell": _running(SHELL_CLASS), "panels": {c: _running(c) for c, _, _ in PANELS}}


def shell_command() -> str:
    login = os.environ.get("SHELL", "/bin/bash")
    if settings.get("desktop.desk_shell", "shell") == "agent" and settings.get("agents.default"):
        return f"sh -c 'aiws banner; aiws agent run; exec {login} -l'"
    return f"sh -c 'aiws banner; exec {login} -l'"


def write_session() -> Path:
    """kitty session: shell on the left, AI monitor + Core stacked on the right."""
    SESSION.parent.mkdir(parents=True, exist_ok=True)
    left = int(round(100 * float(settings.get("desktop.desk_split", 0.5))))
    SESSION.write_text(
        "# AIWS Desk: Desktop Shell layout (managed by aiws desk)\n"
        "layout splits\n"
        f"cd {paths.USER_HOME}\n"
        f"launch --title 'Desktop Shell' --var aiws=shell {shell_command()}\n"
        f"launch --location=vsplit --bias={100 - left} --title 'STRATA · local inference' "
        "env AIWS_MONITOR_PANEL=ai aiws monitor\n"
        "launch --location=hsplit --bias=50 --title 'AIWS CORE' env AIWS_MONITOR_PANEL=core aiws monitor\n"
        "focus_matching_window var:aiws=shell\n"
    )
    return SESSION


def _kitty(cls: str, title: str, *args: str, font: float | None = None) -> None:
    opts = ["-o", "background_opacity=1.0", "-o", "confirm_os_window_close=0"]
    if font:
        opts += ["-o", f"font_size={font}"]
    subprocess.Popen(["kitty", "--class", cls, "--title", title, *opts, *args],
                     cwd=str(paths.USER_HOME), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install_kwin_script() -> bool:
    if desktop.current() != "kde":
        return False
    src = paths.DATA / "kwin" / KWIN_ID
    if shutil.which("kpackagetool6") and not (Path("/usr/share/kwin/scripts") / KWIN_ID).exists():
        if subprocess.call(["kpackagetool6", "--type=KWin/Script", "-u", str(src)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
            subprocess.call(["kpackagetool6", "--type=KWin/Script", "-i", str(src)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    w = shutil.which("kwriteconfig6")
    if not w:
        return False
    grp = ["--file", "kwinrc", "--group", f"Script-{KWIN_ID}"]
    subprocess.call([w, "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "true"])
    for key, default in (("shellRatio", 0.77), ("gap", 12)):
        subprocess.call([w, *grp, "--key", key, str(settings.get(f"desktop.desk_{'ratio' if key == 'shellRatio' else 'gap'}", default))])
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q:
        # unload + reload so geometry changes apply immediately
        subprocess.call([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", KWIN_ID],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
    return True


def install_hypr_desk(on: bool = True) -> bool:
    """Hyprland: the desk is the lua:aiws-desk layout on workspace 1
    (data/hypr/default/desk.lua). Write its settings for the AIWS session."""
    if desktop.current() != "hyprland":
        return False
    f = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "hypr" / "aiws" / "desk.lua"
    text = ("-- Managed by `aiws desk` (settings desktop.desk, desktop.desk_ratio)\n"
            f"aiws.desk.enabled = {'true' if on else 'false'}\n"
            f"aiws.desk.ratio = {float(settings.get('desktop.desk_ratio', 0.68)):.3f}\n")
    if f.exists() and f.read_text() == text:
        return True
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        subprocess.call(["hyprctl", "reload"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def start() -> int:
    if not _term():
        util.say("The desk uses kitty (it can split panes and tag windows). Installing it…")
        util.privileged("pkg-install", "kitty")
        _term() or util.die("kitty did not install")
    install_kwin_script()
    install_hypr_desk()
    started = []
    if not _running(SHELL_CLASS):
        _kitty(SHELL_CLASS, "Desktop Shell", "--session", str(write_session()))
        started.append("Desktop Shell")
    if settings.get("desktop.desk_hud", True):
        for cls, title, panel in PANELS:
            if not _running(cls):
                _kitty(cls, title, "env", f"AIWS_MONITOR_PANEL={panel}", "aiws", "monitor", font=9)
                started.append(title)
    util.say(f"desk: started {', '.join(started)}" if started else "desk: already running")
    return 0


def stop() -> int:
    for cls in ALL_CLASSES:
        subprocess.call(["pkill", "-u", str(os.getuid()), "-f", f"kitty .*--class[ =]{cls}( |$)"])
    return 0


def restart() -> int:
    stop()
    return start()


def enable(on: bool) -> int:
    settings.set("desktop.desk", on)
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=AIWS Desk\n"
                             "Comment=Desktop Shell with AI monitor + Core, and CPU/GPU/MEM panels\n"
                             "Exec=aiws desk start\nIcon=aiws\nX-GNOME-Autostart-Delay=3\nX-AIWS=true\n")
        return start()
    AUTOSTART.unlink(missing_ok=True)
    install_hypr_desk(False)
    w = shutil.which("kwriteconfig6")
    if w:
        subprocess.call([w, "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "false"])
    return stop()

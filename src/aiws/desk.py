"""AIWS Desk: the pinned desktop shell + live HUD layout.

KDE: a KWin script pins both to the desktop layer (below windows, no
borders, all virtual desktops), sized from the real screen.
Hyprland/Sway: both open tiled on workspace 1. GNOME/others: normal windows.
The shell runs as YOU (passwordless mode makes sudo silent), never as root,
so files agents create stay yours.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import desktop, paths, settings, util

SHELL_CLASS = "aiws-desktop-shell"
HUD_CLASS = "aiws-hud"
KWIN_ID = "aiws-desk"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "autostart" / "aiws-desk.desktop"
CLASS_TERMINALS = ("kitty", "foot", "ghostty", "alacritty")   # can set an app id per window


def _term() -> str | None:
    pref = settings.get("desktop.terminal", "auto")
    if pref in CLASS_TERMINALS and shutil.which(pref):
        return pref
    return next((t for t in CLASS_TERMINALS if shutil.which(t)), None)


def _argv(term: str, cls: str, title: str, cmd: list[str], font_size: float | None = None) -> list[str]:
    if term == "kitty":
        extra = ["-o", f"font_size={font_size}"] if font_size else []
        return ["kitty", "--class", cls, "--title", title, *extra, "--directory", str(paths.USER_HOME), *cmd]
    if term == "foot":
        extra = ["-o", f"main.font=JetBrains Mono:size={font_size}"] if font_size else []
        return ["foot", "--app-id", cls, "--title", title, *extra, *cmd]
    if term == "ghostty":
        extra = [f"--font-size={font_size}"] if font_size else []
        return ["ghostty", f"--class={cls}", f"--title={title}", *extra, "-e", *cmd]
    return ["alacritty", "--class", cls, "--title", title, "-e", *cmd]


def _running(cls: str) -> bool:
    return subprocess.call(["pgrep", "-u", str(os.getuid()), "-f", f"(--class|--app-id)[ =]{cls}"],
                           stdout=subprocess.DEVNULL) == 0


def shell_command() -> list[str]:
    mode = settings.get("desktop.desk_shell", "shell")
    login = os.environ.get("SHELL", "/bin/bash")
    if mode == "agent" and settings.get("agents.default"):
        return ["sh", "-c", f"aiws banner; aiws agent run; exec {login} -l"]
    return ["sh", "-c", f"aiws banner; exec {login} -l"]


def install_kwin_script() -> bool:
    if desktop.current() != "kde":
        return False
    system = Path("/usr/share/kwin/scripts") / KWIN_ID
    src = paths.DATA / "kwin" / KWIN_ID
    if not system.exists() and shutil.which("kpackagetool6"):
        if subprocess.call(["kpackagetool6", "--type=KWin/Script", "-u", str(src)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
            subprocess.call(["kpackagetool6", "--type=KWin/Script", "-i", str(src)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    w = shutil.which("kwriteconfig6")
    if not w:
        return False
    subprocess.call([w, "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "true"])
    subprocess.call([w, "--file", "kwinrc", "--group", f"Script-{KWIN_ID}", "--key", "shellRatio",
                     str(settings.get("desktop.desk_ratio", 0.68))])
    subprocess.call([w, "--file", "kwinrc", "--group", f"Script-{KWIN_ID}", "--key", "gap",
                     str(settings.get("desktop.desk_gap", 12))])
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q:
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
    return True


def start() -> int:
    term = _term()
    if not term:
        util.say("The desk needs kitty (it can tag windows for the layout). Installing it…")
        util.privileged("pkg-install", "kitty")
        term = _term() or util.die("kitty did not install")
    install_kwin_script()
    started = []
    if not _running(SHELL_CLASS):
        subprocess.Popen(_argv(term, SHELL_CLASS, "Desktop Shell", shell_command()),
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started.append("shell")
    if settings.get("desktop.desk_hud", True) and not _running(HUD_CLASS):
        subprocess.Popen(_argv(term, HUD_CLASS, "AIWS HUD", ["aiws", "monitor", "--hud"], font_size=9),
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        started.append("HUD")
    util.say(f"desk: started {', '.join(started)}" if started else "desk: already running")
    return 0


def stop() -> int:
    for cls in (SHELL_CLASS, HUD_CLASS):
        subprocess.call(["pkill", "-u", str(os.getuid()), "-f", f"(--class|--app-id)[ =]{cls}"])
    return 0


def terminal_available() -> str | None:
    return _term()


def running() -> dict:
    return {"shell": _running(SHELL_CLASS), "hud": _running(HUD_CLASS)}


def restart() -> int:
    stop()
    return start()


def enable(on: bool) -> int:
    settings.set("desktop.desk", on)
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=AIWS Desk\n"
                             "Comment=Pinned desktop shell and live HUD\nExec=aiws desk start\n"
                             "Icon=aiws\nX-GNOME-Autostart-Delay=3\nX-AIWS=true\n")
        return start()
    AUTOSTART.unlink(missing_ok=True)
    w = shutil.which("kwriteconfig6")
    if w:
        subprocess.call([w, "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "false"])
    return stop()

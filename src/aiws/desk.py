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
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import desktop, paths, settings, util

SHELL_CLASS = "aiws-desktop-shell"
HUD_CLASS = "aiws-hud"            # legacy single-column HUD (desk_layout = "hud")
PANELS = [("aiws-hud-cpu", "[1] CPU / CORES", "cpu"),
          ("aiws-hud-gpu", "[2] GPU COMPUTE", "gpu"),
          ("aiws-hud-mem", "[3] MEM / I/O & TOP PROCESSES", "mem")]
# AIWS Retro: every pane its own window with a title bar, like a workstation's screen
STRATA_CLASS = "aiws-desk-strata"
CORE_CLASS = "aiws-desk-core"
ALL_CLASSES = [SHELL_CLASS, HUD_CLASS, STRATA_CLASS, CORE_CLASS] + [c for c, _, _ in PANELS]
KWIN_ID = "aiws-desk"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "autostart" / "aiws-desk.desktop"
SESSION = paths.STATE / "desk.kitty-session"


def _term() -> str | None:
    return "kitty" if shutil.which("kitty") else None


def terminal_available() -> str | None:
    return _term()


def _pids(cls: str) -> list[int]:
    """This desktop's kitty windows of a desk class. With Plasma and Hyprland running side
    by side (aiws session), each has its own desk, told apart by their Wayland display."""
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", f"kitty .*--class[ =]{cls}( |$)"],
                       capture_output=True, text=True)
    pids = [int(p) for p in r.stdout.split()]
    mine = os.environ.get("WAYLAND_DISPLAY")
    if not mine:
        return pids
    out = []
    for p in pids:
        try:
            env = Path(f"/proc/{p}/environ").read_bytes().split(b"\0")
        except OSError:
            continue
        disp = next((e.split(b"=", 1)[1].decode() for e in env if e.startswith(b"WAYLAND_DISPLAY=")), None)
        if disp in (None, mine):
            out.append(p)
    return out


def _running(cls: str) -> bool:
    return bool(_pids(cls))


def desk_opacity() -> float:
    """With Glass on (and desktop.desk_glass, default on) the desk is see-through like
    every terminal: the wallpaper blurred behind, text and the window itself stay solid.
    Not when the desktop is drawn in software (VM without 3D, no GPU driver): re-blurring
    a full-screen desk on every monitor refresh would keep the CPU busy; then it is solid
    unless desktop.desk_glass is "always". Otherwise desktop.desk_opacity (1.0 = solid)."""
    from . import glass
    mode = settings.get("desktop.desk_glass", True)
    if glass.enabled() and mode and (mode == "always" or not glass.software_rendering()):
        return glass.terminal_opacity()
    try:
        return min(1.0, max(0.3, float(settings.get("desktop.desk_opacity", 1.0))))
    except (TypeError, ValueError):
        return 1.0


def refresh_if_running() -> bool:
    """Restart a running desk so it picks up a changed look (Glass on/off)."""
    if STOPPED.exists() or not any(running().values()):
        return False
    restart()
    return True


def windows_layout() -> bool:
    """AIWS Retro: the panes as separate titled windows (Desktop Shell, STRATA, AIWS CORE,
    [1] CPU, [2] GPU, [3] MEM) instead of one bezel with splits."""
    try:
        from . import retro
        return retro.active()
    except Exception:  # noqa: BLE001 - the classic desk then
        return False


def running() -> dict:
    if windows_layout():
        return {"shell": _running(SHELL_CLASS) and _running(STRATA_CLASS) and _running(CORE_CLASS),
                "hud": all(_running(c) for c, _, _ in PANELS)}
    return {"shell": _running(SHELL_CLASS), "hud": _running(HUD_CLASS)}


def shell_command() -> str:
    login = os.environ.get("SHELL", "/bin/bash")
    if settings.get("desktop.desk_shell", "shell") == "agent" and settings.get("agents.default"):
        return f"sh -c 'aiws banner; aiws agent run; exec {login} -l'"
    # AIWS_GREETING: fish redraws the greeting if the desk is resized before you type (aiws.fish)
    from . import shared        # the same shell on both desktops (aiws session)
    return shared.command("desk", f"sh -c 'aiws banner; AIWS_GREETING=1 exec {login} -l'")


def write_session() -> Path:
    """kitty session: shell on the left, AI monitor + Core stacked on the right
    (AIWS Retro: the shell alone; STRATA and AIWS CORE are windows of their own)."""
    SESSION.parent.mkdir(parents=True, exist_ok=True)
    if windows_layout():
        SESSION.write_text("# AIWS Desk: Desktop Shell (managed by aiws desk)\n"
                           f"cd {paths.USER_HOME}\n"
                           f"launch --title 'Desktop Shell' --var aiws=shell {shell_command()}\n")
        return SESSION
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


HUD_SESSION = paths.STATE / "desk-hud.kitty-session"


def write_hud_session() -> Path:
    """Right column: [1] CPU / [2] GPU / [3] MEM as splits of ONE window, so it
    shares the Desktop Shell's bezel and green dividers."""
    HUD_SESSION.parent.mkdir(parents=True, exist_ok=True)
    HUD_SESSION.write_text(
        "# AIWS Desk: monitor column (managed by aiws desk)\n"
        "layout splits\n"
        "launch --title '[1] CPU / CORES' env AIWS_MONITOR_PANEL=cpu aiws monitor\n"
        "launch --location=hsplit --bias=74 --title '[2] GPU COMPUTE' env AIWS_MONITOR_PANEL=gpu aiws monitor\n"
        "launch --location=hsplit --bias=68 --title '[3] MEM / I/O & TOP PROCESSES' "
        "env AIWS_MONITOR_PANEL=mem aiws monitor\n"
    )
    return HUD_SESSION


def frame_style() -> str:
    """bezel (default): no title bar, thin green frame. none: no frame at all.
    titlebar: normal window decorations (always in AIWS Retro: _ [] X on every pane)."""
    if windows_layout():
        return "titlebar"
    f = str(settings.get("desktop.desk_frame", "bezel") or "bezel")
    return f if f in ("bezel", "none", "titlebar") else "bezel"


def _kitty(cls: str, title: str, *args: str, font: float | None = None) -> None:
    from . import theme
    ui = theme.palette()["ui"]
    from . import glass
    opacity = desk_opacity()
    opts = ["-o", f"background_opacity={opacity}", "-o", f"background_blur={32 if opacity < 1 else 0}",
            "-o", "confirm_os_window_close=0", "-o", "window_padding_width=6"]
    if opacity < 1:     # the monitor / Core / Strata panes see-through too, not only the shell
        opts += ["-o", f"transparent_background_colors={glass.kitty_tui_glass(opacity)}"]
    frame = frame_style()
    if frame != "titlebar":
        opts += ["-o", "hide_window_decorations=yes"]
    if frame == "bezel":
        # every pane gets a 1px border: outer edge = bezel, inner = dividers
        opts += ["-o", "draw_minimal_borders=no", "-o", "window_border_width=1px",
                 "-o", f"active_border_color={ui['accent_bright']}",
                 "-o", f"inactive_border_color={ui['accent']}"]
    else:
        opts += ["-o", f"active_border_color={ui['accent_bright']}", "-o", f"inactive_border_color={ui['accent']}"]
    if font:
        opts += ["-o", f"font_size={font}"]
    # util.desktop_env: never the private variables of the shell or agent this runs from
    subprocess.Popen(["kitty", "--class", cls, "--title", title, *opts, *args],
                     cwd=str(paths.USER_HOME), start_new_session=True, env=util.desktop_env(),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


PANE_RULE = "aiws-desk-panes"


LOGOUT_UNIT = "aiws-desk-logout.service"


def _logout_watch_enabled() -> bool:
    return subprocess.call(["systemctl", "--user", "--quiet", "is-enabled", LOGOUT_UNIT],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def pane_rule() -> bool:
    """A KWin window rule: the desk's panes are part of the desktop - they can't be closed,
    minimised or maximised, so their title bars show no buttons (AIWS Retro's frame doesn't
    draw buttons a window doesn't offer). Kept as one named rule next to any of yours.
    "Can't be closed" only with the logout watch (aiws-desk-logout): Plasma waits for every
    window before it logs out, and the watch closes the panes the moment it starts."""
    w, r = shutil.which("kwriteconfig6"), shutil.which("kreadconfig6")
    if not w or not r:
        return False
    cur = subprocess.run([r, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
                         capture_output=True, text=True).stdout.strip()
    ids = [i for i in cur.split(",") if i]
    if PANE_RULE not in ids:
        ids.append(PANE_RULE)
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "rules", ",".join(ids)])
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "count", str(len(ids))])
    rx = "^(" + "|".join(re.escape(c) for c in ALL_CLASSES) + ")$"
    for k, v in (("Description", "AIWS desk: panes are part of the desktop"), ("wmclass", rx),
                 ("wmclassmatch", "3"), ("wmclasscomplete", "false"),
                 ("minimize", "false"), ("minimizerule", "2"),
                 ("maximizehoriz", "false"), ("maximizehorizrule", "2"),
                 ("maximizevert", "false"), ("maximizevertrule", "2")):
        subprocess.call([w, "--file", "kwinrulesrc", "--group", PANE_RULE, "--key", k, v])
    if _logout_watch_enabled():
        for k, v in (("closeable", "false"), ("closeablerule", "2")):
            subprocess.call([w, "--file", "kwinrulesrc", "--group", PANE_RULE, "--key", k, v])
    else:          # without the watch "can't be closed" would hold up logging out
        for k in ("closeable", "closeablerule"):
            subprocess.call([w, "--file", "kwinrulesrc", "--group", PANE_RULE, "--key", k, "--delete"])
    return True


LOGGING_OUT = paths.STATE / "desk-logging-out"     # the keep-alive leaves the desk closed meanwhile


def logout_watch() -> int:
    """(aiws-desk-logout.service) Plasma is logging out - KWin was asked to close every
    window: close the desk's panes at once (they have no close button, and Plasma would
    otherwise wait for them). A cancelled logout brings them back."""
    exe = shutil.which("busctl")
    if not exe:
        util.warn("desk: busctl not found; the desk's panes keep their close button")
        return 1
    proc = subprocess.Popen([exe, "--user", "monitor",
                             "--match", "type='method_call',member='closeWaylandWindows'",
                             "--match", "type='signal',member='logoutCancelled'"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    assert proc.stdout is not None
    for line in proc.stdout:
        if "Member=closeWaylandWindows" in line:
            LOGGING_OUT.parent.mkdir(parents=True, exist_ok=True)
            LOGGING_OUT.touch()
            _kill()
        elif "Member=logoutCancelled" in line and LOGGING_OUT.exists():
            LOGGING_OUT.unlink(missing_ok=True)
            if not STOPPED.exists() and settings.get("desktop.desk", True):
                start()
    return proc.wait()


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
    subprocess.call([w, *grp, "--key", "frame", frame_style()])
    subprocess.call([w, *grp, "--key", "layout", "windows" if windows_layout() else "classic"])
    pane_rule()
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


STARTER_ICONS = ("Home.desktop", "trash.desktop")   # openSUSE's default desktop shortcuts


def tidy_desktop() -> None:
    """The desk is the (solid) desktop of virtual desktop 1 only; desktops 2-4 show
    the normal desktop, so openSUSE's starter icons stay (desktop.desk_hide_icons
    moves them, never deletes, to ~/.local/share/aiws/desktop-icons). Also keep
    the openSUSE Welcome window from covering the desk at every login."""
    if not settings.get("desktop.desk_hide_icons", False):
        restore_desktop_icons()
    else:
        desk_dir = paths.USER_HOME / "Desktop"
        keep = paths.SHARE / "desktop-icons"
        for name in STARTER_ICONS:
            f = desk_dir / name
            if f.is_file() and not f.is_symlink():
                keep.mkdir(parents=True, exist_ok=True)
                f.rename(keep / name)
    if settings.get("desktop.hide_opensuse_welcome", True):
        auto = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "autostart"
        f = auto / "org.opensuse.opensuse_welcome_launcher.desktop"
        if not f.exists():
            auto.mkdir(parents=True, exist_ok=True)
            f.write_text("[Desktop Entry]\nType=Application\nName=openSUSE Welcome\nHidden=true\nX-AIWS=true\n")


def restore_desktop_icons() -> None:
    keep = paths.SHARE / "desktop-icons"
    desk_dir = paths.USER_HOME / "Desktop"
    for name in STARTER_ICONS:
        if (keep / name).is_file() and not (desk_dir / name).exists():
            desk_dir.mkdir(parents=True, exist_ok=True)
            (keep / name).rename(desk_dir / name)


def start() -> int:
    if not _term():
        util.say("The desk uses kitty (it can split panes and tag windows). Installing it…")
        util.privileged("pkg-install", "kitty")
        _term() or util.die("kitty did not install")
    STOPPED.unlink(missing_ok=True)
    LOGGING_OUT.unlink(missing_ok=True)     # a new session
    install_kwin_script()
    install_hypr_desk()
    tidy_desktop()
    started = []
    if windows_layout():
        if not _running(SHELL_CLASS):
            _kitty(SHELL_CLASS, "Desktop Shell", "--session", str(write_session()))
            started.append("Desktop Shell")
        for cls, title, panel in ((STRATA_CLASS, "STRATA", "ai"), (CORE_CLASS, "AIWS CORE", "core")):
            if not _running(cls):
                _kitty(cls, title, "env", f"AIWS_MONITOR_PANEL={panel}", "aiws", "monitor")
                started.append(title)
        if settings.get("desktop.desk_hud", True):
            for cls, title, panel in PANELS:
                if not _running(cls):
                    _kitty(cls, title, "env", f"AIWS_MONITOR_PANEL={panel}", "aiws", "monitor", font=9)
                    started.append(title)
        util.say(f"desk: started {', '.join(started)}" if started else "desk: already running")
        return 0
    if not _running(SHELL_CLASS):
        _kitty(SHELL_CLASS, "Desktop Shell", "--session", str(write_session()))
        started.append("Desktop Shell")
    if settings.get("desktop.desk_hud", True) and not _running(HUD_CLASS):
        _kitty(HUD_CLASS, "AIWS Monitor", "--session", str(write_hud_session()), font=9)
        started.append("monitor column")
    util.say(f"desk: started {', '.join(started)}" if started else "desk: already running")
    return 0


STOPPED = paths.STATE / "desk-stopped"   # the user stopped it: the keep-alive leaves it alone


def _kill() -> None:
    import signal
    for cls in ALL_CLASSES:
        for p in _pids(cls):
            try:
                os.kill(p, signal.SIGTERM)
            except OSError:
                pass


def stop() -> int:
    """Close the desk until the next start/login (the keep-alive respects this)."""
    STOPPED.parent.mkdir(parents=True, exist_ok=True)
    STOPPED.touch()
    _kill()
    return 0


def restart() -> int:
    _kill()
    STOPPED.unlink(missing_ok=True)
    return start()


def _reload_kwin_script() -> None:
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q and desktop.current() == "kde":
        subprocess.call([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", KWIN_ID],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)


PLACE_SHORTCUT = "AIWS Desk: put the panels back"       # registered by the aiws-desk KWin script


def place() -> int:
    """The desk's windows back where they belong (after a panel moved, a monitor changed):
    nothing is closed - the shell, its agents and every monitor keep running. Through the
    KWin script's own action; if KWin does not know it yet, the script is loaded afresh."""
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if not q or desktop.current() != "kde":
        util.say("desk: nothing to place (the Hyprland desk tiles itself)")
        return 0
    if subprocess.call([q, "org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component.invokeShortcut",
                        PLACE_SHORTCUT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
        install_kwin_script()
        _reload_kwin_script()
    util.say("desk: panels back in place (nothing closed)")
    return 0


def reset() -> int:
    """Something went wrong: close every desk window, rebuild its layout files,
    reload the KWin placement script and start it fresh."""
    _kill()
    time.sleep(1)
    STOPPED.unlink(missing_ok=True)
    for f in (SESSION, HUD_SESSION):
        f.unlink(missing_ok=True)
    install_kwin_script()
    _reload_kwin_script()
    rc = start()
    util.say("desk: reset (fresh windows, layout and placement)")
    return rc


def fresh(yes: bool = False) -> int:
    """A clean start: the Desktop Shell's session itself closes - everything running in it
    (programs, an agent working there, the scrollback) - and the desk starts afresh with a
    new shell. The agent console and every other window keep running. Asks first (the
    AIWS menu asks with a second click and passes --yes)."""
    if not yes:
        import sys
        if not sys.stdin.isatty():
            util.die("aiws desk fresh --yes  (closes everything running in the Desktop Shell)")
        ans = input("Close everything running in the Desktop Shell and start a fresh one? [y/N] ")
        if ans.strip().lower() not in ("y", "yes"):
            util.say("desk: nothing closed")
            return 1
    if not os.environ.get("AIWS_DESK_FRESH"):
        # the work runs in a session of its own: typed in the Desktop Shell itself, closing that
        # shell would end this command before the new desk is up
        env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}
        env["AIWS_DESK_FRESH"] = "1"
        subprocess.Popen([shutil.which("aiws") or "aiws", "desk", "fresh", "--yes"], env=env, cwd=str(paths.USER_HOME),
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        util.say("desk: a fresh Desktop Shell is starting")
        return 0
    from . import shared
    if shutil.which("tmux"):
        subprocess.call(["tmux", "-L", shared.SOCKET, "kill-session", "-t", "=desk"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return reset()


_respawns: list[float] = []


def keepalive() -> None:
    """Called every few seconds by `aiws core watch` in the user session: the desk
    is part of the desktop, so bring it back if it was closed or crashed. Gives up
    (with a notification) if it keeps dying, instead of looping."""
    if not settings.get("desktop.desk", True) or STOPPED.exists():
        return
    if LOGGING_OUT.exists():
        if time.time() - LOGGING_OUT.stat().st_mtime < 600:
            return
        LOGGING_OUT.unlink(missing_ok=True)
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")) or not _term():
        return
    st = running()
    if st["shell"] and (st["hud"] or not settings.get("desktop.desk_hud", True)):
        return
    now = time.time()
    _respawns[:] = [t for t in _respawns if now - t < 120]
    if len(_respawns) >= 3:
        if len(_respawns) == 3:
            _respawns.append(now)
            util.notify("AIWS desk keeps closing", "Use Reset desk in the AIWS panel (or `aiws desk reset`).")
        return
    _respawns.append(now)
    start()


ICONS_MARK = "aiws-desk-no-icons"   # Folder View filter the KWin script sets on the desk desktop


def show_icons_everywhere() -> None:
    """Undo the desk desktop's icon filter (only AIWS's own, never a user's filter)."""
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if not q or desktop.current() != "kde":
        return
    js = ("desktops().forEach(function (d) { if (d.type !== 'org.kde.plasma.folder') return;"
          " d.currentConfigGroup = ['General'];"
          f" if (String(d.readConfig('filterPattern', '')) !== '{ICONS_MARK}') return;"
          " d.writeConfig('filterMode', 0); d.writeConfig('filterPattern', ''); d.reloadConfig(); });")
    subprocess.call([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def enable(on: bool) -> int:
    settings.set("desktop.desk", on)
    if on:
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text("[Desktop Entry]\nType=Application\nName=AIWS Desk\n"
                             "Comment=Desktop Shell with AI monitor + Core, and CPU/GPU/MEM panels\n"
                             "Exec=aiws desk start\nIcon=aiws\nX-GNOME-Autostart-Delay=3\nX-AIWS=true\n")
        return start()
    AUTOSTART.unlink(missing_ok=True)
    restore_desktop_icons()
    show_icons_everywhere()
    install_hypr_desk(False)
    w = shutil.which("kwriteconfig6")
    if w:
        subprocess.call([w, "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "false"])
    return stop()

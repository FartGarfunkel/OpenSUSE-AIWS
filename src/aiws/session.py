"""Switch between the AIWS desktops:

  plasma     KDE Plasma, the openSUSE desktop (default)
  retro      AIWS Retro, an 80s/90s phosphor terminal workstation built on Plasma
  hyprland   AIWS Hyprland, Omarchy's keyboard-driven tiling desktop

Hyprland runs next to Plasma or Retro (instant switch). Plasma and Retro are both
built on KWin and plasmashell, so one of them runs at a time: switching between
those two logs out and straight back in.

  aiws session                 which one this is, and what is installed
  aiws session switch [NAME]   bring the other one to the front: both keep running, each
                               on its own screen (VT), nothing closes; the first switch to
                               Hyprland starts it next to Plasma
  aiws session status --json   for the panel / waybar switch buttons

The button next to the AIWS button (Plasma panel, Hyprland's waybar) runs
`aiws session switch --gui`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import desktop, paths, util

SESSION_DIRS = ("/usr/share/wayland-sessions", "/usr/local/share/wayland-sessions")
# session name -> candidate .desktop files (Plasma's name changed across versions)
FILES = {"plasma": ("plasmawayland.desktop", "plasma.desktop"), "retro": ("aiws-retro.desktop",),
         "hyprland": ("aiws-hyprland.desktop",)}
LABEL = {"plasma": "KDE Plasma (openSUSE)", "retro": "AIWS Retro (80s/90s workstation)",
         "hyprland": "AIWS Hyprland (Omarchy style)"}
BLURB = {"plasma": "the openSUSE desktop: taskbar, start menu, windows you move with the mouse",
         "retro": "an 80s/90s phosphor terminal workstation, built on Plasma: every app and setting works the same",
         "hyprland": "Omarchy's keyboard-driven tiling desktop: Super + Return, Super + 1..9, Super + K for every key"}
KDE_BASED = ("plasma", "retro")      # KWin + plasmashell: one of the two at a time


def session_file(name: str) -> str | None:
    for f in FILES.get(name, ()):
        if any((Path(d) / f).is_file() for d in SESSION_DIRS):
            return f
    return None


def available() -> dict[str, str]:
    return {n: f for n in FILES if (f := session_file(n))}


def _kde_kind() -> str:
    """Which Plasma-based desktop a KDE session is: the retro look is in place while
    AIWS Retro runs (aiws retro env)."""
    from . import retro
    return "retro" if retro.active() else "plasma"


def current() -> str | None:
    cur = {"kde": "plasma", "hyprland": "hyprland"}.get(desktop.current())
    if cur == "plasma" and os.environ.get("AIWS_DESKTOP") == "retro":
        return "retro"
    return cur


def other() -> str | None:
    """The switch button's target: Hyprland from Plasma or Retro (both keep running),
    back from Hyprland; Plasma <-> Retro when Hyprland is not installed."""
    cur, avail = current(), available()
    if cur in KDE_BASED:
        if "hyprland" in avail:
            return "hyprland"
        rest = [n for n in KDE_BASED if n != cur and n in avail]
        return rest[0] if rest else None
    if cur == "hyprland":
        kde = [n for n in _my_sessions() if n in KDE_BASED]
        if kde:
            return kde[0]
        return _kde_kind() if _kde_kind() in avail else ("plasma" if "plasma" in avail else None)
    rest = [n for n in avail if n != cur]
    return rest[0] if len(rest) == 1 else None


PREVIEWS = paths.USER_HOME / ".cache" / "aiws" / "session"
DESK_CLASSES = {"aiws-desktop-shell", "aiws-hud", "xwaylandvideobridge"}


def snapshot() -> None:
    """A picture of this desktop as you leave it. A desktop in the background draws
    nothing, so this is what the switch button on the other one shows when hovered."""
    cur = current()
    if not cur:
        return
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    out, tmp = PREVIEWS / f"{cur}.png", PREVIEWS / f".{cur}.tmp.png"
    if cur == "hyprland" and shutil.which("grim"):
        cmd = ["grim", "-s", "0.35", "-l", "1", str(tmp)]
    elif cur == "plasma" and shutil.which("spectacle"):
        cmd = ["spectacle", "--background", "--nonotify", "--fullscreen", "--output", str(tmp)]
    else:
        return
    try:
        subprocess.run(cmd, timeout=4, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.replace(tmp, out)
    except (OSError, subprocess.SubprocessError):
        tmp.unlink(missing_ok=True)


def _hyprland_apps() -> list[str]:
    """Open windows in the running Hyprland desktop (from any desktop: its IPC socket)."""
    base = Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")) / "hypr"
    try:
        sig = max(base.iterdir(), key=lambda d: d.stat().st_mtime).name
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=3,
                             env={**os.environ, "HYPRLAND_INSTANCE_SIGNATURE": sig}).stdout
        apps = []
        for c in json.loads(out or "[]"):
            if c.get("class") in DESK_CLASSES or not c.get("mapped", True):
                continue
            apps.append(c.get("title") or c.get("class") or "?")
        return apps
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def status() -> dict:
    cur, tgt = current(), other()
    running = sorted(_my_sessions())
    prev = PREVIEWS / f"{tgt}.png" if tgt else None
    return {"current": cur, "target": tgt, "available": sorted(available()), "running": running,
            "seamless": bool(tgt) and (tgt in running or (tgt == "hyprland" and any(k in running for k in KDE_BASED))),
            "label": LABEL.get(tgt or "", ""), "current_label": LABEL.get(cur or "", ""),
            "preview": str(prev) if prev and prev.is_file() else "",
            "preview_t": int(prev.stat().st_mtime) if prev and prev.is_file() else 0,
            "apps": _hyprland_apps() if tgt == "hyprland" and "hyprland" in running else []}


def _my_sessions() -> dict[str, dict]:
    """This user's graphical sessions at this machine, by desktop: plasma / hyprland."""
    try:
        out = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    found: dict[str, dict] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 2 or parts[1] != str(os.getuid()):
            continue
        r = subprocess.run(["loginctl", "show-session", parts[0], "-p", "Id", "-p", "Type", "-p", "Desktop",
                            "-p", "VTNr", "-p", "Active", "-p", "State", "-p", "Seat", "-p", "Class"],
                           capture_output=True, text=True, timeout=10)
        p = dict(x.split("=", 1) for x in r.stdout.splitlines() if "=" in x)
        if p.get("Seat") != "seat0" or p.get("Type") not in ("wayland", "x11") or p.get("Class") != "user" \
                or p.get("State") == "closing":
            continue
        d = p.get("Desktop", "").lower()
        kind = _kde_kind() if ("kde" in d or "plasma" in d) else "hyprland" if "hyprland" in d else None
        if kind and kind not in found:
            found[kind] = p
    return found


def _activate(sid: str) -> int:
    # polkit (45-aiws-session.rules) lets a user at the machine bring their own session to the front
    if subprocess.call(["loginctl", "activate", sid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
        return 0
    return util.privileged("session-activate", sid, check=False)


def _start_second() -> int:
    import pwd
    import time
    unit = f"aiws-desktop2@{pwd.getpwuid(os.getuid()).pw_name}.service"
    if subprocess.call(["systemctl", "start", "--no-block", unit], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL) != 0 and util.privileged("desktop2-start", check=False) != 0:
        util.notify("Hyprland", "Could not start the Hyprland desktop.")
        return 1
    # it fails within a second or two when it cannot start at all: say so, never a silent no-op
    for _ in range(8):
        time.sleep(0.5)
        if subprocess.call(["systemctl", "is-failed", "--quiet", unit]) == 0:
            msg = f"The Hyprland desktop did not start. Details: journalctl -b -u {unit}"
            util.notify("Hyprland", msg)
            util.warn(msg)
            return 1
    return 0


def _confirm_logout(target: str) -> bool:
    """Only when the other desktop cannot run next to this one (Plasma <-> Retro, or
    Hyprland picked at the login screen as the main desktop): then switching means
    logging out and straight back in."""
    if target in KDE_BASED and current() in KDE_BASED:
        text = (f"Switch to {LABEL[target]}?\n\nBoth are built on KDE Plasma, so one runs at a time: this logs "
                "you out and straight back in (a few seconds). Open apps close: save your work first.")
    else:
        text = (f"Switch to {LABEL[target]}?\n\nHyprland is your main desktop this time (picked at the login "
                "screen), so switching logs you out: open apps close. Save your work first.\n\n"
                "Log in to KDE Plasma next time and the switch button keeps both desktops running.")
    if shutil.which("kdialog"):
        return subprocess.call(["kdialog", "--title", "Switch desktop", "--yesno", text,
                                "--yes-label", "Log out and switch", "--no-label", "Cancel"]) == 0
    if shutil.which("fuzzel"):
        r = subprocess.run(["fuzzel", "--dmenu", "--prompt", "Log out and switch? (apps close) "],
                           input="Log out and switch\nCancel\n", capture_output=True, text=True)
        return r.stdout.strip() == "Log out and switch"
    return False


def _logout() -> int:
    if "gamescope" in (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower():
        # Steam Game Mode: closing Steam ends the session (gamescope-session-plus)
        return subprocess.call(["steam", "-shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if desktop.current() == "kde":
        q = shutil.which("qdbus6") or shutil.which("qdbus")
        if q:
            return subprocess.call([q, "org.kde.Shutdown", "/Shutdown", "org.kde.Shutdown.logout"])
    if desktop.current() == "hyprland":
        if shutil.which("uwsm") and subprocess.call(["uwsm", "check", "is-active"], stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL) == 0:
            return subprocess.call(["uwsm", "stop"])
        return subprocess.call(["hyprctl", "dispatch", "hl.dsp.exit()"], stdout=subprocess.DEVNULL)
    return 1


CLIP_MAX = 64 << 20
CLIP_PREFER = ("text/plain;charset=utf-8", "UTF8_STRING", "text/plain", "image/png", "text/uri-list", "text/html")


def _display_of(kind: str) -> str | None:
    """The Wayland display of a running desktop: Plasma owns the systemd user environment;
    Hyprland lists its instances."""
    try:
        if kind == "plasma":
            out = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True,
                                 timeout=5).stdout
            return next((x.split("=", 1)[1] for x in out.splitlines() if x.startswith("WAYLAND_DISPLAY=")), None)
        if kind == "hyprland" and shutil.which("hyprctl"):
            inst = json.loads(subprocess.run(["hyprctl", "instances", "-j"], capture_output=True, text=True,
                                             timeout=5).stdout or "[]")
            return max(inst, key=lambda i: i.get("time", 0)).get("wl_socket") if inst else None
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _clipboard_take() -> tuple[str, bytes] | None:
    """What is on this desktop's clipboard (text, an image, files), to take along."""
    if not shutil.which("wl-paste") or not os.environ.get("WAYLAND_DISPLAY"):
        return None
    try:
        types = subprocess.run(["wl-paste", "--list-types"], capture_output=True, text=True, timeout=2).stdout.split()
        mime = next((t for t in CLIP_PREFER if t in types), None)
        if not mime:
            return None
        data = subprocess.run(["wl-paste", "--type", mime], capture_output=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return (mime, data) if data and len(data) <= CLIP_MAX else None


def _clipboard_give(clip: tuple[str, bytes] | None, kind: str) -> None:
    disp = _display_of(kind) if clip else None
    if not disp or not shutil.which("wl-copy"):
        return
    try:     # wl-copy keeps serving it in the background until something else is copied
        subprocess.run(["wl-copy", "--type", clip[0]], input=clip[1], timeout=5, start_new_session=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       env={**os.environ, "WAYLAND_DISPLAY": disp})
    except (OSError, subprocess.SubprocessError):
        pass


def switch(target: str | None = None, *, ask: bool = True) -> int:
    """Both desktops run side by side, each on its own screen (VT): the switch brings the
    other one to the front, instantly; nothing closes. The first switch to Hyprland
    starts it (aiws-desktop2@.service, a few seconds)."""
    avail = available()
    target = target or other()
    if not target or target not in avail:
        util.die(f"nothing to switch to (installed: {', '.join(sorted(avail)) or 'none'})"
                 + ("" if "hyprland" in avail else "; the Hyprland desktop comes with: sudo zypper in aiws-hyprland"))
    running = _my_sessions()
    if target in running:
        if running[target].get("Active") == "yes":
            return 0
        from . import settings
        clip = _clipboard_take() if settings.get("desktop.share_clipboard", True) else None
        snapshot()
        rc = _activate(running[target]["Id"])
        if rc == 0:
            _clipboard_give(clip, target)      # the clipboard comes along
        return rc
    if target == "hyprland" and any(k in running for k in KDE_BASED):
        snapshot()
        return _start_second()
    if target in KDE_BASED and any(k in running for k in KDE_BASED) and current() not in KDE_BASED:
        util.die(f"{LABEL[[k for k in KDE_BASED if k in running][0]]} is running: switch to it first, "
                 f"then to {LABEL[target]}")
    # Hyprland is the main desktop and Plasma is not running: only a logout gets there
    if ask and not _confirm_logout(target):
        return 1
    if util.privileged("session-next", avail[target], gui=True, check=False) != 0:
        util.die("could not set the next desktop")
    return _logout()


def login_done() -> None:
    """After a switch the login manager logged straight in once; turn that off again."""
    if Path("/etc/sddm.conf.d/50-aiws-session.conf").is_file() and \
            "Relogin=true" in Path("/etc/sddm.conf.d/50-aiws-session.conf").read_text(errors="replace"):
        util.privileged("session-relogin-off", check=False)


def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub == "switch":
        return switch(words[1] if len(words) > 1 else None, ask="--yes" not in argv)
    st = status()
    if "--json" in argv:
        print(json.dumps(st))
        return 0
    print(f"This desktop: {st['current_label'] or 'unknown'}")
    for n in FILES:
        print(f"  {'●' if n == st['current'] else '○'} {LABEL[n]}{'' if n in st['available'] else '  (not installed)'}")
    if st["target"]:
        print(f"Switch: aiws session switch   (to {st['label']})")
    return 0

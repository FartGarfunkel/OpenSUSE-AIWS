"""AIWS Retro's screensaver: digital rain in the phosphor, like cmatrix.

After a few minutes without input (hypridle, through the Wayland idle protocol KWin
speaks), a fullscreen terminal with no background on every screen fills with falling
phosphor characters in your tint, over the desktop. Apps that keep the screen on - a
film in a browser, a call, a game - hold it off: they ask Plasma's power management
(org.freedesktop.ScreenSaver, the portal), which hypridle cannot hear in Plasma, so the
rain asks it before it starts and waits while one does. Any key or a mouse move ends
it; the lock screen still comes at its own time, on top.

  aiws retro screensaver            the rain itself (in this terminal)
  aiws retro screensaver start|stop  open / close it fullscreen on every screen
  aiws retro screensaver idle       (aiws-retro-screensaver.service) watch for idle
"""
from __future__ import annotations

import os
import random
import shutil
import signal
import subprocess
import sys
import time

from . import paths, settings, util

CLASS = "aiws-screensaver"
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ@#$%&*+=<>?/\\|{}[]~^:;"


def wait_minutes() -> int:
    """The waiting time chosen, whether the screensaver is on or not."""
    try:
        return max(1, min(240, int(settings.get("retro.screensaver", 3)) or 3))
    except (TypeError, ValueError):
        return 3


def enabled() -> bool:
    """The on/off switch (older settings: 0 minutes meant off)."""
    try:
        if int(settings.get("retro.screensaver", 3)) == 0:
            return False
    except (TypeError, ValueError):
        pass
    return bool(settings.get("retro.screensaver_on", True))


def minutes() -> int:
    """Minutes without input before the rain (0: off)."""
    return wait_minutes() if enabled() else 0


def which_screens() -> str:
    """"all" (every screen) or "primary" (the main screen only)."""
    v = str(settings.get("retro.screensaver_screens", "all"))
    return v if v in ("all", "primary") else "all"


def over_video() -> bool:
    """Start even while an app keeps the screen on (a film, a call)."""
    return bool(settings.get("retro.screensaver_videos", False))


def _rgb(hexv: str) -> tuple[int, int, int]:
    return int(hexv[1:3], 16), int(hexv[3:5], 16), int(hexv[5:7], 16)


def rain(tint: str | None = None, fps: int = 20) -> int:
    """Falling phosphor characters until a key is pressed."""
    import select
    import termios
    import tty
    if tint is None:
        try:
            from . import retro
            tint = retro.tint()
        except Exception:  # noqa: BLE001
            tint = "#33ff66"
    r, g, b = _rgb(tint)
    levels = 10                    # trail brightness steps; the head is lighter than the tint
    shades = [f"\033[38;2;{int(r * k)};{int(g * k)};{int(b * k)}m"
              for k in [(i / levels) ** 1.6 for i in range(levels + 1)]]
    head = f"\033[38;2;{min(255, r + 150)};{min(255, g + 150)};{min(255, b + 150)}m"
    out = sys.stdout
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd) if os.isatty(fd) else None
    size = [0, 0]
    grid: list[list[int]] = []
    chars: list[list[str]] = []
    drops: list[list[float]] = []      # per column: [row, speed] or [] when idle

    def resize(*_a) -> None:
        cols, rows = shutil.get_terminal_size((80, 24))
        size[:] = [cols, rows]
        grid[:] = [[0] * cols for _ in range(rows)]
        chars[:] = [[" "] * cols for _ in range(rows)]
        drops[:] = [[] for _ in range(cols)]
        out.write("\033[2J")

    try:
        if old:
            tty.setcbreak(fd)
        out.write("\033[?1049h\033[?25l\033[2J")
        resize()
        signal.signal(signal.SIGWINCH, resize)
        frame = 0
        while True:
            t0 = time.monotonic()
            cols, rows = size
            buf = []
            for x in range(cols):
                d = drops[x]
                if not d:
                    if random.random() < 0.02:
                        drops[x] = [0.0, random.uniform(0.35, 1.0)]
                    continue
                y0 = int(d[0])
                d[0] += d[1]
                for y in range(y0, min(rows, int(d[0]) + 1)):
                    grid[y][x] = levels
                    chars[y][x] = random.choice(CHARS)
                    buf.append(f"\033[{y + 1};{x + 1}H{head}{chars[y][x]}")
                if d[0] >= rows + levels:
                    drops[x] = []
            if frame % 2 == 0:                     # the trails fade
                for y in range(rows):
                    row = grid[y]
                    for x in range(cols):
                        if row[x]:
                            row[x] -= 1
                            if row[x] == 0:
                                buf.append(f"\033[{y + 1};{x + 1}H ")
                            else:
                                if random.random() < 0.03:
                                    chars[y][x] = random.choice(CHARS)
                                buf.append(f"\033[{y + 1};{x + 1}H{shades[row[x]]}{chars[y][x]}")
            out.write("".join(buf))
            out.flush()
            frame += 1
            wait = max(0.0, 1 / fps - (time.monotonic() - t0))
            if select.select([sys.stdin], [], [], wait)[0]:
                return 0                           # a key: back to work
    except KeyboardInterrupt:
        return 0
    finally:
        out.write("\033[0m\033[?25h\033[?1049l")
        out.flush()
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _pids(pattern: str = f"kitty --class {CLASS}") -> list[int]:
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", pattern], capture_output=True, text=True)
    return [int(p) for p in r.stdout.split() if int(p) != os.getpid()]


WAITER = "aiws retro screensaver wait"


def _qdbus() -> str | None:
    return shutil.which("qdbus6") or shutil.which("qdbus")


def screen_kept_on() -> bool:
    """An app keeps the screen on (a film playing in a browser, a call, a game): Plasma's
    power management holds that ("ChangeScreenSettings", 4). Music alone only keeps the
    computer awake (1), so the rain still comes while it plays."""
    q = _qdbus()
    if not q:
        return False
    try:
        r = subprocess.run([q, "org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement/PolicyAgent",
                            "org.kde.Solid.PowerManagement.PolicyAgent.HasInhibition", "4"],
                           capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and r.stdout.strip() == "true"


def outputs() -> list[str]:
    """The screens that are on, by connector name, the main screen first."""
    try:
        import json
        r = subprocess.run(["kscreen-doctor", "-j"], capture_output=True, text=True, timeout=5)
        outs = [o for o in json.loads(r.stdout).get("outputs", []) if o.get("enabled")]
        outs.sort(key=lambda o: (int(o.get("priority") or 99), str(o.get("name"))))
        return [str(o.get("name")) for o in outs if o.get("name")][:8]
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError, TypeError):
        return []


def screens() -> int:
    """How many screens get their own rain."""
    n = len(outputs())
    return 1 if which_screens() == "primary" else max(1, n)


PLACE_SCRIPT = "aiws-screensaver-place"
# KWin starts a window that asks for fullscreen on the active screen and does not apply the
# "screen" window rule to it, so both rains used to land on one screen (often the one with
# the mouse). This script puts rain N fullscreen on its own screen, by connector name, and
# keeps it there; it stays loaded while the rain is up (stop() unloads it).
_PLACE_JS = """// AIWS: each screensaver window fullscreen on its own screen (managed by AIWS)
const names = %s;
function place(w) {
    const m = /^aiws-screensaver-(\\d+)$/.exec(w.resourceClass || "");
    if (!m) return;
    const screens = workspace.screens;
    const want = names[parseInt(m[1])];
    let out = null;
    for (const s of screens) if (s.name === want) out = s;
    if (!out) out = screens[parseInt(m[1]) %% screens.length];
    if (!out) return;
    if (w.output !== out || !w.fullScreen) {
        w.fullScreen = false;
        workspace.sendClientToScreen(w, out);
        w.frameGeometry = out.geometry;
        w.fullScreen = true;
    }
    w.keepAbove = true;
}
for (const w of workspace.stackingOrder) place(w);
workspace.windowAdded.connect(function (w) {
    place(w);
    w.outputChanged.connect(function () { place(w); });
    w.fullScreenChanged.connect(function () { if (!w.fullScreen) place(w); });
});
"""


def _place_script(names: list[str]) -> None:
    """Load (or reload) the placing script in KWin."""
    q = _qdbus()
    if not q:
        return
    import json
    path = paths.STATE / "screensaver-place.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_PLACE_JS % json.dumps(names))
    kw = dict(capture_output=True, text=True, timeout=5)
    try:
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", PLACE_SCRIPT], **kw)
        r = subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript",
                            str(path), PLACE_SCRIPT], **kw)
        sid = r.stdout.strip()
        if r.returncode == 0 and sid.lstrip("-").isdigit() and int(sid) >= 0:
            subprocess.run([q, "org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script.run"], **kw)
        else:   # older KWin: the id-less entry point
            subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.start"], **kw)
    except (OSError, subprocess.SubprocessError):
        pass


def _unplace_script() -> None:
    q = _qdbus()
    if q:
        subprocess.run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", PLACE_SCRIPT],
                       capture_output=True, timeout=5)


RULE = "aiws-screensaver"
RULE_KEYS = (("layer", "overlay"), ("layerrule", "2"), ("fullscreen", "true"), ("fullscreenrule", "2"),
             ("fsplevel", "0"), ("fsplevelrule", "2"), ("skiptaskbar", "true"), ("skiptaskbarrule", "2"),
             ("skipswitcher", "true"), ("skipswitcherrule", "2"))


def ensure_rule(count: int = 1) -> None:
    """KWin rules: the rain covers every screen - one window per screen (aiws-screensaver-N
    on screen N), above the bar and everything else (the lock screen still comes on top),
    fullscreen, focused, not in the taskbar."""
    w, r = shutil.which("kwriteconfig6"), shutil.which("kreadconfig6")
    if not w or not r:
        return

    def read(group: str, key: str) -> str:
        return subprocess.run([r, "--file", "kwinrulesrc", "--group", group, "--key", key],
                              capture_output=True, text=True).stdout.strip()

    # KWin 6 keeps the list as "Order" (older: "rules"); whichever is there
    ids = [i for i in (read("General", "Order") or read("General", "rules")).split(",") if i]
    changed = False
    for n in range(count):
        rule = f"{RULE}-{n}"
        if rule in ids and read(rule, "layer") == "overlay" and not read(rule, "screenrule"):
            continue
        if rule not in ids:
            ids.append(rule)
        for k, v in (("Description", f"AIWS Retro: the screensaver covers screen {n + 1}"),
                     ("wmclass", f"{CLASS}-{n}"), ("wmclassmatch", "1"), ("wmclasscomplete", "false"),
                     *RULE_KEYS):
            subprocess.call([w, "--file", "kwinrulesrc", "--group", rule, "--key", k, v])
        # the screen is the placing script's job now (the rule's was never applied to it)
        for k in ("screen", "screenrule"):
            subprocess.call([w, "--file", "kwinrulesrc", "--group", rule, "--key", k, "--delete"])
        changed = True
    if changed:
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "Order", ",".join(ids)])
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "rules", ",".join(ids)])
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "count", str(len(ids))])
        q = _qdbus()
        if q:
            subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)


def _rain_everywhere() -> None:
    names = outputs()
    count = 1 if which_screens() == "primary" else max(1, len(names))
    ensure_rule(count)
    _place_script(names[:count])
    aiws = shutil.which("aiws") or "aiws"
    for n in range(count):
        subprocess.Popen(["kitty", "--class", f"{CLASS}-{n}", "--title", "AIWS", "--start-as=fullscreen",
                          # no background of its own: the falling characters over the whole screen,
                          # blurred behind them
                          "-o", "background=#000000", "-o", "background_opacity=0", "-o", "background_blur=64",
                          "-o", "window_padding_width=0",
                          "-o", "cursor_shape=block", "-o", "confirm_os_window_close=0",
                          "-o", "hide_window_decorations=yes",
                          aiws, "retro", "screensaver", "run"],
                         cwd=str(paths.USER_HOME), start_new_session=True, env=util.desktop_env(),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def start() -> int:
    """Open the rain fullscreen on every screen (unless it is up). While an app keeps the
    screen on, wait for it instead (until the rain may start, or any input ends the wait)."""
    if _pids() or not shutil.which("kitty"):
        return 0
    if not over_video() and screen_kept_on():
        if not _pids(WAITER):
            aiws = shutil.which("aiws") or "aiws"
            subprocess.Popen([aiws, "retro", "screensaver", "wait"], cwd=str(paths.USER_HOME),
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    _rain_everywhere()
    return 0


def wait() -> int:
    """(start) The film ended while nobody is back yet: then the rain. Any input before
    that ends this wait (hypridle's on-resume runs stop)."""
    while True:
        time.sleep(15)
        if _pids():
            return 0
        if not screen_kept_on():
            _rain_everywhere()
            return 0


def stop() -> int:
    for p in _pids() + _pids(WAITER) + _pids("hypridle -c " + str(paths.STATE / "screensaver-preview.conf")):
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    _unplace_script()
    return 0


def preview() -> int:
    """Show it now, whatever plays; any key or a mouse move ends it as usual."""
    if not shutil.which("kitty"):
        util.die("the screensaver needs kitty")
    stop()
    _rain_everywhere()
    # hypridle is not watching for the end of a preview: end it on the next input ourselves
    aiws = shutil.which("aiws") or "aiws"
    conf = paths.STATE / "screensaver-preview.conf"
    conf.write_text("listener {\n    timeout = 1\n    on-timeout = true\n"
                    f"    on-resume = {aiws} retro screensaver stop\n}}\n")
    if shutil.which("hypridle"):
        subprocess.Popen(["timeout", "600", "hypridle", "-c", str(conf)], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=util.desktop_env())
    return 0


def describe() -> str:
    if not enabled():
        return "screensaver: off"
    where = "every screen" if which_screens() == "all" else "the main screen"
    video = ", even while a video plays" if over_video() else ", held off while a video plays"
    return f"screensaver: on after {wait_minutes()} min without input, on {where}{video}"


CONF = paths.STATE / "retro-hypridle.conf"


def idle() -> int:
    """(aiws-retro-screensaver.service) Start the rain after `minutes()` without input."""
    from . import retro
    if not retro.running() or minutes() == 0 or not shutil.which("hypridle"):
        return 0
    aiws = shutil.which("aiws") or "aiws"
    CONF.parent.mkdir(parents=True, exist_ok=True)
    CONF.write_text("# AIWS Retro's screensaver (aiws retro screensaver; managed by AIWS)\n"
                    "general {\n    ignore_dbus_inhibit = true\n}\n\n"
                    "listener {\n"
                    f"    timeout = {minutes() * 60}\n"
                    f"    on-timeout = {aiws} retro screensaver start\n"
                    f"    on-resume = {aiws} retro screensaver stop\n"
                    "}\n")
    os.execvp("hypridle", ["hypridle", "-c", str(CONF)])
    return 0


def configure(on: bool | None = None, minutes_: int | None = None, where: str | None = None,
              videos: bool | None = None) -> list[str]:
    """Change any of the settings, restart the idle watch, say what it is now."""
    if minutes_ is not None:
        if int(minutes_) <= 0:
            on = False
        else:
            settings.set("retro.screensaver", max(1, min(240, int(minutes_))))
    elif on and not settings.get("retro.screensaver", 3):
        settings.set("retro.screensaver", 3)     # turned back on after "0 = off"
    if on is not None:
        settings.set("retro.screensaver_on", bool(on))
        if not on:
            stop()
    if where is not None:
        if where not in ("all", "primary"):
            util.die("screens: all | primary")
        settings.set("retro.screensaver_screens", where)
    if videos is not None:
        settings.set("retro.screensaver_videos", bool(videos))
    restart_idle()
    return [describe()]


USAGE = """aiws retro screensaver [command]
  (none) | status       what it is set to
  on | off              turn it on or off
  MINUTES               wait this long without input (0: off)
  screens all|primary   every screen, or the main screen only
  videos on|off         start even while a video or call keeps the screen on
  preview               show it now (any key or the mouse ends it)
  run                   the rain itself, in this terminal"""


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "status"
    arg = argv[1] if len(argv) > 1 else ""
    if sub == "start":
        return start()
    if sub == "stop":
        return stop()
    if sub == "wait":
        return wait()
    if sub == "idle":
        return idle()
    if sub == "run":
        return rain()
    if sub in ("preview", "test", "now"):
        return preview()
    if sub == "status":
        print(describe())
        return 0
    if sub in ("on", "off"):
        notes = configure(on=sub == "on")
    elif sub.isdigit():
        notes = configure(minutes_=int(sub))
    elif sub == "screens" and arg in ("all", "primary"):
        notes = configure(where=arg)
    elif sub in ("videos", "video") and arg in ("on", "off"):
        notes = configure(videos=arg == "on")
    else:
        print(USAGE)
        return 0 if sub in ("help", "-h", "--help") else 2
    for n in notes:
        util.say(n)
    return 0


def restart_idle() -> None:
    """The waiting time changed: restart the watcher so it takes the new one."""
    subprocess.call(["systemctl", "--user", "try-restart", "aiws-retro-screensaver.service"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))


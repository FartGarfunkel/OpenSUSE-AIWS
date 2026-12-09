"""AIWS Retro's screensaver: digital rain in the phosphor, like cmatrix.

After a few minutes without input (hypridle, through the Wayland idle protocol KWin
speaks; apps that keep the screen awake - a film, a game - hold it off), a fullscreen
terminal with no background fills with falling phosphor characters in your tint, over
the desktop. Any key or a mouse move
ends it; the lock screen still comes at its own time, on top.

  aiws retro screensaver            the rain itself (in this terminal)
  aiws retro screensaver start|stop  open / close it fullscreen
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

from . import paths, settings

CLASS = "aiws-screensaver"
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ@#$%&*+=<>?/\\|{}[]~^:;"


def minutes() -> int:
    """Minutes without input before the rain (0: never)."""
    try:
        return max(0, min(240, int(settings.get("retro.screensaver", 3))))
    except (TypeError, ValueError):
        return 3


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


def _pids() -> list[int]:
    r = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", f"kitty --class {CLASS}"], capture_output=True, text=True)
    return [int(p) for p in r.stdout.split()]


RULE = "aiws-screensaver"


def ensure_rule() -> None:
    """A KWin rule: the rain covers the whole screen - above the bar and everything else
    (the lock screen still comes on top), fullscreen, focused, not in the taskbar."""
    w, r = shutil.which("kwriteconfig6"), shutil.which("kreadconfig6")
    if not w or not r:
        return
    ids = [i for i in subprocess.run([r, "--file", "kwinrulesrc", "--group", "General", "--key", "rules"],
                                     capture_output=True, text=True).stdout.strip().split(",") if i]
    have = subprocess.run([r, "--file", "kwinrulesrc", "--group", RULE, "--key", "layer"],
                          capture_output=True, text=True).stdout.strip() == "overlay"
    if RULE in ids and have:
        return
    if RULE not in ids:
        ids.append(RULE)
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "rules", ",".join(ids)])
        subprocess.call([w, "--file", "kwinrulesrc", "--group", "General", "--key", "count", str(len(ids))])
    for k, v in (("Description", "AIWS Retro: the screensaver covers the whole screen"), ("wmclass", CLASS),
                 ("wmclassmatch", "1"), ("wmclasscomplete", "false"),
                 ("layer", "overlay"), ("layerrule", "2"), ("fullscreen", "true"), ("fullscreenrule", "2"),
                 ("fsplevel", "0"), ("fsplevelrule", "2"), ("skiptaskbar", "true"), ("skiptaskbarrule", "2"),
                 ("skipswitcher", "true"), ("skipswitcherrule", "2")):
        subprocess.call([w, "--file", "kwinrulesrc", "--group", RULE, "--key", k, v])
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q:
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)


def start() -> int:
    """Open the rain fullscreen (unless it is already up)."""
    if _pids() or not shutil.which("kitty"):
        return 0
    ensure_rule()
    aiws = shutil.which("aiws") or "aiws"
    subprocess.Popen(["kitty", "--class", CLASS, "--title", "AIWS", "--start-as=fullscreen",
                      # no background of its own: the falling characters over the whole screen,
                      # blurred behind them
                      "-o", "background=#000000", "-o", "background_opacity=0", "-o", "background_blur=64",
                      "-o", "window_padding_width=0",
                      "-o", "cursor_shape=block", "-o", "confirm_os_window_close=0", "-o", "hide_window_decorations=yes",
                      aiws, "retro", "screensaver"],
                     cwd=str(paths.USER_HOME), start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def stop() -> int:
    for p in _pids():
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass
    return 0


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


def main(argv: list[str]) -> int:
    sub = argv[0] if argv else "run"
    if sub == "start":
        return start()
    if sub == "stop":
        return stop()
    if sub == "idle":
        return idle()
    return rain()


def restart_idle() -> None:
    """The waiting time changed: restart the watcher so it takes the new one."""
    subprocess.call(["systemctl", "--user", "try-restart", "aiws-retro-screensaver.service"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))


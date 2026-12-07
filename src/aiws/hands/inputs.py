"""Keyboard, mouse and clipboard.

Input goes through ydotool, which talks to ydotoold (a root daemon that owns a
virtual uinput device). AIWS runs one per user: aiws-ydotoold@USER.service,
socket /run/aiws-hands/USER/ydotool.sock (mode 0600, owned by the user).

Mouse positions are logical screen coordinates (the space KWin/Hyprland window
geometry uses). ydotool only moves relatively, so a move is "slam to the top
left, then go right/down"; that is exact only when pointer acceleration is off
for the ydotoold device, which `aiws hands setup` configures on Plasma.
"""
from __future__ import annotations

import getpass
import os
import shutil
import time

from .. import settings
from . import guard

# Linux input-event-codes.h
KEYS: dict[str, int] = {
    "esc": 1, "escape": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "minus": 12, "-": 12, "equal": 13, "=": 13, "backspace": 14, "tab": 15,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "leftbrace": 26, "[": 26, "rightbrace": 27, "]": 27, "enter": 28, "return": 28,
    "ctrl": 29, "control": 29, "leftctrl": 29,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    "semicolon": 39, ";": 39, "apostrophe": 40, "'": 40, "grave": 41, "`": 41,
    "shift": 42, "leftshift": 42, "backslash": 43, "\\": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    "comma": 51, ",": 51, "dot": 52, "period": 52, ".": 52, "slash": 53, "/": 53, "rightshift": 54,
    "kpasterisk": 55, "alt": 56, "leftalt": 56, "space": 57, " ": 57, "capslock": 58,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64, "f7": 65, "f8": 66, "f9": 67, "f10": 68,
    "numlock": 69, "scrolllock": 70, "f11": 87, "f12": 88, "kpenter": 96, "rightctrl": 97,
    "print": 99, "printscreen": 99, "sysrq": 99, "altgr": 100, "rightalt": 100,
    "home": 102, "up": 103, "pageup": 104, "pgup": 104, "left": 105, "right": 106, "end": 107,
    "down": 108, "pagedown": 109, "pgdown": 109, "insert": 110, "delete": 111, "del": 111,
    "mute": 113, "volumedown": 114, "volumeup": 115, "power": 116, "pause": 119,
    "meta": 125, "super": 125, "win": 125, "cmd": 125, "leftmeta": 125, "rightmeta": 126,
    "menu": 139, "compose": 127, "playpause": 164, "nextsong": 163, "previoussong": 165,
    "brightnessdown": 224, "brightnessup": 225,
}
MODIFIERS = {29, 42, 56, 97, 54, 100, 125, 126}
BUTTONS = {"left": 0, "right": 1, "middle": 2, "side": 3, "extra": 4, "forward": 5, "back": 6}


def socket_path() -> str:
    """The ydotoold socket to use ('' if none is running)."""
    cands = [os.environ.get("YDOTOOL_SOCKET", ""),
             f"/run/aiws-hands/{getpass.getuser()}/ydotool.sock",
             os.path.join(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"), ".ydotool_socket"),
             "/tmp/.ydotool_socket"]
    return next((c for c in cands if c and os.path.exists(c)), "")


def ydotool(*args: str, timeout: float = 30) -> str:
    if not shutil.which("ydotool"):
        raise RuntimeError("ydotool is not installed (zypper in ydotool)")
    sock = socket_path()
    if not sock:
        raise RuntimeError("the input daemon is not running. Ask the user to run `aiws hands setup` "
                           f"(it starts aiws-ydotoold@{getpass.getuser()}.service).")
    guard.check("input")
    rc, out, err = guard.run(["ydotool", *args], timeout=timeout, env={"YDOTOOL_SOCKET": sock})
    if rc != 0:
        raise RuntimeError(f"ydotool {args[0]} failed: {(err or out or '').strip()[:300]}")
    return out


# ---- keys ---------------------------------------------------------------------

def parse_combo(combo: str) -> list[int]:
    """'ctrl+shift+t' -> [29, 42, 20]. Accepts key names, single characters, 'f5', 'Return', ..."""
    combo = combo.strip()
    if combo.endswith("++"):
        names = [*combo[:-2].split("+"), "+"]
    else:
        names = combo.split("+")
    codes = []
    for n in names:
        k = n.strip().lower()
        if k == "+":
            codes += [42, 13]          # shift+equal
            continue
        if k not in KEYS:
            if k.isdigit() and int(k) > 0:   # a raw keycode
                codes.append(int(k))
                continue
            raise ValueError(f"unknown key {n!r} in {combo!r}. Use names like ctrl, alt, shift, super, "
                             "enter, esc, tab, space, backspace, up, f5, a, 1.")
        codes.append(KEYS[k])
    return codes


def key_events(combo: str) -> list[str]:
    """Press everything in order, release in reverse: ydotool key arguments."""
    codes = parse_combo(combo)
    return [f"{c}:1" for c in codes] + [f"{c}:0" for c in reversed(codes)]


def key(combos: str, repeat: int = 1) -> str:
    """One or more combos separated by spaces: 'ctrl+a ctrl+c', 'Down Down Enter'."""
    seq = combos.split()
    if not seq:
        raise ValueError("no key given")
    events: list[str] = []
    for c in seq:
        events += key_events(c)
    for _ in range(max(1, min(int(repeat), 200))):
        guard.check("input")
        ydotool("key", "--key-delay", "12", *events)
    return f"pressed {combos}" + (f" x{repeat}" if repeat > 1 else "")


# ---- typing -------------------------------------------------------------------

def _typable(text: str) -> bool:
    return all(c == "\n" or c == "\t" or 32 <= ord(c) < 127 for c in text)


def type_text(text: str, method: str = "auto") -> str:
    """'type' = key by key (US keymap, ASCII only); 'paste' = clipboard + Ctrl+V
    (any Unicode, any layout; Ctrl+Shift+V in terminals is the caller's job)."""
    if not text:
        return "nothing to type"
    method = method or settings.get("hands.type_method", "auto") or "auto"
    if method == "auto":
        method = "type" if _typable(text) else "paste"
    if method == "paste":
        old = None
        try:
            old = clipboard_get()
        except Exception:  # noqa: BLE001
            pass
        clipboard_set(text)
        time.sleep(0.15)
        key("ctrl+v")
        if old is not None:
            time.sleep(0.4)
            clipboard_set(old)
        return f"pasted {len(text)} characters"
    if not _typable(text):
        raise ValueError("method 'type' only handles ASCII; use method='paste' for other characters")
    for i in range(0, len(text), 200):           # chunks, so the kill switch bites quickly
        guard.check("input")
        ydotool("type", "--key-delay", "6", "--key-hold", "6", "--", text[i:i + 200], timeout=120)
    return f"typed {len(text)} characters"


# ---- mouse ----------------------------------------------------------------------

def _origin() -> tuple[int, int]:
    """Top-left of the whole desktop in logical coordinates (where 'slam to 0,0' lands)."""
    try:
        from . import windows
        sc = windows.backend().screens()
        if sc:
            return min(s["x"] for s in sc), min(s["y"] for s in sc)
    except Exception:  # noqa: BLE001
        pass
    return 0, 0


def to_screen(x: float, y: float, space: str = "image") -> tuple[int, int]:
    from . import screen
    if space == "image" and screen.last_shot is not None:
        if not screen.last_shot.k:
            raise ValueError("your last image was a browser_screenshot (page pixels, not screen pixels). "
                             "Take a screenshot first, or pass space='screen'.")
        return screen.last_shot.to_screen(x, y)
    if space not in ("image", "screen"):
        raise ValueError("space must be 'image' (pixels in the last screenshot) or 'screen'")
    return round(x), round(y)


def move(x: float, y: float, space: str = "image") -> tuple[int, int]:
    sx, sy = to_screen(x, y, space)
    ox, oy = _origin()
    k = float(settings.get("hands.pointer_scale", 1.0) or 1.0)
    ydotool("mousemove", "--absolute", "-x", str(round((sx - ox) * k)), "-y", str(round((sy - oy) * k)))
    return sx, sy


def click(x: float | None = None, y: float | None = None, button: str = "left", count: int = 1,
          space: str = "image") -> str:
    b = BUTTONS.get(button.lower())
    if b is None:
        raise ValueError(f"button must be one of {', '.join(BUTTONS)}")
    where = ""
    if x is not None and y is not None:
        sx, sy = move(x, y, space)
        where = f" at screen {sx},{sy}"
        time.sleep(0.05)
    count = max(1, min(int(count), 3))
    ydotool("click", "--repeat", str(count), "--next-delay", "60", hex(0xC0 | b))
    return f"{button} click{' x' + str(count) if count > 1 else ''}{where}"


def scroll(direction: str = "down", amount: int = 3, x: float | None = None, y: float | None = None,
           space: str = "image") -> str:
    if x is not None and y is not None:
        move(x, y, space)
    n = max(1, min(int(amount), 50))
    dx, dy = {"down": (0, -n), "up": (0, n), "left": (-n, 0), "right": (n, 0)}[direction.lower()]
    ydotool("mousemove", "--wheel", "-x", str(dx), "-y", str(dy))
    return f"scrolled {direction} {n}"


def drag(x1: float, y1: float, x2: float, y2: float, button: str = "left", space: str = "image") -> str:
    b = BUTTONS[button.lower()]
    a = move(x1, y1, space)
    ydotool("click", hex(0x40 | b))           # down
    try:
        time.sleep(0.1)
        e = move(x2, y2, space)
        time.sleep(0.1)
    finally:
        ydotool("click", hex(0x80 | b))       # up
    return f"dragged from {a} to {e}"


# ---- clipboard ------------------------------------------------------------------

def clipboard_get(primary: bool = False) -> str:
    if not shutil.which("wl-paste"):
        raise RuntimeError("wl-clipboard is not installed (zypper in wl-clipboard)")
    rc, out, err = guard.run(["wl-paste", "--no-newline", *(["--primary"] if primary else []),
                              "--type", "text"], timeout=5)
    if rc != 0:
        if "No selection" in (err or "") or "nothing is copied" in (err or "").lower():
            return ""
        raise RuntimeError((err or "wl-paste failed").strip())
    return out


def clipboard_set(text: str, primary: bool = False) -> str:
    if not shutil.which("wl-copy"):
        raise RuntimeError("wl-clipboard is not installed (zypper in wl-clipboard)")
    import subprocess
    # wl-copy forks a server that keeps serving the selection: never wait on its pipes.
    p = subprocess.Popen(["wl-copy", *(["--primary"] if primary else [])], stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    p.communicate(text.encode(), timeout=5)
    if p.returncode != 0:
        raise RuntimeError("wl-copy failed")
    return f"clipboard set ({len(text)} characters)"

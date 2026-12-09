"""Omarchy's keyboard workflow on KDE Plasma 6 (KWin, Wayland), per user.

`aiws keys apply` maps Omarchy's Super bindings (default/hypr/bindings/*.lua)
onto KWin's own global shortcuts, so nothing runs in the background:

  * window/desktop actions  -> KWin actions ("Window Close", "Switch to Desktop 2" ...)
  * apps                    -> the app's own .desktop file ([services] in kglobalshortcutsrc)
  * auto-tiling             -> the Krohnkite KWin script (Tumbleweed OSS), when installed
  * what KWin lacks         -> the small aiws-keys KWin script (move-and-follow, pop out,
                               placement of the console and the cheat sheet)
  * Quake console (Super+`) -> yakuake, seeded with the default agent the first time it opens
  * terminal panes          -> kitty splits (theme.py) and the same keys in Konsole

Changes are pushed live over D-Bus to kglobalaccel (it runs inside kwin_wayland
on Plasma 6), which also persists them to ~/.config/kglobalshortcutsrc. Without a
session bus they are written to the config files and take effect at next login.
Every Plasma default that collides with an Omarchy key is unbound from that key
(e.g. Meta+W Overview moves to Meta+Alt+W, Meta+1..9 stop activating taskbar entries).
`aiws keys reset` restores KDE's defaults for everything AIWS touched.
"""
from __future__ import annotations

import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import desktop, paths, settings, util

CFG = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config"))
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share"))
STATE_FILE = paths.STATE / "keys.json"
KWIN_SCRIPT = "aiws-keys"
KROHNKITE = "krohnkite"
DESKTOPS = max(1, min(9, int(settings.get("keys.desktops", 4) or 4)))   # openSUSE-style 2x2 grid
DESKTOP_ROWS = max(1, int(settings.get("keys.desktop_rows", 2) or 1))

# ---- key notation ---------------------------------------------------------------

_MOD = {"meta": 0x10000000, "super": 0x10000000, "ctrl": 0x04000000, "control": 0x04000000,
        "alt": 0x08000000, "shift": 0x02000000}
_NAMED = {"return": 0x01000004, "enter": 0x01000005, "escape": 0x01000000, "esc": 0x01000000,
          "tab": 0x01000001, "backspace": 0x01000003, "delete": 0x01000007, "del": 0x01000007,
          "print": 0x01000009, "home": 0x01000010, "end": 0x01000011, "left": 0x01000012,
          "up": 0x01000013, "right": 0x01000014, "down": 0x01000015, "pgup": 0x01000016,
          "pgdown": 0x01000017, "space": 0x20, "minus": 0x2d, "equal": 0x3d, "plus": 0x2b,
          "grave": 0x60, "comma": 0x2c, "period": 0x2e, "slash": 0x2f}
_NAMED.update({f"f{i}": 0x01000030 + i - 1 for i in range(1, 13)})


def _split(combo: str) -> tuple[list[str], str]:
    combo = combo.strip()
    if combo.endswith("++"):            # "Meta++"
        return [m for m in combo[:-2].split("+") if m], "+"
    parts = combo.split("+")
    return parts[:-1], parts[-1]


def qt_key(combo: str) -> int:
    """'Meta+Shift+Return' -> Qt key combination int (what kglobalaccel speaks)."""
    mods, key = _split(combo)
    code = 0
    for m in mods:
        try:
            code |= _MOD[m.strip().lower()]
        except KeyError:
            raise ValueError(f"unknown modifier in {combo!r}") from None
    k = key.strip()
    if k.lower() in _NAMED:
        return code | _NAMED[k.lower()]
    if len(k) == 1:
        return code | ord(k.upper())
    raise ValueError(f"unknown key in {combo!r}")


# KWin on Wayland matches Shift+digit by the symbol it types, with Shift consumed:
# Super+Shift+2 arrives as Meta+@ on a US layout. Each Shift+digit/symbol binding is
# therefore registered twice, as written and as the layout's symbol.
_SHIFTED = {
    "us": dict(zip("1234567890-=`", "!@#$%^&*()_+~")),
    "gb": dict(zip("1234567890-=", "!\"£$%^&*()_+")),
    "de": dict(zip("1234567890", "!\"§$%&/()=")),
    "ch": dict(zip("1234567890", "+\"*ç%&/()=")),
    "es": dict(zip("1234567890", "!\"·$%&/()=")),
    "it": dict(zip("1234567890", "!\"£$%&/()=")),
    "se": dict(zip("1234567890", "!\"#¤%&/()=")),
    "no": dict(zip("1234567890", "!\"#¤%&/()=")),
    "dk": dict(zip("1234567890", "!\"#¤%&/()=")),
}


def _layout() -> str:
    lay = _kread("kxkbrc", ["Layout"], "LayoutList").split(",")[0].strip().lower() if _tool("kreadconfig6") else ""
    return lay if lay in _SHIFTED else "us"


def variants(combo: str, layout: str | None = None) -> list[str]:
    mods, key = _split(combo)
    if "shift" not in [m.lower() for m in mods]:
        return [combo]
    sym = _SHIFTED[layout or _layout()].get(key)
    if not sym:
        return [combo]
    rest = [m for m in mods if m.lower() != "shift"]
    return [combo, "+".join(rest + [sym])]


def pretty(combo: str) -> str:
    """'Meta+Shift+Return' -> 'Super + Shift + Return' (Omarchy's notation)."""
    mods, key = _split(combo)
    names = {"meta": "Super", "ctrl": "Ctrl", "alt": "Alt", "shift": "Shift"}
    keyname = {"Del": "Delete", "Esc": "Escape", "Meta": "Super"}.get(key, key)
    return " + ".join([names.get(m.lower(), m) for m in mods] + [keyname])


# ---- the bindings -----------------------------------------------------------------

@dataclass(frozen=True)
class Bind:
    keys: tuple[str, ...]     # KDE notation, e.g. ("Meta+W", "Meta+Q")
    what: str                 # cheat-sheet text
    group: str
    target: tuple = ()        # ("kwin", action) | ("plasmashell", ...) | ("app", name) | () = docs only
    mode: str = ""            # "tiling" = only with krohnkite, "floating" = only without


def _ws(n: int) -> list[Bind]:
    return [Bind((f"Meta+{n}",), f"Go to desktop {n}", "Workspaces", ("kwin", f"Switch to Desktop {n}")),
            Bind((f"Meta+Shift+{n}",), f"Move window to desktop {n}", "Workspaces",
                 ("kwin", f"AIWS Window to Desktop {n}")),
            Bind((f"Meta+Shift+Alt+{n}",), f"Move window to desktop {n} silently", "Workspaces",
                 ("kwin", f"Window to Desktop {n}"))]


BINDINGS: list[Bind] = [
    # Apps (Omarchy: Super+Shift = apps)
    Bind(("Meta+Return", "Ctrl+Alt+T"), "Terminal (kitty)", "Apps", ("app", "terminal")),
    Bind(("Meta+Shift+Return", "Meta+Shift+B"), "Browser", "Apps", ("app", "browser")),
    Bind(("Meta+Shift+F", "Meta+E"), "File manager", "Apps", ("app", "files")),
    Bind(("Meta+Shift+N",), "Editor", "Apps", ("app", "editor")),
    Bind(("Meta+Alt+Return",), "Tmux in a terminal", "Apps", ("app", "tmux")),
    # Menus and help
    Bind(("Meta+Space", "Alt+Space"), "Launcher / search (KRunner)", "System",
         ("org.kde.krunner.desktop", "_launch")),
    Bind(("Meta",), "Apps menu (tap Super)", "System"),
    Bind(("Meta+Alt+Space",), "AIWS panel (status, agents, models)", "System"),
    Bind(("Meta+K",), "Show these keybindings", "System", ("app", "keys")),
    Bind(("Meta+Ctrl+Shift+Space", "Meta+Ctrl+T"), "Theme menu (AIWS Geeko + Omarchy's themes)", "System",
         ("app", "theme")),
    Bind(("Meta+Escape", "Ctrl+Alt+Del"), "Power menu (sleep, restart, log out)", "System",
         ("ksmserver", "Log Out")),
    Bind(("Meta+Ctrl+L",), "Lock the screen", "System", ("ksmserver", "Lock Session")),
    Bind(("Meta+Ctrl+V", "Meta+V"), "Clipboard history (Klipper)", "System", ("plasmashell", "show-on-mouse-pos")),
    Bind(("Print",), "Screenshot (Spectacle)", "System", ("org.kde.spectacle.desktop", "_launch")),
    Bind(("Meta+Shift+S", "Meta+Ctrl+Alt+C"), "Screenshot a region", "System",
         ("org.kde.spectacle.desktop", "RectangularRegionScreenShot")),
    Bind(("Alt+Print",), "Record the screen", "System", ("org.kde.spectacle.desktop", "RecordScreen")),
    Bind(("Meta+Ctrl+Z",), "Zoom in", "System", ("kwin", "view_zoom_in")),
    Bind(("Meta+Ctrl+Alt+Z",), "Zoom back out", "System", ("kwin", "view_actual_size")),
    Bind(("Meta+Alt+W",), "Overview of all windows", "System", ("kwin", "Overview")),
    # Windows and focus
    Bind(("Meta+W", "Meta+Q"), "Close window", "Windows", ("kwin", "Window Close")),
    Bind(("Meta+F",), "Full screen", "Windows", ("kwin", "Window Fullscreen")),
    Bind(("Meta+Alt+F",), "Full width (maximize)", "Windows", ("kwin", "Window Maximize")),
    Bind(("Meta+M",), "Minimize", "Windows", ("kwin", "Window Minimize")),
    Bind(("Meta+O",), "Pop window out (pin on top)", "Windows", ("kwin", "AIWS Pop Window")),
    Bind(("Meta+Left",), "Focus window to the left", "Windows", ("kwin", "Switch Window Left")),
    Bind(("Meta+Right",), "Focus window to the right", "Windows", ("kwin", "Switch Window Right")),
    Bind(("Meta+Up",), "Focus window above", "Windows", ("kwin", "Switch Window Up")),
    Bind(("Meta+Down",), "Focus window below", "Windows", ("kwin", "Switch Window Down")),
    Bind(("Meta+Shift+Ctrl+Left",), "Move window to the monitor on the left", "Windows",
         ("kwin", "Window One Screen to the Left")),
    Bind(("Meta+Shift+Ctrl+Right",), "Move window to the monitor on the right", "Windows",
         ("kwin", "Window One Screen to the Right")),
    Bind(("Alt+Tab",), "Cycle windows", "Windows"),
    # Tiling (Krohnkite = Hyprland-style auto tiling)
    Bind(("Meta+Shift+Left",), "Swap window left", "Tiling", ("kwin", "KrohnkiteShiftLeft"), "tiling"),
    Bind(("Meta+Shift+Right",), "Swap window right", "Tiling", ("kwin", "KrohnkiteShiftRight"), "tiling"),
    Bind(("Meta+Shift+Up",), "Swap window up", "Tiling", ("kwin", "KrohnkiteShiftUp"), "tiling"),
    Bind(("Meta+Shift+Down",), "Swap window down", "Tiling", ("kwin", "KrohnkiteShiftDown"), "tiling"),
    Bind(("Meta+T",), "Toggle window floating / tiling", "Tiling", ("kwin", "KrohnkiteToggleFloat"), "tiling"),
    Bind(("Meta+J",), "Toggle split direction", "Tiling", ("kwin", "KrohnkiteRotate"), "tiling"),
    Bind(("Meta+L",), "Next layout (tile, float, columns, max)", "Tiling",
         ("kwin", "KrohnkiteNextLayout"), "tiling"),
    Bind(("Meta+Alt+L",), "Previous layout", "Tiling", ("kwin", "KrohnkitePreviousLayout"), "tiling"),
    Bind(("Meta+-",), "Shrink window width", "Tiling", ("kwin", "KrohnkiteShrinkWidth"), "tiling"),
    Bind(("Meta+=",), "Grow window width", "Tiling", ("kwin", "KrohnkitegrowWidth"), "tiling"),
    Bind(("Meta+Shift+-",), "Shrink window height", "Tiling", ("kwin", "KrohnkiteShrinkHeight"), "tiling"),
    Bind(("Meta+Shift+=",), "Grow window height", "Tiling", ("kwin", "KrohnkiteGrowHeight"), "tiling"),
    Bind(("Meta+Shift+Left",), "Tile window left half", "Tiling", ("kwin", "Window Quick Tile Left"), "floating"),
    Bind(("Meta+Shift+Right",), "Tile window right half", "Tiling", ("kwin", "Window Quick Tile Right"), "floating"),
    Bind(("Meta+Shift+Up",), "Tile window top half", "Tiling", ("kwin", "Window Quick Tile Top"), "floating"),
    Bind(("Meta+Shift+Down",), "Tile window bottom half", "Tiling", ("kwin", "Window Quick Tile Bottom"), "floating"),
    Bind(("Meta+T",), "Tile layout editor", "Tiling", ("kwin", "Edit Tiles"), "floating"),
    Bind(("Meta+-",), "Shrink window width", "Tiling", ("kwin", "Window Shrink Horizontal"), "floating"),
    Bind(("Meta+=",), "Grow window width", "Tiling", ("kwin", "Window Grow Horizontal"), "floating"),
    Bind(("Meta+Shift+-",), "Shrink window height", "Tiling", ("kwin", "Window Shrink Vertical"), "floating"),
    Bind(("Meta+Shift+=",), "Grow window height", "Tiling", ("kwin", "Window Grow Vertical"), "floating"),
    # Workspaces
    *[b for n in range(1, DESKTOPS + 1) for b in _ws(n)],
    Bind(("Meta+Tab",), "Next desktop", "Workspaces", ("kwin", "Switch to Next Desktop")),
    Bind(("Meta+Shift+Tab",), "Previous desktop", "Workspaces", ("kwin", "Switch to Previous Desktop")),
    # Terminal panes: kitty (theme.py) and Konsole (konsole_shortcuts) - same keys everywhere
    Bind(("Alt+Return", "Ctrl+Shift+O"), "Split pane below", "Terminal panes"),
    Bind(("Alt+Shift+Return", "Ctrl+Shift+E"), "Split pane to the right", "Terminal panes"),
    Bind(("Alt+Escape", "Ctrl+Shift+D"), "Close pane (Ctrl+Shift+D: kitty; Konsole keeps its own)", "Terminal panes"),
    Bind(("Ctrl+Alt+Arrows",), "Move between panes", "Terminal panes"),
    Bind(("Ctrl+Alt+Shift+Arrows",), "Resize pane", "Terminal panes"),
    Bind(("Ctrl+Alt+Z",), "Zoom one pane (toggle)", "Terminal panes"),
    # AIWS Shell: kitty keys (kitty.CONF via theme.py) and fish keys (data/shell/aiws.fish)
    Bind(("Ctrl+Shift+A",), "AI chat panel (split, seeded with the last output)", "AIWS Shell"),
    Bind(("Ctrl+Shift+Y",), "View a path on screen in a split (aiws view)", "AIWS Shell"),
    Bind(("Ctrl+Shift+W",), "Workspaces: save / switch (aiws ws)", "AIWS Shell"),
    Bind(("Ctrl+Shift+S",), "SSH connections picker (aiws ssh)", "AIWS Shell"),
    Bind(("Alt+A",), "Ask AI about the line / fix the last command", "AIWS Shell"),
    Bind(("Alt+Shift+A",), "English on the line → a command", "AIWS Shell"),
]

# AIWS's own hotkeys live in settings (desktop.hotkey_*) and are registered by
# desktop.install_hotkeys; they are listed (and conflict-freed) here too.
AIWS_LABELS = {"hotkey_console": "Agent console (drop-down)", "hotkey_agent": "Default agent in a window",
               "hotkey_control": "AIWS Control Center", "hotkey_monitor": "Activity monitor",
               "hotkey_models": "Local models", "hotkey_look": "Ask AI about a screen area",
               "hotkey_ocr": "Copy text from a screen area (OCR)",
               "hotkey_dictate": "Dictation: press, speak, press again"}

# Krohnkite registers ~40 shortcuts with i3-ish defaults (Meta+Return = set master,
# Meta+F = float, Meta+K/J/H/L ...) that fight Omarchy's. Only the ones in
# BINDINGS keep a key.
KROHNKITE_ACTIONS = [
    "KrohnkiteFocusNext", "KrohnkiteFocusPrev", "KrohnkiteFocusLeft", "KrohnkiteFocusRight", "KrohnkitetoggleDock",
    "KrohnkiteFocusDown", "KrohnkiteFocusUp", "KrohnkiteShiftDown", "KrohnkiteShiftUp", "KrohnkiteShiftLeft",
    "KrohnkiteShiftRight", "KrohnkiteGrowHeight", "KrohnkiteShrinkHeight", "KrohnkiteShrinkWidth",
    "KrohnkitegrowWidth", "KrohnkiteIncrease", "KrohnkiteDecrease", "KrohnkiteToggleFloat", "KrohnkiteFloatAll",
    "KrohnkiteNextLayout", "KrohnkitePreviousLayout", "KrohnkiteRotate", "KrohnkiteRotatePart",
    "KrohnkiteSetMaster", "KrohnkiteRaiseSurfaceCapacity", "KrohnkiteLowerSurfaceCapacity", "KrohnkiteMeta",
    "KrohnkiteTileLayout", "KrohnkiteMonocleLayout", "KrohnkiteTreeColumnLayout", "KrohnkiteSpreadLayout",
    "KrohnkiteStairLayout", "KrohnkiteFloatingLayout", "KrohnkiteQuarterLayout", "KrohnkiteStackedLayout",
    "KrohnkiteBTreeLayout", "KrohnkiteSpiralLayout", "KrohnkiteColumnsLayout", "KrohnkiteCascadeLayout",
]

# Windows Krohnkite must leave alone (pinned desk, drop-down console, cheat sheet).
_IGNORE_DEFAULT = ("krunner,yakuake,spectacle,kded5,xwaylandvideobridge,plasmashell,ksplashqml,"
                   "org.kde.plasmashell,org.kde.polkit-kde-authentication-agent-1,org.kde.kruler,kruler,"
                   "kwin_wayland,ksmserver-logout-greeter")
_AIWS_FLOATING = ["org.kde.yakuake", "aiws-console", "aiws-keys", "aiws-desktop-shell", "aiws-hud",
                  "aiws-hud-cpu", "aiws-hud-gpu", "aiws-hud-mem"]


# ---- small helpers ----------------------------------------------------------------

def _tool(*names: str) -> str | None:
    return next((shutil.which(n) for n in names if shutil.which(n)), None)


def _kwrite(file: str, groups: list[str], key: str, value: str | None) -> None:
    w = _tool("kwriteconfig6", "kwriteconfig5")
    if not w:
        return
    cmd = [w, "--file", file]
    for g in groups:
        cmd += ["--group", g]
    cmd += ["--key", key]
    cmd += ["--delete"] if value is None else [value]
    subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _kread(file: str, groups: list[str], key: str) -> str:
    r = _tool("kreadconfig6", "kreadconfig5")
    if not r:
        return ""
    cmd = [r, "--file", file]
    for g in groups:
        cmd += ["--group", g]
    return util.capture(cmd + ["--key", key], timeout=5).strip()


def _qdbus(*args: str, timeout: float = 5) -> str | None:
    q = _tool("qdbus6", "qdbus")
    if not q:
        return None
    try:
        p = subprocess.run([q, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def _bus_has(name: str, timeout: float = 2) -> bool:
    """Whether a program owns this bus name. Asks the bus itself: calling the name would
    D-Bus activate it (a second copy while the first is still starting)."""
    return _qdbus("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.NameHasOwner",
                  name, timeout=timeout) == "true"


def _gv(s: str) -> object:
    """Parse gdbus' GVariant text output into Python values."""
    s = re.sub(r"@[a-z(){}]+ ", "", s)
    s = re.sub(r"\b(objectpath|uint32|int64|uint64|byte|int16|uint16|double|handle) ", "", s)
    s = re.sub(r"\btrue\b", "True", re.sub(r"\bfalse\b", "False", s))
    return ast.literal_eval(s)


def _q(s: str) -> str:
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _strv(items: list[str]) -> str:
    return "[" + ", ".join(_q(i) for i in items) + "]"


def _keyv(keys: list[int]) -> str:
    return "[" + ", ".join(f"([{k}, 0, 0, 0],)" for k in keys) + "]" if keys else "@a(ai) []"


class KGlobalAccel:
    """kglobalaccel over D-Bus, via gdbus (no Python D-Bus binding needed)."""

    def __init__(self) -> None:
        self.gdbus = shutil.which("gdbus")
        self.ok = bool(self.gdbus and os.environ.get("DBUS_SESSION_BUS_ADDRESS")) and \
            self.call("allMainComponents") is not None

    def call(self, method: str, *args: str, timeout: float = 5) -> object | None:
        if not self.gdbus:
            return None
        cmd = [self.gdbus, "call", "--session", "--dest", "org.kde.kglobalaccel", "--object-path",
               "/kglobalaccel", "--method", f"org.kde.KGlobalAccel.{method}", *args]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError):
            return None
        if p.returncode != 0:
            return None
        try:
            out = _gv(p.stdout.strip())
        except (ValueError, SyntaxError):
            return None
        return out[0] if isinstance(out, tuple) and len(out) == 1 else out

    @staticmethod
    def _id(comp: str, action: str) -> str:
        return _strv([comp, action, "", ""])

    def components(self) -> set[str]:
        res = self.call("allMainComponents") or []
        return {c[0] for c in res if c}

    def actions(self, comp: str) -> set[str]:
        res = self.call("allActionsForComponent", _strv([comp])) or []
        return {a[1] for a in res if len(a) > 1}

    def keys(self, comp: str, action: str) -> list[tuple] | None:
        res = self.call("shortcutKeys", self._id(comp, action))
        return [tuple(k[0]) for k in res] if isinstance(res, list) else None

    def defaults(self, comp: str, action: str) -> list[tuple]:
        res = self.call("defaultShortcutKeys", self._id(comp, action))
        return [tuple(k[0]) for k in res] if isinstance(res, list) else []

    def set(self, comp: str, action: str, keys: list[tuple]) -> None:
        val = "[" + ", ".join(f"([{', '.join(str(x) for x in k)}],)" for k in keys) + "]" if keys else "@a(ai) []"
        self.call("setForeignShortcutKeys", self._id(comp, action), val)

    def owners(self, key: int) -> list[tuple[str, str]]:
        res = self.call("getGlobalShortcutsByKey", str(key)) or []
        return [(r[2], r[0]) for r in res if len(r) >= 3]

    def ensure_service(self, desktop_id: str) -> bool:
        """Make kglobalaccel load an app's .desktop as a shortcut component.

        doRegister(<app>.desktop, _launch) would create a second, never-active
        _launch next to the one loaded from the .desktop file (kglobalacceld's
        addAction runs after getOrCreateComponent has already registered it), so a
        throwaway action is registered instead: that loads the component with a live
        _launch, and the throwaway is dropped again.
        """
        if desktop_id in self.components():
            return True
        self.call("doRegister", _strv([desktop_id, "aiws-probe", "", "aiws-probe"]))
        self.call("unregister", _q(desktop_id), _q("aiws-probe"))
        return desktop_id in self.components()


# ---- what is installed ------------------------------------------------------------

def _app_dirs() -> list[Path]:
    dirs = [DATA_HOME] + [Path(d) for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    return [d / "applications" for d in dirs]


def _desktop_file(did: str) -> Path | None:
    return next((d / did for d in _app_dirs() if (d / did).is_file()), None)


def tiling_available() -> bool:
    return any((d / "kwin" / "scripts" / KROHNKITE).is_dir()
               for d in [DATA_HOME, Path("/usr/share"), Path("/usr/local/share")])


def tiling_enabled() -> bool:
    want = settings.get("keys.tiling", "off")   # openSUSE window behaviour unless asked
    return want not in (False, "off", "kwin") and tiling_available()


def console_backend() -> str:
    want = settings.get("keys.console", "auto")
    if want in ("yakuake", "auto") and shutil.which("yakuake"):
        return "yakuake"
    return "kitty"


def _browser() -> str | None:
    did = util.capture(["xdg-settings", "get", "default-web-browser"], timeout=5).strip() \
        if shutil.which("xdg-settings") else ""
    if not did:
        b = _kread("kdeglobals", ["General"], "BrowserApplication").lstrip("!")
        did = b if b.endswith(".desktop") or not b else f"{b}.desktop"
    for cand in [did, "firefox.desktop", "org.mozilla.firefox.desktop", "chromium-browser.desktop",
                 "google-chrome.desktop", "brave-browser.desktop"]:
        if cand and _desktop_file(cand):
            return cand
    return None


def _launcher(did: str, name: str, cmd: str, combo: str, icon: str = "aiws") -> str:
    """An AIWS-owned launcher in ~/.local/share/applications (never overwrites the user's own)."""
    f = desktop.APPS / did
    desktop.APPS.mkdir(parents=True, exist_ok=True)
    if not f.exists() or "X-AIWS=true" in f.read_text():
        f.write_text(desktop._desktop_entry(name, name, cmd, icon, categories="System;")
                     + "NoDisplay=true\n" + f"X-KDE-Shortcuts={combo}\n")
    return did


def resolve_apps() -> dict[str, str | None]:
    term = "kitty.desktop" if shutil.which("kitty") and _desktop_file("kitty.desktop") else None
    if not term:
        t = desktop.terminal()
        term = {"konsole": "org.kde.konsole.desktop", "ghostty": "com.mitchellh.ghostty.desktop",
                "alacritty": "Alacritty.desktop", "foot": "foot.desktop"}.get(t)
        term = term if term and _desktop_file(term) else None
    editor = next((d for d in ("org.kde.kate.desktop", "org.kde.kwrite.desktop") if _desktop_file(d)), None)
    files = "org.kde.dolphin.desktop" if _desktop_file("org.kde.dolphin.desktop") else None
    tmux = None
    if shutil.which("tmux"):
        tmux = _launcher("aiws-tmux.desktop", "Tmux (AIWS)", "kitty -e tmux new -A -s Work"
                         if shutil.which("kitty") else "konsole -e tmux new -A -s Work",
                         "Meta+Alt+Return", "utilities-terminal")
    keys_app = _launcher("aiws-keys.desktop", "AIWS: Keybindings", "aiws keys show", "Meta+K",
                         "preferences-desktop-keyboard-shortcut")
    theme_app = _launcher("aiws-theme.desktop", "AIWS: Theme", "aiws theme pick", "Meta+Ctrl+Shift+Space",
                          "preferences-desktop-color")
    return {"terminal": term, "browser": _browser(), "files": files, "editor": editor, "tmux": tmux,
            "keys": keys_app, "theme": theme_app}


def active_bindings(tiling: bool | None = None) -> list[Bind]:
    tiling = tiling_enabled() if tiling is None else tiling
    return [b for b in BINDINGS if not b.mode or (b.mode == "tiling") == tiling]


def aiws_hotkeys() -> list[tuple[str, str, str]]:
    """(combo, label, desktop id) for the AIWS actions from settings."""
    out = []
    for key, (aid, _label, _cmd) in desktop.HOTKEYS.items():
        combo = settings.get(f"desktop.{key}", "")
        if combo:
            out.append((combo, AIWS_LABELS.get(key, _label), f"{aid}.desktop"))
    return out


def desired(apps: dict | None = None, tiling: bool | None = None) -> dict[tuple[str, str], list[str]]:
    """(component, action) -> KDE key strings this layer wants."""
    apps = resolve_apps() if apps is None else apps
    layout = _layout()
    want: dict[tuple[str, str], list[str]] = {}
    for b in active_bindings(tiling):
        if not b.target:
            continue
        if b.target[0] == "app":
            did = apps.get(b.target[1])
            if not did:
                continue
            tgt = (did, "_launch")
        else:
            tgt = b.target
        want.setdefault(tgt, [])
        want[tgt] += [v for k in b.keys for v in variants(k, layout) if v not in want[tgt]]
    if settings.get("desktop.hotkeys", True):
        for combo, _label, did in aiws_hotkeys():
            want.setdefault((did, "_launch"), [])
            if combo not in want[(did, "_launch")]:
                want[(did, "_launch")].append(combo)
    return want


# ---- apply ------------------------------------------------------------------------

def _state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(st: dict) -> None:
    paths.STATE.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(st, indent=1, sort_keys=True))


def _install_kwin_script() -> None:
    if (Path("/usr/share/kwin/scripts") / KWIN_SCRIPT).exists():
        return
    src = paths.DATA / "kwin" / KWIN_SCRIPT
    k = shutil.which("kpackagetool6")
    if k and src.is_dir():
        if subprocess.call([k, "--type=KWin/Script", "-u", str(src)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
            subprocess.call([k, "--type=KWin/Script", "-i", str(src)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _floating_classes() -> list[str]:
    extra = []
    try:
        from . import desk
        extra = list(getattr(desk, "ALL_CLASSES", []))
    except Exception:  # noqa: BLE001 - the desk module is optional here
        pass
    return list(dict.fromkeys(_AIWS_FLOATING + extra))


def configure_kwin(tiling: bool) -> list[str]:
    """kwinrc: virtual desktops (default 4 in a 2x2 grid), the aiws-keys script, Krohnkite (or KWin's own tiling)."""
    done = []
    _install_kwin_script()
    _kwrite("kwinrc", ["Plugins"], f"{KWIN_SCRIPT}Enabled", "true")
    _kwrite("kwinrc", ["Plugins"], f"{KROHNKITE}Enabled", "true" if tiling else "false")
    if tiling:
        g = ["Script-krohnkite"]
        cur = _kread("kwinrc", g, "ignoreClass") or _IGNORE_DEFAULT
        classes = [c for c in cur.split(",") if c]
        _kwrite("kwinrc", g, "ignoreClass", ",".join(dict.fromkeys(classes + _floating_classes())))
        # Omarchy's dwindle first, then floating, a scrolling-like columns layout, monocle.
        orders = {"binaryTreeLayoutOrder": 1, "floatingLayoutOrder": 2, "columnsLayoutOrder": 3,
                  "monocleLayoutOrder": 4, "tileLayoutOrder": 0, "threeColumnLayoutOrder": 0,
                  "spiralLayoutOrder": 0, "quarterLayoutOrder": 0, "stackedLayoutOrder": 0,
                  "spreadLayoutOrder": 0, "stairLayoutOrder": 0, "cascadeLayoutOrder": 0}
        for k, v in orders.items():
            _kwrite("kwinrc", g, k, str(v))
        gap = str(max(0, min(48, int(settings.get("plasma.tile_gaps", 8) or 0))))
        for k in ("screenGapLeft", "screenGapRight", "screenGapTop", "screenGapBottom", "screenGapBetween"):
            _kwrite("kwinrc", g, k, gap)
        # Omarchy: tiled windows have no title bar (floating ones keep theirs)
        _kwrite("kwinrc", g, "noTileBorder", "true" if settings.get("plasma.tile_no_titlebars", False) else "false")
        _kwrite("kwinrc", g, "monocleMaximize", "false")
        done.append("auto-tiling (Krohnkite)")
    else:
        done.append("normal openSUSE window moving (auto-tiling off; Meta+T tile editor, Meta+arrows quick tile)")
    # Desktops: live through KWin when it is running, kwinrc otherwise.
    # count is a property: read it as one (a plain call makes KWin log "Could not find slot")
    count = _qdbus("org.kde.KWin", "/VirtualDesktopManager", "org.freedesktop.DBus.Properties.Get",
                   "org.kde.KWin.VirtualDesktopManager", "count")
    if count and count.isdigit():
        n = int(count)
        while n < DESKTOPS:
            _qdbus("org.kde.KWin", "/VirtualDesktopManager", "org.kde.KWin.VirtualDesktopManager.createDesktop",
                   str(n), f"Desktop {n + 1}")
            n += 1
        if n > DESKTOPS:
            # Trim extras that only carry a default "Desktop N" name (e.g. left by
            # an older AIWS that made 9). Desktops the user renamed are kept.
            lit = util.capture(["qdbus6", "--literal", "org.kde.KWin", "/VirtualDesktopManager",
                                "org.freedesktop.DBus.Properties.Get", "org.kde.KWin.VirtualDesktopManager",
                                "desktops"], timeout=5)
            for pos, did, name in re.findall(r'\(uss\) (\d+), "([^"]+)", "([^"]*)"', lit):
                if int(pos) >= DESKTOPS and re.fullmatch(r"Desktop \d+", name):
                    _qdbus("org.kde.KWin", "/VirtualDesktopManager",
                           "org.kde.KWin.VirtualDesktopManager.removeDesktop", did)
        _qdbus("org.kde.KWin", "/VirtualDesktopManager", "org.freedesktop.DBus.Properties.Set",
               "org.kde.KWin.VirtualDesktopManager", "rows", str(DESKTOP_ROWS))
    else:
        cur = _kread("kwinrc", ["Desktops"], "Number")
        if not cur.isdigit() or int(cur) < DESKTOPS:
            _kwrite("kwinrc", ["Desktops"], "Number", str(DESKTOPS))
        _kwrite("kwinrc", ["Desktops"], "Rows", str(DESKTOP_ROWS))
    _kwrite("kwinrc", ["Windows"], "RollOverDesktops", "true")
    done.append(f"{DESKTOPS} virtual desktops")
    _qdbus("org.kde.KWin", "/KWin", "reconfigure")
    return done


def _wait_for(kga: KGlobalAccel, actions: list[str], seconds: float = 8) -> None:
    end = time.time() + seconds
    while time.time() < end:
        have = kga.actions("kwin")
        if all(a in have for a in actions):
            return
        time.sleep(0.4)


def _bind_live(kga: KGlobalAccel, want: dict[tuple[str, str], list[str]], clear: list[tuple[str, str]],
               st: dict) -> int:
    touched = {tuple(t) for t in st.get("touched", [])}
    exact = set(clear)
    wanted_by_key: dict[int, tuple[str, str]] = {}
    for tgt, combos in want.items():
        for c in combos:
            wanted_by_key[qt_key(c)] = tgt
    # 1. free every key we want from whoever else holds it (remembering what it had,
    #    so `aiws keys reset` gives back exactly that, e.g. a user's or a widget's own key)
    before = st.setdefault("before", {})
    for key, tgt in wanted_by_key.items():
        for owner in kga.owners(key):
            if owner == tgt:
                continue
            cur = kga.keys(*owner) or []
            if owner not in want:
                before.setdefault("\x1f".join(owner), [list(k) for k in cur])
            kga.set(*owner, [k for k in cur if k[0] != key or any(k[1:])])
            touched.add(owner)
    # 2. Krohnkite actions that keep no key
    for tgt in clear:
        if tgt not in want:
            kga.set(*tgt, [])
            touched.add(tgt)
    # 3. our keys first, then whatever else the action had that nobody else wants
    n = 0
    for tgt, combos in want.items():
        if tgt[0].endswith(".desktop") and not kga.ensure_service(tgt[0]):
            continue
        cur = kga.keys(*tgt)
        if cur is None:
            continue
        ours = [qt_key(c) for c in combos]
        # Krohnkite's own defaults are i3-style and collide with Omarchy: drop them
        keep = [] if tgt in exact else [k for k in cur if not (k[0] in wanted_by_key and not any(k[1:]))]
        kga.set(*tgt, [(k, 0, 0, 0) for k in ours] + keep)
        touched.add(tgt)
        n += 1
    st["touched"] = sorted(list(t) for t in touched)
    return n


def _desktop_shortcuts(did: str, action: str) -> str:
    """X-KDE-Shortcuts of an app (or one of its [Desktop Action]s), tab-separated.
    kglobalaccel's own copies (share/kglobalaccel/) win over share/applications/."""
    ga = [d.parent / "kglobalaccel" / did for d in _app_dirs()]
    f = next((p for p in ga if p.is_file()), None) or _desktop_file(did)
    if not f:
        return ""
    want = "[Desktop Entry]" if action == "_launch" else f"[Desktop Action {action}]"
    section = ""
    for line in f.read_text(errors="replace").splitlines():
        if line.startswith("["):
            section = line.strip()
        elif section == want and line.startswith("X-KDE-Shortcuts="):
            return line.split("=", 1)[1].replace(",", "\t")
    return ""


def _bind_offline(want: dict[tuple[str, str], list[str]], clear: list[tuple[str, str]], st: dict) -> int:
    """No session bus: edit kglobalshortcutsrc (read at next login)."""
    rc = CFG / "kglobalshortcutsrc"
    text = rc.read_text() if rc.exists() else ""
    unesc = {"t": "\t", "n": "\n", "s": " ", "\\": "\\"}
    entries: dict[tuple[str, str], str] = {}
    group = ""
    for line in text.splitlines():
        if line.startswith("["):
            group = line.strip()[1:-1].replace("][", "\x00")
        elif "=" in line and group:
            k, v = line.split("=", 1)
            # KConfig escapes (\t between keys, \\ before kglobalaccel's own "\,")
            entries[(group, k)] = re.sub(r"\\(.)", lambda m: unesc.get(m.group(1), "\\" + m.group(1)), v)
    taken = {c.lower(): tgt for tgt, combos in want.items() for c in combos}
    touched = {tuple(t) for t in st.get("touched", [])}

    def where(comp: str) -> list[str]:
        return ["services", comp] if comp.endswith(".desktop") else [comp]

    for (grp, action), val in list(entries.items()):
        comp = grp.split("\x00")[-1] if grp.startswith("services\x00") else grp
        if grp.startswith("services\x00"):
            cur, rest = val, None
        else:
            parts = re.split(r"(?<!\\),", val)     # current,default,friendly ("\," inside)
            cur, rest = parts[0], parts[1:]
        keys = [k for k in cur.split("\t") if k and k != "none"]
        if not any(k.lower() in taken and taken[k.lower()] != (comp, action) for k in keys):
            continue
        keys = [k for k in keys if not (k.lower() in taken and taken[k.lower()] != (comp, action))]
        new = "\t".join(keys) or "none"
        _kwrite("kglobalshortcutsrc", where(comp), action, ",".join([new] + rest) if rest is not None else new)
        touched.add((comp, action))
    for tgt in clear:
        if tgt not in want:
            _kwrite("kglobalshortcutsrc", [tgt[0]], tgt[1], "none,none,")
            touched.add(tgt)
    for (comp, action), combos in want.items():
        if comp.endswith(".desktop"):
            old = [entries.get((f"services\x00{comp}", action)) or _desktop_shortcuts(comp, action)]
        else:
            old = re.split(r"(?<!\\),", entries.get((comp, action), "none,none,"))
        keep = [] if (comp, action) in clear else \
            [k for k in old[0].split("\t") if k and k != "none" and k.lower() not in taken]
        value = "\t".join(combos + keep)
        if not comp.endswith(".desktop"):
            value = ",".join([value] + (old[1:] or ["none", ""]))
        _kwrite("kglobalshortcutsrc", where(comp), action, value)
        touched.add((comp, action))
    st["touched"] = sorted(list(t) for t in touched)
    return len(want)


def configure_terminal() -> list[str]:
    done = []
    if shutil.which("kitty"):
        _kwrite("kdeglobals", ["General"], "TerminalApplication", "kitty")
        _kwrite("kdeglobals", ["General"], "TerminalService", "kitty.desktop")
        done.append("kitty is the KDE default terminal")
    if shutil.which("konsole"):
        konsole_shortcuts()
        done.append("Konsole pane keys")
    return done


_KONSOLE_UI = {
    # konsoleui.rc (main window / view manager)
    "konsoleui.rc": ("konsole", {
        "split-view-top-bottom": "Alt+Return; Ctrl+Shift+O", "split-view-left-right": "Alt+Shift+Return; Ctrl+Shift+E",
        "focus-view-left": "Ctrl+Alt+Left", "focus-view-right": "Ctrl+Alt+Right",
        "focus-view-above": "Ctrl+Alt+Up", "focus-view-below": "Ctrl+Alt+Down",
        "shrink-active-view": "Ctrl+Alt+Shift+Left; Ctrl+Alt+Shift+Up",
        "expand-active-view": "Ctrl+Alt+Shift+Right; Ctrl+Alt+Shift+Down",
        "toggle-maximize-current-view": "Ctrl+Alt+Z"}),
    # sessionui.rc (per terminal): closing the session closes the pane
    # (Ctrl+Shift+D is Konsole's own already: adding it here makes it ambiguous, so it stays out)
    "sessionui.rc": ("session", {"close-session": "Alt+Escape; Ctrl+Shift+W"}),
}


# what earlier AIWS releases wrote: still those, they are AIWS's and may be updated
_KONSOLE_UI_BEFORE = {
    "split-view-top-bottom": ("Alt+Return",), "split-view-left-right": ("Alt+Shift+Return",),
    "close-session": ("Alt+Escape; Ctrl+Shift+W", "Alt+Escape; Ctrl+Shift+D; Ctrl+Shift+W"),
}


def konsole_shortcuts() -> None:
    """Konsole split keys, written as kxmlgui ActionProperties. Konsole merges these files
    into its own full UI files (and drops our marker), so each action is set in place: when
    it has no shortcut yet, or still the one AIWS wrote - a key the user set stays."""
    d = DATA_HOME / "kxmlgui5" / "konsole"
    d.mkdir(parents=True, exist_ok=True)
    for fname, (gui, acts) in _KONSOLE_UI.items():
        f = d / fname
        if not f.exists():
            lines = "\n".join(f'  <Action name="{n}" shortcut="{s}"/>' for n, s in acts.items())
            f.write_text('<?xml version="1.0"?>\n<!DOCTYPE gui SYSTEM "kpartgui.dtd">\n'
                         f'<!-- AIWS: Omarchy pane keys (aiws keys apply) -->\n<gui name="{gui}" version="1">\n'
                         f' <ActionProperties scheme="Default">\n{lines}\n </ActionProperties>\n</gui>\n')
            continue
        text = f.read_text()
        props = re.search(r"<ActionProperties[^>]*>(.*?)</ActionProperties>", text, re.S)
        if not props:
            block = " <ActionProperties scheme=\"Default\">\n </ActionProperties>\n"
            text = text.replace("</gui>", block + "</gui>") if "</gui>" in text else text
            props = re.search(r"<ActionProperties[^>]*>(.*?)</ActionProperties>", text, re.S)
            if not props:
                continue
        body = props.group(1)
        for name, keys_ in acts.items():
            m = re.search(rf'<Action\s+name="{re.escape(name)}"\s+shortcut="([^"]*)"\s*/>', body)
            if m:
                if m.group(1) in (keys_, *_KONSOLE_UI_BEFORE.get(name, ())):
                    body = body.replace(m.group(0), f'<Action name="{name}" shortcut="{keys_}"/>')
            elif not re.search(rf'<Action\s+name="{re.escape(name)}"', body):
                body = body.rstrip(" ") + f'  <Action name="{name}" shortcut="{keys_}"/>\n '
        text = text[:props.start(1)] + body + text[props.end(1):]
        f.write_text(text)


def configure_console() -> list[str]:
    if console_backend() != "yakuake":
        return ["console: kitty drop-down (install yakuake for the native one)"]
    g = "yakuakerc"
    # An opaque profile of its own: nothing on the desktop shows through the console.
    # (yakuake's embedded Konsole reads its default profile from yakuakerc.)
    kd = DATA_HOME / "konsole"
    kd.mkdir(parents=True, exist_ok=True)
    scheme = kd / "AIWSGeeko.colorscheme"
    if scheme.exists():
        text = re.sub(r"^Opacity=.*$", "Opacity=1", scheme.read_text(), flags=re.M)
        text = re.sub(r"^Blur=.*$", "Blur=false", text, flags=re.M)
        (kd / "AIWSGeekoSolid.colorscheme").write_text(text.replace("Description=", "Description=Solid ", 1))
    base = kd / "AIWS.profile"
    prof = base.read_text() if base.exists() else "[General]\nParent=FALLBACK/\n"
    prof = re.sub(r"^Name=.*$", "Name=AIWS Console", prof, flags=re.M)
    if "Name=AIWS Console" not in prof:
        prof = prof.replace("[General]\n", "[General]\nName=AIWS Console\n", 1)
    if scheme.exists():
        prof = re.sub(r"^ColorScheme=.*$", "ColorScheme=AIWSGeekoSolid", prof, flags=re.M)
    # The first tab of each yakuake starts the default agent (console_shell), the rest a shell.
    cmd = f"{shutil.which('aiws') or 'aiws'} keys console-shell"
    prof = re.sub(r"^Command=.*$", f"Command={cmd}", prof, flags=re.M) if re.search(r"^Command=", prof, re.M) \
        else prof.replace("[General]\n", f"[General]\nCommand={cmd}\n", 1)
    (kd / "AIWS-Console.profile").write_text(prof)
    _kwrite(g, ["Desktop Entry"], "DefaultProfile", "AIWS-Console.profile")
    _kwrite(g, ["Dialogs"], "FirstRun", "false")
    _kwrite(g, ["Window"], "Height", str(settings.get("keys.console_height", 60)))
    _kwrite(g, ["Window"], "Width", "100")
    _kwrite(g, ["Window"], "KeepOpen", "true")
    _kwrite(g, ["Window"], "ShowSystrayIcon", "false")
    _kwrite(g, ["Window"], "ToggleToFocus", "true")
    _kwrite(g, ["Animation"], "Frames", "12")
    _kwrite(g, ["Notifications"], "ShowStartupNotification", "false")
    return ["yakuake drop-down console"]


def apply(*, with_hotkeys: bool = True, quiet: bool = False) -> list[str]:
    """Apply the Omarchy keyboard layer to the running KDE session (or its config)."""
    if desktop.current() != "kde":
        return [f"{desktop.current()}: the Omarchy key layer is for KDE Plasma (Hyprland has its own)"]
    done: list[str] = []
    if with_hotkeys and settings.get("desktop.hotkeys", True):
        desktop.install_hotkeys()
    tiling = tiling_enabled()
    done += configure_kwin(tiling)
    apps = resolve_apps()
    if shutil.which("kbuildsycoca6"):     # let kglobalaccel see new launchers now
        subprocess.call(["kbuildsycoca6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    want = desired(apps, tiling)
    clear = [("kwin", a) for a in KROHNKITE_ACTIONS] if tiling else []
    st = _state()
    kga = KGlobalAccel()
    if kga.ok:
        _wait_for(kga, ["AIWS Pop Window"] + (["KrohnkiteSetMaster"] if tiling else []))
        n = _bind_live(kga, want, clear, st)
        done.append(f"{n} shortcuts active now")
    else:
        n = _bind_offline(want, clear, st)
        done.append(f"{n} shortcuts written (active after next login)")
    st["tiling"] = tiling
    _save_state(st)
    done += configure_terminal()
    done += configure_console()
    missing = [k for k, v in apps.items() if not v and k != "tmux"]
    if missing:
        done.append(f"no app found for: {', '.join(missing)}")
    return done


def reset() -> list[str]:
    """Back to KDE's own shortcuts for everything AIWS changed."""
    st = _state()
    touched = [tuple(t) for t in st.get("touched", [])]
    before = st.get("before", {})
    kga = KGlobalAccel()
    for comp, action in touched:
        if kga.ok:
            prev = before.get(f"{comp}\x1f{action}")
            kga.set(comp, action, [tuple(k) for k in prev] if prev is not None else kga.defaults(comp, action))
        else:
            _kwrite("kglobalshortcutsrc", ["services", comp] if comp.endswith(".desktop") else [comp], action, None)
    _kwrite("kwinrc", ["Plugins"], f"{KROHNKITE}Enabled", "false")
    _kwrite("kwinrc", ["Plugins"], f"{KWIN_SCRIPT}Enabled", "false")
    _qdbus("org.kde.KWin", "/KWin", "reconfigure")
    for f in ("aiws-keys.desktop", "aiws-tmux.desktop"):
        p = desktop.APPS / f
        if p.exists() and "X-AIWS=true" in p.read_text():
            p.unlink()
    for fname in _KONSOLE_UI:
        p = DATA_HOME / "kxmlgui5" / "konsole" / fname
        if p.exists() and "AIWS" in p.read_text():
            p.unlink()
    STATE_FILE.unlink(missing_ok=True)
    return [f"{len(touched)} shortcuts back to KDE defaults", "auto-tiling off"]


# ---- the console (Super+`) -------------------------------------------------------

def _seed_command() -> str:
    from . import agents
    return "aiws agent run" if agents.default_id() else "aiws agent list"


def console() -> int:
    """Toggle the drop-down agent console. The first open starts the default agent."""
    if console_backend() == "yakuake":
        # Never call org.kde.yakuake before it is on the bus: the name is D-Bus activatable,
        # so a call would start a copy behind our back (one that skips seeding the agent).
        running = subprocess.call(["pgrep", "-u", str(os.getuid()), "-x", "yakuake"],
                                  stdout=subprocess.DEVNULL) == 0
        if running and _bus_has("org.kde.yakuake") and \
                _qdbus("org.kde.yakuake", "/yakuake/window", "org.kde.yakuake.toggleWindowState") is not None:
            return 0
        if not running:   # its first terminal seeds the agent itself (console_shell)
            subprocess.Popen(["yakuake"], start_new_session=True, env=util.desktop_env(), stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        end = time.time() + 10
        while time.time() < end:
            shown = None
            if _bus_has("org.kde.yakuake"):
                shown = _qdbus("org.kde.yakuake", "/yakuake/MainWindow_1", "org.freedesktop.DBus.Properties.Get",
                               "org.qtproject.Qt.QWidget", "visible", timeout=2)
            if shown is not None:
                # yakuake usually drops down by itself on its first start; open it only if not
                if shown != "true":
                    time.sleep(0.3)
                    _qdbus("org.kde.yakuake", "/yakuake/window", "org.kde.yakuake.toggleWindowState")
                return 0
            time.sleep(0.25)
        util.die("yakuake did not start")
    # kitty fallback: the aiws-keys KWin script pins class aiws-console to the top, 60% high
    if subprocess.call(["pgrep", "-u", str(os.getuid()), "-f", "kitty .*--class[ =]aiws-console( |$)"],
                       stdout=subprocess.DEVNULL) == 0:
        return _kwin_eval("""
const w = workspace.windowList().find(w => String(w.resourceClass) === "aiws-console");
if (w) { if (w.minimized || workspace.activeWindow !== w) { w.minimized = false; workspace.activeWindow = w; }
         else { w.minimized = true; } }""")
    from . import agents
    login = os.environ.get("SHELL", "/bin/bash")
    argv = ["kitty", "--class", "aiws-console", "--title", "AIWS Console", "-o", "background_opacity=1.0",
            "--directory", agents._start_dir(), "sh", "-c", f"{_seed_command()}; exec {login} -l"]
    subprocess.Popen(argv, start_new_session=True, env=util.desktop_env(), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return 0


def console_shell() -> int:
    """The console profile's command: the first terminal of each yakuake runs the
    default agent (then a shell), every later tab is just a shell."""
    login = os.environ.get("SHELL") or "/bin/bash"
    rt = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp")
    marker = rt / f"aiws-console-{os.getppid()}"
    if marker.exists():
        os.execvp(login, [login, "-l"])
    try:
        for old in rt.glob("aiws-console-*"):          # markers of yakuakes that are gone
            if not Path(f"/proc/{old.name.rsplit('-', 1)[-1]}").exists():
                old.unlink(missing_ok=True)
        marker.touch()
        from . import agents
        os.chdir(agents._start_dir())
    except OSError:
        pass
    from . import shared
    if shared.enabled():          # the same console (and running agent) on both desktops
        return shared.attach("console", f"{_seed_command()}; exec {shlex.quote(login)} -l")
    os.execvp(login, [login, "-l", "-c", f"{_seed_command()}; exec {shlex.quote(login)} -l"])
    return 0


def _kwin_eval(js: str) -> int:
    """Run a one-off KWin script (the Wayland way to poke at a window)."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    f = paths.STATE / "kwin-oneshot.js"
    f.write_text(js)
    name = "aiws-oneshot"
    _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)
    sid = _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", str(f), name)
    if not sid or not sid.lstrip("-").isdigit() or int(sid) < 0:
        return 1
    _qdbus("org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script.run")
    _qdbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name)
    return 0


# ---- the cheat sheet -------------------------------------------------------------

GROUP_ORDER = ["Apps", "System", "Windows", "Tiling", "Workspaces", "AIWS", "Terminal panes", "AIWS Shell"]

# Cheat-sheet rows that stand for several bindings (target action -> row, None = folded away)
_ARROWS = ("Left", "Right", "Up", "Down")
SHEET_ROWS: dict[str, tuple[str, str] | None] = {
    "Switch Window Left": ("Super + Arrows", "Focus the window in that direction"),
    **{f"Switch Window {d}": None for d in _ARROWS[1:]},
    "Window One Screen to the Left": ("Super + Shift + Ctrl + Left/Right", "Move window to the next monitor"),
    "Window One Screen to the Right": None,
    "KrohnkiteShiftLeft": ("Super + Shift + Arrows", "Swap window in that direction"),
    **{f"KrohnkiteShift{d}": None for d in _ARROWS[1:]},
    "Window Quick Tile Left": ("Super + Shift + Arrows", "Tile window to that half"),
    **{f"Window Quick Tile {d}": None for d in ("Right", "Top", "Bottom")},
    "KrohnkiteShrinkWidth": ("Super + - / =", "Narrower / wider"),
    "KrohnkitegrowWidth": None,
    "KrohnkiteShrinkHeight": ("Super + Shift + - / =", "Shorter / taller"),
    "KrohnkiteGrowHeight": None,
    "Window Shrink Horizontal": ("Super + - / =", "Narrower / wider"),
    "Window Grow Horizontal": None,
    "Window Shrink Vertical": ("Super + Shift + - / =", "Shorter / taller"),
    "Window Grow Vertical": None,
}


def sheet(width: int | None = None) -> str:
    G, T, D, B, R = util.GREEN, util.TEAL, util.DIM, util.BOLD, util.RESET
    width = width or shutil.get_terminal_size((120, 40)).columns
    tiling = _state().get("tiling", tiling_enabled())
    rows: dict[str, list[tuple[str, str]]] = {g: [] for g in GROUP_ORDER}
    seen_ws = False
    for b in active_bindings(tiling):
        if b.group == "Workspaces" and b.target and b.target[1].startswith(("Switch to Desktop", "AIWS Window",
                                                                              "Window to Desktop")):
            if not seen_ws:
                seen_ws = True
                rows["Workspaces"] += [("Super + 1…9", "Go to desktop 1-9"),
                                       ("Super + Shift + 1…9", "Move window there (and follow)"),
                                       ("Super + Shift + Alt + 1…9", "Move window there silently")]
            continue
        if b.target and len(b.target) > 1 and b.target[1] in SHEET_ROWS:
            row = SHEET_ROWS[b.target[1]]
            if row:
                rows[b.group].append(row)
            continue
        rows[b.group].append((" / ".join(pretty(k) for k in b.keys), b.what))
    for combo, label, _did in aiws_hotkeys():
        rows["AIWS"].append((pretty(combo), label))
    blocks = []
    for g in GROUP_ORDER:
        if not rows[g]:
            continue
        kw = max(len(k) for k, _ in rows[g])
        lines = [f"{T}{B}{g}{R}"] + [f"  {G}{k:<{kw}}{R}  {w}" for k, w in rows[g]]
        blocks.append(lines)
    title = f"{G}{B}AIWS keybindings{R} {D}· Omarchy's keys on KDE Plasma · "
    title += ("auto-tiling on (Krohnkite)" if tiling else "KWin tiling") + f" · aiws keys apply|reset{R}"
    plain = lambda s: re.sub(r"\033\[[0-9;]*m", "", s)  # noqa: E731
    # two columns, balanced by height, when the terminal is wide enough
    total = sum(len(b) + 1 for b in blocks)
    left, right, h = [], [], 0
    for blk in blocks:
        (left if h < total / 2 else right).append(blk)
        h += len(blk) + 1
    L = [ln for blk in left for ln in blk + [""]]
    Rr = [ln for blk in right for ln in blk + [""]]
    colw = max(len(plain(ln)) for ln in L) + 4
    if right and colw + max(len(plain(ln)) for ln in Rr) <= width:
        out = []
        for i in range(max(len(L), len(Rr))):
            a = L[i] if i < len(L) else ""
            out.append(a + " " * (colw - len(plain(a))) + (Rr[i] if i < len(Rr) else ""))
        body = "\n".join(out).rstrip()
    else:
        body = "\n\n".join("\n".join(b) for b in blocks)
    return f"{title}\n\n{body}\n"


def list_keys(wait: bool = False) -> int:
    print(sheet())
    if wait and sys.stdin.isatty():
        print(f"{util.DIM}any key closes{util.RESET}", end="", flush=True)
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return 0


def show() -> int:
    """Super+K: the cheat sheet in a floating kitty window (pressing it again closes it)."""
    pat = "kitty .*--class[ =]aiws-keys( |$)"
    if subprocess.call(["pkill", "-u", str(os.getuid()), "-f", pat], stdout=subprocess.DEVNULL) == 0:
        return 0
    if shutil.which("kitty"):
        argv = ["kitty", "--class", "aiws-keys", "--title", "AIWS Keybindings", "-o", "background_opacity=1.0",
                "-o", "font_size=10", "-o", "remember_window_size=no", "-o", "initial_window_width=172c",
                "-o", "initial_window_height=46c", "aiws", "keys", "list", "--wait"]
    else:
        argv = desktop.terminal_argv(["aiws", "keys", "list", "--wait"], title="AIWS Keybindings", app_id="aiws-keys")
    subprocess.Popen(argv, start_new_session=True, env=util.desktop_env(), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
    return 0


def main(args: list[str]) -> int:
    sub = args[0] if args else "list"
    if sub == "apply":
        for item in apply():
            util.say(item)
        return 0
    if sub == "reset":
        for item in reset():
            util.say(item)
        return 0
    if sub in ("list", "ls"):
        return list_keys(wait="--wait" in args)
    if sub == "show":
        return show()
    if sub == "console":
        return console()
    if sub == "console-shell":
        return console_shell()
    util.die("aiws keys apply | list | reset | show")

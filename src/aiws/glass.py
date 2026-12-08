"""Glass: the Windows Vista / 7 "Aero" look for KDE Plasma, on or off.

Like Aero, the window frame is glass and the content stays solid (readable):

  title bars   see-through + blurred: an "AIWS Glass" colour scheme made from
               the current one (Breeze Dark), with translucent Header / title
               bar colours, which Breeze's own window decoration draws as glass
  menus        translucent + blurred (Breeze application style)
  taskbar      translucent panels
  blur         KWin's blur effect on (it stays off by itself on weak or
               software graphics)
  terminals    kitty, Konsole and the AIWS desk see-through with blur

Settings: theme.glass (off by default), theme.glass_opacity (title bars,
0.35-0.95), theme.glass_terminal_opacity. Everything it changes is recorded
in settings theme.glass_saved first, and `off` puts exactly that back.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import paths, settings

SCHEME = "AIWSGlass"
UNSET = "__aiws_unset__"
SCHEME_DIRS = (paths.USER_HOME / ".local" / "share" / "color-schemes", Path("/usr/share/color-schemes"))


def enabled() -> bool:
    return bool(settings.get("theme.glass", False))


def frame_opacity() -> float:
    return min(0.95, max(0.35, float(settings.get("theme.glass_opacity", 0.75) or 0.75)))


def terminal_opacity() -> float:
    return min(1.0, max(0.5, float(settings.get("theme.glass_terminal_opacity", 0.80) or 0.80)))


def terminal_opacity_or(default: float) -> float:
    """What terminals should use: the glass value while glass is on."""
    return min(float(default), terminal_opacity()) if enabled() else float(default)


# ---- colour scheme -------------------------------------------------------------

def _find_scheme(name: str) -> Path | None:
    for d in SCHEME_DIRS:
        f = d / f"{name}.colors"
        if f.is_file():
            return f
    return None


def glass_scheme(base_text: str, alpha: float) -> str:
    """The base scheme with translucent title bar colours (pure; unit-tested)."""
    a = max(0, min(255, round(alpha * 255)))
    out, group = [], ""
    for line in base_text.splitlines():
        m = re.match(r"^\[(.+)\]\s*$", line)
        if m:
            group = m.group(1)
            out.append(line)
            continue
        k, sep, v = line.partition("=")
        if sep and (
            (group in ("Colors:Header", "Colors:Header][Inactive") and k in ("BackgroundNormal", "BackgroundAlternate"))
            or (group == "WM" and k in ("activeBackground", "inactiveBackground"))
        ):
            rgb = [x.strip() for x in v.split(",")][:3]
            if len(rgb) == 3 and all(x.isdigit() for x in rgb):
                line = f"{k}={','.join(rgb)},{a}"
        elif sep and group == "General" and k == "Name":
            line = "Name=AIWS Glass"
        elif sep and group == "General" and k == "ColorScheme":
            line = f"ColorScheme={SCHEME}"
        out.append(line)
    text = "\n".join(out) + "\n"
    if "[General]" not in text:
        text = f"[General]\nColorScheme={SCHEME}\nName=AIWS Glass\n\n" + text
    return text


# ---- KDE config helpers --------------------------------------------------------

def _read(file: str, group: list[str], key: str) -> str | None:
    q = shutil.which("kreadconfig6")
    if not q:
        return None
    args = [q, "--file", file]
    for g in group:
        args += ["--group", g]
    out = subprocess.run(args + ["--key", key, "--default", UNSET], capture_output=True, text=True).stdout.strip()
    return None if out == UNSET else out


def _write(file: str, group: list[str], key: str, value: str | None) -> None:
    w = shutil.which("kwriteconfig6")
    if not w:
        return
    args = [w, "--file", file]
    for g in group:
        args += ["--group", g]
    if value is None:
        subprocess.call(args + ["--key", key, "--delete"])
    else:
        subprocess.call(args + ["--key", key, value])


DECO_GROUP = ["org.kde.kdecoration2"]
DECO_KEYS = ("library", "theme", "BorderSize", "BorderSizeAuto")


def tint() -> str:
    """Glass colour (Win7's "colour" setting): theme.glass_color, default the AIWS teal-green."""
    c = str(settings.get("theme.glass_color", "") or "")
    return c if re.fullmatch(r"#[0-9a-fA-F]{6}", c) else "#1f5c4a"


def frame_alpha() -> float:
    """Frame glass opacity: Win7's "colour intensity". Lower = clearer glass."""
    return min(0.85, max(0.15, float(settings.get("theme.glass_frame_alpha", 0.30) or 0.30)))


def install_frames() -> str | None:
    """Write the AIWS Glass Aurorae theme (window frames) for this user; returns the
    decoration library to use, or None when Aurorae is not installed."""
    libs = ("org.kde.kwin.aurorae.v2", "org.kde.kwin.aurorae")
    found = [lib for lib in libs if any(Path(d, "qt6/plugins/org.kde.kdecoration3", lib + ".so").exists()
                                        for d in ("/usr/lib64", "/usr/lib"))]
    if not found:
        return None
    from . import aero
    aero.write_theme(paths.USER_HOME / ".local" / "share" / "aurorae" / "themes", tint(), frame_alpha())
    return found[0]


# (file, group, key, glass value)
KDE_KEYS = [
    ("kwinrc", ["Plugins"], "blurEnabled", "true"),
    ("kwinrc", ["Plugins"], "contrastEnabled", "true"),
    ("kwinrc", ["Effect-blur"], "BlurStrength", "3"),     # gentle, like Aero: shapes stay recognisable
    ("kwinrc", ["Effect-blur"], "NoiseStrength", "0"),
    ("breezerc", ["Style"], "MenuOpacity", "72"),
]

PANEL_SCRIPT = r"""
var want = %s, out = {};
panels().forEach(function (p) {
    out[p.id] = String(p.opacity);
    if (want === null) return;
    var w = (typeof want === "string") ? want : (want[p.id] || "adaptive");
    p.opacity = w;
});
print(JSON.stringify(out));
"""


def _panels(want) -> dict:
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if not q:
        return {}
    r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                        PANEL_SCRIPT % json.dumps(want)], capture_output=True, text=True, timeout=20)
    line = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "{}")
    try:
        return json.loads(line)
    except ValueError:
        return {}


def _kwin_reconfigure() -> None:
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q:
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for eff in ("blur", "contrast"):
            subprocess.call([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.loadEffect", eff],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _base_scheme() -> str:
    s = str(settings.get("theme.kde_colors", "BreezeDark") or "BreezeDark")
    return "BreezeDark" if s == SCHEME else s


def apply_kde(on: bool) -> list[str]:
    done: list[str] = []
    saved = settings.get("theme.glass_saved") or {}
    if on:
        if not saved:   # record what was there before the first switch-on
            saved = {"keys": {f"{f}|{'/'.join(g)}|{k}": _read(f, g, k) for f, g, k, _ in KDE_KEYS},
                     "panels": _panels(None),
                     "deco": {k: _read("kwinrc", DECO_GROUP, k) for k in DECO_KEYS}}
            settings.set("theme.glass_saved", saved)
        if "deco" not in saved:   # glass turned on by an older AIWS: record the frames now
            cur = {k: _read("kwinrc", DECO_GROUP, k) for k in DECO_KEYS}
            if cur.get("theme") != "__aurorae__svg__AIWSGlass":
                saved["deco"] = cur
                settings.set("theme.glass_saved", saved)
        lib = install_frames()
        if lib:
            _write("kwinrc", DECO_GROUP, "library", lib)
            _write("kwinrc", DECO_GROUP, "theme", "__aurorae__svg__AIWSGlass")
            # Aurorae caps borders by the user's border size: Large = Aero's thick glass frame
            _write("kwinrc", DECO_GROUP, "BorderSize", "Large")
            _write("kwinrc", DECO_GROUP, "BorderSizeAuto", "false")
            done.append("glass window frames (frosted, glossy, AIWS Glass)")
        base = _find_scheme(_base_scheme())
        if base and shutil.which("plasma-apply-colorscheme"):
            d = SCHEME_DIRS[0]
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{SCHEME}.colors").write_text(glass_scheme(base.read_text(), frame_opacity()))
            # plasma-apply-colorscheme ignores re-applying the current name: bounce
            subprocess.call(["plasma-apply-colorscheme", _base_scheme()], stdout=subprocess.DEVNULL)
            subprocess.call(["plasma-apply-colorscheme", SCHEME], stdout=subprocess.DEVNULL)
            done.append("glass title bars (AIWS Glass colours)")
        for f, g, k, v in KDE_KEYS:
            _write(f, g, k, v)
        done.append("blur on, translucent menus")
        _panels("translucent")
        done.append("translucent taskbar")
    else:
        if shutil.which("plasma-apply-colorscheme"):
            subprocess.call(["plasma-apply-colorscheme", _base_scheme()], stdout=subprocess.DEVNULL)
            done.append(f"solid title bars ({_base_scheme()})")
        keys = saved.get("keys", {})
        for f, g, k, _ in KDE_KEYS:
            _write(f, g, k, keys.get(f"{f}|{'/'.join(g)}|{k}"))
        if saved.get("panels"):
            _panels(saved["panels"])
        if "deco" in saved:
            for k in DECO_KEYS:   # a key that was unset before is removed again
                _write("kwinrc", DECO_GROUP, k, saved["deco"].get(k))
            done.append("window frames as before")
        done.append("menus, blur and taskbar as before")
        settings.set("theme.glass_saved", {})
    _kwin_reconfigure()
    return done


def set_glass(on: bool) -> list[str]:
    """Switch glass on or off everywhere AIWS themes (desktop, terminals, desk)."""
    from . import desktop, theme
    settings.set("theme.glass", bool(on))
    done: list[str] = []
    if desktop.current() == "kde":
        done += apply_kde(on)
    else:
        done.append(f"glass window frames are for KDE Plasma (this is {desktop.current() or 'unknown'}); "
                    "terminals follow")
    done += theme.apply(["terminals"])
    try:
        from . import desk
        if desk.running().get("shell"):
            desk.restart()
            done.append("desk restarted")
    except Exception:  # noqa: BLE001 - the desk is optional
        pass
    return done

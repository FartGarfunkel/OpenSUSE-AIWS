"""Glass: your original openSUSE look (Breeze, Breeze Dark), made of frosted glass.

Nothing is restyled: same Breeze window frames, same Breeze application style,
same file manager. Only the material changes:

  windows      see-through (90 % the window you use, 80 % the others) by the
               aiws-glass KWin script; fully solid when fullscreen (games,
               video) and for media / creative / 3D apps and the AIWS desk
  frost        Better Blur DX (package kwin6-effect-better-blur-dx from the AIWS
               repo) blurs what is behind every window, title bar, menu and the
               taskbar, so text stays readable; without it KWin's own blur does
               menus, the taskbar and terminals and windows are see-through only
  title bars   an "AIWS Glass" copy of the colour scheme (Breeze Dark) with
               translucent title bar / header colours
  menus        translucent (Breeze application style menu opacity)
  taskbar      translucent panels
  terminals    kitty, Konsole, foot... see-through, the desk too (desktop.desk_glass)

Settings: theme.glass (ON by default: the AIWS look), theme.glass_active / theme.glass_inactive
(window opacity, percent), theme.glass_blur (blur strength), theme.glass_opacity
(title bars), theme.glass_terminal_opacity. Everything it changes is recorded in
settings theme.glass_saved first, and `off` puts exactly that back.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import paths, settings

SCHEME = "AIWSGlass"
UNSET = "__aiws_unset__"
SCHEME_DIRS = (paths.USER_HOME / ".local" / "share" / "color-schemes", Path("/usr/share/color-schemes"))
GLASS_SCRIPT = "aiws-glass"
BETTER_BLUR = "better_blur_dx"
DECO_GROUP = ["org.kde.kdecoration2"]
DECO_KEYS = ("library", "theme", "BorderSize", "BorderSizeAuto")


def enabled() -> bool:
    """Glass is the openSUSE Plasma desktop's look; AIWS Retro is solid and sharp unless
    its own see-through windows are on (aiws retro glass on)."""
    from . import retro
    if retro.active():
        return retro.glass()
    return bool(settings.get("theme.glass", True))


def plasma_enabled() -> bool:
    """openSUSE Plasma's Glass (its colour scheme, panels, KWin keys); never while the
    retro look is in place - AIWS Retro's see-through windows are its own look keys."""
    from . import retro
    return bool(settings.get("theme.glass", True)) and not retro.active()


def frame_opacity() -> float:
    return min(0.95, max(0.35, float(settings.get("theme.glass_opacity", 0.80) or 0.80)))


# The panel colours the AIWS TUIs paint (tui/monitor.py BG, SURFACE). kitty renders
# cells in these colours translucent too (transparent_background_colors), so the
# monitor / Core / Strata panes show the Glass like a shell does.
TUI_BACKGROUNDS = ("#0d1117", "#161b22")


def software_rendering() -> bool:
    """KWin composites on the CPU (llvmpipe / softpipe / QPainter): a VM without 3D, or
    no GPU driver. Blur is then CPU work, so the costliest part of Glass (the always
    redrawing, full-screen desk blurred) is left out."""
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if not q:
        return False
    try:
        out = subprocess.run([q, "org.kde.KWin", "/KWin", "org.kde.KWin.supportInformation"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    if re.search(r"^Compositing Type: QPainter", out, re.M):
        return True
    m = re.search(r"^OpenGL renderer string: (.+)$", out, re.M)
    return bool(m and re.search(r"llvmpipe|softpipe|lavapipe|software rasterizer|swrast", m.group(1), re.I))


def kitty_tui_glass(opacity: float) -> str:
    """kitty transparent_background_colors value for the AIWS TUI panels ('' when solid)."""
    return " ".join(f"{c}@{opacity:g}" for c in TUI_BACKGROUNDS) if opacity < 1 else ""


def terminal_opacity() -> float:
    return min(1.0, max(0.5, float(settings.get("theme.glass_terminal_opacity", 0.80) or 0.80)))


def terminal_opacity_or(default: float) -> float:
    """What terminals should use: the glass value while glass is on."""
    return min(float(default), terminal_opacity()) if enabled() else float(default)


def window_opacity() -> tuple[int, int]:
    a = int(settings.get("theme.glass_active", 90) or 90)
    i = int(settings.get("theme.glass_inactive", 80) or 80)
    return min(100, max(30, a)), min(100, max(30, i))


def better_blur_installed() -> bool:
    return any(Path(d, "qt6/plugins/kwin/effects/plugins", BETTER_BLUR + ".so").exists()
               for d in ("/usr/lib64", "/usr/lib"))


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


def _qdbus() -> str | None:
    return shutil.which("qdbus6") or shutil.which("qdbus")


def _kwin_run(js: str) -> None:
    """Run a one-off KWin script in the live session."""
    q = _qdbus()
    if not q:
        return
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js)
        path = f.name
    name = "aiws-oneshot"
    for args in (["unloadScript", name], ["loadScript", path, name], ["start"]):
        subprocess.call([q, "org.kde.KWin", "/Scripting", f"org.kde.kwin.Scripting.{args[0]}", *args[1:]],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    import time
    time.sleep(0.5)
    subprocess.call([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    Path(path).unlink(missing_ok=True)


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
    q = _qdbus()
    if not q:
        return {}
    r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                        PANEL_SCRIPT % json.dumps(want)], capture_output=True, text=True, timeout=20)
    line = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "{}")
    try:
        return json.loads(line)
    except ValueError:
        return {}


def _kwin_reconfigure(load: tuple[str, ...] = (), unload: tuple[str, ...] = ()) -> None:
    q = _qdbus()
    if not q:
        return
    for eff in unload:
        subprocess.call([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.unloadEffect", eff],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for eff in load:
        subprocess.call([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.loadEffect", eff],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _base_scheme() -> str:
    s = str(settings.get("theme.kde_colors", "BreezeDark") or "BreezeDark")
    return "BreezeDark" if s == SCHEME else s


def _install_glass_script() -> None:
    src = paths.DATA / "kwin" / GLASS_SCRIPT
    if (Path("/usr/share/kwin/scripts") / GLASS_SCRIPT).exists() or not shutil.which("kpackagetool6"):
        return
    if subprocess.call(["kpackagetool6", "--type=KWin/Script", "-u", str(src)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
        subprocess.call(["kpackagetool6", "--type=KWin/Script", "-i", str(src)],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# (file, group, key, glass value): recorded before the first switch-on, restored by off
def kde_keys(frost: bool) -> list[tuple[str, list[str], str, str]]:
    a, i = window_opacity()
    blur = str(min(15, max(1, int(settings.get("theme.glass_blur", 6) or 6))))
    keys = [
        ("kwinrc", ["Plugins"], "contrastEnabled", "true"),
        ("kwinrc", ["Plugins"], f"{GLASS_SCRIPT}Enabled", "true"),
        ("kwinrc", [f"Script-{GLASS_SCRIPT}"], "activeOpacity", str(a)),
        ("kwinrc", [f"Script-{GLASS_SCRIPT}"], "inactiveOpacity", str(i)),
        ("breezerc", ["Style"], "MenuOpacity", "72"),
    ]
    if frost:
        g = ["Effect-better-blur-dx"]
        keys += [
            ("kwinrc", ["Plugins"], "blurEnabled", "false"),          # Better Blur replaces it
            ("kwinrc", ["Plugins"], f"{BETTER_BLUR}Enabled", "true"),
            ("kwinrc", g, "BlurMatching", "false"),
            ("kwinrc", g, "BlurNonMatching", "true"),                  # every window ...
            # ... but the desk, and Omarchy's shell hosting plugins on the Plasma bar (aiws plugins):
            # its bar is a clear strip laid over the panel, and blurred it blurred the panel away
            ("kwinrc", g, "WindowClasses", "aiws-desktop-shell\naiws-hud\nquickshell"),
            ("kwinrc", g, "BlurDecorations", "true"),
            ("kwinrc", g, "BlurMenus", "true"),
            ("kwinrc", g, "BlurDocks", "true"),
            ("kwinrc", g, "BlurStrength", blur),
            ("kwinrc", g, "NoiseStrength", "0"),
        ]
    else:
        keys += [("kwinrc", ["Plugins"], "blurEnabled", "true"),
                 ("kwinrc", ["Effect-blur"], "BlurStrength", blur),
                 ("kwinrc", ["Effect-blur"], "NoiseStrength", "0")]
    return keys


def _key_id(f: str, g: list[str], k: str) -> str:
    return f"{f}|{'/'.join(g)}|{k}"


def apply_kde(on: bool) -> list[str]:
    done: list[str] = []
    saved = settings.get("theme.glass_saved") or {}
    frost = better_blur_installed()
    if on:
        keys = kde_keys(frost)
        rec = saved.setdefault("keys", {})
        for f, g, k, _ in keys:          # record anything not recorded yet (also after upgrades)
            rec.setdefault(_key_id(f, g, k), _read(f, g, k))
        if "panels" not in saved:
            saved["panels"] = _panels(None)
        settings.set("theme.glass_saved", saved)
        _undo_older_glass(saved, done)
        base = _find_scheme(_base_scheme())
        if base and shutil.which("plasma-apply-colorscheme"):
            d = SCHEME_DIRS[0]
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{SCHEME}.colors").write_text(glass_scheme(base.read_text(), frame_opacity()))
            # plasma-apply-colorscheme ignores re-applying the current name: bounce
            subprocess.call(["plasma-apply-colorscheme", _base_scheme()], stdout=subprocess.DEVNULL)
            subprocess.call(["plasma-apply-colorscheme", SCHEME], stdout=subprocess.DEVNULL)
            done.append("see-through title bars (Breeze Dark, AIWS Glass colours)")
        _install_glass_script()
        for f, g, k, v in keys:
            _write(f, g, k, v)
        a, i = window_opacity()
        done.append(f"see-through windows ({a}% active, {i}% others; solid when fullscreen and for media apps)")
        done.append("frosted blur behind windows, title bars, menus and the taskbar" if frost else
                    "blur on menus and the taskbar (frosted windows need kwin6-effect-better-blur-dx)")
        _panels("translucent")
        done.append("translucent menus and taskbar")
        settings.set("theme.glass_frost", frost)
        q = _qdbus()
        if q:   # (re)start the glass script so new opacities apply now
            subprocess.call([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", GLASS_SCRIPT],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _kwin_reconfigure(load=(BETTER_BLUR,) if frost else ("blur", "contrast"), unload=("blur",) if frost else ())
    else:
        if shutil.which("plasma-apply-colorscheme"):
            subprocess.call(["plasma-apply-colorscheme", _base_scheme()], stdout=subprocess.DEVNULL)
            done.append(f"solid title bars ({_base_scheme()})")
        rec = saved.get("keys", {})
        for f, g, k, _ in kde_keys(True) + kde_keys(False):
            if _key_id(f, g, k) in rec:
                _write(f, g, k, rec[_key_id(f, g, k)])
        if saved.get("panels"):
            _panels(saved["panels"])
        _undo_older_glass(saved, done)
        _kwin_reconfigure(load=("blur",) if (rec.get(_key_id("kwinrc", ["Plugins"], "blurEnabled")) or "true")
                          != "false" else (), unload=(BETTER_BLUR,))
        _kwin_run("workspace.windowList().forEach(function (w) { if (w.opacity < 1) w.opacity = 1.0; });")
        done.append("windows, menus, blur and taskbar as before")
        settings.set("theme.glass_saved", {})
    return done


def _undo_older_glass(saved: dict, done: list[str]) -> None:
    """Earlier AIWS builds tried other window frames / app styles for glass:
    put the user's own back (once)."""
    deco = saved.pop("deco", None)
    if deco is not None and _read("kwinrc", DECO_GROUP, "theme") == "__aurorae__svg__AIWSGlass":
        for k in DECO_KEYS:
            _write("kwinrc", DECO_GROUP, k, deco.get(k))
        done.append("original Breeze window frames")
    if "style" in saved:
        style, kv = saved.pop("style"), saved.pop("kvantum", None)
        if _read("kdeglobals", ["KDE"], "widgetStyle") in ("kvantum", "kvantum-dark"):
            _write("kdeglobals", ["KDE"], "widgetStyle", style)
            f = paths.USER_HOME / ".config" / "Kvantum" / "kvantum.kvconfig"
            if f.exists():
                text = re.sub(r"^theme=AIWSGlass\n?", f"theme={kv}\n" if kv else "", f.read_text(), flags=re.M)
                f.write_text(text)
            done.append("original Breeze application style")
    settings.set("theme.glass_saved", saved)


def sync() -> list[str]:
    """Every login: if the frosted effect became available or was set aside (KWin
    updated, effect being rebuilt by aiws-better-blur), re-apply Glass to match."""
    if not plasma_enabled():
        return []
    from . import desktop
    if desktop.current() != "kde":
        return []
    frost = better_blur_installed()
    if settings.get("theme.glass_frost") == frost and _read("kwinrc", ["Plugins"], f"{GLASS_SCRIPT}Enabled") == "true":
        return []
    settings.set("theme.glass_frost", frost)
    return apply_kde(True)


def set_glass(on: bool) -> list[str]:
    """Switch glass on or off everywhere AIWS themes (desktop, terminals)."""
    from . import desktop, retro, theme
    if retro.active():           # AIWS Retro's own see-through windows
        return retro.set_glass(on)
    settings.set("theme.glass", bool(on))
    done: list[str] = []
    if desktop.current() == "kde":
        done += apply_kde(on)
    else:
        done.append(f"glass windows are for KDE Plasma (this is {desktop.current() or 'unknown'}); terminals follow")
    done += theme.apply(["terminals"])
    try:
        from . import desk
        if desk.refresh_if_running():
            done.append("desk (restarted with the new look)")
    except Exception:  # noqa: BLE001 - the desk keep-alive brings it back anyway
        pass
    return done

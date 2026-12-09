"""AIWS Retro: the retro desktop, an 80s/90s phosphor terminal workstation.

Its own desktop environment, built on KDE Plasma the way Plasma Mobile and Plasma
Bigscreen are: KWin, plasmashell, KDE Frameworks and every app underneath (so
everything works and updates like Plasma), with its own

  session        "AIWS Retro" at the login screen (startaiws-retro)
  shell          org.opensuse.aiws.retro: the desktop, the bar, the ☰ APPS launcher,
                 text task buttons, the 2 x 2 desktops grid, MEM / OK / clock readouts;
                 its own panel layout file (plasma-org.opensuse.aiws.retro-appletsrc)
  look           phosphor colours (green, amber, white or any colour), the terminal
                 font everywhere, outlined window frames with _ □ X, square outlined
                 popups, an optional subtle CRT

Your openSUSE Plasma desktop is not touched: both share one account, so the look
each one keeps is swapped before KWin starts (aiws-desktop.sh, `aiws retro env`),
like Plasma Mobile's envmanager. Changes you make in either one stay with it.

  aiws retro                       status
  aiws retro on | off              AIWS Retro (or openSUSE Plasma) as your desktop:
                                   log out and straight back in (--yes: no question)
  aiws retro color green|amber|white|#rrggbb|r,g,b
  aiws retro crt 0..100            scanlines and glow (0 = off)
  aiws retro env retro|plasma      (login) the look of the desktop that is starting
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import paths, retro_art as art, settings, util

SESSION_FILE = "aiws-retro.desktop"
SHELL = "org.opensuse.aiws.retro"
STATE_DIR = paths.STATE / "retro"
ACTIVE = STATE_DIR / "active"            # "retro" | "plasma": whose look is in place
PROFILES = STATE_DIR / "profiles.json"   # {"plasma": {...}, "retro_user": {...}}
ART_STAMP = STATE_DIR / "art.json"
ART_VERSION = 5
BREEZE_ICONS = Path("/usr/share/icons/breeze-dark")
SCHEME = "AIWSRetro"
LNF = "org.opensuse.aiws.retro.desktop"
PLASMA_STYLE = "aiws-retro"
CFG = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config"))
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share"))
UNSET = "__aiws_unset__"


# ---- settings ------------------------------------------------------------------

def tint() -> str:
    try:
        return art.norm(settings.get("retro.color", art.DEFAULT_TINT) or art.DEFAULT_TINT)
    except ValueError:
        return art.DEFAULT_TINT


def crt() -> int:
    try:
        return max(0, min(100, int(settings.get("retro.crt", 40))))
    except (TypeError, ValueError):
        return 40


def font() -> str:
    return str(settings.get("retro.font", art.FONT) or art.FONT)


def palette() -> dict:
    return art.palette(tint(), font())


def installed() -> bool:
    return any((Path(d) / "wayland-sessions" / SESSION_FILE).is_file() for d in ("/usr/share", "/usr/local/share"))


def running() -> bool:
    """This session is AIWS Retro."""
    return os.environ.get("AIWS_DESKTOP") == "retro"


def active() -> bool:
    """The retro look is in place (AIWS Retro is the Plasma-based desktop that started last)."""
    try:
        return ACTIVE.read_text().strip() == "retro"
    except OSError:
        return False


# ---- KDE config ----------------------------------------------------------------

def _read(file: str, group: tuple[str, ...], key: str) -> str | None:
    q = shutil.which("kreadconfig6")
    if not q:
        return None
    args = [q, "--file", file]
    for g in group:
        args += ["--group", g]
    try:
        out = subprocess.run(args + ["--key", key, "--default", UNSET], capture_output=True, text=True,
                             timeout=10).stdout.rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        return None
    return None if out == UNSET else out


def _write(file: str, group: tuple[str, ...], key: str, value: str | None) -> None:
    w = shutil.which("kwriteconfig6")
    if not w:
        return
    args = [w, "--file", file]
    for g in group:
        args += ["--group", g]
    args += ["--key", key] + (["--delete"] if value is None else ["--", value])
    try:
        subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass


def _kid(f: str, g: tuple[str, ...], k: str) -> str:
    return f"{f}|{'/'.join(g)}|{k}"


def _split(kid: str) -> tuple[str, tuple[str, ...], str]:
    f, g, k = kid.split("|", 2)
    return f, tuple(x for x in g.split("/") if x), k


def look(p: dict | None = None) -> dict[str, str | None]:
    """What AIWS Retro sets (key id -> value; None removes the key). Everything listed
    here is saved from Plasma first and put back when Plasma starts again."""
    p = p or palette()
    f = font()
    deco = ("org.kde.kdecoration2",)
    strength = crt() / 100
    effect = effect_installed() and strength > 0
    vals: dict[str, str | None] = {
        _kid("kdeglobals", ("General",), "font"): art.font_spec(f, 10),
        _kid("kdeglobals", ("General",), "fixed"): art.font_spec(f, 10),
        _kid("kdeglobals", ("General",), "smallestReadableFont"): art.font_spec(f, 8),
        _kid("kdeglobals", ("General",), "toolBarFont"): art.font_spec(f, 9),
        _kid("kdeglobals", ("General",), "menuFont"): art.font_spec(f, 10),
        # window titles in the VGA bitmap font, at the size it was drawn for (16 px)
        _kid("kdeglobals", ("WM",), "activeFont"): art.font_spec(art.PIXEL_FONT, 12),
        _kid("kdeglobals", ("General",), "accentColorFromWallpaper"): "false",
        _kid("kdeglobals", ("General",), "AccentColor"): art.kde(p["ui"]["fg"]),
        # old hardware: windows and menus appear at once (and it is lighter)
        _kid("kdeglobals", ("KDE",), "AnimationDurationFactor"): "0",
        # sharp outlined widgets (Kvantum, kvantum-qt6); Breeze in the phosphor colours without it
        _kid("kdeglobals", ("KDE",), "widgetStyle"): "kvantum" if kvantum_installed() else "Breeze",
        _kid("Kvantum/kvantum.kvconfig", ("General",), "theme"): art.KVANTUM if kvantum_installed() else None,
        _kid("kdeglobals", ("Icons",), "Theme"): art.ICON_THEME,
        # Aurorae's C++ engine (v2, lighter) when there, else its QML one
        _kid("kwinrc", deco, "library"): aurorae_library(),
        _kid("kwinrc", deco, "theme"): f"__aurorae__svg__{art.AURORAE}",
        _kid("kwinrc", deco, "ButtonsOnLeft"): "",
        _kid("kwinrc", deco, "ButtonsOnRight"): "IAX",
        _kid("kwinrc", deco, "BorderSize"): "Normal",
        _kid("kwinrc", deco, "BorderSizeAuto"): "false",
        # solid and sharp: no blur, no see-through windows (AIWS Glass stays Plasma's)
        _kid("kwinrc", ("Plugins",), "blurEnabled"): "false",
        _kid("kwinrc", ("Plugins",), "contrastEnabled"): "false",
        _kid("kwinrc", ("Plugins",), "better_blur_dxEnabled"): "false",
        _kid("kwinrc", ("Plugins",), "aiws-glassEnabled"): "false",
        _kid("kwinrc", ("Plugins",), "aiws_retroEnabled"): "true" if effect else "false",
        _kid("kwinrc", ("Effect-aiws_retro",), "Tint"): art.kde(p["ui"]["fg"]),
        _kid("kwinrc", ("Effect-aiws_retro",), "Mono"): "0",
        # the CRT: at 40 % clearly a tube (bloom, raster, edges), never a colour wash
        _kid("kwinrc", ("Effect-aiws_retro",), "Scanlines"): f"{0.45 * strength:.3f}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Glow"): f"{0.55 * strength:.3f}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Vignette"): f"{0.50 * strength:.3f}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Lift"): f"{0.015 * strength:.4f}",
        _kid("breezerc", ("Style",), "MenuOpacity"): "100",
        # the start-up screen: a power-on self test, WELCOME BACK! (look-and-feel package)
        _kid("ksplashrc", ("KSplash",), "Theme"): LNF,
        _kid("ksplashrc", ("KSplash",), "Engine"): "KSplashQML",
        _kid("plasmarc", ("Theme",), "name"): PLASMA_STYLE,
        # the env variable picks the retro shell; a stale choice in plasmashellrc would win
        _kid("plasmashellrc", ("Shell",), "ShellPackage"): None,
    }
    return vals


# ---- artwork -------------------------------------------------------------------

def _write_files(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists() or f.read_text(errors="replace") != text:
            f.write_text(text)


def aurorae_library() -> str:
    v2 = any(Path(d, "qt6/plugins/org.kde.kdecoration3/org.kde.kwin.aurorae.v2.so").exists()
             for d in ("/usr/lib64", "/usr/lib"))
    return "org.kde.kwin.aurorae.v2" if v2 else "org.kde.kwin.aurorae"


def kvantum_installed() -> bool:
    return any(Path(d, "qt6/plugins/styles/libkvantum.so").exists() for d in ("/usr/lib64", "/usr/lib"))


GTK_CSS = (CFG / "gtk-3.0" / "gtk.css", CFG / "gtk-4.0" / "gtk.css")


def _gtk(p: dict | None) -> None:
    """GTK apps: the retro block in each gtk.css (between markers; the rest is kept)."""
    for f in GTK_CSS:
        try:
            text = f.read_text() if f.exists() else ""
        except OSError:
            continue
        a, b = text.find(art.GTK_BEGIN), text.find(art.GTK_END)
        if a >= 0 and b > a:
            text = (text[:a].rstrip("\n") + "\n" + text[b + len(art.GTK_END):].lstrip("\n")).strip("\n")
            text = text + "\n" if text else ""
        if p is not None:
            text = (text.rstrip("\n") + "\n\n" if text.strip() else "") + art.gtk_css(p)
        if text or f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)


def wallpaper_file() -> Path:
    return DATA_HOME / "aiws" / "retro" / "wallpaper.png"


def _wallpaper(p: dict) -> Path | None:
    from . import theme
    try:
        w, h = theme.screen_size()
    except Exception:  # noqa: BLE001 - before KWin runs there is no screen to ask
        w, h = 1920, 1080
    out = wallpaper_file()
    out.parent.mkdir(parents=True, exist_ok=True)
    svg = out.with_suffix(".svg")
    svg.write_text(art.wallpaper_svg(p, w, h))
    for cmd in (["rsvg-convert", "-w", str(w), "-h", str(h), "-o", str(out), str(svg)],
                ["magick", str(svg), str(out)]):
        if shutil.which(cmd[0]) and subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            return out
    return None


def write_art(p: dict | None = None, *, force: bool = False) -> list[str]:
    """Colour scheme, window frames, Plasma style, wallpaper, fonts: for this account."""
    p = p or palette()
    stamp = {"v": ART_VERSION, "tint": p["retro"]["tint"], "font": p["retro"]["font"]}
    try:
        same = json.loads(ART_STAMP.read_text()) == stamp
    except (OSError, ValueError):
        same = False
    if same and not force and (DATA_HOME / "aurorae" / "themes" / art.AURORAE).is_dir() and wallpaper_file().is_file():
        return []
    _write_files(DATA_HOME / "color-schemes", {f"{SCHEME}.colors": art.kde_colors(p)})
    _write_files(DATA_HOME / "aurorae" / "themes" / art.AURORAE, art.aurorae(p))
    _write_files(DATA_HOME / "plasma" / "desktoptheme" / PLASMA_STYLE, art.plasma_style())
    _write_files(CFG / "Kvantum", art.kvantum(p))
    write_icons()
    _wallpaper(p)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    ART_STAMP.write_text(json.dumps(stamp))
    return ["retro artwork (colours, window frames, Plasma style, wallpaper)"]


def _symlink(link: Path, target: Path) -> None:
    try:
        if link.is_symlink() and Path(os.readlink(link)) == target:
            return
        if link.is_dir() and not link.is_symlink():
            shutil.rmtree(link)
        else:
            link.unlink(missing_ok=True)
        link.symlink_to(target)
    except OSError:
        pass


def write_icons() -> None:
    """The AIWS-Retro icon theme: phosphor line icons at every size. Places, devices and
    status are Breeze's monochrome 22 px sets; file types and the bar's apps are drawn
    here (retro_art.RETRO_ICONS); anything else comes from Breeze Dark."""
    root = DATA_HOME / "icons" / art.ICON_THEME
    files = {"index.theme": art.icon_index()}
    files |= {f"apps/{n}.svg": svg for n, svg in art.RETRO_ICONS.items()}
    _write_files(root, files)
    # the bar's icons in hicolor too: found whatever icon theme you pick in Retro
    _write_files(DATA_HOME / "icons" / "hicolor" / "scalable" / "apps",
                 {f"{n}.svg": svg for n, svg in art.RETRO_ICONS.items()})
    for d in ("places", "devices", "status"):
        if (BREEZE_ICONS / d / "22").is_dir():
            _symlink(root / d, BREEZE_ICONS / d / "22")
    mt = root / "mimetypes"
    mt.mkdir(parents=True, exist_ok=True)
    names = {f.name for f in (BREEZE_ICONS / "mimetypes" / "22").glob("*.svg")} | {f"{g}.svg" for g in art.MIME_GENERIC}
    for n in names:
        _symlink(mt / n, Path("..") / "apps" / f"{art.mime_icon(n)}.svg")


FONTCONF = CFG / "fontconfig" / "conf.d" / "60-aiws-retro.conf"


def _fonts(on: bool) -> None:
    if on:
        FONTCONF.parent.mkdir(parents=True, exist_ok=True)
        FONTCONF.write_text(art.fontconfig(font()))
    else:
        FONTCONF.unlink(missing_ok=True)


def _apply_scheme(name: str) -> None:
    a = shutil.which("plasma-apply-colorscheme")
    if not a:
        return
    # it ignores re-applying the name already set: bounce through another one
    other = "BreezeDark" if name != "BreezeDark" else "BreezeClassic"
    subprocess.call([a, other], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.call([a, name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _scheme_exists(name: str) -> bool:
    return any((d / f"{name}.colors").is_file() for d in (DATA_HOME / "color-schemes", Path("/usr/share/color-schemes")))


# ---- the environment manager ---------------------------------------------------

def _profiles() -> dict:
    try:
        d = json.loads(PROFILES.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_profiles(d: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PROFILES.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, sort_keys=True))
    tmp.replace(PROFILES)


SCHEME_KEY = _kid("kdeglobals", ("General",), "ColorScheme")


def _to_retro() -> list[str]:
    p = palette()
    notes = write_art(p)
    want = look(p)
    prof = _profiles()
    if not active():
        # leaving Plasma's look: remember it exactly (absent keys too)
        prof["plasma"] = {k: _read(*_split(k)) for k in list(want) + [SCHEME_KEY]}
        _save_profiles(prof)
    else:
        # a key a newer AIWS manages: Retro never wrote it, so it still holds Plasma's value
        new = [k for k in want if k not in prof.get("plasma", {})]
        if new:
            prof.setdefault("plasma", {}).update({k: _read(*_split(k)) for k in new})
            _save_profiles(prof)
    user = prof.get("retro_user", {})
    for k, v in want.items():
        v = user.get(k, v) if k in user else v
        if _read(*_split(k)) != v:
            _write(*_split(k), v)
    scheme = user.get(SCHEME_KEY) or SCHEME
    stamp = f"{p['retro']['tint']}:{ART_VERSION}"     # a new colour, or new AIWS artwork
    if _read(*_split(SCHEME_KEY)) != scheme or prof.get("scheme_applied") != stamp:
        _apply_scheme(scheme if _scheme_exists(scheme) else SCHEME)
        prof["scheme_applied"] = stamp
        _save_profiles(prof)
    _fonts(True)
    _gtk(p)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    ACTIVE.write_text("retro\n")
    notes.append("AIWS Retro look")
    return notes


def _to_plasma() -> list[str]:
    if not active():
        return []
    prof = _profiles()
    want = look()
    # what you changed while in Retro stays with Retro
    user = {}
    for k, v in want.items():
        cur = _read(*_split(k))
        if cur != v:
            user[k] = cur
    cur_scheme = _read(*_split(SCHEME_KEY))
    if cur_scheme and cur_scheme != SCHEME:
        user[SCHEME_KEY] = cur_scheme
    prof["retro_user"] = user
    saved = prof.get("plasma", {})
    for k in want:
        if k in saved:
            _write(*_split(k), saved[k])
    scheme = saved.get(SCHEME_KEY) or str(settings.get("theme.kde_colors", "BreezeDark") or "BreezeDark")
    _apply_scheme(scheme if _scheme_exists(scheme) else "BreezeDark")
    prof.pop("scheme_applied", None)
    _save_profiles(prof)
    _fonts(False)
    _gtk(None)
    ACTIVE.write_text("plasma\n")
    return ["openSUSE Plasma look"]


def env(kind: str) -> list[str]:
    """Login (aiws-desktop.sh, before KWin): the look of the desktop that is starting.
    Quick when it is already in place."""
    if kind == "retro":
        notes = _to_retro()
    elif kind == "plasma":
        notes = _to_plasma()
    else:
        util.die("aiws retro env retro|plasma")
    if notes:
        _theme_apps()
    return notes


def _theme_apps() -> None:
    """Terminals, editors, btop, the Hyprland desktop: AIWS themes them from the palette,
    which is the phosphor one while the retro look is in place (theme.palette)."""
    try:
        from . import theme
        # "wallpaper": the Hyprland desktop's (Plasma's own is in its layout, untouched)
        theme.apply(["wallpaper", "terminals", "btop", "editors", "agents", "hyprland"])
    except Exception:  # noqa: BLE001 - never stop a login over a terminal colour
        pass


# ---- the CRT on Hyprland (a screen shader: one full-screen pass) ------------------

def hypr_shader(strength: int) -> str:
    """The same tube as the KWin effect, for Hyprland's screen shader (sRGB values)."""
    s = max(0, min(100, strength)) / 100
    t = art.rgb(tint())
    return f"""#version 300 es
// AIWS Retro CRT for Hyprland (aiws retro crt {strength}): bloom, scan lines, darker edges
precision highp float;
in vec2 v_texcoord;
uniform sampler2D tex;
out vec4 fragColor;

vec3 tap(vec2 o, vec2 res) {{ return texture(tex, v_texcoord + o / res).rgb; }}

void main() {{
    vec2 res = vec2(textureSize(tex, 0));
    vec4 c = texture(tex, v_texcoord);
    vec3 b = (tap(vec2(1.0, 0.0), res) + tap(vec2(-1.0, 0.0), res) + tap(vec2(0.0, 1.0), res) + tap(vec2(0.0, -1.0), res)) * 0.16
           + (tap(vec2(2.0, 0.0), res) + tap(vec2(-2.0, 0.0), res) + tap(vec2(0.0, 2.0), res) + tap(vec2(0.0, -2.0), res)) * 0.09
           + (tap(vec2(3.0, 1.0), res) + tap(vec2(-3.0, -1.0), res) + tap(vec2(1.0, -3.0), res) + tap(vec2(-1.0, 3.0), res)) * 0.05;
    c.rgb += {0.55 * s:.3f} * 0.9 * b;
    float l = clamp(dot(c.rgb, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0);
    c.rgb += vec3({t[0] / 255:.3f}, {t[1] / 255:.3f}, {t[2] / 255:.3f}) * {0.12 * s:.3f} * (1.0 - l);
    float sl = 0.5 + 0.5 * cos(6.2831853 * v_texcoord.y * res.y / 3.0);
    c.rgb *= 1.0 - {0.45 * s:.3f} * sl;
    vec2 d = (v_texcoord - 0.5) * vec2(1.0, res.y / res.x);
    c.rgb *= 1.0 - {0.50 * s:.3f} * smoothstep(0.28, 0.85, length(d));
    fragColor = c;
}}
"""


# ---- effect, live changes ------------------------------------------------------

def effect_installed() -> bool:
    return any(Path(d, "qt6/plugins/kwin/effects/plugins/aiws_retro.so").exists() for d in ("/usr/lib64", "/usr/lib"))


def _qdbus() -> str | None:
    return shutil.which("qdbus6") or shutil.which("qdbus")


def _live(colours: bool = False) -> None:
    """In a running AIWS Retro session: reload what reads the changed files."""
    if not running():
        return
    q = _qdbus()
    if q and colours and (_read("kwinrc", ("org.kde.kdecoration2",), "library") or "").startswith("org.kde.kwin.aurorae"):
        # KWin keeps an Aurorae theme while any frame uses it: hand the frames to Breeze
        # for a moment, so they come back drawn from the new files
        deco = ("org.kde.kdecoration2",)
        _write("kwinrc", deco, "library", "org.kde.breeze")
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        import time
        time.sleep(0.4)
        _write("kwinrc", deco, "library", aurorae_library())
    if colours:   # kitty (the desk too) re-reads its colours on SIGUSR1
        subprocess.call(["pkill", "-USR1", "-U", str(os.getuid()), "-x", "kitty"], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
    if q:
        subprocess.call([q, "org.kde.KWin", "/KWin", "reconfigure"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        verb = "loadEffect" if effect_installed() and crt() > 0 else "unloadEffect"
        subprocess.call([q, "org.kde.KWin", "/Effects", f"org.kde.kwin.Effects.{verb}", "aiws_retro"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.call([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect", "aiws_retro"],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if shutil.which("plasma-apply-wallpaperimage") and wallpaper_file().is_file():
        subprocess.call(["plasma-apply-wallpaperimage", str(wallpaper_file())], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)


def set_color(value: str) -> list[str]:
    c = art.norm(value)            # ValueError: not a colour
    settings.set("retro.color", c)
    notes = [f"phosphor colour {c}"]
    if active():
        p = palette()
        write_art(p, force=True)
        _gtk(p)
        for k in (_kid("kdeglobals", ("General",), "AccentColor"), _kid("kwinrc", ("Effect-aiws_retro",), "Tint")):
            _write(*_split(k), look(p)[k])
        _apply_scheme(SCHEME)
        prof = _profiles()
        prof["scheme_applied"] = f"{p['retro']['tint']}:{ART_VERSION}"
        _save_profiles(prof)
        _theme_apps()
        _live(colours=True)
        try:   # the desk's terminals take their border colours on the command line: restart them
            from . import desk
            desk.refresh_if_running()
        except Exception:  # noqa: BLE001 - its keep-alive brings it back anyway
            pass
        notes.append("applied (apps started from now on pick it up; open ones at their next start)")
    if settings.get("retro.enabled", False):
        notes += system_screens(True)
    return notes


def set_crt(value: int) -> list[str]:
    settings.set("retro.crt", max(0, min(100, int(value))))
    if active():
        _theme_apps()          # the Hyprland desktop's screen shader
        want = look()
        for k, v in want.items():
            if "aiws_retro" in k:
                _write(*_split(k), v)
        _live()
    if not effect_installed():
        return [f"CRT {crt()}% (the CRT effect, kwin6-effect-aiws-retro, is not installed)"]
    return [f"CRT {crt()}%" if crt() else "CRT off"]


# ---- the ☰ APPS launcher's index -----------------------------------------------

# freedesktop main categories -> the launcher's sections, first match wins
SECTIONS = (("GAMES", ("Game",)), ("DEVELOPMENT", ("Development",)), ("GRAPHICS", ("Graphics",)),
            ("MULTIMEDIA", ("AudioVideo", "Audio", "Video")), ("OFFICE", ("Office",)),
            ("INTERNET", ("Network",)), ("EDUCATION", ("Education", "Science")),
            ("SETTINGS", ("Settings",)), ("SYSTEM", ("System",)), ("UTILITIES", ("Utility",)))


def _app_dirs() -> list[Path]:
    dirs = [DATA_HOME / "applications"]
    # exactly the folders Plasma's own menu reads (Flatpak adds its exports here at login)
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d and Path(d) / "applications" not in dirs:
            dirs.append(Path(d) / "applications")
    return dirs


def _localized(entry: dict[str, str], key: str) -> str:
    lang = (os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").split(".")[0].split("@")[0]
    if lang and lang not in ("C", "POSIX"):
        for k in (f"{key}[{lang}]", f"{key}[{lang.split('_')[0]}]"):
            if entry.get(k):
                return entry[k]
    return entry.get(key, "")


def _parse_desktop(f: Path) -> dict[str, str] | None:
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    entry: dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            if inside:
                break
            inside = line == "[Desktop Entry]"
            continue
        if inside and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            entry[k.strip()] = v.strip()
    return entry if inside or entry else None


def _shown(e: dict[str, str]) -> bool:
    if e.get("Type", "Application") != "Application" or e.get("NoDisplay") == "true" or e.get("Hidden") == "true":
        return False
    desk = {x for x in (os.environ.get("XDG_CURRENT_DESKTOP") or "KDE").split(":") if x}
    only = {x for x in e.get("OnlyShowIn", "").split(";") if x}
    if only and not only & desk:
        return False
    if {x for x in e.get("NotShowIn", "").split(";") if x} & desk:
        return False
    tx = e.get("TryExec", "")
    if tx and not (Path(tx).is_file() if tx.startswith("/") else shutil.which(tx)):
        return False
    return bool(e.get("Name"))


def menu() -> dict:
    """Every app the launcher lists, by section; the AIWS favourites."""
    seen: set[str] = set()
    apps = []
    for d in _app_dirs():
        if not d.is_dir():
            continue
        for f in sorted(d.rglob("*.desktop")):
            did = str(f.relative_to(d)).replace("/", "-")
            if did in seen:
                continue
            seen.add(did)            # the first one found wins, shown or not (a local override hides)
            e = _parse_desktop(f)
            if not e or not _shown(e):
                continue
            cats = [c for c in e.get("Categories", "").split(";") if c]
            sec = next((name for name, keys in SECTIONS if any(c in keys for c in cats)), "OTHER")
            apps.append({"id": did, "name": _localized(e, "Name"), "generic": _localized(e, "GenericName"),
                         "comment": _localized(e, "Comment"), "icon": e.get("Icon", ""), "section": sec,
                         "keywords": _localized(e, "Keywords").replace(";", " ").strip()})
    apps.sort(key=lambda a: a["name"].lower())
    present = {a["section"] for a in apps}
    sections = [s for s, _ in SECTIONS if s in present] + (["OTHER"] if "OTHER" in present else [])
    try:
        from . import apps as apps_mod
        term = "kitty" if settings.get("desktop.terminal", "auto") == "kitty" else "konsole"
        ids = {a["id"] for a in apps}
        browser = ""
        if shutil.which("xdg-settings"):
            try:
                browser = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True,
                                         text=True, timeout=5).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
        favs = [browser if x == "preferred://browser" else x for x in apps_mod.favorites_plan(seen, term)]
        favs = [x for x in dict.fromkeys(favs) if x in ids]
    except Exception:  # noqa: BLE001 - a launcher without favourites still launches
        favs = []
    import getpass
    import socket
    return {"apps": apps, "sections": sections, "favorites": favs,
            "user": f"{getpass.getuser()}@{socket.gethostname().split('.')[0]}"}


# ---- the boot and login screens (system-wide: while AIWS Retro is your desktop) ----

PLYMOUTH_SPINNER = Path("/usr/share/plymouth/themes/spinner")


def boot_art(target: str, color: str) -> int:
    """(root, from aiws-privileged retro-boot) the boot screen in TARGET, in COLOR."""
    out = Path(target)
    p = art.palette(art.norm(color))
    out.mkdir(parents=True, exist_ok=True)
    conv = shutil.which("rsvg-convert")
    if not conv:
        util.die("rsvg-convert is needed to draw the boot screen (zypper in rsvg-convert)")
    for name, text in art.plymouth(p).items():
        if not name.endswith(".svg"):
            (out / name).write_text(text)
            continue
        svg = out / name
        svg.write_text(text)
        png = svg.with_suffix(".png")
        if subprocess.call([conv, "-o", str(png), str(svg)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
            util.die(f"could not draw {png.name}")
        svg.unlink()
    # the keyboard-layout and caps-lock pictures of the passphrase prompt: openSUSE's own
    for f in ("keymap-render.png", "capslock.png", "keyboard.png"):
        if (PLYMOUTH_SPINNER / f).is_file():
            shutil.copyfile(PLYMOUTH_SPINNER / f, out / f)
    return 0


def system_screens(on: bool) -> list[str]:
    """The login screen (SDDM) and the boot screen (Plymouth) follow your desktop. Never
    asks: only with silent sudo (passwordless AIWS); otherwise it says how."""
    if not util.can_sudo_silently():
        return ["login and boot screens: unchanged (run `aiws retro on` in a terminal to change them too)"]
    notes = []
    args = ["on", tint()] if on else ["off"]
    if util.privileged("retro-login", *args, check=False) == 0:
        notes.append("login screen: " + ("AIWS Retro" if on else "openSUSE"))
    if util.privileged("retro-boot", *args, check=False) == 0:
        notes.append("boot screen: " + ("AIWS Retro" if on else "openSUSE") + " (start-up files rebuilt in the background)")
    return notes


# ---- switching -----------------------------------------------------------------

def switch(on: bool, *, ask: bool = True) -> int:
    from . import session
    if on and not installed():
        util.die("AIWS Retro is not installed (sudo zypper in aiws-retro)")
    settings.set("retro.enabled", bool(on))
    for n in system_screens(on):
        util.say(n)
    return session.switch("retro" if on else "plasma", ask=ask)


def status() -> dict:
    return {"installed": installed(), "running": running(), "active": active(), "color": tint(), "crt": crt(),
            "font": font(), "effect": effect_installed(), "enabled": bool(settings.get("retro.enabled", False))}


def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub == "env":
        env(words[1] if len(words) > 1 else "")
        return 0
    if sub in ("on", "off"):
        return switch(sub == "on", ask="--yes" not in argv)
    if sub in ("color", "colour"):
        if len(words) < 2:
            util.die("aiws retro color green|amber|white|#rrggbb|r,g,b")
        try:
            notes = set_color(words[1])
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub == "crt":
        try:
            notes = set_crt(int(words[1]))
        except (IndexError, ValueError):
            util.die("aiws retro crt 0..100")
        for n in notes:
            util.say(n)
        return 0
    if sub == "menu":    # the ☰ APPS launcher's index (JSON)
        print(json.dumps(menu()))
        return 0
    if sub == "boot-art":    # (root, aiws-privileged) draw the boot screen: DIR COLOR
        if len(words) < 3:
            util.die("aiws retro boot-art DIR COLOR")
        return boot_art(words[1], words[2])
    if sub == "art":     # (re)write the artwork for this account
        for n in write_art(force=True) or ["artwork up to date"]:
            util.say(n)
        return 0
    st = status()
    if "--json" in argv:
        print(json.dumps(st))
        return 0
    if not st["installed"]:
        print("AIWS Retro is not installed (sudo zypper in aiws-retro)")
        return 0
    print("AIWS Retro: " + ("this desktop" if st["running"] else "your desktop" if st["enabled"] else "off"))
    print(f"  phosphor {st['color']}   CRT {st['crt']}%{'' if st['effect'] else ' (effect not installed)'}   "
          f"font {st['font']}")
    print("  aiws retro on|off · color green|amber|white|#rrggbb · crt 0..100")
    return 0

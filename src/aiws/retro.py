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
import re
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
ART_VERSION = 6                          # 6: Kvantum pieces that fell back to its blue default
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


# the picture (Control Center > AIWS Retro > Picture, aiws retro brightness|contrast|gamma):
# percent, (lowest, highest, default). Contrast 0 keeps the paper look's soft blacks, 100 the
# screen's own deep blacks; gamma above 100 darkens the midtones, below lightens them
PICTURE = {"brightness": (30, 200, 100), "contrast": (0, 100, 0), "gamma": (40, 250, 100)}

# the paper (Control Center > AIWS Retro > Paper, aiws retro paper ...): the colour e-paper /
# NXTPAPER look of the Muted and Blend colours, (lowest, highest, default) in the Control
# Center's units. warmth: an e-reader's front light, -100 cool .. 100 warm; white: the paper
# white (Oklab lightness %); colour: the strongest colour the page holds, 0 nearly grey ..
# 100 NXTPAPER-rich; grain: the matte surface; ink: 1 = E Ink's 16 levels a channel (4096
# colours, ordered dither), 0 = smooth
PAPER = {"warmth": (-100, 100, 30), "white": (60, 100, 88), "colour": (0, 100, 40),
         "grain": (0, 100, 40), "ink": (0, 1, 0)}
# after the real screens (docs/RETRO.md); "contrast" is the Picture card's (soft ink blacks)
PAPER_PRESETS: dict[str, tuple[str, dict[str, int]]] = {
    "kaleido": ("Colour e-reader (E Ink Kaleido 3)",
                {"warmth": 25, "white": 80, "colour": 25, "grain": 55, "ink": 1, "contrast": 0}),
    "gallery": ("Richer colour e-paper (E Ink Gallery 3)",
                {"warmth": 15, "white": 84, "colour": 50, "grain": 45, "ink": 0, "contrast": 0}),
    "nxtpaper": ("TCL NXTPAPER Colour Paper",
                 {"warmth": 50, "white": 90, "colour": 70, "grain": 30, "ink": 0, "contrast": 15}),
    "newsprint": ("Newsprint", {"warmth": 60, "white": 82, "colour": 20, "grain": 75, "ink": 0, "contrast": 0}),
}


def paper(name: str) -> int:
    lo, hi, default = PAPER[name]
    try:
        return max(lo, min(hi, int(settings.get(f"retro.paper_{name}", default))))
    except (TypeError, ValueError):
        return default


def set_paper(name: str, value: int) -> list[str]:
    if name not in PAPER:
        raise ValueError("aiws retro paper warmth|white|colour|grain|ink N")
    lo, hi, _ = PAPER[name]
    settings.set(f"retro.paper_{name}", max(lo, min(hi, int(value))))
    return _effect_live() + [f"paper {name} {paper(name)}"]


def paper_preset() -> str:
    """The preset the paper settings match, else "custom"."""
    for pid, (_title, vals) in PAPER_PRESETS.items():
        if all((picture(k) if k in PICTURE else paper(k)) == v for k, v in vals.items()):
            return pid
    return "custom"


def set_paper_preset(pid: str) -> list[str]:
    if pid not in PAPER_PRESETS:
        raise ValueError(f"aiws retro paper preset {'|'.join(PAPER_PRESETS)}")
    for k, v in PAPER_PRESETS[pid][1].items():
        settings.set(f"retro.{k}" if k in PICTURE else f"retro.paper_{k}", v)
    return _effect_live() + [f"paper: {PAPER_PRESETS[pid][0]}"]


def paper_amounts() -> dict[str, str]:
    """The effect's own numbers (kwinrc Effect-aiws_retro) for the paper settings."""
    return {"PaperWarmth": f"{paper('warmth') / 100:g}", "PaperWhite": f"{paper('white') / 100:g}",
            "PaperChroma": f"{0.015 + 0.145 * paper('colour') / 100:.4g}",
            "PaperGrain": f"{paper('grain') / 100:g}", "PaperLevels": "16" if paper("ink") else "0"}


def picture(name: str) -> int:
    lo, hi, default = PICTURE[name]
    try:
        return max(lo, min(hi, int(settings.get(f"retro.{name}", default))))
    except (TypeError, ValueError):
        return default


def set_picture(name: str, value: int) -> list[str]:
    if name not in PICTURE:
        raise ValueError("aiws retro brightness|contrast|gamma N")
    lo, hi, _ = PICTURE[name]
    settings.set(f"retro.{name}", max(lo, min(hi, int(value))))
    return _effect_live() + [f"{name} {picture(name)}%"]


def crt() -> int:
    try:
        return max(0, min(100, int(settings.get("retro.crt", 40))))
    except (TypeError, ValueError):
        return 40


# the colours on screen: (CRT effect Mono, Fade) per mode. blend (the default): the phosphor
# and the paper colour mixed - greys take the phosphor, colours keep their hue, softly;
# phosphor: everything in the one colour (pictures, web, video, games, icons); muted: paper
# colour like an e-paper / NXTPAPER screen; full: as it is
COLOR_MODES = {"blend": (0.5, 0.6), "phosphor": (1.0, 0.0), "muted": (0.0, 1.0), "full": (0.0, 0.0)}


def colors() -> str:
    m = str(settings.get("retro.colors", "blend") or "blend")
    return m if m in COLOR_MODES else "blend"


def color_strength() -> int:
    """The blend's colour strength, 0 (all phosphor) .. 100 (the paper colour)."""
    try:
        return max(0, min(100, int(settings.get("retro.color_strength", 60))))
    except (TypeError, ValueError):
        return 60


def color_amounts() -> tuple[float, float]:
    """(Mono, Fade) for the CRT effect: the mode's, or for the blend from its strength -
    more colour is less phosphor and a little less fading."""
    if colors() != "blend":
        return COLOR_MODES[colors()]
    c = color_strength() / 100
    return round(1.0 - c, 2), round(0.6 - 0.3 * c, 2)


# apps drawn in pure phosphor whatever the colour mode, if you want one that way (Control
# Center > Always in phosphor). Window names (Wayland app id / X11 class), exact or a prefix
# with "*": "steam" is the Steam client, not its games (steam_app_...)
PHOSPHOR_APPS: list[str] = []   # none by default: the tube gives every picture its paper colour
                                #  (earlier: Discover, Myrlyn and Steam, whose catalogue pictures
                                #  broke into patches under the old per-pixel colour switch)


# Every app matches: each app's interface is drawn in the phosphor - its own colours, logos
# and icons included - whatever it is made with (Qt, GTK, Electron, Steam, Flatpak, custom-
# drawn) and whenever it was installed, while the pictures in it (photos, websites' images,
# video, artwork: the effect finds them by their colour texture) keep the colour mode's
# colours. These keep the colour mode's colours throughout (window names,
# exact or a prefix with "*"): AIWS's own windows and the terminals, already drawn in the
# phosphor palette, and games. Anything fullscreen (a film, a game) does too.
COLOR_APPS = ["aiws*", "kitty", "org.kde.konsole", "konsole", "foot", "alacritty", "com.mitchellh.ghostty",
              "org.wezfurlong.wezterm", "steam_app_*", "gamescope"]


# Browsers and web apps: a web page is content, so every coloured element on it (images,
# logos, badges, video) keeps the colour mode's colours; the page itself turns phosphor
# (Dark Reader, in every browser, already makes it dark). Window names as above.
WEB_APPS = ["firefox*", "org.mozilla.firefox", "app.zen_browser.zen", "zen*", "vivaldi*", "chromium*",
            "org.chromium.chromium", "google-chrome*", "com.google.chrome", "chrome-*", "brave*",
            "com.brave.browser", "librewolf*", "io.gitlab.librewolf-community", "falkon", "org.kde.falkon",
            "microsoft-edge*", "msedge-*", "com.microsoft.edge", "org.gnome.epiphany", "floorp*",
            "one.ablaze.floorp", "waterfox*", "net.waterfox.waterfox", "helium*"]


# Picture viewers and editors: drawn like any app (interface phosphor, pictures paper colour),
# but never measured as a whole - their window is mostly the picture, so a bright photo made
# e-paper turn the whole viewer dark and each photo moved its background tone (Gwenview).
VIEWER_APPS = ["org.kde.gwenview", "gwenview", "org.gnome.loupe", "loupe", "eog", "org.gnome.eog",
               "nomacs", "org.nomacs.imagelounge", "qimgv", "imv", "feh", "ristretto", "org.xfce.ristretto",
               "gthumb", "org.gnome.gthumb", "geeqie", "org.kde.koko", "photoqt", "org.photoqt.photoqt",
               "vimiv", "swayimg", "oculante", "shotwell", "org.gnome.shotwell", "digikam", "org.kde.digikam",
               "showfoto", "org.kde.showfoto", "darktable", "org.darktable.darktable", "rawtherapee",
               "com.rawtherapee.rawtherapee", "gimp*", "org.gimp.gimp", "krita", "org.kde.krita", "inkscape",
               "org.inkscape.inkscape", "pinta", "com.github.pinta_project.pinta", "kolourpaint",
               "org.kde.kolourpaint", "blender", "org.blender.blender"]


def viewer_apps() -> list[str]:
    v = settings.get("retro.viewer_apps", VIEWER_APPS)
    return [str(x).strip().lower() for x in (v if isinstance(v, list) else VIEWER_APPS)
            if str(x).strip() and "," not in str(x)]


def web_apps() -> list[str]:
    v = settings.get("retro.web_apps", WEB_APPS)
    return [str(x).strip().lower() for x in (v if isinstance(v, list) else WEB_APPS)
            if str(x).strip() and "," not in str(x)]


def set_web_apps(apps: list[str]) -> list[str]:
    settings.set("retro.web_apps", [a.strip().lower() for a in apps if a.strip() and "," not in a])
    return _effect_live() + [f"web content: {len(web_apps())} browsers"]


def phosphor_all() -> bool:
    v = settings.get("retro.phosphor_all", True)
    return True if v is None else bool(v)


def color_apps() -> list[str]:
    v = settings.get("retro.color_apps", COLOR_APPS)
    return [str(x).strip().lower() for x in (v if isinstance(v, list) else COLOR_APPS)
            if str(x).strip() and "," not in str(x)]


def set_phosphor_all(on: bool) -> list[str]:
    settings.set("retro.phosphor_all", bool(on))
    return _effect_live() + ["every app in the phosphor" if on else "apps keep their own colours"]


def set_color_apps(apps: list[str]) -> list[str]:
    settings.set("retro.color_apps", [a.strip().lower() for a in apps if a.strip() and "," not in a])
    return _effect_live() + [f"keep colours: {len(color_apps())} apps"]


def phosphor_apps() -> list[str]:
    v = settings.get("retro.phosphor_apps", PHOSPHOR_APPS)
    return [str(x).strip().lower() for x in (v if isinstance(v, list) else PHOSPHOR_APPS)
            if str(x).strip() and "," not in str(x)]


def set_phosphor_apps(apps: list[str]) -> list[str]:
    settings.set("retro.phosphor_apps", [a.strip().lower() for a in apps if a.strip() and "," not in a])
    return _effect_live() + ["always phosphor: " + (", ".join(phosphor_apps()) or "none")]


# ---- customising the desktop (Control Center → AIWS Retro → Customise) -------------

def launcher_icons() -> bool:
    return bool(settings.get("retro.launcher_icons", False))


def pager() -> str:
    v = str(settings.get("retro.pager", "grid") or "grid")
    return v if v in ("grid", "row") else "grid"


def bar_stripe() -> bool:
    v = settings.get("retro.bar_stripe", True)
    return True if v is None else bool(v)


def _widgets_config(plugin: str, key: str, value, only_retro_style: bool = False) -> bool:
    """Set a config key of every such widget on the bar (live, through plasmashell)."""
    cond = "if (w.readConfig('style', '') !== 'retro') continue; " if only_retro_style else ""
    js = ("var ps = panels(); for (var i = 0; i < ps.length; i++) { var ws = ps[i].widgets(%s);"
          " for (var j = 0; j < ws.length; j++) { var w = ws[j]; w.currentConfigGroup = ['General']; %s"
          "w.writeConfig(%s, %s); } }") % (json.dumps(plugin), cond, json.dumps(key), json.dumps(value))
    return _plasma_script(js)


def set_launcher_icons(on: bool) -> list[str]:
    settings.set("retro.launcher_icons", bool(on))
    if running():
        _widgets_config("org.opensuse.aiws.retro.apps", "showIcons", bool(on))
    return ["launcher: app icons " + ("shown" if on else "hidden")]


def set_pager(layout: str) -> list[str]:
    if layout not in ("grid", "row"):
        raise ValueError("aiws retro pager grid|row")
    settings.set("retro.pager", layout)
    if running():
        _widgets_config("org.opensuse.aiws.desktops", "layout", layout, only_retro_style=True)
    return ["desktops on the bar: " + ("2 x 2" if layout == "grid" else "one row")]


def set_bar_stripe(on: bool) -> list[str]:
    settings.set("retro.bar_stripe", bool(on))
    if active():
        _write_files(DATA_HOME / "plasma" / "desktoptheme" / PLASMA_STYLE, art.plasma_style(stripe=bar_stripe()))
        a = shutil.which("plasma-apply-desktoptheme")
        if a and running():          # Plasma keeps a style it already shows: bounce through Breeze
            subprocess.call([a, "breeze-dark"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            subprocess.call([a, PLASMA_STYLE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _effect_live()
    return ["bar: colour stripe " + ("on" if on else "off")]


# the bar (Control Center > AIWS Retro > Taskbar, aiws retro bar NAME VALUE): each setting's
# choices, the first the default. colours: phosphor - the bar always in the pure phosphor
# (every tray icon matches); paper - the same tube as the rest of the screen (tray icons
# keep some colour)
BAR = {"position": ("bottom", "top"), "size": ("normal", "small", "large"),
       "hide": ("never", "auto", "dodge"), "colours": ("phosphor", "paper")}
BAR_HEIGHT = {"small": 1.6, "normal": 2.0, "large": 2.6}          # grid units (layout.js: 2)
BAR_HIDING = {"never": "none", "auto": "autohide", "dodge": "dodgewindows"}


def bar(name: str) -> str:
    v = str(settings.get(f"retro.bar_{name}", BAR[name][0]) or BAR[name][0])
    return v if v in BAR[name] else BAR[name][0]


def _bar_live() -> bool:
    """The bar (the panel holding the retro task buttons) takes its position, size and
    hiding now, through plasmashell; Plasma keeps them in the shell's own layout file."""
    js = ("var ps = panels(); for (var i = 0; i < ps.length; i++) { var p = ps[i];"
          " if (p.widgets(%s).length === 0) continue;"
          " p.location = %s; p.height = Math.round(gridUnit * %s); p.hiding = %s; }"
          ) % (json.dumps(TASKS_APPLET), json.dumps(bar("position")), BAR_HEIGHT[bar("size")],
               json.dumps(BAR_HIDING[bar("hide")]))
    return _plasma_script(js)


def set_bar(name: str, value: str) -> list[str]:
    if name not in BAR or value not in BAR[name]:
        raise ValueError("aiws retro bar position bottom|top · size small|normal|large · "
                         "hide never|auto|dodge · colours phosphor|paper")
    settings.set(f"retro.bar_{name}", value)
    notes = []
    if name != "colours" and running():
        _bar_live()
    if name in ("colours", "position"):       # the tube: the bar's phosphor, its stripe's place
        notes = _effect_live()
    return notes + [f"bar {name}: {value}"]


def _saver_minutes() -> int:
    from . import screensaver
    return screensaver.minutes()


def set_screensaver(minutes: int) -> list[str]:
    """The waiting time (0 turns it off)."""
    from . import screensaver
    return screensaver.configure(minutes_=int(minutes))


def set_screensaver_on(on: bool) -> list[str]:
    from . import screensaver
    return screensaver.configure(on=bool(on))


def set_screensaver_screens(where: str) -> list[str]:
    from . import screensaver
    return screensaver.configure(where=where)


def set_screensaver_videos(on: bool) -> list[str]:
    from . import screensaver
    return screensaver.configure(videos=bool(on))


def screensaver_preview() -> list[str]:
    from . import screensaver
    screensaver.preview()
    return ["screensaver preview: any key or a mouse move ends it"]


def _saver_status() -> dict:
    from . import screensaver
    return {"screensaver": screensaver.minutes(), "screensaver_on": screensaver.enabled(),
            "screensaver_wait": screensaver.wait_minutes(), "screensaver_screens": screensaver.which_screens(),
            "screensaver_videos": screensaver.over_video()}


def glass() -> bool:
    """See-through windows in AIWS Retro (off: solid and sharp, the default)."""
    return bool(settings.get("retro.glass", False))


def _glass_keys() -> dict[str, str]:
    from . import glass as g
    on = glass()
    frost = on and g.better_blur_installed()
    a, i = g.window_opacity()
    blur = str(min(15, max(1, int(settings.get("theme.glass_blur", 6) or 6))))
    keys = {
        _kid("kwinrc", ("Plugins",), "aiws-glassEnabled"): "true" if on else "false",
        _kid("kwinrc", ("Plugins",), "contrastEnabled"): "false",
        _kid("kwinrc", ("Plugins",), "better_blur_dxEnabled"): "true" if frost else "false",
        # KWin's blur stays available (it only blurs windows that ask: the screensaver),
        # unless Better Blur does it all with see-through windows on
        _kid("kwinrc", ("Plugins",), "blurEnabled"): "false" if frost else "true",
    }
    if on:
        keys |= {_kid("kwinrc", ("Script-aiws-glass",), "activeOpacity"): str(a),
                 _kid("kwinrc", ("Script-aiws-glass",), "inactiveOpacity"): str(i)}
        if frost:
            keys |= {_kid("kwinrc", ("Effect-better-blur-dx",), k): v for k, v in (
                ("BlurMatching", "false"), ("BlurNonMatching", "true"), ("BlurDecorations", "true"),
                ("BlurMenus", "true"), ("BlurDocks", "true"), ("BlurStrength", blur), ("NoiseStrength", "0"))}
        else:
            keys |= {_kid("kwinrc", ("Effect-blur",), "BlurStrength"): blur,
                     _kid("kwinrc", ("Effect-blur",), "NoiseStrength"): "0"}
    return keys


def set_glass(on: bool) -> list[str]:
    settings.set("retro.glass", bool(on))
    if active():
        want = look()
        for k, v in want.items():
            if any(x in k for x in ("aiws-glass", "blur", "contrast")):
                _write(*_split(k), v)
        from . import glass as g
        if on:
            g._install_glass_script()
        frost = on and g.better_blur_installed()
        # KWin's own blur stays loaded without Better Blur (the screensaver asks for it)
        g._kwin_reconfigure(load=("better_blur_dx",) if frost else ("blur",),
                            unload=("blur",) if frost else ("better_blur_dx",))
        _theme_apps()          # terminals' own transparency
        try:
            from . import desk
            desk.refresh_if_running()
        except Exception:  # noqa: BLE001 - its keep-alive brings it back anyway
            pass
    return ["see-through windows " + ("on" if on else "off")]


def font() -> str:
    return str(settings.get("retro.font", art.FONT) or art.FONT)


def palette() -> dict:
    return art.palette(tint(), font(), accents())


def installed() -> bool:
    return any((Path(d) / "wayland-sessions" / SESSION_FILE).is_file() for d in ("/usr/share", "/usr/local/share"))


def running() -> bool:
    """This session is AIWS Retro. A shell can outlive its session (the desk's shared tmux
    keeps the first login's environment): without AIWS_DESKTOP, ask the session itself -
    the user's plasmashell carries it."""
    v = os.environ.get("AIWS_DESKTOP")
    if v:
        return v == "retro"
    try:
        uid = os.getuid()
        for d in Path("/proc").iterdir():
            if not d.name.isdigit():
                continue
            try:
                if d.stat().st_uid != uid or (d / "comm").read_text().strip() != "plasmashell":
                    continue
                return b"AIWS_DESKTOP=retro" in (d / "environ").read_bytes().split(b"\0")
            except OSError:
                continue
    except OSError:
        pass
    return False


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
    # the effect draws the colours on screen and the bar's phosphor too, not only the tube:
    # on at CRT 0 % as well (it was off then, and the next login had no paper colours at all)
    effect = effect_installed()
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
        # solid and sharp - or, with see-through windows on (aiws retro glass on), the
        # openSUSE desktop's Glass: windows a little transparent, the desktop blurred behind
        **_glass_keys(),
        _kid("kwinrc", ("Plugins",), "aiws_retroEnabled"): "true" if effect else "false",
        _kid("kwinrc", ("Effect-aiws_retro",), "Tint"): art.kde(p["ui"]["fg"]),
        # the colours on screen (aiws retro colors): one phosphor, muted 80s colour or full
        _kid("kwinrc", ("Effect-aiws_retro",), "Mono"): f"{color_amounts()[0]:g}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Fade"): f"{color_amounts()[1]:g}",
        # the picture controls
        _kid("kwinrc", ("Effect-aiws_retro",), "Brightness"): f"{picture('brightness') / 100:g}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Contrast"): f"{picture('contrast') / 100:g}",
        _kid("kwinrc", ("Effect-aiws_retro",), "Gamma"): f"{picture('gamma') / 100:g}",
        # the paper (colour e-paper / NXTPAPER): warmth, paper white, colour, grain, ink levels
        **{_kid("kwinrc", ("Effect-aiws_retro",), k): v for k, v in paper_amounts().items()},
        # the bar always in pure phosphor (every tray icon matches), its colour stripe kept
        # (Taskbar > Colours: paper - the bar in the same tube as everything else). On a bar at
        # the top Plasma draws no edge along the screen's, so no stripe either
        _kid("kwinrc", ("Effect-aiws_retro",), "PanelMono"): "true" if bar("colours") == "phosphor" else "false",
        _kid("kwinrc", ("Effect-aiws_retro",), "PanelMonoInset"):
            str(len(art.RAINBOW) if bar_stripe() and bar("position") == "bottom" else 0),
        # apps always in pure phosphor (their pictures can't follow the icon theme)
        _kid("kwinrc", ("Effect-aiws_retro",), "MonoClasses"): ",".join(phosphor_apps()),
        # every app matches the desktop; these keep colour (and anything fullscreen)
        _kid("kwinrc", ("Effect-aiws_retro",), "PhosphorApps"): "true" if phosphor_all() else "false",
        _kid("kwinrc", ("Effect-aiws_retro",), "ColorClasses"): ",".join(color_apps()),
        _kid("kwinrc", ("Effect-aiws_retro",), "WebClasses"): ",".join(web_apps()),
        _kid("kwinrc", ("Effect-aiws_retro",), "ViewerClasses"): ",".join(viewer_apps()),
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
    stamp = {"v": ART_VERSION, "tint": p["retro"]["tint"], "font": p["retro"]["font"],
             "accents": p["retro"].get("accents", {})}
    try:
        same = json.loads(ART_STAMP.read_text()) == stamp
    except (OSError, ValueError):
        same = False
    if same and not force and (DATA_HOME / "aurorae" / "themes" / art.AURORAE).is_dir() and wallpaper_file().is_file():
        return []
    _write_files(DATA_HOME / "color-schemes", {f"{SCHEME}.colors": art.kde_colors(p)})
    _write_files(DATA_HOME / "aurorae" / "themes" / art.AURORAE, art.aurorae(p))
    _write_files(DATA_HOME / "plasma" / "desktoptheme" / PLASMA_STYLE, art.plasma_style(stripe=bar_stripe()))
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
    # the colour scheme recolours them in KDE apps; GTK apps show the colour written here
    files |= {f"apps/{n}.svg": svg.replace(art.ICON_DEFAULT, tint()) for n, svg in art.RETRO_ICONS.items()}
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


# ---- Firefox-family browsers: their own menus, panels and tooltips in the retro style ----

CHROME_BEGIN = "/* AIWS Retro: begin (written by AIWS while AIWS Retro is your desktop) */"
CHROME_END = "/* AIWS Retro: end */"
# Firefox, Zen (package and Flatpak), Floorp, LibreWolf, Waterfox: where their profiles live
FIREFOX_ROOTS = (".mozilla/firefox", ".zen", ".var/app/app.zen_browser.zen/.zen", ".floorp",
                 ".var/app/one.ablaze.floorp/.floorp", ".librewolf", ".var/app/io.gitlab.librewolf-community/.librewolf",
                 ".waterfox", ".var/app/org.mozilla.firefox/.mozilla/firefox")


def firefox_profiles() -> list[Path]:
    out = []
    for root in FIREFOX_ROOTS:
        ini = paths.USER_HOME / root / "profiles.ini"
        try:
            text = ini.read_text(errors="replace")
        except OSError:
            continue
        for path in re.findall(r"^Path=(.+)$", text, re.M):
            pth = Path(path.strip())
            prof = pth if pth.is_absolute() else ini.parent / pth
            if prof.is_dir():
                out.append(prof)
    return list(dict.fromkeys(out))


def firefox_css(p: dict) -> str:
    u, font = p["ui"], p["retro"]["font"]
    return f"""{CHROME_BEGIN}
:root, menupopup, panel, tooltip {{
  --panel-border-radius: 0px !important;
  --arrowpanel-border-radius: 0px !important;
  --panel-background: {u["bg1"]} !important;
  --arrowpanel-background: {u["bg1"]} !important;
  --panel-color: {u["fg"]} !important;
  --arrowpanel-color: {u["fg"]} !important;
  --panel-border-color: {u["line"]} !important;
  --arrowpanel-border-color: {u["line"]} !important;
  --menu-background-color: {u["bg1"]} !important;
  --menu-color: {u["fg"]} !important;
  --menu-border-color: {u["line"]} !important;
  --menuitem-hover-background-color: {u["bg3"]} !important;
  --menuitem-border-radius: 0px !important;
  --menuitem-padding: 4px 10px !important;
  --toolbarbutton-border-radius: 0px !important;
  --tab-border-radius: 0px !important;
}}
menupopup, panel, tooltip, #contentAreaContextMenu, menupopup menuitem, menupopup menu {{
  font-family: "{font}", monospace !important;
  border-radius: 0 !important;
}}
menupopup, tooltip {{
  appearance: none !important;
  background: {u["bg1"]} !important;
  color: {u["fg"]} !important;
  border: 1px solid {u["line"]} !important;
}}
menupopup menuitem[_moz-menuactive], menupopup menu[_moz-menuactive] {{
  background: {u["bg3"]} !important;
  color: {u["accent_bright"]} !important;
}}
menupopup menuitem[disabled="true"] {{ color: {u["fg_faint"]} !important; }}
menuseparator {{ border-top: 1px solid {u["line"]} !important; padding: 0 !important; margin: 3px 0 !important; }}
{CHROME_END}
"""


def firefox_chrome(on: bool) -> list[str]:
    """Write (AIWS Retro) or remove (Plasma) our block in each Firefox-family profile's
    chrome/userChrome.css; anything of your own in the file stays as it is."""
    done = 0
    block = firefox_css(palette()) if on else ""
    for prof in firefox_profiles():
        css = prof / "chrome" / "userChrome.css"
        try:
            cur = css.read_text() if css.exists() else ""
        except OSError:
            continue
        if CHROME_BEGIN in cur:
            i = cur.index(CHROME_BEGIN)
            j = cur.find(CHROME_END, i)
            cur = cur[:i] + (cur[j + len(CHROME_END):].lstrip("\n") if j >= 0 else "")
        new = (block + cur) if on else cur
        if new == (css.read_text() if css.exists() else ""):
            continue
        if not new.strip() and css.exists():
            css.unlink()
        elif new.strip():
            css.parent.mkdir(parents=True, exist_ok=True)
            css.write_text(new)
        done += 1
    return [f"Firefox-family browsers: menus {'retro' if on else 'their own'} ({done} profiles)"] if done else []


def env(kind: str) -> list[str]:
    """Login (aiws-desktop.sh, before KWin): the look of the desktop that is starting.
    Quick when it is already in place."""
    if kind == "retro":
        notes = _to_retro()
        notes += firefox_chrome(True)
        from . import retro_icons    # every app's icon drawn in phosphor: before Plasma starts when
        if retro_icons.outdated():   # the drawing itself changed (once, a few seconds), else in
            retro_icons.generate(quiet=True)   # the background (new and changed apps only)
        else:
            retro_icons.start_background()
    elif kind == "plasma":
        notes = _to_plasma()
        notes += firefox_chrome(False)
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

def _hypr_colors(mode: str) -> str:
    """The colour mode in Hyprland's shader (the KWin effect's maths, on `lin`)."""
    mono, fade = color_amounts() if mode == colors() else COLOR_MODES.get(mode, (0.0, 0.0))
    out = ""
    if mono > 0:
        out += f"""    float k = l / max(dot(tl, vec3(0.2126, 0.7152, 0.0722)), 0.05);
    vec3 p = tl * k;
    float over = max(k * max(tl.r, max(tl.g, tl.b)) - 1.0, 0.0);
    lin = mix(lin, min(p, vec3(1.0)) + min(over, 1.0) * 0.35 * (vec3(1.0) - tl), {mono:.2f});
"""
    if fade > 0:
        out += f"""    vec3 g = pow(max(lin, vec3(0.0)), vec3(1.0 / 2.2));
    float y = dot(g, vec3(0.299, 0.587, 0.114));
    vec3 f = mix(vec3(y), g, 0.55) * 0.86 + vec3(0.075, 0.068, 0.06);
    f *= mix(vec3(0.94, 1.0, 1.03), vec3(1.0, 0.97, 0.87), clamp(y, 0.0, 1.0));
    lin = mix(lin, pow(max(f, vec3(0.0)), vec3(2.2)), {fade:.2f});
"""
    return out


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
    vec3 tl = pow(vec3({t[0] / 255:.3f}, {t[1] / 255:.3f}, {t[2] / 255:.3f}), vec3(2.2));
    vec3 lin = pow(max(c.rgb, vec3(0.0)), vec3(2.2));
    float l = clamp(dot(lin, vec3(0.2126, 0.7152, 0.0722)), 0.0, 1.0);
{_hypr_colors(colors())}
    c.rgb = pow(max(lin, vec3(0.0)), vec3(1.0 / 2.2));
    c.rgb += pow(tl, vec3(1.0 / 2.2)) * {0.12 * s:.3f} * (1.0 - sqrt(l));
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
        _reconfigure_tube(q)
    if shutil.which("plasma-apply-wallpaperimage") and wallpaper_file().is_file():
        subprocess.call(["plasma-apply-wallpaperimage", str(wallpaper_file())], stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)


def _restyle(*, icons: bool = False, fonts: bool = False) -> list[str]:
    """The look follows a changed palette (the phosphor, an accent, the font): artwork,
    colour scheme, GTK, terminals and editors, the frames, the browsers' menus, the desk.
    icons: the app icons are drawn again (they carry the phosphor, not the accents);
    fonts: the font settings too (KDE's fonts, fontconfig's monospace)."""
    if not active():
        return []
    p = palette()
    write_art(p, force=True)
    _gtk(p)
    want = look(p)
    keys = [_kid("kdeglobals", ("General",), "AccentColor"), _kid("kwinrc", ("Effect-aiws_retro",), "Tint")]
    if fonts:
        keys += [k for k in want if k.startswith("kdeglobals|") and "font" in k.lower()]
        _fonts(True)
    for k in keys:
        _write(*_split(k), want[k])
    _apply_scheme(SCHEME)
    prof = _profiles()
    prof["scheme_applied"] = f"{p['retro']['tint']}:{ART_VERSION}"
    _save_profiles(prof)
    _theme_apps()
    _live(colours=True)
    firefox_chrome(True)         # the browsers' menus take the new colour at their next start
    if icons:
        from . import retro_icons    # the drawn app icons carry the colour for GTK apps
        retro_icons.start_background()
    try:   # the desk's terminals take their border colours on the command line: restart them
        from . import desk
        desk.refresh_if_running()
    except Exception:  # noqa: BLE001 - its keep-alive brings it back anyway
        pass
    return ["applied (apps started from now on pick it up; open ones at their next start)"]


def set_color(value: str) -> list[str]:
    c = art.norm(value)            # ValueError: not a colour
    settings.set("retro.color", c)
    notes = [f"phosphor colour {c}"] + _restyle(icons=True)
    if settings.get("retro.enabled", False):
        notes += system_screens(True)
    return notes


# ---- your own font and accents (Control Center > AIWS Retro > Phosphor colour) ----

def accents() -> dict[str, str]:
    """The accents you set (the others follow the phosphor): name -> #rrggbb."""
    v = settings.get("retro.accents", {})
    out = {}
    for k, c in (v.items() if isinstance(v, dict) else []):
        try:
            if k in art.ACCENTS and c:
                out[k] = art.norm(str(c))
        except ValueError:
            continue
    return out


def accent_colours() -> dict[str, str]:
    """Every accent as it is drawn now (yours or the phosphor's)."""
    u = palette()["ui"]
    return {"highlight": u["accent_bright"], "selection": u["selection"], "warning": u["neutral"],
            "error": u["negative"], "link": u["link"]}


def set_accent(name: str, value: str) -> list[str]:
    """One accent your colour, or back to following the phosphor ("auto")."""
    if name not in art.ACCENTS:
        raise ValueError("aiws retro accent " + "|".join(art.ACCENTS) + " #rrggbb|auto")
    mine = accents()
    if value in ("", "auto", "default"):
        mine.pop(name, None)
        note = f"{name}: follows the phosphor"
    else:
        mine[name] = art.norm(value)       # ValueError: not a colour
        note = f"{name} {mine[name]}"
    settings.set("retro.accents", mine)
    return [note] + _restyle()


def fonts_installed(mono_only: bool = True) -> list[str]:
    """Font families on this system (fontconfig), monospaced ones by default."""
    if not shutil.which("fc-list"):
        return []
    args = ["fc-list", ":spacing=mono" if mono_only else ":", "family"]
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({line.split(",")[0].strip() for line in out.splitlines() if line.strip()}, key=str.lower)


def set_font(name: str) -> list[str]:
    """The desktop's font (menus, windows, terminals), or back to the default."""
    name = (name or "").strip()
    if name.lower() in ("", "default", "auto"):
        settings.set("retro.font", None)
        note = f"font: {art.FONT} (the default)"
    else:
        if any(c in name for c in "\n\r\"'=[]") or len(name) > 80:
            raise ValueError(f"not a font name: {name!r}")
        known = {f.lower(): f for f in fonts_installed(mono_only=False)}
        if known and name.lower() not in known:
            raise ValueError(f"{name} is not installed (aiws retro font lists what is)")
        name = known.get(name.lower(), name)
        settings.set("retro.font", name)
        note = f"font: {name}"
    return [note] + _restyle(fonts=True)


def set_colors(mode: str) -> list[str]:
    if mode not in COLOR_MODES:
        raise ValueError("aiws retro colors blend|phosphor|muted|full")
    settings.set("retro.colors", mode)
    return _effect_live() + [{"blend": "colours: phosphor and paper colour, blended",
                              "phosphor": "colours: everything in the phosphor",
                              "muted": "colours: paper colour (e-paper / NXTPAPER)", "full": "colours: full colour"}[mode]]


def set_color_strength(value: int) -> list[str]:
    settings.set("retro.color_strength", max(0, min(100, int(value))))
    return _effect_live() + [f"colour strength {color_strength()}%"]


def set_crt(value: int) -> list[str]:
    settings.set("retro.crt", max(0, min(100, int(value))))
    notes = _effect_live()
    return notes + ([f"CRT {crt()}%" if crt() else "CRT off"] if not notes else [])


def _loaded_effects(q: str) -> list[str]:
    # a property: read as one (a plain call makes KWin log "Could not find slot")
    r = subprocess.run([q, "org.kde.KWin", "/Effects", "org.freedesktop.DBus.Properties.Get", "org.kde.kwin.Effects",
                        "loadedEffects"], capture_output=True, text=True)
    return r.stdout.split() if r.returncode == 0 else []


def _reconfigure_tube(q: str) -> None:
    """The running CRT re-reads its settings. A development build (aiws_retro_devN,
    docs/RETRO.md) may be the one running: then it is the one - loading aiws_retro next to
    it would draw the tube twice."""
    loaded = _loaded_effects(q)
    dev = [e for e in loaded if e.startswith("aiws_retro_dev")]
    if dev:
        names = dev
    else:
        on = effect_installed()               # the bar's phosphor, always
        if on != ("aiws_retro" in loaded):
            subprocess.call([q, "org.kde.KWin", "/Effects", f"org.kde.kwin.Effects.{'loadEffect' if on else 'unloadEffect'}",
                             "aiws_retro"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        names = ["aiws_retro"] if on else []
    for name in names:
        subprocess.call([q, "org.kde.KWin", "/Effects", "org.kde.kwin.Effects.reconfigureEffect", name],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _config_group(file: str, group: str) -> dict[str, str]:
    """One group of a KDE config file, read at once (kreadconfig6 is a process per key)."""
    try:
        lines = (CFG / file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    out: dict[str, str] = {}
    inside = False
    for line in lines:
        s = line.strip()
        if s.startswith("["):
            inside = s == f"[{group}]"
        elif inside and "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _effect_live() -> list[str]:
    """Write the CRT's settings and have the running tube re-read them - only the tube (no
    KWin-wide reconfigure, no wallpaper, no app themes) and only the keys that changed, so
    the Control Center can follow a slider while it moves. The AIWS Hyprland desktop's
    screen shader is written from the same settings."""
    if active():
        try:
            from . import theme
            theme.apply(["hyprland"])
        except Exception:  # noqa: BLE001 - never stop a setting over the other desktop's files
            pass
        groups: dict[tuple[str, str], dict[str, str]] = {}
        for k, v in look().items():
            if "aiws_retro" not in k:
                continue
            f, g, key = _split(k)
            have = groups.setdefault((f, "/".join(g)), _config_group(f, g[0]) if len(g) == 1 else {})
            if v is not None and have.get(key) == v:
                continue
            _write(f, g, key, v)
        q = _qdbus()
        if q and running():
            _reconfigure_tube(q)
    if not effect_installed():
        return ["(the CRT effect, kwin6-effect-aiws-retro, is not installed)"]
    return []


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


def _menu_icon(icon: str) -> str:
    """An icon given as a file path: its phosphor drawing, once drawn (aiws retro icons)."""
    if icon.startswith("/"):
        from . import retro_icons
        name = retro_icons.path_name(icon)
        if (retro_icons.theme_dir() / retro_icons.GEN / "scalable" / f"{name}.svg").is_file():
            return name
    return icon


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
                         "comment": _localized(e, "Comment"), "icon": _menu_icon(e.get("Icon", "")), "section": sec,
                         "actions": _actions(f, e),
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
    return {"apps": apps, "sections": sections, "favorites": favs, "pinned": pinned(),
            "user": f"{getpass.getuser()}@{socket.gethostname().split('.')[0]}"}


# ---- the launcher's right-click menu (aiws retro app ...) --------------------------

_DID = re.compile(r"^[A-Za-z0-9._@+-]+\.desktop$")
_KEY = re.compile(r"^[A-Za-z0-9._-]+$")
TASKS_APPLET = "org.opensuse.aiws.retro.tasks"
RETRO_APPLETSRC = CFG / "plasma-org.opensuse.aiws.retro-appletsrc"


def _groups(text: str) -> dict[str, dict[str, str]]:
    """A KDE config file's groups: {'[A][B]': {key: value}}."""
    out: dict[str, dict[str, str]] = {}
    cur: dict[str, str] | None = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            cur = out.setdefault(line, {})
        elif cur is not None and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            cur[k.strip()] = v.strip()
    return out


def _actions(f: Path, e: dict[str, str]) -> list[list[str]]:
    """An app's own actions ([Desktop Action ...]: New Window, New Private Window ...)."""
    keys = [k for k in e.get("Actions", "").split(";") if k and _KEY.match(k)]
    if not keys:
        return []
    try:
        g = _groups(f.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return []
    out = []
    for k in keys:
        a = g.get(f"[Desktop Action {k}]")
        if a and a.get("Exec"):
            out.append([k, _localized(a, "Name") or k])
    return out[:8]


def pinned() -> list[str]:
    """Apps pinned to the bar (the retro task bar's launchers), as desktop ids."""
    try:
        g = _groups(RETRO_APPLETSRC.read_text(errors="replace"))
    except OSError:
        return []
    out: list[str] = []
    for name, keys in g.items():
        if keys.get("plugin") == TASKS_APPLET:
            for u in g.get(name + "[Configuration][General]", {}).get("launchers", "").split(","):
                u = u.strip()
                if u.startswith("applications:"):
                    out.append(u.split(":", 1)[1])
    return out


def _find_desktop(did: str) -> Path | None:
    for d in _app_dirs():
        f = d / did
        if f.is_file():
            return f
        if "-" in did and d.is_dir():       # kde4-foo.desktop is kde4/foo.desktop
            for g in d.rglob("*.desktop"):
                if str(g.relative_to(d)).replace("/", "-") == did:
                    return g
    return None


def _plasma_script(js: str) -> bool:
    q = _qdbus()
    return bool(q) and subprocess.call([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def app_command(act: str, did: str, key: str = "") -> int:
    """The launcher's right-click menu: add to desktop, pin to / unpin from the bar, an
    app's own action, edit the menu entry, uninstall or manage."""
    if not _DID.match(did):
        util.die(f"not an app id: {did}")
    f = _find_desktop(did)
    if not f:
        util.die(f"no such app: {did}")
    if act == "desktop":
        try:
            dest = Path(subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True,
                                       timeout=5).stdout.strip() or paths.USER_HOME / "Desktop")
        except (OSError, subprocess.SubprocessError):
            dest = paths.USER_HOME / "Desktop"
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / did
        out.write_bytes(f.read_bytes())
        out.chmod(0o755)          # a launcher you put there yourself: trusted, starts without asking
        util.say(f"on the desktop: {out}")
        return 0
    if act in ("pin", "unpin"):
        url = json.dumps("applications:" + did)
        js = ("var u = %s, pin = %s; var ps = panels();"
              "for (var i = 0; i < ps.length; i++) { var ws = ps[i].widgets('%s');"
              " for (var j = 0; j < ws.length; j++) { var w = ws[j]; w.currentConfigGroup = ['General'];"
              "  var l = w.readConfig('launchers', []); if (typeof l === 'string') { l = l ? l.split(',') : []; }"
              "  var k = l.indexOf(u); if (pin && k < 0) { l.push(u); } if (!pin && k >= 0) { l.splice(k, 1); }"
              "  w.writeConfig('launchers', l); } }"
              ) % (url, "true" if act == "pin" else "false", TASKS_APPLET)
        return 0 if _plasma_script(js) else 1
    if act == "action":
        if not _KEY.match(key):
            util.die(f"not an action: {key}")
        a = _groups(f.read_text(encoding="utf-8", errors="replace")).get(f"[Desktop Action {key}]", {})
        import shlex
        try:
            argv = [x for x in shlex.split(a.get("Exec", "")) if not re.fullmatch(r"%[fFuUdDnNickvm]", x)]
        except ValueError:
            argv = []
        if not argv:
            util.die(f"{did} has no action {key}")
        runner = ["kstart", "--"] if shutil.which("kstart") else []
        subprocess.Popen(runner + argv, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    if act == "edit":
        subprocess.Popen(["kmenuedit", "/", did], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    if act == "uninstall":
        subprocess.Popen(["plasma-discover", "--application", "appstream://" + did.removesuffix(".desktop")],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0
    util.die("aiws retro app desktop|pin|unpin|action|edit|uninstall ID [ACTION]")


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
            **{name: picture(name) for name in PICTURE},
            **{f"paper_{name}": paper(name) for name in PAPER}, "paper_preset": paper_preset(),
            "colors": colors(), "color_strength": color_strength(), "glass": glass(),
            "launcher_icons": launcher_icons(), "pager": pager(), "bar_stripe": bar_stripe(),
            **{f"bar_{name}": bar(name) for name in BAR},
            "phosphor_apps": phosphor_apps(), "phosphor_all": phosphor_all(), "color_apps": color_apps(),
            "web_apps": web_apps(), **_saver_status(),
            "font": font(), "font_default": art.FONT, "accents": accents(), "accent_colours": accent_colours(),
            "effect": effect_installed(), "enabled": bool(settings.get("retro.enabled", False))}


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
    if sub in ("colors", "colours"):
        try:
            notes = set_colors(words[1] if len(words) > 1 else "")
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub in ("launcher-icons", "bar-stripe"):
        if len(words) < 2 or words[1] not in ("on", "off"):
            util.die(f"aiws retro {sub} on|off")
        fn = set_launcher_icons if sub == "launcher-icons" else set_bar_stripe
        for n in fn(words[1] == "on"):
            util.say(n)
        return 0
    if sub == "font":            # aiws retro font [NAME|default]: no name lists the installed ones
        if len(words) < 2:
            print(f"font: {font()}  (aiws retro font NAME|default)")
            for f in fonts_installed():
                print(("* " if f == font() else "  ") + f)
            return 0
        try:
            notes = set_font(" ".join(words[1:]))
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub == "accent":          # aiws retro accent [NAME COLOUR|auto]
        if len(words) < 3:
            mine = accents()
            for k, c in accent_colours().items():
                print(f"{k:10} {c}  {'yours' if k in mine else 'from the phosphor'}  - {art.ACCENTS[k]}")
            print("aiws retro accent " + "|".join(art.ACCENTS) + " #rrggbb|auto")
            return 0
        try:
            notes = set_accent(words[1], words[2])
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub == "bar":             # aiws retro bar position|size|hide|colours VALUE
        try:
            notes = set_bar(words[1] if len(words) > 1 else "", words[2] if len(words) > 2 else "")
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub == "pager":
        try:
            notes = set_pager(words[1] if len(words) > 1 else "")
        except ValueError as e:
            util.die(str(e))
        for n in notes:
            util.say(n)
        return 0
    if sub == "every-app":           # aiws retro every-app on|off: every app window in the phosphor
        if len(words) < 2 or words[1] not in ("on", "off"):
            util.die("aiws retro every-app on|off")
        for n in set_phosphor_all(words[1] == "on"):
            util.say(n)
        return 0
    if sub == "web-apps":            # aiws retro web-apps firefox*,vivaldi*,... (web pages: images in colour)
        for n in set_web_apps((words[1] if len(words) > 1 else "").split(",")):
            util.say(n)
        return 0
    if sub == "color-apps":          # aiws retro color-apps firefox*,mpv,... (they keep colour)
        for n in set_color_apps((words[1] if len(words) > 1 else "").split(",")):
            util.say(n)
        return 0
    if sub == "phosphor-apps":       # aiws retro phosphor-apps discover,myrlyn (empty: none)
        for n in set_phosphor_apps((words[1] if len(words) > 1 else "").split(",")):
            util.say(n)
        return 0
    if sub == "glass":
        if len(words) < 2 or words[1] not in ("on", "off"):
            util.die("aiws retro glass on|off")
        for n in set_glass(words[1] == "on"):
            util.say(n)
        return 0
    if sub == "color-strength":
        try:
            notes = set_color_strength(int(words[1]))
        except (IndexError, ValueError):
            util.die("aiws retro color-strength 0..100")
        for n in notes:
            util.say(n)
        return 0
    if sub == "paper":
        # aiws retro paper                      show the paper settings
        # aiws retro paper preset kaleido|...   a preset after a real screen
        # aiws retro paper warmth|white|colour|grain|ink N
        try:
            if len(words) == 1:
                print(f"preset {paper_preset()}  " + "  ".join(f"{n} {paper(n)}" for n in PAPER))
                print("presets: " + "  ".join(f"{k} ({t})" for k, (t, _v) in PAPER_PRESETS.items()))
                return 0
            notes = (set_paper_preset(words[2]) if words[1] == "preset" else set_paper(words[1], int(words[2])))
        except (IndexError, ValueError):
            util.die("aiws retro paper [preset " + "|".join(PAPER_PRESETS) + " | "
                     + "|".join(PAPER) + " N]")
        for n in notes:
            util.say(n)
        return 0
    if sub in PICTURE:
        lo, hi, default = PICTURE[sub]
        try:
            notes = set_picture(sub, int(words[1]))
        except (IndexError, ValueError):
            util.die(f"aiws retro {sub} {lo}..{hi} (default {default})")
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
    if sub == "screensaver":     # the digital rain and its settings (aiws retro screensaver help)
        from . import screensaver
        return screensaver.main(words[1:])
    if sub == "tray":    # (aiws-retro-tray.service) apps' picture tray icons as drawn icons
        from . import retro_tray
        return retro_tray.main()
    if sub == "icons":   # every app's icon drawn in phosphor (login, colour change, installs)
        from . import retro_icons
        if not active() and "--force" not in argv:
            return 0         # Plasma's look is in place: drawn at the next AIWS Retro login
        retro_icons.generate(force="--force" in argv, quiet="--quiet" in argv)
        return 0
    if sub == "app":     # the launcher's right-click menu
        if len(words) < 3:
            util.die("aiws retro app desktop|pin|unpin|action|edit|uninstall ID [ACTION]")
        return app_command(words[1], words[2], words[3] if len(words) > 3 else "")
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
    print(f"  colours on screen: {st['colors']}")
    print("  aiws retro on|off · color green|amber|white|#rrggbb · colors blend|phosphor|muted|full · crt 0..100")
    return 0

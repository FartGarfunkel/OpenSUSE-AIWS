"""AIWS Geeko theme: one palette (data/theme/*.json) applied everywhere.

Targets are applied per user and never overwrite your own config files:
terminals get an AIWS theme file plus a one-line include, KDE gets a
colour scheme, btop a theme file. `aiws theme apply` is safe to re-run.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import desktop, paths, settings, util, wallpaper

CFG = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config"))
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share"))


def palette(name: str | None = None) -> dict:
    name = name or settings.get("theme.name", "aiws-geeko")
    with open(paths.DATA / "theme" / f"{name}.json", encoding="utf-8") as f:
        return json.load(f)


def _rgb(hex_: str) -> str:
    h = hex_.lstrip("#")
    return ",".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))


def _ensure_line(path: Path, line: str, *, top: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text() if path.exists() else ""
    if line in text.splitlines():
        return
    text = (line + "\n" + text) if top else (text.rstrip("\n") + ("\n" if text else "") + line + "\n")
    path.write_text(text)


# ---- KDE ----------------------------------------------------------------------

def kde_colors(p: dict) -> str:
    u = p["ui"]
    common = {
        "DecorationFocus": u["accent_bright"], "DecorationHover": u["accent"],
        "ForegroundActive": u["accent_bright"], "ForegroundInactive": u["fg_dim"],
        "ForegroundLink": u["link"], "ForegroundNegative": u["negative"],
        "ForegroundNeutral": u["neutral"], "ForegroundNormal": u["fg"],
        "ForegroundPositive": u["positive"], "ForegroundVisited": u["visited"],
    }
    groups = {
        "Button": (u["bg3"], u["bg2"]),
        "Complementary": (u["bg0"], u["bg2"]),
        "Header": (u["bg1"], u["bg2"]),
        "Header][Inactive": (u["bg1"], u["bg1"]),
        "Tooltip": (u["bg2"], u["bg3"]),
        "View": (u["bg1"], u["bg2"]),
        "Window": (u["bg2"], u["bg1"]),
    }
    out = [f"[General]\nColorScheme=AIWSGeeko\nName={p['name']}\nshadeSortColumn=true\n",
           "[KDE]\ncontrast=4\n",
           "[ColorEffects:Disabled]\nColor=56,56,56\nColorAmount=0\nColorEffect=0\nContrastAmount=0.65\n"
           "ContrastEffect=1\nIntensityAmount=0.1\nIntensityEffect=2\n",
           "[ColorEffects:Inactive]\nChangeSelectionColor=true\nEnable=false\n"]
    for g, (normal, alt) in groups.items():
        lines = [f"[Colors:{g}]", f"BackgroundNormal={_rgb(normal)}", f"BackgroundAlternate={_rgb(alt)}"]
        lines += [f"{k}={_rgb(v)}" for k, v in common.items()]
        out.append("\n".join(lines) + "\n")
    sel = dict(common, ForegroundNormal="#ffffff", ForegroundActive="#ffffff", ForegroundInactive=u["fg"])
    out.append("\n".join([f"[Colors:Selection]", f"BackgroundNormal={_rgb(u['accent_dark'])}",
                          f"BackgroundAlternate={_rgb(u['accent_dark'])}"] +
                         [f"{k}={_rgb(v)}" for k, v in sel.items()]) + "\n")
    out.append(f"[WM]\nactiveBackground={_rgb(u['bg1'])}\nactiveBlend={_rgb(u['accent'])}\n"
               f"activeForeground={_rgb(u['fg'])}\ninactiveBackground={_rgb(u['bg0'])}\n"
               f"inactiveBlend={_rgb(u['bg2'])}\ninactiveForeground={_rgb(u['fg_dim'])}\n")
    return "\n".join(out)


def apply_kde(p: dict, wp: Path | None) -> list[str]:
    done = []
    d = DATA_HOME / "color-schemes"
    d.mkdir(parents=True, exist_ok=True)
    (d / "AIWSGeeko.colors").write_text(kde_colors(p))
    if shutil.which("plasma-apply-colorscheme"):
        subprocess.call(["plasma-apply-colorscheme", "AIWSGeeko"], stdout=subprocess.DEVNULL)
        done.append("KDE colours")
    if wp and shutil.which("plasma-apply-wallpaperimage"):
        subprocess.call(["plasma-apply-wallpaperimage", str(wp)], stdout=subprocess.DEVNULL)
        done.append("KDE wallpaper")
    w = shutil.which("kwriteconfig6")
    if w:  # accent from the colour scheme, not the default blue
        subprocess.call([w, "--file", "kdeglobals", "--group", "General", "--key", "accentColorFromWallpaper", "false"])
        subprocess.call([w, "--file", "kdeglobals", "--group", "General", "--key", "AccentColor", _rgb(p["ui"]["accent"])])
    # Konsole
    kd = DATA_HOME / "konsole"
    kd.mkdir(parents=True, exist_ok=True)
    (kd / "AIWSGeeko.colorscheme").write_text(konsole_colorscheme(p))
    shell = os.environ.get("SHELL", "/bin/bash")
    t = p["terminal"]
    (kd / "AIWS.profile").write_text(
        f"[Appearance]\nColorScheme=AIWSGeeko\nFont={t['font']},{t['font_size']},-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n"
        "UseFontLineChararacters=true\n\n[General]\n"
        f"Command={shell}\nName=AIWS\nParent=FALLBACK/\nTerminalMargin=8\n\n"
        "[Scrolling]\nHistoryMode=2\n\n[Interaction]\nAutoCopySelectedText=true\n")
    if w:
        subprocess.call([w, "--file", "konsolerc", "--group", "Desktop Entry", "--key", "DefaultProfile", "AIWS.profile"])
    done.append("Konsole")
    return done


def konsole_colorscheme(p: dict) -> str:
    a, t = p["ansi"], p["terminal"]
    names = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
    out = [f"[General]\nDescription={p['name']}\nOpacity={t['opacity']}\nBlur=true\n",
           f"[Background]\nColor={_rgb(t['background'])}\n", f"[BackgroundIntense]\nColor={_rgb(t['background'])}\n",
           f"[BackgroundFaint]\nColor={_rgb(t['background'])}\n",
           f"[Foreground]\nColor={_rgb(t['foreground'])}\n", f"[ForegroundIntense]\nColor={_rgb(a['bright_white'])}\n",
           f"[ForegroundFaint]\nColor={_rgb(p['ui']['fg_dim'])}\n"]
    for i, n in enumerate(names):
        out.append(f"[Color{i}]\nColor={_rgb(a[n])}\n")
        out.append(f"[Color{i}Intense]\nColor={_rgb(a['bright_' + n])}\n")
        out.append(f"[Color{i}Faint]\nColor={_rgb(a[n])}\n")
    return "\n".join(out)


# ---- terminals -----------------------------------------------------------------

def _ansi_list(p: dict) -> list[str]:
    a = p["ansi"]
    names = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
    return [a[n] for n in names] + [a["bright_" + n] for n in names]


def apply_terminals(p: dict) -> list[str]:
    t, cols, done = p["terminal"], _ansi_list(p), []
    # kitty
    kd = CFG / "kitty"
    kd.mkdir(parents=True, exist_ok=True)
    (kd / "aiws-geeko.conf").write_text(
        "# AIWS Geeko (managed by aiws theme)\n"
        f"font_family {t['font']}\nfont_size {t['font_size']}\nbackground {t['background']}\n"
        f"foreground {t['foreground']}\ncursor {t['cursor']}\nselection_background {t['selection_bg']}\n"
        f"selection_foreground {t['selection_fg']}\nbackground_opacity {t['opacity']}\n"
        f"active_border_color {p['ui']['accent']}\ninactive_border_color {p['ui']['line']}\n"
        f"active_tab_background {p['ui']['accent_dark']}\ninactive_tab_background {p['ui']['bg2']}\n"
        f"url_color {p['ui']['link']}\nwindow_padding_width 8\nconfirm_os_window_close 0\n"
        + "".join(f"color{i} {c}\n" for i, c in enumerate(cols)))
    _ensure_line(kd / "kitty.conf", "include aiws-geeko.conf", top=True)
    done.append("kitty")
    # ghostty
    gd = CFG / "ghostty"
    (gd / "themes").mkdir(parents=True, exist_ok=True)
    (gd / "themes" / "aiws-geeko").write_text(
        f"background = {t['background']}\nforeground = {t['foreground']}\ncursor-color = {t['cursor']}\n"
        f"selection-background = {t['selection_bg']}\nselection-foreground = {t['selection_fg']}\n"
        + "".join(f"palette = {i}={c}\n" for i, c in enumerate(cols)))
    gconf = gd / "config"
    if not gconf.exists() or not re.search(r"^\s*theme\s*=", gconf.read_text(), re.M):
        _ensure_line(gconf, "theme = aiws-geeko")
        _ensure_line(gconf, f"background-opacity = {t['opacity']}")
        _ensure_line(gconf, f"font-family = {t['font']}")
    done.append("Ghostty")
    # foot
    fd = CFG / "foot"
    fd.mkdir(parents=True, exist_ok=True)
    h = lambda c: c.lstrip("#")  # noqa: E731
    (fd / "aiws-geeko.ini").write_text(
        f"[main]\nfont={t['font']}:size={t['font_size']}\npad=8x8\n\n[colors]\nalpha={t['opacity']}\n"
        f"background={h(t['background'])}\nforeground={h(t['foreground'])}\n"
        f"selection-background={h(t['selection_bg'])}\nselection-foreground={h(t['selection_fg'])}\n"
        + "".join(f"regular{i}={h(c)}\n" for i, c in enumerate(cols[:8]))
        + "".join(f"bright{i}={h(c)}\n" for i, c in enumerate(cols[8:])))
    _ensure_line(fd / "foot.ini", f"include={fd / 'aiws-geeko.ini'}", top=True)
    done.append("foot")
    # alacritty
    ad = CFG / "alacritty"
    ad.mkdir(parents=True, exist_ok=True)
    names = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
    (ad / "aiws-geeko.toml").write_text(
        f"[window]\nopacity = {t['opacity']}\npadding = {{ x = 8, y = 8 }}\n\n[font]\nsize = {t['font_size']}\n"
        f"normal = {{ family = \"{t['font']}\" }}\n\n[colors.primary]\nbackground = \"{t['background']}\"\n"
        f"foreground = \"{t['foreground']}\"\n\n[colors.normal]\n"
        + "".join(f'{n} = "{p["ansi"][n]}"\n' for n in names) + "\n[colors.bright]\n"
        + "".join(f'{n} = "{p["ansi"]["bright_" + n]}"\n' for n in names))
    at = ad / "alacritty.toml"
    if not at.exists():
        at.write_text(f'[general]\nimport = ["{ad / "aiws-geeko.toml"}"]\n')
        done.append("Alacritty")
    return done


def apply_btop(p: dict) -> list[str]:
    u, a = p["ui"], p["ansi"]
    d = CFG / "btop" / "themes"
    d.mkdir(parents=True, exist_ok=True)
    keys = {
        "main_bg": "", "main_fg": u["fg"], "title": u["fg"], "hi_fg": u["accent_bright"],
        "selected_bg": u["accent_dark"], "selected_fg": "#ffffff", "inactive_fg": u["fg_faint"],
        "graph_text": u["fg_dim"], "meter_bg": u["bg3"], "proc_misc": u["accent2"],
        "cpu_box": u["accent"], "mem_box": u["accent2"], "net_box": a["blue"], "proc_box": u["accent"],
        "div_line": u["line"], "temp_start": u["accent"], "temp_mid": a["yellow"], "temp_end": a["red"],
        "cpu_start": u["accent_dark"], "cpu_mid": u["accent"], "cpu_end": u["accent_bright"],
        "free_start": u["accent_dark"], "free_mid": u["accent"], "free_end": u["accent_bright"],
        "cached_start": "#1f6f68", "cached_mid": u["accent2"], "cached_end": a["bright_cyan"],
        "available_start": "#3c6e2a", "available_mid": u["accent"], "available_end": u["accent_bright"],
        "used_start": "#7a5a14", "used_mid": a["yellow"], "used_end": a["red"],
        "download_start": "#1d4f7a", "download_mid": a["blue"], "download_end": a["bright_blue"],
        "upload_start": "#5a3a8a", "upload_mid": a["magenta"], "upload_end": a["bright_magenta"],
        "process_start": u["accent_dark"], "process_mid": u["accent"], "process_end": a["yellow"],
    }
    (d / "aiws-geeko.theme").write_text("".join(f'theme[{k}]="{v}"\n' for k, v in keys.items()))
    conf = CFG / "btop" / "btop.conf"
    if conf.exists():
        text = re.sub(r'^color_theme = .*$', 'color_theme = "aiws-geeko"', conf.read_text(), flags=re.M)
        if "color_theme" not in text:
            text += '\ncolor_theme = "aiws-geeko"\n'
        conf.write_text(text)
    else:
        conf.write_text('color_theme = "aiws-geeko"\ntheme_background = False\nrounded_corners = True\n'
                        'graph_symbol = "braille"\n')
    return ["btop"]


# ---- other desktops ------------------------------------------------------------

def apply_gnome(p: dict, wp: Path | None) -> list[str]:
    if not shutil.which("gsettings"):
        return []
    gs = lambda *a: subprocess.call(["gsettings", "set", *a], stderr=subprocess.DEVNULL)  # noqa: E731
    gs("org.gnome.desktop.interface", "color-scheme", "prefer-dark")
    gs("org.gnome.desktop.interface", "accent-color", "green")
    if wp:
        uri = wp.as_uri()
        gs("org.gnome.desktop.background", "picture-uri", uri)
        gs("org.gnome.desktop.background", "picture-uri-dark", uri)
        gs("org.gnome.desktop.background", "picture-options", "zoom")
    return ["GNOME dark + green accent + wallpaper"]


def apply_hyprland(p: dict, wp: Path | None) -> list[str]:
    u = p["ui"]
    f = CFG / "hypr" / "aiws-theme.conf"
    f.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# AIWS Geeko (managed by aiws theme)",
             f"general {{\n  col.active_border = rgb({u['accent_bright'][1:]}) rgb({u['accent2'][1:]}) 45deg\n"
             f"  col.inactive_border = rgb({u['line'][1:]})\n}}",
             "decoration {\n  rounding = 8\n}"]
    if wp and wp.suffix == ".png":
        lines.append(f"exec-once = swaybg -m fill -i {wp}" if shutil.which("swaybg") else
                     f"exec-once = hyprctl hyprpaper wallpaper ',{wp}'")
    f.write_text("\n".join(lines) + "\n")
    main = CFG / "hypr" / "hyprland.conf"
    if main.exists():
        _ensure_line(main, f"source = {f}")
    return ["Hyprland borders"]


def apply_sway(p: dict, wp: Path | None) -> list[str]:
    u = p["ui"]
    d = CFG / "sway" / "config.d"
    d.mkdir(parents=True, exist_ok=True)
    lines = ["# AIWS Geeko (managed by aiws theme)",
             f"client.focused {u['accent']} {u['bg2']} {u['fg']} {u['accent_bright']} {u['accent']}",
             f"client.unfocused {u['line']} {u['bg1']} {u['fg_dim']} {u['line']} {u['line']}"]
    if wp:
        lines.append(f"output * bg {wp} fill")
    (d / "40-aiws-theme.conf").write_text("\n".join(lines) + "\n")
    return ["Sway colours + wallpaper"]


# ---- entry point ---------------------------------------------------------------

def screen_size() -> tuple[int, int]:
    """Largest enabled output, physical pixels. Falls back to 1920x1080."""
    if shutil.which("kscreen-doctor"):
        try:
            data = json.loads(util.capture(["kscreen-doctor", "-j"], timeout=5))
            sizes = []
            for o in data.get("outputs", []):
                if not o.get("enabled"):
                    continue
                mode = next((m for m in o.get("modes", []) if m.get("id") == o.get("currentModeId")), None)
                s = (mode or {}).get("size") or o.get("size") or {}
                if s:
                    sizes.append((int(s["width"]), int(s["height"])))
            if sizes:
                return max(sizes, key=lambda wh: wh[0] * wh[1])
        except (ValueError, KeyError, TypeError):
            pass
    for cmd, rx in ((["hyprctl", "monitors"], r"(\d+)x(\d+)@"), (["swaymsg", "-t", "get_outputs", "-r"], None),
                    (["xrandr", "--current"], r"current (\d+) x (\d+)")):
        if not shutil.which(cmd[0]):
            continue
        out = util.capture(cmd, timeout=5)
        if rx:
            m = re.search(rx, out)
            if m:
                return int(m.group(1)), int(m.group(2))
        else:
            try:
                modes = [o["current_mode"] for o in json.loads(out) if o.get("current_mode")]
                if modes:
                    return modes[0]["width"], modes[0]["height"]
            except (ValueError, KeyError):
                pass
    return 1920, 1080


def make_wallpaper(p: dict) -> Path:
    w, h = screen_size()
    return wallpaper.render(w, h, paths.SHARE / "wallpapers" / f"aiws-geeko-{w}x{h}.png", p)


def apply(targets: list[str] | None = None) -> list[str]:
    p = palette()
    de = desktop.current()
    want = set(targets or ["wallpaper", "desktop", "terminals", "btop"])
    done: list[str] = []
    wp = make_wallpaper(p) if "wallpaper" in want else None
    if wp:
        done.append(f"wallpaper {wp.name}")
    if "desktop" in want:
        fn = {"kde": apply_kde, "gnome": apply_gnome, "hyprland": apply_hyprland, "sway": apply_sway}.get(de)
        if fn:
            done += fn(p, wp)
        elif wp:
            done.append(f"({de}: set {wp} as wallpaper in your desktop settings)")
    if "terminals" in want:
        done += apply_terminals(p)
    if "btop" in want:
        done += apply_btop(p)
    settings.set("theme.applied", p["id"])
    return done

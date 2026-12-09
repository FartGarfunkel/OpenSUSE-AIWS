"""AIWS Geeko theme: one palette (data/theme/*.json) applied everywhere.

Targets are applied per user and never overwrite your own config files:
terminals get an AIWS theme file plus a one-line include, KDE gets a
colour scheme, btop a theme file, the AIWS Hyprland session colour files
that its configs include. `aiws theme apply` is safe to re-run.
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
    if name is None:
        from . import retro
        if retro.active():       # AIWS Retro: everything AIWS themes glows in phosphor
            return retro.palette()
    name = name or settings.get("theme.name", "aiws-geeko")
    f = paths.DATA / "theme" / f"{name}.json"
    if not f.is_file():
        f = paths.DATA / "theme" / "aiws-geeko.json"       # a theme that is gone: the default
    with open(f, encoding="utf-8") as fh:
        return json.load(fh)


def themes() -> list[dict]:
    """Every colour theme: AIWS Geeko first, then Omarchy's (packaging/omarchy-themes.py)."""
    out = []
    for f in sorted((paths.DATA / "theme").glob("*.json")):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append({"id": p.get("id", f.stem), "name": p.get("name", f.stem), "mode": p.get("mode", "dark"),
                    "accent": p.get("ui", {}).get("accent", "")})
    return sorted(out, key=lambda t: (t["id"] != "aiws-geeko", t["name"].lower()))


def set_theme(theme_id: str) -> list[str]:
    """Switch the colour theme everywhere AIWS themes, both desktops included."""
    if not (paths.DATA / "theme" / f"{theme_id}.json").is_file():
        util.die(f"no theme {theme_id} (aiws theme list)")
    settings.set("theme.name", theme_id)
    targets = ["wallpaper", "desktop", "terminals", "btop", "editors", "agents"]
    if any(Path(d, "wayland-sessions", "aiws-hyprland.desktop").is_file() for d in ("/usr/share", "/usr/local/share")):
        targets.append("hyprland")         # the AIWS Hyprland desktop matches too
    return apply(targets)


def pick() -> int:
    """The theme menu (Super + Ctrl + Shift + Space, like Omarchy's): fuzzel on Hyprland,
    a list dialog elsewhere."""
    ts = themes()
    cur = settings.get("theme.name", "aiws-geeko")
    labels = [f"{t['name']}{'  (light)' if t['mode'] == 'light' else ''}" for t in ts]
    choice = ""
    if desktop.current() in ("hyprland", "sway") and shutil.which("fuzzel"):
        r = subprocess.run(["fuzzel", "--dmenu", "--prompt", "Theme ❯ ", "--select",
                            labels[next((i for i, t in enumerate(ts) if t["id"] == cur), 0)]],
                           input="\n".join(labels) + "\n", capture_output=True, text=True)
        choice = r.stdout.strip()
    elif shutil.which("kdialog"):
        r = subprocess.run(["kdialog", "--title", "Theme", "--combobox", "Colour theme for AIWS "
                            "(terminals, wallpaper, accent; the whole Hyprland desktop)", *labels,
                            "--default", labels[next((i for i, t in enumerate(ts) if t["id"] == cur), 0)]],
                           capture_output=True, text=True)
        choice = r.stdout.strip()
    if not choice or choice not in labels:
        return 1
    for item in set_theme(ts[labels.index(choice)]["id"]):
        util.say(item)
    return 0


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


STORE_API = "https://api.kde-look.org/ocs/v1/content/data/{id}"


def ensure_store_icons(name: str, store_id: int) -> bool:
    """Install a KDE Store icon theme for this user, exactly like Plasma's
    "Get New…" does: newest release via the store API, md5-checked, unpacked
    into ~/.local/share/icons. Not bundled in the ISO (no licence declared by
    its author), so it is fetched per user and needs the network once."""
    import hashlib
    import re as _re
    import tarfile
    import tempfile
    import urllib.request

    dest = DATA_HOME / "icons"
    if (dest / name / "index.theme").exists():
        return True
    try:
        req = urllib.request.Request(STORE_API.format(id=store_id), headers={"User-Agent": "aiws-theme"})
        with urllib.request.urlopen(req, timeout=20) as r:
            meta = r.read().decode("utf-8", "replace")
        url = _re.search(r"<downloadlink1>([^<]+)</downloadlink1>", meta)
        md5 = _re.search(r"<downloadmd5sum1>([0-9a-f]{32})</downloadmd5sum1>", meta)
        if not url:
            return False
        with tempfile.TemporaryDirectory() as tmp:
            arc = Path(tmp) / "icons.tar"
            with urllib.request.urlopen(url.group(1).replace("&amp;", "&"), timeout=120) as r, open(arc, "wb") as f:
                shutil.copyfileobj(r, f)
            if md5 and hashlib.md5(arc.read_bytes()).hexdigest() != md5.group(1):
                util.warn(f"{name}: checksum mismatch, not installing")
                return False
            with tarfile.open(arc) as t:
                tops = {m.name.split("/", 1)[0] for m in t.getmembers()}
                if tops != {name}:
                    util.warn(f"{name}: unexpected archive layout {sorted(tops)[:3]}")
                    return False
                dest.mkdir(parents=True, exist_ok=True)

                def icons_filter(member, path):
                    # Icon themes may link into the system Breeze set; allow
                    # exactly that, everything else gets the strict data filter.
                    if member.issym() and member.linkname.startswith("/usr/share/icons/") \
                            and ".." not in member.linkname:
                        return member.replace(uid=None, gid=None, uname=None, gname=None)
                    return tarfile.data_filter(member, path)

                # extract next to the target, then move into place: never half-installed
                stage = Path(tempfile.mkdtemp(prefix=".aiws-icons-", dir=dest))
                try:
                    t.extractall(stage, filter=icons_filter)
                    shutil.rmtree(dest / name, ignore_errors=True)
                    os.replace(stage / name, dest / name)
                finally:
                    shutil.rmtree(stage, ignore_errors=True)
        return (dest / name / "index.theme").exists()
    except (OSError, ValueError, tarfile.TarError) as e:
        util.warn(f"{name}: could not fetch from the KDE Store ({e}); using the fallback for now")
        return False


def _changeicons(icons: str) -> None:
    changeicons = next((c for c in ("/usr/libexec/plasma-changeicons", "/usr/lib64/libexec/plasma-changeicons",
                                    "/usr/lib/libexec/plasma-changeicons") if os.path.exists(c)), None)
    if changeicons:
        subprocess.call([changeicons, icons], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif shutil.which("kwriteconfig6"):
        subprocess.call(["kwriteconfig6", "--file", "kdeglobals", "--group", "Icons", "--key", "Theme", icons])


def current_icons() -> str:
    if not shutil.which("kreadconfig6"):
        return ""
    return util.capture(["kreadconfig6", "--group", "Icons", "--key", "Theme"], timeout=5).strip()


def store_icons_pending() -> bool:
    """The AIWS icons (a KDE Store theme, fetched per user) are still missing because the
    first login had no network, and the fallback AIWS put in their place is still in use
    (an icon theme the user picked stays)."""
    icons = settings.get("theme.kde_icons", "Breeze-openSUSE Dark Icons")
    if not icons or not settings.get("theme.kde_icons_store_id", 1339434):
        return False
    if (DATA_HOME / "icons" / icons / "index.theme").exists():
        return False
    return current_icons() in ("", "breeze", settings.get("theme.kde_icons_fallback", "breeze-dark"))


def fetch_store_icons() -> list[str]:
    """`aiws theme icons`: fetch the AIWS icons and use them (login retries this while pending)."""
    icons = settings.get("theme.kde_icons", "Breeze-openSUSE Dark Icons")
    store_id = settings.get("theme.kde_icons_store_id", 1339434)
    if not icons or not store_id:
        return []
    from .apps import online
    if not online():
        return []
    if not ensure_store_icons(icons, int(store_id)):
        return []
    _changeicons(icons)
    return [f"KDE icons {icons}"]


def apply_kde(p: dict, wp: Path | None) -> list[str]:
    if p.get("id") == "aiws-retro":     # AIWS Retro has its own look (retro.py)
        from . import retro
        return retro.write_art(p) + ["AIWS Retro look (aiws retro)"]
    done = []
    d = DATA_HOME / "color-schemes"
    d.mkdir(parents=True, exist_ok=True)
    (d / "AIWSGeeko.colors").write_text(kde_colors(p))   # still offered as an option
    # Defaults: Breeze Dark global theme + Breeze Dark icons (settings: theme.kde_*)
    laf = settings.get("theme.kde_lookandfeel", "org.kde.breezedark.desktop")
    if laf and shutil.which("plasma-apply-lookandfeel"):
        # no --resetLayout: panels, widgets and the desk stay as they are
        subprocess.call(["plasma-apply-lookandfeel", "--apply", laf],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        done.append(f"KDE global theme {laf}")
    scheme = settings.get("theme.kde_colors", "BreezeDark")
    if scheme and shutil.which("plasma-apply-colorscheme"):
        subprocess.call(["plasma-apply-colorscheme", scheme], stdout=subprocess.DEVNULL)
        done.append(f"KDE colours {scheme}")
    icons = settings.get("theme.kde_icons", "Breeze-openSUSE Dark Icons")
    store_id = settings.get("theme.kde_icons_store_id", 1339434)
    if icons and store_id and not ensure_store_icons(icons, int(store_id)):
        icons = settings.get("theme.kde_icons_fallback", "breeze-dark")
    if icons:
        _changeicons(icons)
        done.append(f"KDE icons {icons}")
    if wp and shutil.which("plasma-apply-wallpaperimage"):
        subprocess.call(["plasma-apply-wallpaperimage", str(wp)], stdout=subprocess.DEVNULL)
        done.append("KDE wallpaper")
    if wp and shutil.which("kwriteconfig6"):   # lock screen shows the same wallpaper
        subprocess.call(["kwriteconfig6", "--file", "kscreenlockerrc", "--group", "Greeter", "--group", "Wallpaper",
                         "--group", "org.kde.image", "--group", "General", "--key", "Image", wp.as_uri()])
        subprocess.call(["kwriteconfig6", "--file", "kscreenlockerrc", "--group", "Greeter", "--group", "Wallpaper",
                         "--group", "org.kde.image", "--group", "General", "--key", "PreviewImage", wp.as_uri()])
        done.append("lock screen wallpaper")
    if wp and os.path.isdir("/usr/share/sddm/themes") and settings.get("theme.login_wallpaper", True):
        # the login screen (SDDM) is system-wide: only change it without a prompt
        if util.can_sudo_silently() and util.privileged("login-wallpaper", str(wp), check=False) == 0:
            done.append("login screen wallpaper")
    w = shutil.which("kwriteconfig6")
    if w:  # accent from the colour scheme, not the default blue
        subprocess.call([w, "--file", "kdeglobals", "--group", "General", "--key", "accentColorFromWallpaper", "false"])
        subprocess.call([w, "--file", "kdeglobals", "--group", "General", "--key", "AccentColor", _rgb(p["ui"]["accent"])])
    # Konsole
    kd = DATA_HOME / "konsole"
    kd.mkdir(parents=True, exist_ok=True)
    (kd / "AIWSGeeko.colorscheme").write_text(konsole_colorscheme(p))
    shell = _login_shell()
    t = p["terminal"]
    (kd / "AIWS.profile").write_text(
        f"[Appearance]\nColorScheme=AIWSGeeko\nFont={t['font']},{t['font_size']},-1,5,400,0,0,0,0,0,0,0,0,0,0,1\n"
        "UseFontLineChararacters=true\n\n[General]\n"
        f"Command={shell}\nName=AIWS\nParent=FALLBACK/\nTerminalMargin=8\n\n"
        "[Scrolling]\nHistoryMode=2\nScrollBarPosition=2\n\n[Interaction]\nAutoCopySelectedText=true\n")
    if w:
        subprocess.call([w, "--file", "konsolerc", "--group", "Desktop Entry", "--key", "DefaultProfile", "AIWS.profile"])
        # as clean as kitty and the desk: no toolbars, menu bar or split headers (the panes'
        # keys: aiws keys list); the scroll bar is hidden in the profile above
        for groups, key, value in ((["MainWindow", "Toolbar mainToolBar"], "Hidden", "true"),
                                   (["MainWindow", "Toolbar sessionToolbar"], "Hidden", "true"),
                                   (["KonsoleWindow"], "ShowMenuBarByDefault", "false"),
                                   (["SplitView"], "SplitViewVisibility", "AlwaysHideSplitHeader")):
            args = [w, "--file", "konsolerc"]
            for g in groups:
                args += ["--group", g]
            subprocess.call(args + ["--key", key, value])
    done.append("Konsole")
    from . import glass
    if glass.plasma_enabled():   # the scheme above is solid: keep the glass look
        done += glass.apply_kde(True)
    return done


def konsole_colorscheme(p: dict) -> str:
    a, t = p["ansi"], p["terminal"]
    names = ["black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"]
    from . import glass
    out = [f"[General]\nDescription={p['name']}\nOpacity={glass.terminal_opacity_or(t['opacity'])}\nBlur=true\n",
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


# Omarchy's pane keys (its tmux/herdr scheme), the same in kitty, Konsole and herdr.
KITTY_PANES = """
# Panes: Omarchy keys (see `aiws keys list`)
enabled_layouts splits,stack
map alt+enter launch --location=hsplit --cwd=current
map alt+shift+enter launch --location=vsplit --cwd=current
map alt+escape close_window
# the classic split keys too (Terminator / Tilix style)
map ctrl+shift+e launch --location=vsplit --cwd=current
map ctrl+shift+o launch --location=hsplit --cwd=current
map ctrl+shift+d close_window
map ctrl+alt+left neighboring_window left
map ctrl+alt+right neighboring_window right
map ctrl+alt+up neighboring_window up
map ctrl+alt+down neighboring_window down
map ctrl+alt+shift+left resize_window narrower 3
map ctrl+alt+shift+right resize_window wider 3
map ctrl+alt+shift+up resize_window taller 2
map ctrl+alt+shift+down resize_window shorter 2
map ctrl+alt+z toggle_layout stack
"""


def _login_shell() -> str:
    """The account's login shell (fish by default on AIWS), not $SHELL: that one is
    stale until the next login after `aiws shell fish|bash`."""
    from .shell import login_shell
    return login_shell()


def _kitty_shell_conf() -> str:
    """AIWS Shell keys + safe remote control (kitty.py). Setting shell.kitty_keys=false leaves them out."""
    if not settings.get("shell.kitty_keys", True):
        return ""
    from .kitty import CONF
    return CONF


TERMINAL_ICON = desktop.TERMINAL_ICON   # the user's chameleon inside the AIWS hexagon
_OWNED = "X-AIWS-Owned=true"


def _terminal_icons() -> bool:
    """kitty windows (and its menu entry) show the AIWS terminal icon instead of the cat:
    a per-user copy of kitty's own .desktop entry with only Icon= changed. Rewritten
    from the package's entry every time (kitty updates carry over); a kitty.desktop
    the user made is left alone. Also moves older AIWS agent/model launchers off the
    generic terminal icon (to the AIWS logo, like every AI tool)."""
    apps = paths.USER_HOME / ".local" / "share" / "applications"
    dst = apps / "kitty.desktop"
    dirs = [d for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    src = next((Path(d) / "applications" / "kitty.desktop" for d in dirs
                if (Path(d) / "applications" / "kitty.desktop").is_file()), None)
    changed = False
    try:
        mine = dst.is_file() and _OWNED in dst.read_text(encoding="utf-8", errors="replace")
        if dst.exists() and not mine:
            pass                                            # the user's own entry
        elif src is None:
            if mine:
                dst.unlink()                                # kitty was removed
                changed = True
        else:
            out = []
            for line in src.read_text(encoding="utf-8").splitlines():
                out.append(f"Icon={TERMINAL_ICON}" if line.startswith("Icon=") else line)
                if line.strip() == "[Desktop Entry]":
                    out.append(_OWNED)
            new = "\n".join(out) + "\n"
            if not mine or dst.read_text(encoding="utf-8") != new:
                apps.mkdir(parents=True, exist_ok=True)
                dst.write_text(new, encoding="utf-8")
                changed = True
        # agent / model launchers AIWS wrote with the generic terminal icon: the AI logo
        for f in [*apps.glob("aiws-agent-*.desktop"), *apps.glob("aiws-model-*.desktop")]:
            txt = f.read_text(encoding="utf-8")
            if "X-AIWS=true" in txt and "\nIcon=utilities-terminal\n" in txt:
                f.write_text(txt.replace("\nIcon=utilities-terminal\n", f"\nIcon={desktop.AI_ICON}\n"), encoding="utf-8")
                changed = True
    except OSError:
        return False
    if changed:
        _refresh_app_cache()
    return changed


def _refresh_app_cache() -> None:
    """KDE's application cache: windows pick up a changed icon now, not after a re-login."""
    if shutil.which("kbuildsycoca6"):
        subprocess.Popen(["kbuildsycoca6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


def apply_terminals(p: dict) -> list[str]:
    from . import glass
    t, cols, done = dict(p["terminal"]), _ansi_list(p), []
    t["opacity"] = glass.terminal_opacity_or(t["opacity"])
    # kitty
    kd = CFG / "kitty"
    kd.mkdir(parents=True, exist_ok=True)
    (kd / "aiws-geeko.conf").write_text(
        "# AIWS Geeko (managed by aiws theme)\n"
        f"shell {_login_shell()} --login\n"
        f"font_family {t['font']}\nfont_size {t['font_size']}\nbackground {t['background']}\n"
        f"foreground {t['foreground']}\ncursor {t['cursor']}\nselection_background {t['selection_bg']}\n"
        f"selection_foreground {t['selection_fg']}\nbackground_opacity {t['opacity']}\n"
        + ("background_blur 32\n" if float(t["opacity"]) < 1 else "")
        + (f"transparent_background_colors {glass.kitty_tui_glass(float(t['opacity']))}\n"
           if float(t["opacity"]) < 1 else "")
        + f"active_border_color {p['ui']['accent']}\ninactive_border_color {p['ui']['line']}\n"
        f"active_tab_background {p['ui']['accent_dark']}\ninactive_tab_background {p['ui']['bg2']}\n"
        f"url_color {p['ui']['link']}\nwindow_padding_width 8\nconfirm_os_window_close 0\n"
        # kitty would reopen every window maximized after one was closed maximized, and
        # auto-tiling (Krohnkite, Omarchy style) leaves maximized windows alone
        "remember_window_size no\ninitial_window_width 110c\ninitial_window_height 32c\n"
        + "".join(f"color{i} {c}\n" for i, c in enumerate(cols))
        + KITTY_PANES + _kitty_shell_conf())
    _ensure_line(kd / "kitty.conf", "include aiws-geeko.conf", top=True)
    done.append("kitty")
    if _terminal_icons():
        done.append("terminal icon (AIWS chameleon)")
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


# ---- editors (VS Code, Zed): dark, AIWS accent, native (glass) title bars -------------

ZED_RETRO = "AIWS Retro"


def zed_retro_theme(p: dict) -> dict:
    """AIWS Retro as a Zed theme (~/.config/zed/themes/aiws-retro.json): the phosphor
    palette for the whole editor, its panels, syntax and terminal."""
    u, x = p["ui"], p["ansi"]

    def a(c: str, alpha: str) -> str:
        return c + alpha
    style = {
        "background": u["bg0"], "surface.background": u["bg1"], "elevated_surface.background": u["bg1"],
        "border": u["line"], "border.variant": u["bg3"], "border.focused": u["fg"], "border.selected": u["fg"],
        "border.transparent": "#00000000", "border.disabled": u["bg3"],
        "element.background": u["bg2"], "element.hover": u["bg3"], "element.active": u["bg3"],
        "element.selected": u["bg3"], "element.disabled": u["bg1"],
        "ghost_element.background": "#00000000", "ghost_element.hover": u["bg2"], "ghost_element.active": u["bg3"],
        "ghost_element.selected": u["bg3"], "ghost_element.disabled": "#00000000",
        "drop_target.background": a(u["fg"], "22"),
        "text": u["fg"], "text.muted": u["fg_dim"], "text.placeholder": u["fg_faint"], "text.disabled": u["fg_faint"],
        "text.accent": u["accent_bright"],
        "icon": u["fg"], "icon.muted": u["fg_dim"], "icon.disabled": u["fg_faint"], "icon.placeholder": u["fg_faint"],
        "icon.accent": u["accent_bright"],
        "status_bar.background": u["bg1"], "title_bar.background": u["bg1"], "title_bar.inactive_background": u["bg0"],
        "toolbar.background": u["bg0"], "tab_bar.background": u["bg1"], "tab.inactive_background": u["bg1"],
        "tab.active_background": u["bg0"], "panel.background": u["bg1"], "panel.focused_border": u["fg"],
        "pane.focused_border": u["fg"], "search.match_background": a(u["fg"], "44"),
        "scrollbar.thumb.background": a(u["fg"], "33"), "scrollbar.thumb.hover_background": a(u["fg"], "55"),
        "scrollbar.thumb.border": "#00000000", "scrollbar.track.background": "#00000000",
        "scrollbar.track.border": u["bg2"],
        "editor.foreground": u["fg"], "editor.background": u["bg0"], "editor.gutter.background": u["bg0"],
        "editor.subheader.background": u["bg1"], "editor.active_line.background": u["bg1"],
        "editor.highlighted_line.background": u["bg2"], "editor.line_number": u["fg_faint"],
        "editor.active_line_number": u["fg"], "editor.invisible": u["bg3"], "editor.wrap_guide": u["bg2"],
        "editor.active_wrap_guide": u["bg3"], "editor.indent_guide": u["bg2"], "editor.indent_guide_active": u["bg3"],
        "editor.document_highlight.read_background": a(u["fg"], "22"),
        "editor.document_highlight.write_background": a(u["fg"], "33"),
        "terminal.background": u["bg0"], "terminal.foreground": u["fg"], "terminal.bright_foreground": u["accent_bright"],
        "terminal.dim_foreground": u["fg_dim"], "terminal.ansi.background": u["bg0"],
        "link_text.hover": u["accent_bright"],
        "conflict": x["yellow"], "created": u["fg"], "deleted": x["red"], "modified": x["yellow"], "renamed": u["fg"],
        "error": x["red"], "warning": x["yellow"], "info": u["fg"], "hint": u["fg_dim"], "success": u["fg"],
        "predictive": u["fg_faint"], "unreachable": u["fg_faint"], "ignored": u["fg_faint"], "hidden": u["fg_faint"],
        "players": [{"cursor": u["fg"], "background": u["fg"], "selection": a(u["fg"], "3d")}],
        "accents": [u["fg"], u["accent_bright"], u["fg_dim"]],
        "syntax": {k: {"color": c, **({"font_style": "italic"} if k == "comment" else {})} for k, c in (
            ("comment", u["fg_faint"]), ("comment.doc", u["fg_faint"]), ("keyword", u["accent_bright"]),
            ("string", u["fg_dim"]), ("string.escape", u["accent_bright"]), ("number", u["accent_bright"]),
            ("boolean", u["accent_bright"]), ("constant", u["accent_bright"]), ("function", u["fg"]),
            ("type", u["accent_bright"]), ("variable", u["fg"]), ("property", u["fg"]), ("attribute", u["fg_dim"]),
            ("tag", u["accent_bright"]), ("operator", u["fg_dim"]), ("punctuation", u["fg_dim"]),
            ("title", u["accent_bright"]), ("link_text", u["fg"]), ("link_uri", u["fg_dim"]))},
    }
    for name in ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white"):
        style[f"terminal.ansi.{name}"] = x[name]
        style[f"terminal.ansi.bright_{name}"] = x[f"bright_{name}"]
        style[f"terminal.ansi.dim_{name}"] = x[name]
    return {"$schema": "https://zed.dev/schema/themes/v0.2.0.json", "name": ZED_RETRO, "author": "OpenSUSE AIWS",
            "themes": [{"name": ZED_RETRO, "appearance": "dark", "style": style}]}


def _editor_keys(p: dict) -> dict[str, dict]:
    t, ui = p["terminal"], p["ui"]
    acc = ui["accent"]
    if p.get("id") == "aiws-retro":     # AIWS Retro: the phosphor through and through
        bg0, bg1, bg2, fg, dim = ui["bg0"], ui["bg1"], ui["bg2"], ui["fg"], ui["fg_dim"]
        return {
            "vscode": {
                "workbench.colorTheme": "Default Dark Modern",
                "window.titleBarStyle": "native",
                "editor.fontFamily": f"'{t['font']}', monospace",
                "terminal.integrated.fontFamily": f"'{t['font']}'",
                "workbench.colorCustomizations": {
                    "focusBorder": fg, "foreground": fg, "descriptionForeground": dim, "icon.foreground": fg,
                    "editor.background": bg0, "editor.foreground": fg, "editorLineNumber.foreground": ui["fg_faint"],
                    "editorLineNumber.activeForeground": fg, "editorCursor.foreground": fg,
                    "editor.selectionBackground": fg + "3d", "editor.lineHighlightBackground": bg1,
                    "sideBar.background": bg1, "sideBar.foreground": fg, "activityBar.background": bg1,
                    "activityBar.foreground": fg, "activityBar.inactiveForeground": dim, "activityBar.activeBorder": fg,
                    "statusBar.background": bg1, "statusBar.foreground": fg, "titleBar.activeBackground": bg1,
                    "titleBar.activeForeground": fg, "tab.activeBackground": bg0, "tab.inactiveBackground": bg1,
                    "tab.activeForeground": fg, "tab.inactiveForeground": dim, "tab.activeBorderTop": fg,
                    "editorGroupHeader.tabsBackground": bg1, "panel.background": bg1, "panelTitle.activeBorder": fg,
                    "terminal.background": bg0, "terminal.foreground": fg, "input.background": bg0,
                    "input.foreground": fg, "input.border": ui["line"], "dropdown.background": bg1,
                    "list.activeSelectionBackground": bg2, "list.activeSelectionForeground": ui["accent_bright"],
                    "list.hoverBackground": bg2, "button.background": ui["accent_dark"], "button.foreground": fg,
                    "progressBar.background": fg, "badge.background": ui["accent_dark"], "textLink.foreground": fg},
            },
            "zed": {
                "theme": {"mode": "dark", "light": "One Light", "dark": ZED_RETRO},
                "buffer_font_family": t["font"],
                "ui_font_family": t["font"],
                "terminal": {"font_family": t["font"]},
                "experimental.theme_overrides": {"border.focused": acc, "text.accent": acc, "icon.accent": acc},
            },
        }
    return {
        "vscode": {
            "workbench.colorTheme": "Default Dark Modern",
            "window.titleBarStyle": "native",           # the Breeze (glass) window frame
            "editor.fontFamily": f"'{t['font']}', monospace",
            "terminal.integrated.fontFamily": f"'{t['font']}'",
            "workbench.colorCustomizations": {
                "focusBorder": acc, "button.background": ui["accent_dark"], "progressBar.background": acc,
                "activityBarBadge.background": ui["accent_dark"], "statusBarItem.remoteBackground": ui["accent_dark"],
                "tab.activeBorderTop": acc, "panelTitle.activeBorder": acc, "activityBar.activeBorder": acc,
                "textLink.foreground": ui["link"]},
        },
        "zed": {
            "theme": {"mode": "dark", "light": "One Light", "dark": "One Dark"},
            "buffer_font_family": t["font"],
            "ui_font_family": ".SystemUIFont",
            "terminal": {"font_family": t["font"]},
            "experimental.theme_overrides": {"border.focused": acc, "text.accent": acc, "icon.accent": acc},
        },
    }


def _merge_owned(path: Path, wanted: dict, owner_key: str) -> bool:
    """Add our keys to an editor's settings.json without overriding the user:
    a key is written if it is absent, or still holds the value AIWS put there."""
    import json as _json
    owned = settings.get(owner_key) or {}
    try:
        cur = _json.loads(path.read_text()) if path.exists() and path.read_text().strip() else {}
    except (OSError, ValueError):
        return False                       # comments / unusual JSON: leave the user's file alone
    if not isinstance(cur, dict):
        return False
    changed = False
    for k, v in wanted.items():
        if k not in cur or (k in owned and cur[k] == owned[k]):
            if cur.get(k) != v:
                cur[k] = v
                changed = True
            owned[k] = v
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_json.dumps(cur, indent=2) + "\n")
    settings.set(owner_key, owned)
    return True


def apply_editors(p: dict) -> list[str]:
    done = []
    keys = _editor_keys(p)
    targets = (("vscode", CFG / "Code" / "User" / "settings.json", shutil.which("code"), "VS Code"),
               ("zed", CFG / "zed" / "settings.json", shutil.which("zeditor") or shutil.which("zed"), "Zed"))
    for name, path, installed, label in targets:
        if not installed and not path.exists():
            continue
        if name == "zed" and p.get("id") == "aiws-retro":     # Zed reads its themes from this folder
            import json as _json
            tf = path.parent / "themes" / "aiws-retro.json"
            tf.parent.mkdir(parents=True, exist_ok=True)
            tf.write_text(_json.dumps(zed_retro_theme(p), indent=2) + "\n")
        if _merge_owned(path, keys[name], f"theme.editor_owned.{name}"):
            done.append(f"{label} (" + ("AIWS Retro" if p.get("id") == "aiws-retro" else "dark, AIWS accent") + ")")
    return done


_MISSING = object()


def _toml_set(path: Path, section: str, key: str, value, owner_key: str) -> bool | None:
    """[section] key = value in a TOML config, without overriding the user: only when
    the key is absent or still holds what AIWS wrote. Line edits only (comments and
    layout stay), and the result must parse with the new value or nothing is written.
    True = written, False = left alone (user's choice / already set), None = unreadable."""
    import json as _json
    import re
    import tomllib
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        data = tomllib.loads(text)
    except (OSError, tomllib.TOMLDecodeError):
        return None
    sec = data.get(section, {})
    if not isinstance(sec, dict):
        return None
    owned = settings.get(owner_key) or {}
    tag = f"{section}.{key}"
    cur = sec.get(key, _MISSING)
    if cur is not _MISSING and not (tag in owned and cur == owned[tag]):
        return False                                   # the user's own choice
    owned[tag] = value
    settings.set(owner_key, owned)
    if cur == value:
        return False
    line = f"{key} = {_json.dumps(value)}"              # str / bool: same syntax in TOML
    lines = text.splitlines()
    head = next((i for i, ln in enumerate(lines) if ln.strip() == f"[{section}]"), None)
    if head is None:
        new = text.rstrip("\n") + ("\n\n" if text.strip() else "") + f"[{section}]\n{line}\n"
    else:
        end = next((i for i in range(head + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
        at = next((i for i in range(head + 1, end) if re.match(rf"\s*{re.escape(key)}\s*=", lines[i])), None)
        if at is None:
            lines.insert(head + 1, line)
        else:
            lines[at] = line
        new = "\n".join(lines) + "\n"
    try:
        if tomllib.loads(new).get(section, {}).get(key) != value:
            return None
    except tomllib.TOMLDecodeError:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".aiws-tmp")
    tmp.write_text(new, encoding="utf-8")
    os.replace(tmp, path)
    return True


# Omarchy's apps (Files, Media Viewer, Plain, ... packaging/omarchy-apps) take their colours
# from Omarchy's current theme and follow changes live. Always under ~/.local/state (they
# do not read XDG_STATE_HOME).
OMARCHY_THEME = paths.USER_HOME / ".local" / "state" / "omarchy" / "current" / "theme"


def omarchy_colors(p: dict) -> dict[str, str]:
    """The palette as Omarchy's colors.toml: an Omarchy theme's own values as they are,
    AIWS Geeko (and any other palette) mapped onto the same names."""
    if p.get("omarchy_colors"):
        return dict(p["omarchy_colors"])
    ui, a, term = p["ui"], p["ansi"], p["terminal"]
    return {
        "mode": p.get("mode", "dark"),
        "accent": ui["accent"], "selection": term.get("selection_bg", ui["line"]), "muted": ui["fg_faint"],
        "background": term["background"], "dark_background": ui["bg1"], "darker_background": ui["bg0"],
        "lighter_background": ui["bg3"],
        "foreground": ui["fg"], "dark_foreground": ui["fg_faint"], "light_foreground": ui["fg"],
        "bright_foreground": a["bright_white"],
        "red": a["red"], "yellow": a["yellow"], "orange": ui.get("neutral", a["yellow"]), "green": a["green"],
        "cyan": a["cyan"], "blue": a["blue"], "magenta": a["magenta"], "brown": ui["accent_dark"],
        "bright_red": a["bright_red"], "bright_yellow": a["bright_yellow"], "bright_green": a["bright_green"],
        "bright_cyan": a["bright_cyan"], "bright_blue": a["bright_blue"], "bright_magenta": a["bright_magenta"],
    }


def apply_omarchy_apps(p: dict, wp: Path | None = None) -> list[str]:
    """Omarchy's current theme, for Omarchy's apps and shell (they follow it live): the
    colours, the theme's name, and the background the shell draws (the AIWS wallpaper).
    Rewritten only on change; an Omarchy installation's own theme link is left alone."""
    d = OMARCHY_THEME
    if d.is_symlink():
        return []
    try:
        wp = wp or make_wallpaper(p)
        link = d.parent / "background"
        if wp and wp.is_file() and (not link.is_symlink() or os.readlink(link) != str(wp)):
            d.parent.mkdir(parents=True, exist_ok=True)
            tmp = d.parent / ".background.aiws"
            tmp.unlink(missing_ok=True)
            tmp.symlink_to(wp)
            tmp.replace(link)
        name = d.parent / "theme.name"
        if not name.is_file() or name.read_text(encoding="utf-8").strip() != p.get("id", "aiws-geeko"):
            name.write_text(p.get("id", "aiws-geeko") + "\n", encoding="utf-8")
    except OSError:
        pass
    body = "# Written by AIWS (aiws theme): the current AIWS colour theme, for Omarchy's apps\n" + "".join(
        f'{k} = "{v}"\n' for k, v in omarchy_colors(p).items())
    f = d / "colors.toml"
    try:
        if f.is_file() and f.read_text(encoding="utf-8") == body:
            return []
        d.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(body, encoding="utf-8")
        tmp.replace(f)                  # one change for the apps' file watchers
    except OSError:
        return []
    return [f"Omarchy apps: {p.get('name', 'AIWS')} colours"]


def apply_agents(p: dict) -> list[str]:
    """Coding-agent TUIs on the terminal's own canvas: Glass (translucency + blur) shows
    through them and they take the AIWS terminal colours. Claude Code and Codex already
    draw that way; Grok Build and OpenCode get their terminal themes. Never over a theme
    the user picked (see _toml_set / _merge_owned)."""
    import json as _json
    done = []
    home = paths.USER_HOME
    grok = Path(os.environ.get("GROK_HOME", home / ".grok"))
    if grok.is_dir():
        cfg = grok / "config.toml"
        a = _toml_set(cfg, "ui", "theme", "terminal", "theme.agent_owned.grok")
        # the terminal theme is still rolling out; this enables it locally
        b = _toml_set(cfg, "features", "terminal_theme", True, "theme.agent_owned.grok")
        if a or b:
            done.append("Grok Build (terminal theme: see-through)")
    oc = CFG / "opencode"
    if oc.is_dir() or shutil.which("opencode") or (home / ".opencode" / "bin" / "opencode").exists():
        kv = paths.USER_HOME / ".local" / "state" / "opencode" / "kv.json"
        try:
            picked = bool(_json.loads(kv.read_text()).get("theme"))     # chosen in OpenCode 1's /theme
        except (OSError, ValueError, AttributeError):
            picked = False
        if not picked:
            # AIWS Retro: its own theme, so an AI's replies are in colour (amber headings, cyan
            # code, blue links...) on the see-through canvas; elsewhere the terminal's colours
            name = "system"
            if p.get("id") == "aiws-retro":
                write_opencode_theme(p, oc / "themes" / f"{OPENCODE_RETRO_THEME}.json")
                name = OPENCODE_RETRO_THEME
            # the value AIWS put there before (system) may be swapped, never the user's own
            mine = ("system", OPENCODE_RETRO_THEME)
            old1 = (settings.get("theme.agent_owned.opencode1") or {}).get("theme")
            old2 = (settings.get("theme.agent_owned.opencode") or {}).get("theme")
            if not isinstance(old2, dict) or not old2:
                old2 = {"name": old1} if old1 in mine else {}   # OpenCode 2 migrated AIWS's tui.json value
            if old1 in mine and old1 != name:
                _swap_owned(oc / "tui.json", "theme", old1, "theme.agent_owned.opencode1")
            if old2.get("name") in mine and old2.get("name") != name:
                _swap_owned(oc / "cli.json", "theme", old2, "theme.agent_owned.opencode")
            # OpenCode 1 reads tui.json; OpenCode 2 migrates it into cli.json on its first start
            ok = _merge_owned(oc / "tui.json", {"theme": name}, "theme.agent_owned.opencode1")
            if (oc / "cli.json").exists():
                ok = _merge_owned(oc / "cli.json", {"theme": {"name": name}}, "theme.agent_owned.opencode") or ok
            if ok:
                done.append(f"OpenCode ({name} theme: see-through, " + ("AIWS Retro colours)" if name != "system"
                                                                         else "terminal colours)"))
    return done


OPENCODE_RETRO_THEME = "aiws-retro"


def _swap_owned(path: Path, key: str, value, owner_key: str) -> None:
    """Forget a value AIWS wrote (so _merge_owned may write the new one), but only while the
    file still holds exactly that value - the user's own choice is never touched."""
    import json as _json
    try:
        cur = _json.loads(path.read_text())
    except (OSError, ValueError):
        return
    if isinstance(cur, dict) and cur.get(key) == value:
        del cur[key]
        path.write_text(_json.dumps(cur, indent=2) + "\n")
        owned = settings.get(owner_key) or {}
        owned.pop(key, None)
        settings.set(owner_key, owned)


def opencode_theme(p: dict) -> dict:
    """An OpenCode theme from an AIWS palette: the canvas left to the terminal (Glass shows
    through), the text in the phosphor, and colour where an AI's reply has meaning -
    headings amber, code cyan, links blue, emphasis magenta, errors red."""
    u, a = p["ui"], p["ansi"]
    t = {
        "primary": a["yellow"], "secondary": a["cyan"], "accent": a["yellow"],
        "error": a["red"], "warning": a["yellow"], "success": u["fg"], "info": a["cyan"],
        "text": u["fg"], "textMuted": u["fg_dim"],
        "background": "none", "backgroundPanel": u["bg1"], "backgroundElement": u["bg2"],
        "backgroundMenu": u["bg1"],
        "border": u["line"], "borderActive": u["fg"], "borderSubtle": u["bg3"],
        "diffAdded": u["fg"], "diffRemoved": a["red"], "diffContext": u["fg_dim"],
        "diffHunkHeader": a["cyan"], "diffHighlightAdded": u["accent_bright"],
        "diffHighlightRemoved": a["bright_red"], "diffAddedBg": u["bg3"], "diffRemovedBg": "#2a0d0d",
        "diffContextBg": "none", "diffLineNumber": u["fg_faint"],
        "diffAddedLineNumberBg": u["bg3"], "diffRemovedLineNumberBg": "#2a0d0d",
        "markdownText": u["fg"], "markdownHeading": a["yellow"], "markdownLink": a["blue"],
        "markdownLinkText": a["cyan"], "markdownCode": a["cyan"], "markdownBlockQuote": u["fg_dim"],
        "markdownEmph": a["magenta"], "markdownStrong": u["accent_bright"],
        "markdownHorizontalRule": u["line"], "markdownListItem": a["yellow"],
        "markdownListEnumeration": a["yellow"], "markdownImage": a["blue"],
        "markdownImageText": a["cyan"], "markdownCodeBlock": u["fg"],
        "syntaxComment": u["fg_faint"], "syntaxKeyword": a["magenta"], "syntaxFunction": a["blue"],
        "syntaxVariable": u["fg"], "syntaxString": a["yellow"], "syntaxNumber": a["bright_red"],
        "syntaxType": a["cyan"], "syntaxOperator": u["fg_dim"], "syntaxPunctuation": u["fg_dim"],
    }
    return {"$schema": "https://opencode.ai/theme.json", "theme": t}


def write_opencode_theme(p: dict, path: Path) -> None:
    import json as _json
    path.parent.mkdir(parents=True, exist_ok=True)
    text = _json.dumps(opencode_theme(p), indent=2) + "\n"
    if not path.exists() or path.read_text() != text:
        path.write_text(text)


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


# Hyprland 0.53+ reads Lua (hyprland.lua), not hyprlang. The AIWS Hyprland
# session keeps its config in ~/.config/hypr/aiws/ (data/hypr/user, copied by
# start-aiws-hyprland); these are the colour files in there that aiws owns.
HYPR_AIWS = CFG / "hypr" / "aiws"
_GENERATED = "generated by `aiws theme apply` from the {name} palette; edits are overwritten"


def hyprland_session_files(p: dict) -> dict[str, str]:
    """Geeko colours for Hyprland, hyprlock, waybar, mako and fuzzel, keyed by path in HYPR_AIWS."""
    u = p["ui"]
    h = lambda c: c.lstrip("#")  # noqa: E731
    note = _GENERATED.format(name=p["name"])
    active = f'{{ colors = {{ "rgba({h(u["accent_bright"])}ee)", "rgba({h(u["accent2"])}ee)" }}, angle = 45 }}'
    inactive = f'"rgba({h(u["line"])}aa)"'
    return {
        "theme.lua": (
            f"-- {note}\n"
            "hl.config({\n"
            f"  general = {{ col = {{ active_border = {active}, inactive_border = {inactive} }} }},\n"
            f"  group = {{ col = {{ border_active = {active}, border_inactive = {inactive} }} }},\n"
            f'  misc = {{ background_color = "rgb({h(u["bg0"])})" }},\n'
            "})\n"
            "-- title bars (default/titlebars.lua), like Omarchy's: the raised background, the text colour\n"
            f'if aiws then aiws.titlebar = {{ bar = "rgb({h(u["bg3"])})", text = "rgb({h(u["fg"])})" }} end\n'
            + _hypr_retro(p)),
        **_hypr_retro_shader(p),
        "hyprlock-colors.conf": (
            f"# {note}\n"
            f"$background = rgba({_rgb(u['bg0'])}, 1.0)\n"
            f"$inner_color = rgba({_rgb(u['bg1'])}, 0.85)\n"
            f"$outer_color = rgba({_rgb(u['accent'])}, 1.0)\n"
            f"$font_color = rgba({_rgb(u['fg'])}, 1.0)\n"
            f"$check_color = rgba({_rgb(u['accent2'])}, 1.0)\n"
            f"$fail_color = rgba({_rgb(u['negative'])}, 1.0)\n"
            f"$accent_color = rgba({_rgb(u['accent_bright'])}, 1.0)\n"),
        "waybar/colors.css": (
            f"/* {note} */\n"
            f"@define-color background {u['bg0']};\n@define-color background_alt {u['bg2']};\n"
            f"@define-color foreground {u['fg']};\n@define-color foreground_dim {u['fg_dim']};\n"
            f"@define-color line {u['line']};\n@define-color accent {u['accent']};\n"
            f"@define-color accent_bright {u['accent_bright']};\n@define-color accent2 {u['accent2']};\n"
            f"@define-color warning {u['neutral']};\n@define-color critical {u['negative']};\n"),
        "mako/colors": (
            f"# {note}\n"
            f"background-color={u['bg1']}ee\ntext-color={u['fg']}\nborder-color={u['accent']}\n"
            f"progress-color=over {u['accent_dark']}\n"),  # global options only: included at the top
        "fuzzel/colors.ini": (
            f"# {note}\n[colors]\n"
            f"background={h(u['bg1'])}f2\ntext={h(u['fg'])}ff\nprompt={h(u['accent'])}ff\n"
            f"placeholder={h(u['fg_faint'])}ff\ninput={h(u['fg'])}ff\nmatch={h(u['accent_bright'])}ff\n"
            f"selection={h(u['accent_dark'])}ff\nselection-text=ffffffff\n"
            f"selection-match={h(u['accent_bright'])}ff\ncounter={h(u['fg_dim'])}ff\n"
            f"border={h(u['accent'])}ff\n"),
    }


def _hypr_retro(p: dict) -> str:
    """AIWS Retro on Hyprland (the desktop next to it): square, solid and still like the
    retro desktop, the terminal font, and the CRT as Hyprland's own screen shader."""
    if p.get("id") != "aiws-retro":
        return ""
    from . import retro
    u, font = p["ui"], p["retro"]["font"]
    h = lambda c: c.lstrip("#")  # noqa: E731
    shader = HYPR_AIWS / "retro-crt.frag"         # written with the other session files
    crt = retro.crt() or retro.colors() != "full"     # the tube, or the colour mode alone
    return (
        "-- AIWS Retro (aiws retro): square, solid and still; the CRT as a screen shader\n"
        "hl.config({\n"
        f'  general = {{ border_size = 1, gaps_in = 3, gaps_out = 6, col = {{ active_border = "rgb({h(u["fg"])})", '
        f'inactive_border = "rgb({h(u["line"])})" }} }},\n'
        "  decoration = { rounding = 0, active_opacity = 1.0, inactive_opacity = 1.0,\n"
        "                 shadow = { enabled = false }, blur = { enabled = false }"
        + (f', screen_shader = "{shader}"' if crt else "") + " },\n"
        f'  group = {{ groupbar = {{ font_family = "{font}", gradients = false }} }},\n'
        "  animations = { enabled = false },\n"
        "})\n"
        f'if aiws then aiws.titlebar = {{ bar = "rgb({h(u["bg1"])})", text = "rgb({h(u["fg"])})", font = "{font}" }} end\n')


def _hypr_retro_shader(p: dict) -> dict[str, str]:
    if p.get("id") != "aiws-retro":
        return {}
    from . import retro
    on = retro.crt() or retro.colors() != "full"
    return {"retro-crt.frag": retro.hypr_shader(retro.crt())} if on else {}


_IDLE_DIM_OLD = """# Dim after 2.5 minutes.
listener {
    timeout = 150
    on-timeout = brightnessctl -s set 10%
    on-resume = brightnessctl -r
}"""
_IDLE_DIM_NEW = """# After 2.5 minutes: Omarchy's screensaver ("openSUSE AIWS"), or dimming without it
# (`aiws-hypr screensaver toggle` switches between the two).
listener {
    timeout = 150
    on-timeout = aiws-hypr idle-start
    on-resume = aiws-hypr idle-resume
}"""


def _hypridle_screensaver() -> bool:
    """Once, in your own hypridle.conf copy: the 2.5-minute step becomes `aiws-hypr
    idle-start` (screensaver or dim), if that block is still as AIWS wrote it."""
    f = HYPR_AIWS / "hypridle.conf"
    try:
        text = f.read_text(encoding="utf-8")
    except OSError:
        return False
    if _IDLE_DIM_OLD not in text:
        return False
    f.write_text(text.replace(_IDLE_DIM_OLD, _IDLE_DIM_NEW, 1), encoding="utf-8")
    return True


def _waybar_minimized() -> bool:
    """Once, into your own waybar copy: the minimized-windows counter after the
    workspaces (floating workspaces' − button; it stands in for Omarchy's dock)."""
    cfg, css = HYPR_AIWS / "waybar" / "config.jsonc", HYPR_AIWS / "waybar" / "style.css"
    try:
        text = cfg.read_text(encoding="utf-8")
    except OSError:
        return False
    if '"custom/minimized"' in text or settings.get("theme.waybar_minimized_added"):
        return False
    new = re.sub(r'("hyprland/workspaces")(\s*[,\]])', r'\1, "custom/minimized"\2', text, count=1)
    block = ('  "custom/minimized": {\n    "exec": "aiws-hypr minimized --count",\n    "return-type": "json",\n'
             '    "interval": "once",\n    "signal": 9,\n    "on-click": "aiws-hypr minimized"\n  },\n')
    new, n = re.subn(r'(\n  "custom/aiws": \{)', "\n" + block.rstrip("\n").replace("\\", "\\\\") + r"\1", new, count=1)
    if new == text or n != 1:
        return False
    cfg.write_text(new, encoding="utf-8")
    try:
        c = css.read_text(encoding="utf-8")
        if "#custom-minimized" not in c:
            css.write_text(c + "\n#custom-minimized {\n  margin-left: 8px;\n  padding: 0 6px;\n}\n", encoding="utf-8")
    except OSError:
        pass
    settings.set("theme.waybar_minimized_added", True)
    return True


def _waybar_session_button() -> bool:
    """Your waybar config is your own copy (seeded once, never overwritten): add the
    Switch Desktop button after the AIWS module once, if the AIWS module is still there."""
    cfg, css = HYPR_AIWS / "waybar" / "config.jsonc", HYPR_AIWS / "waybar" / "style.css"
    try:
        text = cfg.read_text(encoding="utf-8")
    except OSError:
        return False
    if '"custom/aiws-session"' in text or settings.get("theme.waybar_session_added"):
        return False
    new = re.sub(r'("custom/aiws")(\s*[,\]])', r'\1, "custom/aiws-session"\2', text, count=1)
    block = ('  "custom/aiws-session": {\n    "format": "\uf373",\n'
             '    "tooltip-format": "Switch to KDE Plasma (the openSUSE desktop)\\nInstant: both desktops keep running, '
             'your apps here stay open.",\n    "on-click": "aiws session switch plasma --gui"\n  },\n')
    new, n = re.subn(r'(\n  "custom/aiws": \{)', "\n" + block.rstrip("\n").replace("\\", "\\\\") + r"\1", new, count=1)
    if new == text or n != 1:
        return False
    cfg.write_text(new, encoding="utf-8")
    try:
        c = css.read_text(encoding="utf-8")
        if "#custom-aiws-session" not in c:
            css.write_text(c + "\n#custom-aiws-session {\n  margin-left: 10px;\n  font-size: 14px;\n}\n", encoding="utf-8")
    except OSError:
        pass
    settings.set("theme.waybar_session_added", True)
    return True


def apply_hyprland(p: dict, wp: Path | None) -> list[str]:
    """Colours (and wallpaper) for the AIWS Hyprland session and plain Hyprland."""
    for rel, text in hyprland_session_files(p).items():
        f = HYPR_AIWS / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    done = ["Hyprland session colours (Hyprland, waybar, mako, fuzzel, hyprlock)"]
    if wp and wp.suffix == ".png":
        link = HYPR_AIWS / "wallpaper.png"
        link.unlink(missing_ok=True)
        link.symlink_to(wp)
        done.append("Hyprland wallpaper")
    # The plain "Hyprland" session with your own ~/.config/hypr/hyprland.lua gets the borders too.
    main = CFG / "hypr" / "hyprland.lua"
    if main.exists():
        _ensure_line(main, f"pcall(dofile, {json.dumps(str(HYPR_AIWS / 'theme.lua'))})  -- AIWS Geeko colours")
    if _waybar_session_button():
        done.append("waybar: Switch Desktop button next to AIWS")
    if _waybar_minimized():
        done.append("waybar: minimized-windows counter")
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):  # live session: reload what reads these files
        for cmd in (["hyprctl", "reload"], ["makoctl", "reload"], ["pkill", "-SIGUSR2", "-x", "waybar"]):
            if shutil.which(cmd[0]):
                subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if wp and shutil.which("aiws-hypr"):
            subprocess.call(["aiws-hypr", "wallpaper", "--restart"], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    return done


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
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")) \
            or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return 1920, 1080          # no screen to ask (login before KWin, ssh): kscreen-doctor would abort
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
    """settings theme.wallpaper: "aiws" (default, data/branding/wallpaper.png),
    "generated" (the rendered swirl) or a path to any image."""
    if p.get("id") == "aiws-retro":
        from . import retro
        f = retro.wallpaper_file()
        if f.is_file() or retro.write_art(p, force=True):
            return f
    want = str(settings.get("theme.wallpaper", "aiws") or "aiws")
    if want not in ("aiws", "generated"):
        custom = Path(os.path.expanduser(want))
        if custom.is_file():
            return custom
        want = "aiws"
    branded = paths.DATA / "branding" / "wallpaper.png"
    # the chameleon artwork belongs to AIWS Geeko; any other theme gets the swirl in its colours
    if want == "aiws" and branded.is_file() and p.get("id", "aiws-geeko") == "aiws-geeko":
        return branded
    w, h = screen_size()
    return wallpaper.render(w, h, paths.SHARE / "wallpapers" / f"{p.get('id', 'aiws-geeko')}-{w}x{h}.png", p)


def apply(targets: list[str] | None = None) -> list[str]:
    p = palette()
    de = desktop.current()
    want = set(targets or ["wallpaper", "desktop", "terminals", "btop", "editors", "agents"])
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
    # "hyprland": the AIWS Hyprland session's files, from any desktop (start-aiws-hyprland
    # runs `aiws theme apply hyprland` before Hyprland starts).
    if "hyprland" in want and not ("desktop" in want and de == "hyprland"):
        done += apply_hyprland(p, wp)
    if "terminals" in want:
        done += apply_terminals(p)
    if "btop" in want:
        done += apply_btop(p)
    if "editors" in want:
        done += apply_editors(p)
    if "agents" in want:
        done += apply_agents(p)
    settings.set("theme.applied", p["id"])
    if want & {"desktop", "terminals", "wallpaper"}:
        done += apply_omarchy_apps(p, wp)
    if "terminals" in want:
        from . import wave
        done += wave.apply_theme(p)
    return done

#!/usr/bin/env python3
"""Bring Omarchy's colour themes into AIWS (data/theme/omarchy-<name>.json).

Omarchy (https://github.com/omacom/omarchy, MIT, (c) David Heinemeier Hansson) keeps
each theme as one themes/<name>/colors.toml. This turns them into AIWS palettes, which
`aiws theme set` applies everywhere AIWS themes: terminals, btop, editors, agent TUIs,
the wallpaper (drawn in the theme's colours), KDE's accent colour, Omarchy's own apps
(their colors.toml, kept verbatim here), and on the AIWS Hyprland desktop the bar,
notifications, launcher, lock screen and window borders.

  packaging/omarchy-themes.py            from Omarchy's newest release
  packaging/omarchy-themes.py v4.6.0     from that tag
The palettes are committed (offline installs, stable look); rerun after an Omarchy
release that changed themes (packaging/omarchy-watch.py says when).
"""
from __future__ import annotations

import colorsys
import json
import sys
import tomllib
import urllib.request
from pathlib import Path

REPO = "omacom/omarchy"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "theme"
TRACKED = ROOT / "data" / "hypr" / "OMARCHY_TRACKED"


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "aiws-omarchy-themes"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _shade(hex_: str, f: float) -> str:
    """f > 0 lighter, f < 0 darker (HLS lightness)."""
    r, g, b = (int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    l = max(0.0, min(1.0, l + f))
    return "#%02x%02x%02x" % tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, l, s))


def convert(name: str, c: dict, tag: str) -> dict:
    light = c.get("mode") == "light"
    fg = c.get("foreground", "#c0c0c0")
    bg = c.get("background", "#101010")
    acc = c.get("accent", c.get("blue", "#5f87ff"))
    pal = {
        "id": f"omarchy-{name}",
        "name": name.replace("-", " ").title().replace("Bluechip", "Bluechip"),
        "description": f"Omarchy's {name} theme ({'light' if light else 'dark'})",
        "source": f"Omarchy {tag} themes/{name}/colors.toml (MIT, (c) David Heinemeier Hansson)",
        "mode": "light" if light else "dark",
        "ui": {
            "bg0": c.get("darker_background", _shade(bg, -0.06)),
            "bg1": c.get("dark_background", _shade(bg, -0.03)),
            "bg2": bg,
            "bg3": c.get("lighter_background", _shade(bg, 0.05 if not light else -0.05)),
            "line": c.get("selection", _shade(bg, 0.1 if not light else -0.1)),
            "fg": c.get("bright_foreground", fg),
            "fg_dim": fg,
            "fg_faint": c.get("dark_foreground", c.get("muted", _shade(fg, -0.3 if not light else 0.3))),
            "accent": acc,
            "accent_bright": _shade(acc, 0.1 if not light else -0.08),
            "accent_dark": _shade(acc, -0.18 if not light else 0.15),
            "accent2": c.get("cyan", acc),
            "link": c.get("blue", acc),
            "visited": c.get("magenta", acc),
            "positive": c.get("green", "#40a02b"),
            "neutral": c.get("yellow", "#df8e1d"),
            "negative": c.get("red", "#d20f39"),
        },
        "ansi": {
            "black": fg if light else c.get("dark_background", bg),
            "bright_black": c.get("dark_foreground", c.get("muted", fg)) if light else c.get("muted", _shade(bg, 0.25)),
            "red": c.get("red"), "bright_red": c.get("bright_red", c.get("red")),
            "green": c.get("green"), "bright_green": c.get("bright_green", c.get("green")),
            "yellow": c.get("yellow"), "bright_yellow": c.get("bright_yellow", c.get("yellow")),
            "blue": c.get("blue"), "bright_blue": c.get("bright_blue", c.get("blue")),
            "magenta": c.get("magenta"), "bright_magenta": c.get("bright_magenta", c.get("magenta")),
            "cyan": c.get("cyan"), "bright_cyan": c.get("bright_cyan", c.get("cyan")),
            "white": c.get("dark_background", bg) if light else fg,
            "bright_white": c.get("lighter_background", bg) if light else c.get("bright_foreground", fg),
        },
        "terminal": {
            "background": bg, "foreground": fg, "cursor": acc,
            "selection_bg": c.get("selection", _shade(bg, 0.12)), "selection_fg": c.get("bright_foreground", fg),
            "opacity": 1.0, "font": "JetBrains Mono", "font_size": 10.5,
        },
    }
    for k, v in pal["ansi"].items():           # every slot filled, whatever the theme defines
        if not v:
            pal["ansi"][k] = fg
    # Omarchy's own colours as they are: AIWS writes them back as Omarchy's theme file
    # (~/.local/state/omarchy/current/theme/colors.toml) for Omarchy's apps
    pal["omarchy_colors"] = {k: v for k, v in c.items() if isinstance(v, str)}
    return pal


def main() -> int:
    tag = sys.argv[1] if len(sys.argv) > 1 else json.loads(
        _get(f"https://api.github.com/repos/{REPO}/releases/latest"))["tag_name"]
    tree = json.loads(_get(f"https://api.github.com/repos/{REPO}/git/trees/{tag}?recursive=1"))
    names = sorted({e["path"].split("/")[1] for e in tree["tree"]
                    if e["path"].startswith("themes/") and e["path"].endswith("/colors.toml")})
    for old in OUT.glob("omarchy-*.json"):
        old.unlink()
    for n in names:
        c = tomllib.loads(_get(f"https://raw.githubusercontent.com/{REPO}/{tag}/themes/{n}/colors.toml").decode())
        (OUT / f"omarchy-{n}.json").write_text(json.dumps(convert(n, c, tag), indent=2) + "\n")
    t = json.loads(TRACKED.read_text())
    t["themes"] = tag
    TRACKED.write_text(json.dumps(t, indent=2) + "\n")
    print(f"{len(names)} Omarchy themes from {tag} -> {OUT}/omarchy-*.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())

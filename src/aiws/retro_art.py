"""AIWS Retro artwork: everything the retro desktop draws with, generated from one
phosphor colour (pure functions, unit-tested; retro.py writes and applies them).

  palette()        an AIWS theme palette (data/theme/*.json format) for terminals,
                   editors, btop, Hyprland...: near-black, phosphor text, dim outlines
  kde_colors()     the KDE colour scheme: inverse-video selection, amber/red accents
  plasma_style()   the "AIWS Retro" Plasma style: square, outlined panel, popups,
                   tooltips, task buttons, fields (colours follow the colour scheme)
  aurorae()        window frames: a 1 px phosphor outline, a title bar with a rule
                   under it, `_ □ X` buttons that invert when pointed at
  wallpaper_svg()  the desktop: phosphor-black with a faint glow and grid
  fontconfig()     generic and common web/UI font names resolve to the terminal font
"""
from __future__ import annotations

import colorsys
import re

PRESETS = {"green": "#33ff66", "amber": "#ffb000", "white": "#d8ecff"}
DEFAULT_TINT = PRESETS["green"]
FONT = "IBM Plex Mono"            # the whole UI (ibm-plex-mono-fonts)
HEAD_FONT = "MxPlus IBM BIOS"     # headings: login, splash, boot (int10h-oldschoolpc-fonts)
# the chrome (window titles, the bar, menus' headings): the IBM VGA bitmap font of the era
# (Stranger Things 4's 1986 screens use a VGA font on phosphor green); pixel-sharp at 16 px
PIXEL_FONT = "Mx437 IBM VGA 8x16"
RAINBOW = ("#e8423f", "#f08a24", "#f5c518", "#3dbb4c", "#2f8fe0")
RED, BLUE, MAGENTA, CYAN = "#ff5050", "#58b4ff", "#d48cff", "#3ee0d0"


# ---- colour helpers ------------------------------------------------------------

def norm(c: str) -> str:
    """'#rgb', '#rrggbb', 'rrggbb', 'r,g,b' or a preset name -> '#rrggbb' (ValueError otherwise)."""
    s = str(c or "").strip().lower()
    if s in PRESETS:
        return PRESETS[s]
    m = re.fullmatch(r"\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*", s)
    if m:
        v = [int(x) for x in m.groups()]
        if all(0 <= x <= 255 for x in v):
            return "#%02x%02x%02x" % tuple(v)
        raise ValueError(f"not a colour: {c}")
    s = s.lstrip("#")
    if re.fullmatch(r"[0-9a-f]{3}", s):
        s = "".join(ch * 2 for ch in s)
    if not re.fullmatch(r"[0-9a-f]{6}", s):
        raise ValueError(f"not a colour: {c}")
    return "#" + s


def rgb(h: str) -> tuple[int, int, int]:
    h = norm(h).lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def hexc(c) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(x))) for x in c)


def mix(a: str, b: str, t: float) -> str:
    A, B = rgb(a), rgb(b)
    return hexc(A[i] + (B[i] - A[i]) * t for i in range(3))


def scale(a: str, f: float, floor: float = 0.0) -> str:
    return hexc(floor + x * f for x in rgb(a))


def luma(c: str) -> float:
    r, g, b = (x / 255 for x in rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def kde(c: str) -> str:
    return ",".join(str(x) for x in rgb(c))


def _amberish(c: str) -> bool:
    h, _, s = colorsys.rgb_to_hls(*(x / 255 for x in rgb(c)))
    return s > 0.3 and 0.04 <= h <= 0.2


# ---- palette -------------------------------------------------------------------

# the accents you can set yourself (Control Center > AIWS Retro > Phosphor colour, aiws
# retro accent NAME COLOUR); unset, each is worked out from the phosphor
ACCENTS = {
    "highlight": "Bright text: the active item, hover, a focused title",
    "selection": "The bar behind selected text and list items",
    "warning": "Warnings and things asking for attention (amber by default)",
    "error": "Errors (red by default)",
    "link": "Links",
}


def palette(tint: str = DEFAULT_TINT, font: str = FONT, accents: dict | None = None) -> dict:
    """The phosphor palette in AIWS theme format, plus a "retro" block. accents: your own
    colours for some of ACCENTS (the rest follow the phosphor)."""
    t = norm(tint)
    # a dark phosphor (deep blue, say) gets lifted toward white so text stays readable
    fg = mix(t, "#ffffff", min(0.6, max(0.0, (0.42 - luma(t)) * 1.4))) if luma(t) < 0.42 else t
    amber = "#ffe066" if _amberish(fg) else "#ffb000"
    ui = {
        "bg0": scale(fg, 0.030, 3), "bg1": scale(fg, 0.050, 4), "bg2": scale(fg, 0.075, 5),
        "bg3": scale(fg, 0.110, 6), "line": scale(fg, 0.34),
        "fg": fg, "fg_dim": scale(fg, 0.66), "fg_faint": scale(fg, 0.42),
        "accent": fg, "accent_bright": mix(fg, "#ffffff", 0.45), "accent_dark": scale(fg, 0.50),
        "accent2": fg, "link": BLUE, "visited": MAGENTA,
        # lists and text selections: a dim phosphor bar, bright text (readable in every app;
        # AIWS's own bar, launcher and menus use full inverse video)
        "selection": mix(scale(fg, 0.030, 3), fg, 0.30),
        "positive": fg, "neutral": amber, "negative": RED,
    }
    ansi = {
        "black": ui["bg1"], "bright_black": ui["line"],
        "red": RED, "bright_red": "#ff8a80",
        "green": fg if not _amberish(fg) else "#33ff66", "bright_green": mix(fg if not _amberish(fg) else "#33ff66", "#ffffff", 0.4),
        "yellow": amber, "bright_yellow": mix(amber, "#ffffff", 0.35),
        "blue": BLUE, "bright_blue": "#8ccaff",
        "magenta": MAGENTA, "bright_magenta": "#e6b8ff",
        "cyan": CYAN, "bright_cyan": "#8af0e6",
        "white": fg, "bright_white": ui["accent_bright"],
    }
    mine = {}
    for k, v in (accents or {}).items():
        try:
            if k in ACCENTS and v:
                mine[k] = norm(v)
        except ValueError:
            continue                    # a broken setting: that accent follows the phosphor
    if "highlight" in mine:
        ui["accent_bright"] = ansi["bright_white"] = mine["highlight"]
    if "selection" in mine:
        ui["selection"] = mine["selection"]
    if "warning" in mine:
        ui["neutral"] = ansi["yellow"] = mine["warning"]
        ansi["bright_yellow"] = mix(mine["warning"], "#ffffff", 0.35)
    if "error" in mine:
        ui["negative"] = ansi["red"] = mine["error"]
        ansi["bright_red"] = mix(mine["error"], "#ffffff", 0.35)
    if "link" in mine:
        ui["link"] = mine["link"]
    return {
        "id": "aiws-retro", "name": "AIWS Retro", "mode": "dark",
        "description": "Retro mode: an 80s/90s phosphor terminal workstation",
        "ui": ui, "ansi": ansi,
        "terminal": {"background": ui["bg0"], "foreground": fg, "cursor": fg,
                     "selection_bg": fg, "selection_fg": ui["bg0"], "opacity": 1.0,
                     "font": font, "font_size": 10.5},
        "retro": {"tint": t, "rainbow": list(RAINBOW), "font": font, "head_font": HEAD_FONT, "pixel_font": PIXEL_FONT,
                  "accents": mine},
    }


# ---- KDE colour scheme ---------------------------------------------------------

def kde_colors(p: dict) -> str:
    u = p["ui"]
    fgs = {
        "DecorationFocus": u["fg"], "DecorationHover": u["accent_bright"],
        "ForegroundActive": u["accent_bright"], "ForegroundInactive": u["fg_dim"],
        "ForegroundLink": u["link"], "ForegroundNegative": u["negative"],
        "ForegroundNeutral": u["neutral"], "ForegroundNormal": u["fg"],
        "ForegroundPositive": u["positive"], "ForegroundVisited": u["visited"],
    }
    sets = {   # set: (normal, alternate background)
        "Button": (u["bg1"], u["bg2"]), "Complementary": (u["bg0"], u["bg1"]),
        "Header": (u["bg1"], u["bg2"]), "Header][Inactive": (u["bg0"], u["bg1"]),
        "Tooltip": (u["bg1"], u["bg2"]), "View": (u["bg0"], u["bg1"]),
        "Window": (u["bg0"], u["bg1"]),
    }
    out = ["[General]\nColorScheme=AIWSRetro\nName=AIWS Retro\nshadeSortColumn=false\n",
           "[KDE]\ncontrast=0\n",
           # disabled: faded toward the background, like a dim phosphor
           f"[ColorEffects:Disabled]\nColor={kde(u['bg0'])}\nColorAmount=0.55\nColorEffect=2\n"
           "ContrastAmount=0.4\nContrastEffect=1\nIntensityAmount=0\nIntensityEffect=0\n",
           "[ColorEffects:Inactive]\nChangeSelectionColor=false\nEnable=false\n"]
    for name, (normal, alt) in sets.items():
        lines = [f"[Colors:{name}]", f"BackgroundNormal={kde(normal)}", f"BackgroundAlternate={kde(alt)}"]
        lines += [f"{k}={kde(v)}" for k, v in fgs.items()]
        out.append("\n".join(lines) + "\n")
    # a lit phosphor bar with bright text
    bright = u["accent_bright"]
    sel = dict(fgs, ForegroundNormal=bright, ForegroundActive=bright, ForegroundInactive=u["fg"],
               ForegroundLink=bright, ForegroundVisited=u["fg"], ForegroundPositive=bright)
    out.append("\n".join(["[Colors:Selection]", f"BackgroundNormal={kde(u['selection'])}",
                          f"BackgroundAlternate={kde(u['accent_dark'])}"] +
                         [f"{k}={kde(v)}" for k, v in sel.items()]) + "\n")
    out.append(f"[WM]\nactiveBackground={kde(u['bg1'])}\nactiveBlend={kde(u['fg'])}\n"
               f"activeForeground={kde(u['fg'])}\ninactiveBackground={kde(u['bg0'])}\n"
               f"inactiveBlend={kde(u['line'])}\ninactiveForeground={kde(u['fg_dim'])}\n")
    return "\n".join(out)


def font_spec(family: str, size: float, weight: int = 400) -> str:
    """A Qt 6 font string, as KDE writes it."""
    return f"{family},{size:g},-1,5,{weight},0,0,0,0,0,0,0,0,0,0,1"


# ---- SVG frames ----------------------------------------------------------------

_PIECES = ("topleft", "top", "topright", "left", "center", "right", "bottomleft", "bottom", "bottomright")


def _rect(x, y, w, h, paint: str) -> str:
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" {paint}/>'


def _fill(color: str) -> str:
    return f'style="fill:{color}"'


def _cls(spec) -> str:
    """('Text', 0.5) -> a colour-scheme class paint; '#rrggbb' -> a fixed colour."""
    if spec is None:
        return 'style="fill:#000000;fill-opacity:0"'
    if isinstance(spec, str):
        return f'style="fill:{spec}"'
    name, alpha = spec
    return f'class="ColorScheme-{name}" style="fill:currentColor;fill-opacity:{alpha:g}"'


def frame(prefix: str, ox: float, oy: float, *, b: int = 2, s: int = 12, fill=None, line=None,
          lw: int = 1, edges: str = "tlbr", rule_y: int | None = None, margins: int | None = None,
          stripe: tuple[str, ...] | None = None) -> str:
    """A KSvg FrameSvg: 9 pieces named [prefix-]topleft ... bottomright, laid out at
    (ox, oy). The outline (lw px) is the outermost pixels of the edges in `edges`;
    rule_y draws a horizontal rule at that row of the top pieces (title bars); stripe
    draws the era's colour stripe (a pixel row per colour) along the top edge instead."""
    pre = f"{prefix}-" if prefix else ""
    top_h = b if rule_y is None else max(b, rule_y + 1)
    sizes = {"topleft": (b, top_h), "top": (s, top_h), "topright": (b, top_h),
             "left": (b, s), "center": (s, s), "right": (b, s),
             "bottomleft": (b, b), "bottom": (s, b), "bottomright": (b, b)}
    xs = {"left": ox, "mid": ox + b + 2, "right": ox + b + s + 4}
    ys = {"top": oy, "mid": oy + top_h + 2, "bottom": oy + top_h + s + 4}
    where = {"topleft": ("left", "top"), "top": ("mid", "top"), "topright": ("right", "top"),
             "left": ("left", "mid"), "center": ("mid", "mid"), "right": ("right", "mid"),
             "bottomleft": ("left", "bottom"), "bottom": ("mid", "bottom"), "bottomright": ("right", "bottom")}
    out = []
    for piece in _PIECES:
        w, h = sizes[piece]
        x, y = xs[where[piece][0]], ys[where[piece][1]]
        parts = [_rect(x, y, w, h, _cls(fill))]
        if line is not None:
            paint = _cls(line)
            if "top" in piece and stripe:
                parts += [_rect(x, y + i, w, 1, f'style="fill:{c}"') for i, c in enumerate(stripe)]
            elif "top" in piece and "t" in edges:
                parts.append(_rect(x, y, w, lw, paint))
            if piece.endswith("left") or piece == "left":
                if "l" in edges:
                    parts.append(_rect(x, y, lw, h, paint))
            if piece.endswith("right") or piece == "right":
                if "r" in edges:
                    parts.append(_rect(x + w - lw, y, lw, h, paint))
            if piece.startswith("bottom") and "b" in edges:
                parts.append(_rect(x, y + h - lw, w, lw, paint))
            if rule_y is not None and piece.startswith("top"):
                parts.append(_rect(x, y + rule_y, w, lw, paint))
        out.append(f'<g id="{pre}{piece}">' + "".join(parts) + "</g>")
    if margins is not None:   # content inset, independent of the border pieces' size
        mx = ox + b * 2 + s + 8
        for i, side in enumerate(("top", "bottom", "left", "right")):
            out.append(f'<rect id="{pre}hint-{side}-margin" x="{mx + i * (margins + 1)}" y="{oy}" '
                       f'width="{margins}" height="{margins}" style="fill:#000000;fill-opacity:0"/>')
    return "\n".join(out)


def _svg(body: str, w: int = 400, h: int = 400, scheme: bool = True) -> str:
    style = ""
    if scheme:   # KSvg swaps this stylesheet for the current colour scheme
        style = ('<style type="text/css" id="current-color-scheme">'
                 ".ColorScheme-Text{color:#33ff66;}.ColorScheme-Background{color:#050b06;}"
                 ".ColorScheme-ViewBackground{color:#050b06;}.ColorScheme-Highlight{color:#33ff66;}"
                 ".ColorScheme-NeutralText{color:#ffb000;}.ColorScheme-NegativeText{color:#ff5050;}"
                 ".ColorScheme-PositiveText{color:#33ff66;}</style>")
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n<defs>{style}</defs>\n{body}\n</svg>\n')


# ---- Plasma style --------------------------------------------------------------

def plasma_style(stripe: bool = True) -> dict[str, str]:
    """The "AIWS Retro" Plasma style, keyed by path under desktoptheme/aiws-retro/.
    Square frames, one-pixel outlines, solid black: no blur, no translucency, no
    shadows. Anything not drawn here comes from Breeze, which follows the colours."""
    TXT, BG, VBG, HL, NEU = "Text", "Background", "ViewBackground", "Highlight", "NeutralText"
    files: dict[str, str] = {}
    popup = frame("", 0, 0, b=2, s=12, fill=(BG, 1), line=(TXT, 0.85), margins=8)
    files["dialogs/background.svg"] = _svg(popup)
    files["widgets/tooltip.svg"] = _svg(frame("", 0, 0, b=2, s=12, fill=(BG, 1), line=(TXT, 0.85), margins=6))
    files["widgets/background.svg"] = _svg(frame("", 0, 0, b=2, s=12, fill=(BG, 1), line=(TXT, 0.6), margins=10))
    files["widgets/translucentbackground.svg"] = files["widgets/background.svg"]
    files["opaque/dialogs/background.svg"] = files["dialogs/background.svg"]
    files["opaque/widgets/tooltip.svg"] = files["widgets/tooltip.svg"]
    # the panel: black, with the era's colour stripe along its top edge (as under the AIWS
    # console's and the Control Center's headings); the screen edges are disabled
    files["widgets/panel-background.svg"] = _svg(
        frame("", 0, 0, b=len(RAINBOW), s=12, fill=(BG, 1), line=(TXT, 0.7), margins=2, stripe=RAINBOW) if stripe
        else frame("", 0, 0, b=2, s=12, fill=(BG, 1), line=(TXT, 0.7), margins=2))
    files["opaque/widgets/panel-background.svg"] = files["widgets/panel-background.svg"]
    # task buttons (the stock task managers): outlined boxes, the active one lit
    tasks = [frame("normal", 0, 0, fill=None, line=(TXT, 0.45), margins=4),
             frame("hover", 40, 0, fill=(TXT, 0.10), line=(TXT, 1.0), margins=4),
             frame("focus", 80, 0, fill=(TXT, 0.22), line=(TXT, 1.0), margins=4),
             frame("attention", 120, 0, fill=(NEU, 0.18), line=(NEU, 1.0), margins=4),
             frame("minimized", 160, 0, fill=None, line=(TXT, 0.25), margins=4),
             frame("progress", 200, 0, fill=(HL, 0.30), line=None, margins=4)]
    files["widgets/tasks.svg"] = _svg("\n".join(tasks), 300, 60)
    buttons = [frame("normal", 0, 0, fill=(BG, 1), line=(TXT, 0.55), margins=5),
               frame("pressed", 40, 0, fill=(TXT, 0.30), line=(TXT, 1.0), margins=5),
               frame("hover", 80, 0, fill=None, line=(TXT, 1.0), margins=5),
               frame("focus", 120, 0, fill=None, line=(TXT, 1.0), margins=5),
               frame("toolbutton-hover", 160, 0, fill=(TXT, 0.12), line=(TXT, 0.9), margins=5),
               frame("toolbutton-pressed", 200, 0, fill=(TXT, 0.30), line=(TXT, 1.0), margins=5),
               frame("toolbutton-focus", 240, 0, fill=None, line=(TXT, 1.0), margins=5)]
    files["widgets/button.svg"] = _svg("\n".join(buttons), 300, 60)
    edits = [frame("base", 0, 0, fill=(VBG, 1), line=(TXT, 0.55), margins=4),
             frame("hover", 40, 0, fill=None, line=(TXT, 0.9), margins=4),
             frame("focus", 80, 0, fill=None, line=(TXT, 1.0), margins=4),
             '<rect id="hint-focus-over-base" x="140" y="0" width="2" height="2" style="fill:#000000;fill-opacity:0"/>']
    files["widgets/lineedit.svg"] = _svg("\n".join(edits), 200, 60)
    items = [frame("normal", 0, 0, fill=None, line=None),
             frame("hover", 40, 0, fill=(TXT, 0.12), line=(TXT, 0.6)),
             frame("selected", 80, 0, fill=(TXT, 0.24), line=(TXT, 1.0)),
             frame("selected+hover", 120, 0, fill=(TXT, 0.30), line=(TXT, 1.0))]
    files["widgets/viewitem.svg"] = _svg("\n".join(items), 200, 60)
    frames = [frame("plain", 0, 0, fill=None, line=(TXT, 0.4)),
              frame("raised", 40, 0, fill=None, line=(TXT, 0.55)),
              frame("sunken", 80, 0, fill=(VBG, 1), line=(TXT, 0.4))]
    files["widgets/frame.svg"] = _svg("\n".join(frames), 200, 60)
    heading = [frame("header", 0, 0, fill=(TXT, 0.05), line=(TXT, 0.5), edges="b", margins=6),
               frame("footer", 40, 0, fill=(TXT, 0.05), line=(TXT, 0.5), edges="t", margins=6)]
    files["widgets/plasmoidheading.svg"] = _svg("\n".join(heading), 200, 60)
    files["widgets/line.svg"] = _svg(
        f'<rect id="horizontal-line" x="0" y="0" width="16" height="1" {_cls((TXT, 0.45))}/>'
        f'<rect id="vertical-line" x="20" y="0" width="1" height="16" {_cls((TXT, 0.45))}/>', 40, 20)
    files["metadata.json"] = (
        '{\n    "KPlugin": {\n        "Authors": [ { "Name": "OpenSUSE AIWS" } ],\n'
        '        "Category": "",\n        "Description": "AIWS Retro: an 80s/90s phosphor terminal workstation",\n'
        '        "EnabledByDefault": true,\n        "Id": "aiws-retro",\n        "License": "GPL-2.0-or-later",\n'
        '        "Name": "AIWS Retro",\n        "Version": "1.0",\n        "Website": ""\n    },\n'
        '    "X-Plasma-API": "5.0"\n}\n')
    files["plasmarc"] = ("[AdaptiveTransparency]\nenabled=false\n\n[ContrastEffect]\nenabled=false\n\n"
                         "[BlurBehindEffect]\nenabled=false\n")
    return files


# ---- window frames (Aurorae) ---------------------------------------------------

AURORAE = "AIWSRetro"
TITLE_H, BORDER = 22, 4
BTN = 20


def _glyph(kind: str, color: str, x: float = 0, y: float = 0) -> str:
    """`_ □ X` and friends, pixel-aligned in a BTN x BTN cell."""
    f = f'style="fill:{color}"'
    s = f'style="fill:none;stroke:{color};stroke-width:1.6;stroke-linecap:square"'
    if kind == "minimize":
        return _rect(x + 6, y + 13, 8, 2, f)
    if kind == "maximize":
        return (_rect(x + 5, y + 5, 10, 2, f) + _rect(x + 5, y + 5, 1, 10, f) + _rect(x + 14, y + 5, 1, 10, f)
                + _rect(x + 5, y + 14, 10, 1, f))
    if kind == "restore":
        return (_rect(x + 8, y + 4, 8, 2, f) + _rect(x + 15, y + 4, 1, 8, f)
                + _rect(x + 4, y + 8, 8, 2, f) + _rect(x + 4, y + 8, 1, 8, f) + _rect(x + 11, y + 8, 1, 8, f)
                + _rect(x + 4, y + 15, 8, 1, f))
    if kind == "close":
        return (f'<path d="M{x + 6},{y + 6} L{x + 14},{y + 14} M{x + 14},{y + 6} L{x + 6},{y + 14}" {s}/>')
    if kind in ("alldesktops", "keepabove", "keepbelow"):
        mark = {"alldesktops": f'<circle cx="{x + 10}" cy="{y + 10}" r="2.5" {f}/>',
                "keepabove": f'<path d="M{x + 6},{y + 12} L{x + 10},{y + 7} L{x + 14},{y + 12}" {s}/>',
                "keepbelow": f'<path d="M{x + 6},{y + 8} L{x + 10},{y + 13} L{x + 14},{y + 8}" {s}/>'}[kind]
        return mark
    return ""


def _button_svg(kind: str, p: dict) -> str:
    u = p["ui"]
    states = {   # state: (cell background or None, glyph colour)
        "active": (None, u["fg"]), "inactive": (None, u["fg_faint"]),
        "hover": (u["fg"], u["bg0"]), "hover-inactive": (u["fg_dim"], u["bg0"]),
        "pressed": (u["accent_bright"], u["bg0"]), "pressed-inactive": (u["accent_bright"], u["bg0"]),
        # a button the window doesn't offer isn't drawn at all (the desk's panes: part of
        # the desktop, never closed or minimised - only their titles show)
        "deactivated": (None, None), "deactivated-inactive": (None, None),
    }
    if kind in ("alldesktops", "keepabove", "keepbelow"):   # toggles: lit while on
        states.update({"checked": (u["fg_dim"], u["bg0"]), "checked-inactive": (u["line"], u["bg0"])})
    body = []
    for i, (state, (bg, fg)) in enumerate(states.items()):
        x = i * (BTN + 4)
        cell = _rect(x, 0, BTN, BTN, f'style="fill:{bg}"' if bg else 'style="fill:#000000;fill-opacity:0"')
        body.append(f'<g id="{state}-center">{cell}{_glyph(kind, fg, x, 0) if fg else ""}</g>')
    return _svg("\n".join(body), len(states) * (BTN + 4), BTN, scheme=False)


def aurorae(p: dict) -> dict[str, str]:
    """Theme files for ~/.local/share/aurorae/themes/AIWSRetro/ (colours baked in)."""
    u = p["ui"]
    top = 1 + TITLE_H + 1            # outline, title, rule
    active = frame("decoration", 0, 0, b=BORDER, s=16, fill=u["bg0"], line=u["fg"], rule_y=top - 1)
    inactive = frame("decoration-inactive", 60, 0, b=BORDER, s=16, fill=u["bg0"], line=u["line"], rule_y=top - 1)
    # maximized: no outline, only the title bar (center piece, drawn at its own height)
    mh = TITLE_H + 1
    maxi = (f'<g id="decoration-maximized-center">{_rect(120, 0, 40, mh, _cls(u["bg0"]))}'
            f'{_rect(120, mh - 1, 40, 1, _cls(u["fg"]))}</g>'
            f'<g id="decoration-maximized-inactive-center">{_rect(170, 0, 40, mh, _cls(u["bg0"]))}'
            f'{_rect(170, mh - 1, 40, 1, _cls(u["line"]))}</g>')
    files = {"decoration.svg": _svg(active + "\n" + inactive + "\n" + maxi, 220, 80, scheme=False)}
    for kind in ("minimize", "maximize", "restore", "close", "alldesktops", "keepabove", "keepbelow"):
        files[f"{kind}.svg"] = _button_svg(kind, p)
    files["metadata.desktop"] = ("[Desktop Entry]\nName=AIWS Retro\nComment=80s/90s phosphor terminal frames\n"
                                 "X-KDE-PluginInfo-Author=OpenSUSE AIWS\nX-KDE-PluginInfo-Name=AIWSRetro\n"
                                 "X-KDE-PluginInfo-Version=1.0\nX-KDE-PluginInfo-License=GPL-2.0-or-later\n")
    files[f"{AURORAE}rc"] = (
        "[General]\n"
        f"ActiveTextColor={kde(u['fg'])}\nInactiveTextColor={kde(u['fg_dim'])}\n"
        "TitleAlignment=Left\nTitleVerticalAlignment=Center\nAnimation=0\nDecorationPosition=0\n"
        "ButtonGroupHover=false\n\n"
        "[Layout]\n"
        f"BorderLeft={BORDER}\nBorderRight={BORDER}\nBorderBottom={BORDER}\nBorderTop=0\n"
        f"TitleEdgeTop=1\nTitleEdgeBottom=1\nTitleEdgeLeft={BORDER + 6}\nTitleEdgeRight={BORDER + 2}\n"
        "TitleEdgeTopMaximized=0\nTitleEdgeBottomMaximized=1\nTitleEdgeLeftMaximized=10\nTitleEdgeRightMaximized=4\n"
        f"TitleBorderLeft=4\nTitleBorderRight=8\nTitleHeight={TITLE_H}\n"
        f"ButtonWidth={BTN}\nButtonHeight={BTN}\nButtonSpacing=2\nButtonMarginTop=1\nButtonMarginTopMaximized=1\n"
        "ExplicitButtonSpacer=8\nPaddingTop=0\nPaddingBottom=0\nPaddingLeft=0\nPaddingRight=0\n")
    return files


# ---- widgets (Kvantum) ---------------------------------------------------------

KVANTUM = "AIWSRetro"
_KV_PARTS = ("topleft", "top", "topright", "left", "right", "bottomleft", "bottom", "bottomright")


def _kv_frame(eid: str, ox: float, oy: float, fill: str | None, line: str | None, b: int = 3, s: int = 10,
              lw: int = 1) -> str:
    """Kvantum frame pieces <eid>-top ... (no center: the interior is its own element)."""
    sizes = {"topleft": (b, b), "top": (s, b), "topright": (b, b), "left": (b, s), "right": (b, s),
             "bottomleft": (b, b), "bottom": (s, b), "bottomright": (b, b)}
    pos = {"topleft": (0, 0), "top": (b + 1, 0), "topright": (b + s + 2, 0), "left": (0, b + 1),
           "right": (b + s + 2, b + 1), "bottomleft": (0, b + s + 2), "bottom": (b + 1, b + s + 2),
           "bottomright": (b + s + 2, b + s + 2)}
    out = []
    for part in _KV_PARTS:
        w, h = sizes[part]
        x, y = ox + pos[part][0], oy + pos[part][1]
        g = [_rect(x, y, w, h, _cls(fill))]
        if line:
            p = _cls(line)
            if part.startswith("top"):
                g.append(_rect(x, y, w, lw, p))
            if part.startswith("bottom"):
                g.append(_rect(x, y + h - lw, w, lw, p))
            if part in ("topleft", "left", "bottomleft"):
                g.append(_rect(x, y, lw, h, p))
            if part in ("topright", "right", "bottomright"):
                g.append(_rect(x + w - lw, y, lw, h, p))
        out.append(f'<g id="{eid}-{part}">' + "".join(g) + "</g>")
    return "".join(out)


def kvantum(p: dict) -> dict[str, str]:
    """The AIWS Retro Kvantum theme (Qt widgets): ~/.config/Kvantum/AIWSRetro/."""
    u = p["ui"]
    fg, bright, dim, faint, line = u["fg"], u["accent_bright"], u["fg_dim"], u["fg_faint"], u["line"]
    bg0, bg1, bg2, bg3 = u["bg0"], u["bg1"], u["bg2"], u["bg3"]
    soft = mix(bg0, fg, 0.14)                 # a hover wash
    mid = mix(bg0, fg, 0.30)
    body: list[str] = []
    x, y = 0, 0

    def place(w: int = 18, h: int = 18) -> tuple[int, int]:
        nonlocal x, y
        if x + w > 1400:
            x, y = 0, y + 24
        at = (x, y)
        x += w + 4
        return at

    def frame(eid, fill, ln, b=3):
        ox, oy = place(b * 2 + 14, b * 2 + 14)
        body.append(_kv_frame(eid, ox, oy, fill, ln, b))

    def interior(eid, fill, extra: str = ""):
        ox, oy = place(12, 12)
        body.append(f'<g id="{eid}">{_rect(ox, oy, 12, 12, _cls(fill))}{extra}</g>')

    # buttons: outlined; pressed and checked are inverse video
    for st, fill, ln in (("normal", bg1, dim), ("focused", soft, fg), ("pressed", fg, fg), ("toggled", fg, fg),
                         ("disabled", bg0, line)):
        frame(f"button-{st}", fill, ln)
        interior(f"button-{st}", fill)
    ox, oy = place(8, 8)
    body.append(f'<g id="button-default-indicator">{_rect(ox, oy, 6, 6, _cls(fg))}</g>')
    for el, states in (("lineedit", (("normal", bg0, dim), ("focused", bg0, fg), ("disabled", bg0, line))),
                       ("spin", (("normal", bg0, dim), ("focused", soft, fg), ("pressed", fg, fg),
                                 ("disabled", bg0, line))),
                       ("common", (("normal", None, line),)), ("group", (("normal", None, line),)),
                       ("tabframe", (("normal", bg0, line),)), ("toolbar", (("normal", bg0, None),)),
                       ("tab", (("normal", bg0, line), ("focused", soft, dim), ("toggled", bg1, fg))),
                       ("menu", (("normal", bg1, fg),)), ("tooltip", (("normal", bg1, fg),)),
                       ("menubaritem", (("pressed", fg, fg), ("toggled", fg, fg))),
                       ("itemview", (("focused", soft, mid), ("pressed", u["selection"], fg),
                                     ("toggled", u["selection"], fg))),
                       ("scrollbarslider", (("normal", mid, mid), ("focused", dim, dim), ("pressed", fg, fg))),
                       ("progress", (("normal", bg0, fg),)),
                       ("slider", (("normal", bg1, line), ("toggled", fg, fg))),
                       ("focus", (("normal", None, fg),))):
        for st, fill, ln in states:
            fid = "focus" if el == "focus" else f"{el}-{st}"
            frame(fid, fill, ln, b=1 if el == "focus" else 3)
            if el != "focus":
                interior(fid, fill)
    for st, fill in (("pressed", fg), ("toggled", fg)):
        interior(f"menuitem-{st}", fill)
    interior("progress-pattern-normal", fg)
    interior("progress-pattern-disabled", dim)
    interior("dock-normal", bg1)
    interior("titlebar-normal", bg1)
    interior("titlebar-focused", fg)
    ox, oy = place(12, 2)
    body.append(f'<g id="header-separator">{_rect(ox, oy, 12, 1, _cls(line))}</g>')
    # the slider's handle and the scroll bar grips: solid blocks
    for st, c in (("normal", fg), ("focused", bright), ("pressed", bright), ("disabled", line)):
        ox, oy = place(12, 12)
        body.append(f'<g id="slidercursor-{st}">{_rect(ox, oy, 12, 12, _cls(c))}</g>')
    for el in ("grip", "splitter-grip"):
        for st, c in (("normal", dim), ("focused", fg), ("pressed", fg)):
            ox, oy = place(12, 12)
            body.append(f'<g id="{el}-{st}">{_rect(ox, oy, 12, 12, _cls(None))}'
                        + "".join(_rect(ox + 1 + 4 * i, oy + 5, 2, 2, _cls(c)) for i in range(3)) + "</g>")
    ox, oy = place(12, 12)
    body.append(f'<g id="sizegrip-normal">{_rect(ox, oy, 12, 12, _cls(None))}'
                + "".join(_rect(ox + 10 - 3 * i, oy + 10 - 3 * j, 2, 2, _cls(dim)) for i in range(3) for j in range(3) if i + j < 3)
                + "</g>")
    # Pieces Kvantum would otherwise take from its built-in default theme, which is glossy
    # blue: the scroll bar groove's glows beside the handle (a blue trail after every
    # scroll bar's handle - here none: a phosphor bar has no glow), a slider's tick marks,
    # the toolbar's handle, the tear at the end of a row of tabs too long to show
    for side in ("topglow", "bottomglow"):
        for st in ("normal", "focused", "pressed", "toggled", "disabled"):
            ox, oy = place(4, 12)
            body.append(f'<g id="slider-{side}-{st}">{_rect(ox, oy, 4, 12, _cls(None))}</g>')
    ox, oy = place(6, 2)
    body.append(f'<g id="slider-tick-normal">{_rect(ox, oy, 6, 1, _cls(dim))}</g>')
    ox, oy = place(12, 12)
    body.append(f'<g id="toolbar-handle">{_rect(ox, oy, 12, 12, _cls(None))}'
                + "".join(_rect(ox + 5, oy + 1 + 4 * i, 2, 2, _cls(dim)) for i in range(3)) + "</g>")
    ox, oy = place(15, 15)
    body.append(f'<g id="tab-tear">{_rect(ox, oy, 15, 15, _cls(bg0))}{_rect(ox, oy, 1, 15, _cls(dim))}</g>')
    # check boxes [■] and radio buttons (•)
    for name, mark in (("checkbox", "square"), ("radio", "dot")):
        for checked in ("", "checked-", "tristate-"):
            if name == "radio" and checked == "tristate-":
                continue
            for st, ln, c in (("normal", dim, fg), ("focused", fg, bright), ("pressed", fg, bright),
                              ("disabled", line, line)):
                ox, oy = place(14, 14)
                if name == "checkbox":
                    box = (_rect(ox, oy, 14, 14, _cls(bg0)) + _rect(ox, oy, 14, 1, _cls(ln)) + _rect(ox, oy + 13, 14, 1, _cls(ln))
                           + _rect(ox, oy, 1, 14, _cls(ln)) + _rect(ox + 13, oy, 1, 14, _cls(ln)))
                    inner = (_rect(ox + 3, oy + 3, 8, 8, _cls(c)) if checked == "checked-"
                             else _rect(ox + 3, oy + 6, 8, 2, _cls(c)) if checked == "tristate-" else "")
                else:
                    box = (f'<circle cx="{ox + 7}" cy="{oy + 7}" r="6.5" style="fill:{bg0};stroke:{ln};stroke-width:1"/>')
                    inner = f'<circle cx="{ox + 7}" cy="{oy + 7}" r="3" {_cls(c)}/>' if checked == "checked-" else ""
                body.append(f'<g id="{name}-{checked}{st}">{box}{inner}</g>')
    # arrows, plus/minus, close crosses: little pixel glyphs
    tri = {"down": "M2,4 L10,4 L6,9 Z", "up": "M2,8 L10,8 L6,3 Z", "left": "M8,2 L8,10 L3,6 Z", "right": "M4,2 L4,10 L9,6 Z"}
    for d, path in tri.items():
        for st, c in (("normal", fg), ("focused", bright), ("pressed", bg0), ("disabled", line)):
            ox, oy = place(12, 12)
            body.append(f'<g id="arrow-{d}-{st}">{_rect(ox, oy, 12, 12, _cls(None))}'
                        f'<path transform="translate({ox},{oy})" d="{path}" {_cls(c)}/></g>')
    for sign in ("plus", "minus"):
        for st, c in (("normal", fg), ("focused", bright), ("pressed", bg0), ("disabled", line)):
            ox, oy = place(12, 12)
            bar = _rect(ox + 2, oy + 5, 8, 2, _cls(c)) + (_rect(ox + 5, oy + 2, 2, 8, _cls(c)) if sign == "plus" else "")
            body.append(f'<g id="arrow-{sign}-{st}">{_rect(ox, oy, 12, 12, _cls(None))}{bar}</g>')
    for el in ("tab-close", "mdi-close"):
        for st, c in (("normal", dim), ("focused", fg), ("pressed", bright), ("disabled", line)):
            ox, oy = place(12, 12)
            body.append(f'<g id="{el}-{st}">{_rect(ox, oy, 12, 12, _cls(None))}'
                        f'<path d="M{ox + 3},{oy + 3} L{ox + 9},{oy + 9} M{ox + 9},{oy + 3} L{ox + 3},{oy + 9}" '
                        f'style="fill:none;stroke:{c};stroke-width:1.5"/></g>')
    for el, kind in (("mdi-minimize", "minimize"), ("mdi-maximize", "maximize"), ("mdi-restore", "restore")):
        for st, c in (("normal", fg), ("focused", bright), ("pressed", bright), ("disabled", line)):
            ox, oy = place(20, 20)
            body.append(f'<g id="{el}-{st}">{_rect(ox, oy, 20, 20, _cls(None))}{_glyph(kind, c, ox, oy)}</g>')
    svg = (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="1420" '
           f'height="{y + 40}">\n' + "\n".join(body) + "\n</svg>\n")

    t = {"normal": fg, "focus": bright, "press": bg0, "toggle": bg0}
    text = "\n".join(f"text.{k}.color={v}" for k, v in t.items())
    conf = f"""[%General]
author=OpenSUSE AIWS
comment=AIWS Retro: an 80s/90s phosphor terminal workstation (generated by aiws retro)
x11drag=menubar_and_primary_toolbar
alt_mnemonic=true
left_tabs=true
attach_active_tab=true
joined_inactive_tabs=false
group_toolbar_buttons=false
composite=false
translucent_windows=false
blurring=false
popup_blurring=false
animate_states=false
no_inactiveness=true
menu_shadow_depth=0
tooltip_shadow_depth=0
submenu_overlap=0
splitter_width=5
scroll_width=12
scroll_min_extent=36
scroll_arrows=false
slider_width=6
slider_handle_width=12
slider_handle_length=12
check_size=14
tree_branch_line=true
fill_rubberband=false
button_contents_shift=false
spread_progressbar=true
progressbar_thickness=14
respect_DE=true
toolbutton_style=0
small_icon_size=16
large_icon_size=32
button_icon_size=16
toolbar_icon_size=22
layout_spacing=4
layout_margin=6

[GeneralColors]
window.color={bg0}
base.color={bg0}
alt.base.color={bg1}
button.color={bg1}
light.color={bg3}
mid.light.color={bg2}
dark.color={scale(bg0, 0.5)}
mid.color={line}
highlight.color={u['selection']}
inactive.highlight.color={mix(bg0, fg, 0.2)}
tooltip.base.color={bg1}
text.color={fg}
window.text.color={fg}
button.text.color={fg}
disabled.text.color={faint}
tooltip.text.color={fg}
highlight.text.color={bright}
link.color={u['link']}
link.visited.color={u['visited']}
progress.indicator.text.color={fg}
progress.inactive.indicator.text.color={fg}

[Hacks]
respect_darkness=false
transparent_dolphin_view=false
blur_konsole=false
normal_default_pushbutton=true
iconless_pushbutton=false
lxqtmainmenu_iconsize=16

[PanelButtonCommand]
frame=true
frame.element=button
frame.top=3
frame.bottom=3
frame.left=3
frame.right=3
interior=true
interior.element=button
indicator.element=arrow
indicator.size=10
{text}
text.shadow=false
text.bold=false
text.margin.top=2
text.margin.bottom=2
text.margin.left=6
text.margin.right=6
text.iconspacing=4

[PanelButtonTool]
inherits=PanelButtonCommand

[ToolbarButton]
inherits=PanelButtonCommand
frame.element=button
interior.element=button

[Dock]
inherits=PanelButtonCommand
frame=false
interior=false

[DockTitle]
inherits=PanelButtonCommand
frame=false
interior=true
interior.element=dock
text.normal.color={fg}
text.focus.color={fg}

[IndicatorSpinBox]
inherits=PanelButtonCommand
frame.element=spin
interior.element=spin
indicator.element=arrow

[RadioButton]
inherits=PanelButtonCommand
interior.element=radio
text.press.color={fg}
text.toggle.color={fg}
text.focus.color={bright}

[CheckBox]
inherits=PanelButtonCommand
interior.element=checkbox
text.press.color={fg}
text.toggle.color={fg}
text.focus.color={bright}

[Focus]
inherits=PanelButtonCommand
interior=false
frame=true
frame.element=focus
frame.top=1
frame.bottom=1
frame.left=1
frame.right=1

[GenericFrame]
inherits=PanelButtonCommand
frame=true
interior=false
frame.element=common
frame.top=3
frame.bottom=3
frame.left=3
frame.right=3

[LineEdit]
inherits=PanelButtonCommand
frame.element=lineedit
interior.element=lineedit
text.press.color={fg}
text.toggle.color={fg}

[DropDownButton]
inherits=PanelButtonCommand
indicator.element=arrow-down

[IndicatorArrow]
indicator.element=arrow
indicator.size=10

[ToolboxTab]
inherits=PanelButtonCommand

[Tab]
inherits=PanelButtonCommand
frame.element=tab
interior.element=tab
indicator.element=tab
text.toggle.color={fg}
text.press.color={fg}
text.margin.left=10
text.margin.right=10

[TabFrame]
inherits=PanelButtonCommand
frame.element=tabframe
interior.element=tabframe

[TreeExpander]
inherits=PanelButtonCommand
frame=false
interior=false
indicator.size=10
indicator.element=arrow

[HeaderSection]
inherits=PanelButtonCommand
frame.element=button
interior.element=button
text.press.color={bg0}

[SizeGrip]
indicator.element=sizegrip

[Toolbar]
inherits=PanelButtonCommand
frame=false
interior.element=toolbar
indicator.element=toolbar
indicator.size=5

[Slider]
inherits=PanelButtonCommand
frame.element=slider
interior.element=slider
frame.top=1
frame.bottom=1
frame.left=1
frame.right=1

[SliderCursor]
inherits=PanelButtonCommand
frame=false
interior.element=slidercursor

[Progressbar]
inherits=PanelButtonCommand
frame.element=progress
interior.element=progress
text.normal.color={fg}
text.focus.color={fg}
text.bold=true

[ProgressbarContents]
inherits=PanelButtonCommand
frame=false
interior.element=progress-pattern

[ItemView]
inherits=PanelButtonCommand
frame.element=itemview
interior.element=itemview
frame.top=1
frame.bottom=1
frame.left=1
frame.right=1
text.margin=0
text.focus.color={fg}
text.press.color={bright}
text.toggle.color={bright}

[Splitter]
inherits=PanelButtonCommand
frame=false
interior=false
indicator.element=splitter-grip
indicator.size=12

[Scrollbar]
inherits=PanelButtonCommand
indicator.element=arrow
indicator.size=8

[ScrollbarSlider]
inherits=PanelButtonCommand
frame.element=scrollbarslider
interior.element=scrollbarslider
frame.top=0
frame.bottom=0
frame.left=0
frame.right=0
indicator.element=grip
indicator.size=10

[ScrollbarGroove]
inherits=PanelButtonCommand
frame.element=slider
interior.element=slider
frame.top=1
frame.bottom=1
frame.left=1
frame.right=1

[MenuItem]
inherits=PanelButtonCommand
frame=false
interior.element=menuitem
indicator.element=arrow
text.normal.color={fg}
text.focus.color={bg0}
text.press.color={bg0}
text.toggle.color={bg0}
text.margin.top=3
text.margin.bottom=3
text.margin.left=6
text.margin.right=6
min_height=22

[MenuBarItem]
inherits=PanelButtonCommand
frame=false
interior.element=menubaritem
text.margin.left=6
text.margin.right=6

[MenuBar]
inherits=PanelButtonCommand
frame=false
interior=false

[TitleBar]
inherits=PanelButtonCommand
frame=false
interior.element=titlebar
indicator.element=mdi
indicator.size=12
text.normal.color={dim}
text.focus.color={bg0}

[ComboBox]
inherits=PanelButtonCommand
text.press.color={bg0}
text.toggle.color={fg}

[Menu]
inherits=PanelButtonCommand
frame.element=menu
interior.element=menu
frame.top=3
frame.bottom=3
frame.left=3
frame.right=3
text.press.color={fg}
text.toggle.color={fg}

[GroupBox]
inherits=GenericFrame
frame=true
frame.element=group
interior=false
text.normal.color={fg}
text.bold=true

[TabBarFrame]
inherits=GenericFrame
frame=false
interior=false

[ToolTip]
inherits=GenericFrame
frame=true
frame.element=tooltip
interior=true
interior.element=tooltip
frame.top=3
frame.bottom=3
frame.left=3
frame.right=3
text.normal.color={fg}

[StatusBar]
inherits=GenericFrame
frame=false
interior=false

[Window]
interior=false
"""
    return {f"{KVANTUM}/{KVANTUM}.kvconfig": conf, f"{KVANTUM}/{KVANTUM}.svg": svg}


GTK_BEGIN = "/* >>> AIWS Retro (aiws retro): removed when you switch back to Plasma */"
GTK_END = "/* <<< AIWS Retro */"


def gtk_css(p: dict) -> str:
    """GTK 3 / 4 apps: square, outlined, phosphor (colours also come from KDE's scheme)."""
    u = p["ui"]
    fg, dim, bg0, bg1, line = u["fg"], u["fg_dim"], u["bg0"], u["bg1"], u["line"]
    soft, mid = mix(bg0, fg, 0.14), mix(bg0, fg, 0.30)
    return f"""{GTK_BEGIN}
@define-color accent_color {fg};
@define-color accent_bg_color {fg};
@define-color accent_fg_color {bg0};
@define-color window_bg_color {bg0};
@define-color window_fg_color {fg};
@define-color view_bg_color {bg0};
@define-color view_fg_color {fg};
@define-color headerbar_bg_color {bg1};
@define-color headerbar_fg_color {fg};
@define-color card_bg_color {bg1};
@define-color popover_bg_color {bg1};
@define-color dialog_bg_color {bg0};
* {{ border-radius: 0; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none; outline-color: {fg}; }}
window, .background, dialog {{ background-color: {bg0}; color: {fg}; }}
button {{ background-image: none; background-color: {bg1}; color: {fg}; border: 1px solid {dim}; }}
button:hover {{ background-color: {soft}; border-color: {fg}; }}
button:active, button:checked {{ background-color: {fg}; color: {bg0}; border-color: {fg}; }}
button.flat {{ border-color: transparent; background-color: transparent; }}
button.flat:hover {{ border-color: {fg}; }}
entry, spinbutton, textview {{ background-color: {bg0}; color: {fg}; }}
entry, spinbutton {{ border: 1px solid {dim}; }}
entry:focus, spinbutton:focus {{ border-color: {fg}; }}
selection, *:selected, row:selected, treeview:selected {{ background-color: {u['selection']}; color: {u['accent_bright']}; }}
headerbar, .titlebar {{ background-image: none; background-color: {bg1}; border-bottom: 1px solid {fg}; color: {fg}; }}
menu, .menu, popover > contents, popover.menu > contents, .popover {{ background-color: {bg1}; border: 1px solid {fg}; }}
menuitem:hover, modelbutton:hover {{ background-color: {fg}; color: {bg0}; }}
tooltip, tooltip.background {{ background-color: {bg1}; border: 1px solid {fg}; color: {fg}; }}
scrollbar slider {{ background-color: {mid}; min-width: 8px; min-height: 8px; border: none; }}
scrollbar slider:hover {{ background-color: {dim}; }}
progressbar progress, scale highlight, levelbar block.filled {{ background-color: {fg}; background-image: none; }}
progressbar trough, scale trough {{ background-color: {bg1}; border: 1px solid {line}; }}
check, radio {{ background-color: {bg0}; border: 1px solid {dim}; color: {fg}; }}
radio {{ border-radius: 50%; }}
check:checked, radio:checked {{ border-color: {fg}; }}
separator {{ background-color: {line}; }}
{GTK_END}
"""


# ---- icons ---------------------------------------------------------------------

ICON_THEME = "AIWS-Retro"


ICON_DEFAULT = "#33ff66"      # the icons' own colour (written as the phosphor: GTK apps)


def _icon(body: str) -> str:
    """A 22 px line icon in the colour scheme's text colour (KDE recolours it: phosphor)."""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 22 22" width="22" height="22">'
            '<defs><style type="text/css" id="current-color-scheme">.ColorScheme-Text { color: ' + ICON_DEFAULT
            + '; }</style></defs>'
            '<g class="ColorScheme-Text" style="fill:none;stroke:currentColor;stroke-width:1.4;'
            f'stroke-linecap:square;stroke-linejoin:miter">{body}</g></svg>\n')


def _page(mark: str) -> str:
    """A sheet with a folded corner and a mark: the file-type icons."""
    return _icon('<path d="M5 2.7 H13.3 L17.3 6.7 V19.3 H5 Z M13.3 2.7 V6.7 H17.3"/>' + mark)


_FILL = 'style="fill:currentColor;stroke:none"'
RETRO_ICONS = {
    # the bar's launchers (and app icons where an app has no own retro icon)
    "aiws-retro-terminal": _icon('<rect x="2.7" y="3.7" width="16.6" height="14.6"/><path d="M6 9 L9 11 L6 13 M11 13.5 H16"/>'),
    "aiws-retro-folder": _icon('<path d="M2.7 5.7 H9 L11 7.7 H19.3 V17.3 H2.7 Z M2.7 9.7 H19.3"/>'),
    "aiws-retro-browser": _icon('<circle cx="11" cy="11" r="8.3"/><ellipse cx="11" cy="11" rx="3.6" ry="8.3"/>'
                                '<path d="M2.7 11 H19.3 M4 6.7 H18 M4 15.3 H18"/>'),
    "aiws-retro-settings": _icon('<circle cx="11" cy="11" r="2.6"/><circle cx="11" cy="11" r="6"/>'
                                 '<path d="M11 2.5 V5 M11 17 V19.5 M2.5 11 H5 M17 11 H19.5 M5 5 L6.8 6.8 '
                                 'M15.2 15.2 L17 17 M17 5 L15.2 6.8 M6.8 15.2 L5 17"/>'),
    "aiws-retro-software": _icon('<path d="M11 2.7 L19 6.5 V15.5 L11 19.3 L3 15.5 V6.5 Z M3 6.5 L11 10.3 L19 6.5 M11 10.3 V19.3"/>'),
    "aiws-retro-games": _icon('<path d="M4.5 7.7 H17.5 L19.3 16.3 H15 L13.5 14 H8.5 L7 16.3 H2.7 Z M6 10.5 H9 M7.5 9 V12"/>'
                              f'<rect x="13.5" y="9.3" width="1.6" height="1.6" {_FILL}/>'
                              f'<rect x="15.5" y="11.3" width="1.6" height="1.6" {_FILL}/>'),
    "aiws-retro-editor": _icon('<path d="M4 18 L5 14 L14.5 4.5 L17.5 7.5 L8 17 Z M12.5 6.5 L15.5 9.5 M3 19.3 H19"/>'),
    "aiws-retro-music": _icon('<path d="M8 16 V4.7 L17 3 V14"/><circle cx="6" cy="16" r="2.2"/><circle cx="15" cy="14" r="2.2"/>'),
    "aiws-retro-video": _icon('<rect x="2.7" y="4.7" width="16.6" height="12.6"/><path d="M9 8 L14 11 L9 14 Z"/>'),
    "aiws-retro-mail": _icon('<rect x="2.7" y="5.7" width="16.6" height="10.6"/><path d="M2.7 5.7 L11 12 L19.3 5.7"/>'),
    "aiws-retro-image": _icon('<rect x="2.7" y="3.7" width="16.6" height="14.6"/><path d="M2.7 15 L8 10 L12 14 L14.5 11.5 L19.3 16"/>'
                              '<circle cx="14.5" cy="7.5" r="1.6"/>'),
    "aiws-retro-phone": _icon('<rect x="6.7" y="2.7" width="8.6" height="16.6"/><path d="M6.7 5.5 H15.3 M6.7 16 H15.3"/>'),
    "aiws-retro-document": _page('<path d="M7.5 10 H15 M7.5 13 H15 M7.5 16 H12.5"/>'),
    "aiws-retro-chat": _icon('<path d="M2.7 3.7 H19.3 V14.3 H10 L6 18.3 V14.3 H2.7 Z M6 7.5 H16 M6 10.5 H13"/>'),
    "aiws-retro-app": _icon('<rect x="2.7" y="3.7" width="16.6" height="14.6"/><path d="M2.7 7.3 H19.3 M15 5.5 H17.5"/>'),
    # file types
    "aiws-retro-text": _page('<path d="M7.5 10 H15 M7.5 13 H15 M7.5 16 H12.5"/>'),
    "aiws-retro-picture": _page('<path d="M7 17 L10 13 L12.5 15.5 L14 14 L16 17"/><circle cx="13.2" cy="10.5" r="1.2"/>'),
    "aiws-retro-movie": _page('<path d="M9 10.5 L14 13.5 L9 16.5 Z"/>'),
    "aiws-retro-sound": _page('<path d="M9.5 16 V10 L14.5 9 V15"/><circle cx="8.5" cy="16" r="1.1"/><circle cx="13.5" cy="15" r="1.1"/>'),
    "aiws-retro-archive": _page('<path d="M11 3 V18 M9.5 5 H11 M11 7 H12.5 M9.5 9 H11 M11 11 H12.5"/><rect x="9.5" y="13" width="3" height="3.5"/>'),
    "aiws-retro-code": _page('<path d="M9.3 11 L7.5 13 L9.3 15 M12.7 11 L14.5 13 L12.7 15"/>'),
    "aiws-retro-program": _page('<path d="M7.5 11 L10 13 L7.5 15 M11 16.3 H15"/>'),
    "aiws-retro-pdf": _page('<path d="M7.5 10 H15 M7.5 12.5 H15 M7.5 15 H15 M7.5 17.5 H11"/><rect x="11.5" y="15.7" width="3.5" height="2.3"/>'),
    "aiws-retro-file": _page('<path d="M9 10.5 Q9 8.7 11 8.7 Q13 8.7 13 10.5 Q13 12 11 12.5 V14 M11 16 V16.6"/>'),
}


# well-known apps, drawn by hand in the same line style (an app's own logo, simplified the
# way icon themes do); the rest are traced from the app's own icon (aiws.retro_icons)
APP_ICONS = {
    "steam": _icon('<circle cx="11" cy="11" r="8.3"/><circle cx="14.3" cy="8.2" r="2.7"/>'
                   f'<circle cx="14.3" cy="8.2" r="0.9" {_FILL}/><path d="M12.2 10 L8.6 12.9"/>'
                   '<circle cx="7.4" cy="14" r="1.7"/>'),
    "firefox": _icon('<circle cx="11" cy="11" r="8.3"/><path d="M5.2 6.4 Q6.6 3.9 9.4 3.4 Q7.9 5.1 8.5 6.9 '
                     'Q10.6 5.9 13 6.8 Q16.3 8.3 15.8 12 Q15.2 15.8 11.2 16.1 Q7.8 16.2 6.4 13.4"/>'),
    "browser": RETRO_ICONS["aiws-retro-browser"],
    "discord": _icon('<path d="M5 6.3 Q11 4.3 17 6.3 L19.2 14.8 Q16.8 17.3 14.2 17.4 L13.2 15.7 Q11 16.2 8.8 15.7 '
                     'L7.8 17.4 Q5.2 17.3 2.8 14.8 Z"/><circle cx="8.4" cy="11.4" r="1.3"/><circle cx="13.6" cy="11.4" r="1.3"/>'),
    "spotify": _icon('<circle cx="11" cy="11" r="8.3"/><path d="M6.3 8.7 Q11.6 7.1 16 9.4 M6.9 11.6 Q11 10.5 14.9 12.3 '
                     'M7.6 14.4 Q10.8 13.6 13.9 14.9"/>'),
    "vlc": _icon('<path d="M11 3 L16.2 17.3 H5.8 Z M8.4 10 H13.6 M7.1 13.6 H14.9 M3.5 18.7 H18.5"/>'),
    "obs": _icon('<circle cx="11" cy="11" r="8.3"/><circle cx="11" cy="7.2" r="2.2"/><circle cx="7.6" cy="13" r="2.2"/>'
                 '<circle cx="14.4" cy="13" r="2.2"/>'),
    "blender": _icon('<circle cx="12.6" cy="12" r="5.6"/><circle cx="12.6" cy="12.4" r="2"/>'
                     '<path d="M8.4 8.2 L3 4.6 M7.2 11.2 H2.8 M9 14.8 L5 17.6"/>'),
    "krita": _icon('<path d="M3.8 18.2 Q4.7 14.6 7.7 14.9 Q9.4 15.3 8.8 17.1 Q7.9 19.1 3.8 18.2 Z '
                   'M8.6 14.7 L17.4 4.4 L18.6 5.6 L10.1 15.7"/>'),
    "gimp": _icon('<path d="M3 13 Q3 6 9.5 5 Q16.5 4 18.5 9.5 Q19.5 13 17 15.5 Q13 19 7.5 17.5 Q3 16 3 13 Z"/>'
                  '<circle cx="9.6" cy="10" r="1.6"/><circle cx="14" cy="9.6" r="1.6"/><path d="M10 14.3 Q12 15.5 14 14"/>'),
    "inkscape": _icon('<path d="M11 2.8 L18.2 10.4 H14.2 L15.6 14.8 H6.4 L7.8 10.4 H3.8 Z M9 17.8 H13 M10 19.6 H12"/>'),
    "audacity": _icon('<path d="M2.7 11 H4.6 L5.8 7 L7.3 15 L8.8 4.8 L10.3 17.2 L11.8 8 L13.3 14 L14.8 9 L16.2 13 '
                      'L17.4 11 H19.3"/>'),
    "writer": _page('<path d="M7.5 10 H15 M7.5 12.5 H15 M7.5 15 H15 M7.5 17.5 H11.5"/>'),
    "calc": _page('<path d="M7 10 H15.5 M7 13 H15.5 M7 16 H15.5 M10 9 V17.5 M13 9 V17.5"/>'),
    "impress": _icon('<rect x="2.7" y="3.7" width="16.6" height="11.6"/><path d="M11 15.3 V18.3 M7 19.3 H15 M6 11.5 L9 8.5 '
                     'L11.5 11 L16 6.5"/>'),
    "office": RETRO_ICONS["aiws-retro-document"],
    "mail": RETRO_ICONS["aiws-retro-mail"],
    "code": _icon('<rect x="2.7" y="3.7" width="16.6" height="14.6"/><path d="M8.5 8 L5.5 11 L8.5 14 M13.5 8 L16.5 11 '
                  'L13.5 14 M12 7 L10 15"/>'),
    "editor": RETRO_ICONS["aiws-retro-editor"],
    "claude": _icon('<path d="M11 3 V19 M3 11 H19 M5.3 5.3 L16.7 16.7 M16.7 5.3 L5.3 16.7"/>'),
    "telegram": _icon('<path d="M2.8 10.4 L19.2 3.8 L16.2 18.2 L10.6 13.6 Z M10.6 13.6 L19.2 3.8 M10.6 13.6 L9.8 18 '
                      'L12.6 15.3"/>'),
    "chat": RETRO_ICONS["aiws-retro-chat"],
    "games": RETRO_ICONS["aiws-retro-games"],
    "video": RETRO_ICONS["aiws-retro-video"],
    "music": RETRO_ICONS["aiws-retro-music"],
    "image": RETRO_ICONS["aiws-retro-image"],
    "pdf": _page('<path d="M7.5 10 H15 M7.5 12.5 H15 M7.5 15 H15 M7.5 17.5 H11"/><rect x="11.5" y="15.7" width="3.5" height="2.3"/>'),
    "terminal": RETRO_ICONS["aiws-retro-terminal"],
    "files": RETRO_ICONS["aiws-retro-folder"],
    "software": RETRO_ICONS["aiws-retro-software"],
    "settings": RETRO_ICONS["aiws-retro-settings"],
    "calculator": _icon('<rect x="4.7" y="2.7" width="12.6" height="16.6"/><rect x="7" y="5" width="8" height="3"/>'
                        '<path d="M7.5 11 H8.5 M10.5 11 H11.5 M13.5 11 H14.5 M7.5 13.8 H8.5 M10.5 13.8 H11.5 M13.5 13.8 H14.5 '
                        'M7.5 16.6 H8.5 M10.5 16.6 H11.5 M13.5 16.6 H14.5"/>'),
    "phone": RETRO_ICONS["aiws-retro-phone"],
    # AIWS itself: "AI" in a square
    "aiws": _icon('<rect x="2.7" y="2.7" width="16.6" height="16.6"/>'
                  '<path d="M5.4 15.6 L8.1 6.4 L10.8 15.6 M6.4 12.4 H9.8 M13.4 6.4 H16.6 M15 6.4 V15.6 M13.4 15.6 H16.6"/>'),
}
# icon names (as apps' .desktop files give them) -> APP_ICONS; first match wins
APP_MATCH = (
    (r"aiws|aiws-start|aiws-control-center|org\.opensuse\.aiws", "aiws"),
    (r"steam|com\.valvesoftware\.steam", "steam"),
    (r"(org\.mozilla\.)?firefox(-esr)?|firefox.*", "firefox"),
    (r"app\.zen_browser\.zen|zen(-browser)?|vivaldi.*|com\.vivaldi\.vivaldi|chromium.*|org\.chromium\.chromium|"
     r"google-chrome.*|com\.google\.chrome|brave.*|com\.brave\.browser|org\.gnome\.epiphany|librewolf.*|"
     r"io\.gitlab\.librewolf.*|org\.kde\.falkon|microsoft-edge.*|opera.*|io\.github\.ungoogled.*|helium.*", "browser"),
    (r"discord.*|com\.discordapp\.discord|dev\.vencord\.vesktop|vesktop|webcord", "discord"),
    (r"spotify.*|com\.spotify\.client", "spotify"),
    (r"vlc|org\.videolan\.vlc", "vlc"),
    (r"obs|com\.obsproject\.studio", "obs"),
    (r"blender.*|org\.blender\.blender", "blender"),
    (r"krita|org\.kde\.krita", "krita"),
    (r"gimp.*|org\.gimp\.gimp", "gimp"),
    (r"inkscape|org\.inkscape\.inkscape", "inkscape"),
    (r"audacity|org\.audacityteam\.audacity|org\.tenacityaudio\.tenacity", "audacity"),
    (r"libreoffice.*writer|org\.libreoffice\.libreoffice\.writer|writer", "writer"),
    (r"libreoffice.*calc|calc", "calc"),
    (r"libreoffice.*impress|impress", "impress"),
    (r"libreoffice.*|org\.libreoffice\.libreoffice|onlyoffice.*|org\.onlyoffice.*|wps-office.*", "office"),
    (r"thunderbird.*|org\.mozilla\.thunderbird|evolution|org\.gnome\.evolution|org\.kde\.kmail.*|kmail.*|geary", "mail"),
    (r"code|com\.visualstudio\.code|vscodium|com\.vscodium\.codium|code-oss|dev\.zed\.zed|zed|"
     r"co\.anysphere\.cursor|cursor|jetbrains-.*|com\.jetbrains\..*", "code"),
    (r"org\.kde\.kate|kate|org\.kde\.kwrite|kwrite|gedit|org\.gnome\.texteditor|mousepad", "editor"),
    (r"claude.*|com\.anthropic\.claude", "claude"),
    (r"telegram.*|org\.telegram\.desktop", "telegram"),
    (r"signal.*|org\.signal\.signal|element.*|im\.riot\.riot|org\.gnome\.fractal|slack|com\.slack\.slack|"
     r"org\.kde\.neochat|neochat|whatsapp.*", "chat"),
    (r"lutris|net\.lutris\.lutris|com\.usebottles\.bottles|bottles|net\.davidotek\.pupgui2|protonup.*|"
     r"io\.github\..*protonplus.*|com\.github\.mtkennerly\.ludusavi|org\.prismlauncher\.prismlauncher|"
     r"minecraft.*|retroarch|org\.libretro\.retroarch|gamemode|game-mode", "games"),
    (r"org\.kde\.kdenlive|kdenlive|shotcut|org\.shotcut\.shotcut|mpv|io\.mpv\.mpv|org\.kde\.haruna|haruna|"
     r"celluloid|io\.github\.celluloid_player\.celluloid|totem|org\.gnome\.totem|smplayer|handbrake.*|"
     r"fr\.handbrake\.ghb", "video"),
    (r"org\.kde\.elisa|elisa|rhythmbox|org\.gnome\.rhythmbox3|strawberry|org\.strawberrymusicplayer.*|"
     r"amarok|clementine|lollypop", "music"),
    (r"org\.kde\.gwenview|gwenview|eog|org\.gnome\.eog|org\.gnome\.loupe|loupe|shotwell|digikam|org\.kde\.digikam", "image"),
    (r"org\.kde\.okular|okular|evince|org\.gnome\.evince|org\.gnome\.papers", "pdf"),
    (r"org\.kde\.konsole|konsole|kitty|org\.gnome\.console|gnome-terminal|com\.mitchellh\.ghostty|ghostty|"
     r"foot|alacritty|org\.wezfurlong\.wezterm|utilities-terminal", "terminal"),
    (r"org\.kde\.dolphin|system-file-manager|nautilus|org\.gnome\.nautilus|thunar", "files"),
    (r"org\.kde\.discover|plasmadiscover|system-software-install|org\.gnome\.software|io\.github\.flattool.*|"
     r"myrlyn|org\.opensuse\.myrlyn", "software"),
    (r"systemsettings|preferences-system|org\.gnome\.settings", "settings"),
    (r"org\.kde\.kcalc|kcalc|accessories-calculator|org\.gnome\.calculator|qalculate.*", "calculator"),
    (r"org\.kde\.kdeconnect.*|kdeconnect.*", "phone"),
)


def app_icon(name: str) -> str | None:
    """The hand-drawn line icon for an app's icon name, if it is a well-known one."""
    import re
    n = name.lower()
    for rx, key in APP_MATCH:
        if re.fullmatch(rx, n):
            return APP_ICONS[key]
    return None


def mime_icon(name: str) -> str:
    """The retro file-type icon for a freedesktop mimetype icon name."""
    n = name.lower().removesuffix(".svg")
    if n in ("inode-directory", "folder", "inode-mount-point"):
        return "aiws-retro-folder"
    rules = (("image-", "aiws-retro-picture"), ("video-", "aiws-retro-movie"), ("audio-", "aiws-retro-sound"),
             ("application-pdf", "aiws-retro-pdf"), ("application-x-pdf", "aiws-retro-pdf"),
             ("text-x-script", "aiws-retro-code"), ("text-x-", "aiws-retro-code"), ("text-html", "aiws-retro-code"),
             ("application-javascript", "aiws-retro-code"), ("application-json", "aiws-retro-code"),
             ("application-xml", "aiws-retro-code"), ("application-x-shellscript", "aiws-retro-program"),
             ("application-x-executable", "aiws-retro-program"), ("application-x-sharedlib", "aiws-retro-program"),
             ("application-x-desktop", "aiws-retro-program"), ("application-x-rpm", "aiws-retro-archive"),
             ("application-vnd.flatpak", "aiws-retro-archive"), ("application-x-iso", "aiws-retro-archive"),
             ("application-x-cd-image", "aiws-retro-archive"), ("text-", "aiws-retro-text"),
             ("x-office-", "aiws-retro-document"), ("libreoffice-", "aiws-retro-document"),
             ("application-vnd.oasis", "aiws-retro-document"), ("application-vnd.openxml", "aiws-retro-document"),
             ("application-msword", "aiws-retro-document"), ("application-vnd.ms", "aiws-retro-document"),
             ("font-", "aiws-retro-text"), ("message", "aiws-retro-text"), ("package-", "aiws-retro-archive"))
    for prefix, icon in rules:
        if n.startswith(prefix):
            return icon
    if any(k in n for k in ("zip", "tar", "compressed", "archive", "7z", "rar", "bzip", "gzip", "xz", "zstd", "lzma")):
        return "aiws-retro-archive"
    return "aiws-retro-file"


MIME_GENERIC = ("inode-directory", "text-x-generic", "text-plain", "image-x-generic", "video-x-generic", "audio-x-generic",
                "package-x-generic", "application-x-executable", "application-octet-stream", "unknown",
                "x-office-document", "x-office-spreadsheet", "x-office-presentation", "application-pdf",
                "text-html", "text-x-script", "application-x-shellscript", "inode-x-generic")


def icon_index() -> str:
    dirs = {"apps": "Applications", "places": "Places", "devices": "Devices", "mimetypes": "MimeTypes",
            "status": "Status"}
    # every other app's icon, drawn on a pixel grid per size (aiws.retro_icons)
    gen = ["gen/16", "gen/scalable"]
    out = ["[Icon Theme]", "Name=AIWS Retro", "Comment=Phosphor line icons (AIWS Retro)",
           "Inherits=breeze-dark,breeze,hicolor", "Example=folder",
           "FollowsColorScheme=true",            # KDE recolours the line icons: phosphor
           "Directories=" + ",".join([*dirs, *gen]), ""]
    for d, ctx in dirs.items():   # one 22 px set for every size: line icons, like the era
        out += [f"[{d}]", "Size=22", "MinSize=8", "MaxSize=512", "Type=Scalable", f"Context={ctx}", ""]
    out += ["[gen/16]", "Size=16", "Type=Fixed", "Context=Applications", "",
            "[gen/scalable]", "Size=32", "MinSize=17", "MaxSize=512", "Type=Scalable", "Context=Applications", ""]
    return "\n".join(out)


# ---- the boot screen (Plymouth, two-step: the plugin openSUSE's own theme uses) ----

PLYMOUTH = "aiws-retro"


def plymouth(p: dict) -> dict[str, str]:
    """aiws-retro.plymouth and the SVGs its PNGs are drawn from (aiws retro boot-art)."""
    u = p["ui"]
    fg, bg0, dim = u["fg"], u["bg0"], u["fg_dim"]
    hexn = lambda c: "0x" + c.lstrip("#")  # noqa: E731
    # the PC BIOS font is square: 10 letters at 88 px are 880 px wide
    stripes = "".join(_rect(40, 150 + i * 9, 880, 9, f'style="fill:{c}"') for i, c in enumerate(RAINBOW))
    files = {
        "watermark.svg": (
            '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="280" viewBox="0 0 960 280">'
            f'<text x="40" y="128" style="font-family:\'{HEAD_FONT}\';font-size:88px;fill:{fg}">AIWS RETRO</text>'
            f'{stripes}'
            f'<text x="40" y="240" style="font-family:\'{FONT}\';font-size:26px;fill:{dim}">'
            'OPENSUSE TUMBLEWEED · AI WORKSTATION</text></svg>\n'),
        # the cursor blinks while the system starts
        "throbber-0001.svg": f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="36">{_rect(2, 2, 20, 32, _fill(fg))}</svg>\n',
        "throbber-0002.svg": '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="36"></svg>\n',
        # the passphrase prompt (encrypted disks)
        "entry.svg": (f'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="34">'
                      f'{_rect(0, 0, 320, 34, _fill(bg0))}'
                      f'<rect x="0.5" y="0.5" width="319" height="33" style="fill:none;stroke:{fg};stroke-width:1"/></svg>\n'),
        "bullet.svg": f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="16">{_rect(1, 2, 10, 12, _fill(fg))}</svg>\n',
        "lock.svg": (f'<svg xmlns="http://www.w3.org/2000/svg" width="34" height="34">'
                     f'<path d="M10 15 V10 A7 7 0 0 1 24 10 V15" style="fill:none;stroke:{fg};stroke-width:2.5"/>'
                     f'{_rect(6, 15, 22, 16, _fill(fg))}</svg>\n'),
    }
    files[f"{PLYMOUTH}.plymouth"] = f"""[Plymouth Theme]
Name=AIWS Retro
Description=AIWS Retro: the phosphor start-up screen (aiws retro on)
ModuleName=two-step

[two-step]
Font={FONT} 12
TitleFont={FONT} 20
ImageDir=/usr/share/plymouth/themes/{PLYMOUTH}
WatermarkPath=/usr/share/plymouth/themes/{PLYMOUTH}/watermark.png
WatermarkHorizontalAlignment=.5
WatermarkVerticalAlignment=.42
HorizontalAlignment=.5
VerticalAlignment=.62
DialogHorizontalAlignment=.5
DialogVerticalAlignment=.62
TitleHorizontalAlignment=.5
TitleVerticalAlignment=.30
Transition=none
TransitionDuration=0.0
BackgroundStartColor={hexn(bg0)}
BackgroundEndColor={hexn(bg0)}
ProgressBarBackgroundColor={hexn(u['bg3'])}
ProgressBarForegroundColor={hexn(fg)}
ProgressBarWidth=420
ProgressBarHeight=6
ProgressBarHorizontalAlignment=.5
ProgressBarVerticalAlignment=.70
DialogClearsFirmwareBackground=true
MessageBelowAnimation=true

[boot-up]
UseEndAnimation=false
UseFirmwareBackground=false
UseProgressBar=true

[shutdown]
UseEndAnimation=false
UseFirmwareBackground=false

[reboot]
UseEndAnimation=false
UseFirmwareBackground=false

[updates]
SuppressMessages=true
ProgressBarShowPercentComplete=true
UseProgressBar=true
Title=INSTALLING UPDATES...
SubTitle=DO NOT TURN OFF YOUR COMPUTER

[system-upgrade]
SuppressMessages=true
ProgressBarShowPercentComplete=true
UseProgressBar=true
Title=UPGRADING SYSTEM...
SubTitle=DO NOT TURN OFF YOUR COMPUTER

[firmware-upgrade]
SuppressMessages=true
ProgressBarShowPercentComplete=true
UseProgressBar=true
Title=UPGRADING FIRMWARE...
SubTitle=DO NOT TURN OFF YOUR COMPUTER
"""
    return files


# ---- wallpaper and fonts -------------------------------------------------------

def wallpaper_svg(p: dict, w: int = 1920, h: int = 1080) -> str:
    """Phosphor-black, a faint glow in the middle of the tube and a faint grid."""
    u = p["ui"]
    step = max(24, round(min(w, h) / 30))
    lines = [f'<path d="M{x},0 V{h}" />' for x in range(step, w, step)]
    lines += [f'<path d="M0,{y} H{w}" />' for y in range(step, h, step)]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<defs><radialGradient id="g" cx="50%" cy="48%" r="70%">'
            f'<stop offset="0" stop-color="{u["bg2"]}"/><stop offset="0.6" stop-color="{u["bg0"]}"/>'
            f'<stop offset="1" stop-color="{scale(u["bg0"], 0.5)}"/></radialGradient></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#g)"/>'
            f'<g stroke="{u["fg"]}" stroke-opacity="0.035" stroke-width="1">{"".join(lines)}</g></svg>\n')


# fonts that pages and apps ask for by name; all of them become the terminal font
UI_FAMILIES = ("sans-serif", "serif", "system-ui", "ui-sans-serif", "ui-serif", "Noto Sans", "Noto Serif",
               "DejaVu Sans", "DejaVu Serif", "Liberation Sans", "Liberation Serif", "Arial", "Helvetica",
               "Helvetica Neue", "Verdana", "Tahoma", "Trebuchet MS", "Times New Roman", "Times", "Georgia",
               "Roboto", "Open Sans", "Segoe UI", "Ubuntu", "Cantarell", "Inter", "Lato", "Source Sans Pro",
               "Source Sans 3", "Noto Sans UI", "Lucida Grande", "San Francisco", "-apple-system",
               "BlinkMacSystemFont", "Google Sans", "Google Sans Text", "Product Sans", "YouTube Sans")


def fontconfig(font: str = FONT) -> str:
    rules = "".join(
        f'  <match target="pattern"><test qual="any" name="family"><string>{fam}</string></test>'
        f'<edit name="family" mode="prepend" binding="strong"><string>{font}</string></edit></match>\n'
        for fam in UI_FAMILIES)
    return ('<?xml version="1.0"?>\n<!DOCTYPE fontconfig SYSTEM "fonts.dtd">\n'
            "<!-- AIWS Retro mode (aiws theme retro): the terminal font for everything. "
            "Removed when Retro mode is switched off. -->\n<fontconfig>\n" + rules + "</fontconfig>\n")

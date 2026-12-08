"""AIWS Glass window frames: an original Aero-style theme for KWin's Aurorae engine.

The frame is drawn as SVG (Aurorae "FrameSvg" pieces) from the AIWS palette:

  glass     a tinted, translucent frame; the "mask" pieces make KWin blur
            whatever is behind the whole frame (title bar AND borders)
  sheen     a bright highlight across the top of the title bar, and soft
            irregular diagonal gloss streaks (tiled along the title bar)
  rim       dark outer edge + bright inner edge (glass thickness), dark line
            around the window contents
  shape     rounded top corners, a soft drop shadow
  buttons   glossy glass buttons that glow on hover; close is a red glass button
  inactive  paler, less glossy glass

Settings: theme.glass_color ("#rrggbb", default the palette's teal-green glass
tint) and theme.glass_opacity (0.35-0.95, the intensity slider of Win7's
colour dialog). Everything here is generated; nothing is copied from Windows.
"""
from __future__ import annotations

import random
from pathlib import Path

NAME = "AIWSGlass"
THEME_ID = f"__aurorae__svg__{NAME}"

# geometry (px)
PAD_L = PAD_R = 14
PAD_T = 10
PAD_B = 18
BORDER = 8                 # left / right / bottom glass border (needs KWin border size Large)
TITLE_EDGE_T, TITLE_H, TITLE_EDGE_B = 5, 21, 5
TOP = TITLE_EDGE_T + TITLE_H + TITLE_EDGE_B
TILE = 360                 # width of the repeating title bar piece (streaks repeat every TILE px)
SIDE_H = 48                # height of the repeating side pieces
RADIUS = 7
BTN_W, BTN_CLOSE_W, BTN_H = 28, 44, 19


def _rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix(a: str, b: str, t: float) -> str:
    ra, ga, ba = _rgb(a)
    rb, gb, bb = _rgb(b)
    return "#%02x%02x%02x" % (round(ra + (rb - ra) * t), round(ga + (gb - ga) * t), round(ba + (bb - ba) * t))


class _Svg:
    def __init__(self) -> None:
        self.defs: list[str] = []
        self.body: list[str] = []
        self._n = 0

    def gid(self, stem: str) -> str:
        self._n += 1
        return f"{stem}{self._n}"

    def lin(self, x1, y1, x2, y2, stops) -> str:
        i = self.gid("l")
        st = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in stops)
        self.defs.append(f'<linearGradient id="{i}" gradientUnits="userSpaceOnUse" x1="{x1}" y1="{y1}" '
                         f'x2="{x2}" y2="{y2}">{st}</linearGradient>')
        return f"url(#{i})"

    def rad(self, cx, cy, r, stops) -> str:
        i = self.gid("r")
        st = "".join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in stops)
        self.defs.append(f'<radialGradient id="{i}" gradientUnits="userSpaceOnUse" cx="{cx}" cy="{cy}" r="{r}">'
                         f'{st}</radialGradient>')
        return f"url(#{i})"

    def clip(self, inner: str) -> str:
        i = self.gid("c")
        self.defs.append(f'<clipPath id="{i}">{inner}</clipPath>')
        return f"url(#{i})"

    def element(self, eid: str, x: float, y: float, w: float, h: float, inner: list[str]) -> None:
        # the transparent rect fixes the element's bounds (Aurorae sizes pieces by them)
        self.body.append(f'<g id="{eid}" transform="translate({x},{y})">'
                         f'<rect x="0" y="0" width="{w}" height="{h}" fill="#000" fill-opacity="0"/>'
                         + "".join(inner) + "</g>")

    def text(self, w: float, h: float) -> str:
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
                f'<defs>{"".join(self.defs)}</defs>{"".join(self.body)}</svg>\n')


# ---- the frame ------------------------------------------------------------------

def _style(tint: str, alpha: float, active: bool) -> dict:
    """Vista/7 glass is clear and bright: a light tint over the blurred
    background, a faint white frost, a strong sheen; inactive is clearer still."""
    light = _mix(tint, "#ffffff", 0.18)
    return {
        "tint": light if active else _mix(tint, "#9aa7a2", 0.55),
        "a": alpha if active else max(0.14, alpha * 0.55),
        "frost": 0.07 if active else 0.05,
        "deep": _mix(tint, "#000000", 0.35),
        "sheen": 0.52 if active else 0.24,
        "streak": 0.11 if active else 0.05,
        "rim_dark": 0.66 if active else 0.45,
        "rim_light": 0.42 if active else 0.22,
        "shadow": 0.50 if active else 0.30,
    }


def _streaks(seed: int, width: int, height: int, s: dict) -> list[str]:
    """Soft diagonal gloss bands, irregular but seamless when tiled."""
    rnd = random.Random(seed)
    out = []
    x = rnd.uniform(10, 60)
    while x < width:
        w = rnd.uniform(14, 46)
        slant = height * rnd.uniform(0.55, 0.9)
        a = s["streak"] * rnd.uniform(0.5, 1.15)
        pts = f"{x:.1f},0 {x + w:.1f},0 {x + w - slant:.1f},{height} {x - slant:.1f},{height}"
        out.append(f'<polygon points="{pts}" fill="#ffffff" fill-opacity="{a:.3f}"/>')
        # wrap the part that leaves the tile on the left back in on the right (seamless tiling)
        if x - slant < 0:
            pts2 = " ".join(f"{float(px) + width:.1f},{py}" for px, py in (p.split(",") for p in pts.split()))
            out.append(f'<polygon points="{pts2}" fill="#ffffff" fill-opacity="{a:.3f}"/>')
        x += w + rnd.uniform(40, 140)
    return out


def _frame(svg: _Svg, prefix: str, s: dict, *, maximized: bool = False, mask: bool = False, oy: float = 0) -> float:
    """The nine pieces of one frame variant, laid out in a row starting at y=oy.
    Returns the height used."""
    pl, pr, pt, pb = (0, 0, 0, 0) if maximized else (PAD_L, PAD_R, PAD_T, PAD_B)
    b = 0 if maximized else BORDER
    bl = max(b, 1)
    top_h = pt + TOP
    bot_h = pb + max(b, 1)
    lw, rw = pl + bl, pr + bl
    row_y = oy
    x = 0.0

    def glass_rect(x0, y0, w, h) -> list[str]:
        if mask:
            return [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="#000"/>']
        return [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="{s["tint"]}" fill-opacity="{s["a"]:.3f}"/>',
                f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="#ffffff" fill-opacity="{s["frost"]:.3f}"/>']

    def title_glass(w, *, streaks_seed=None, x0=0.0) -> list[str]:
        """Glass + sheen + streaks for the title strip [x0, x0+w] x [pt, pt+TOP]."""
        if mask:
            return []
        inner = []
        # deeper tint towards the bottom of the title bar (Aero's glass got denser lower down)
        inner.append(f'<rect x="{x0}" y="{pt}" width="{w}" height="{TOP}" '
                     f'fill="{svg.lin(0, pt, 0, pt + TOP, [(0, s["tint"], 0), (1, s["deep"], 0.18)])}"/>')
        # the sheen: bright at the top edge, fading out by mid title bar
        inner.append(f'<rect x="{x0}" y="{pt}" width="{w}" height="{TOP * 0.62:.1f}" '
                     f'fill="{svg.lin(0, pt, 0, pt + TOP * 0.62, [(0, "#ffffff", s["sheen"]), (0.35, "#ffffff", s["sheen"] * 0.35), (1, "#ffffff", 0)])}"/>')
        if streaks_seed is not None:
            c = svg.clip(f'<rect x="{x0}" y="{pt}" width="{w}" height="{TOP}"/>')
            inner.append(f'<g clip-path="{c}"><g transform="translate({x0},{pt})">'
                         + "".join(_streaks(streaks_seed, int(w), TOP, s)) + "</g></g>")
        return inner

    def shadow_edge(x0, y0, w, h, x1, y1, x2, y2, strength) -> list[str]:
        if mask or maximized:
            return []
        g = svg.lin(x1, y1, x2, y2, [(0, "#000000", 0), (0.65, "#000000", strength * 0.35), (1, "#000000", strength)])
        return [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="{g}"/>']

    def corner_shadow(cx, cy, w, h, x0, y0, r, strength) -> list[str]:
        if mask or maximized:
            return []
        g = svg.rad(cx, cy, r, [(0, "#000000", strength), (0.4, "#000000", strength * 0.35), (1, "#000000", 0)])
        return [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="{g}"/>']

    def rim_h(x0, w, y_outer, *, top_edge=True) -> list[str]:
        if mask:
            return []
        dy = 1 if top_edge else -1
        return [f'<rect x="{x0}" y="{y_outer if top_edge else y_outer - 1}" width="{w}" height="1" '
                f'fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                f'<rect x="{x0}" y="{y_outer + dy if top_edge else y_outer - 2}" width="{w}" height="1" '
                f'fill="#fff" fill-opacity="{s["rim_light"]}"/>']

    def rim_v(y0, h, x_outer, *, left_edge=True) -> list[str]:
        if mask:
            return []
        return [f'<rect x="{x_outer if left_edge else x_outer - 1}" y="{y0}" width="1" height="{h}" '
                f'fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                f'<rect x="{x_outer + 1 if left_edge else x_outer - 2}" y="{y0}" width="1" height="{h}" '
                f'fill="#fff" fill-opacity="{s["rim_light"]}"/>']

    def client_line_h(x0, w, y) -> list[str]:
        return [] if mask else [f'<rect x="{x0}" y="{y}" width="{w}" height="1" fill="#000" fill-opacity="0.55"/>']

    def client_line_v(x, y0, h) -> list[str]:
        return [] if mask or maximized else [f'<rect x="{x}" y="{y0}" width="1" height="{h}" fill="#000" fill-opacity="0.55"/>']

    # -- top-left
    r = 0 if maximized else RADIUS
    inner = corner_shadow(pl, pt + r, lw, top_h, 0, 0, max(pl, pt) + r + 4, s["shadow"] * 0.8)
    if r:
        c = svg.clip(f'<path d="M{pl},{top_h} L{pl},{pt + r} Q{pl},{pt} {pl + r},{pt} L{lw},{pt} L{lw},{top_h} Z"/>')
        inner.append(f'<g clip-path="{c}">' + "".join(glass_rect(pl, pt, bl, TOP) + title_glass(bl, x0=pl)) + "</g>")
        if not mask:
            inner.append(f'<path d="M{pl + 0.5},{top_h} L{pl + 0.5},{pt + r} Q{pl + 0.5},{pt + 0.5} {pl + r},{pt + 0.5} '
                         f'L{lw},{pt + 0.5}" fill="none" stroke="#000" stroke-opacity="{s["rim_dark"]}"/>')
            inner.append(f'<path d="M{pl + 1.5},{top_h} L{pl + 1.5},{pt + r} Q{pl + 1.5},{pt + 1.5} {pl + r},{pt + 1.5} '
                         f'L{lw},{pt + 1.5}" fill="none" stroke="#fff" stroke-opacity="{s["rim_light"]}"/>')
    else:
        inner += glass_rect(pl, pt, bl, TOP) + title_glass(bl, x0=pl)
    svg.element(f"{prefix}-topleft", x, row_y, lw, top_h, inner)
    x += lw + 4
    # -- top (tiled)
    inner = shadow_edge(0, 0, TILE, pt, 0, 0, 0, pt, s["shadow"] * 0.7)
    inner += glass_rect(0, pt, TILE, TOP) + title_glass(TILE, streaks_seed=7 if not maximized else 11)
    inner += [] if maximized else rim_h(0, TILE, pt)
    inner += client_line_h(0, TILE, pt + TOP - 1)
    svg.element(f"{prefix}-top", x, row_y, TILE, top_h, inner)
    x += TILE + 4
    # -- top-right
    inner = corner_shadow(max(bl - r, 0), pt + r, rw, top_h, 0, 0, max(pr, pt) + r + 4, s["shadow"] * 0.8)
    if r:
        c = svg.clip(f'<path d="M0,{pt} L{bl - r},{pt} Q{bl},{pt} {bl},{pt + r} L{bl},{top_h} L0,{top_h} Z"/>')
        inner.append(f'<g clip-path="{c}">' + "".join(glass_rect(0, pt, bl, TOP) + title_glass(bl)) + "</g>")
        if not mask:
            inner.append(f'<path d="M0,{pt + 0.5} L{bl - r},{pt + 0.5} Q{bl - 0.5},{pt + 0.5} {bl - 0.5},{pt + r} '
                         f'L{bl - 0.5},{top_h}" fill="none" stroke="#000" stroke-opacity="{s["rim_dark"]}"/>')
            inner.append(f'<path d="M0,{pt + 1.5} L{bl - r},{pt + 1.5} Q{bl - 1.5},{pt + 1.5} {bl - 1.5},{pt + r} '
                         f'L{bl - 1.5},{top_h}" fill="none" stroke="#fff" stroke-opacity="{s["rim_light"]}"/>')
    else:
        inner += glass_rect(0, pt, bl, TOP) + title_glass(bl)
    svg.element(f"{prefix}-topright", x, row_y, rw, top_h, inner)
    x += rw + 4
    # -- left / right (tiled vertically)
    inner = shadow_edge(0, 0, pl, SIDE_H, 0, 0, pl, 0, s["shadow"] * 0.8) + glass_rect(pl, 0, bl, SIDE_H)
    inner += [] if maximized else rim_v(0, SIDE_H, pl)
    inner += client_line_v(lw - 1, 0, SIDE_H)
    svg.element(f"{prefix}-left", x, row_y, lw, SIDE_H, inner)
    x += lw + 4
    svg.element(f"{prefix}-center", x, row_y, 16, SIDE_H, [])
    x += 20
    inner = shadow_edge(bl, 0, pr, SIDE_H, rw, 0, bl, 0, s["shadow"] * 0.8) + glass_rect(0, 0, bl, SIDE_H)
    inner += [] if maximized else rim_v(0, SIDE_H, bl, left_edge=False)
    inner += client_line_v(0, 0, SIDE_H)
    svg.element(f"{prefix}-right", x, row_y, rw, SIDE_H, inner)
    x += rw + 4
    # -- bottom row
    bh = max(b, 1)
    inner = corner_shadow(pl + bl, 0, lw, bot_h, 0, 0, max(pl, pb) + bl + 2, s["shadow"])
    inner += glass_rect(pl, 0, bl, bh)
    if not mask and not maximized:
        inner += [f'<rect x="{pl}" y="0" width="1" height="{bh}" fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                  f'<rect x="{pl}" y="{bh - 1}" width="{bl}" height="1" fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                  f'<rect x="{pl + 1}" y="0" width="1" height="{bh - 1}" fill="#fff" fill-opacity="{s["rim_light"]}"/>']
    svg.element(f"{prefix}-bottomleft", x, row_y, lw, bot_h, inner)
    x += lw + 4
    inner = shadow_edge(0, bh, TILE, pb, 0, bot_h, 0, bh, s["shadow"]) + glass_rect(0, 0, TILE, bh)
    inner += [] if maximized else rim_h(0, TILE, bh, top_edge=False)
    inner += [] if maximized else client_line_h(0, TILE, 0)
    svg.element(f"{prefix}-bottom", x, row_y, TILE, bot_h, inner)
    x += TILE + 4
    inner = corner_shadow(0, 0, rw, bot_h, 0, 0, max(pr, pb) + bl + 2, s["shadow"])
    inner += glass_rect(0, 0, bl, bh)
    if not mask and not maximized:
        inner += [f'<rect x="{bl - 1}" y="0" width="1" height="{bh}" fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                  f'<rect x="0" y="{bh - 1}" width="{bl}" height="1" fill="#000" fill-opacity="{s["rim_dark"]}"/>',
                  f'<rect x="{bl - 2}" y="0" width="1" height="{bh - 1}" fill="#fff" fill-opacity="{s["rim_light"]}"/>']
    svg.element(f"{prefix}-bottomright", x, row_y, rw, bot_h, inner)
    return top_h + 8


def decoration_svg(tint: str, alpha: float) -> str:
    svg = _Svg()
    y = 0.0
    act, ina = _style(tint, alpha, True), _style(tint, alpha, False)
    y += _frame(svg, "decoration", act, oy=y)
    y += _frame(svg, "decoration-inactive", ina, oy=y)
    y += _frame(svg, "decoration-maximized", act, maximized=True, oy=y)
    y += _frame(svg, "decoration-maximized-inactive", ina, maximized=True, oy=y)
    y += _frame(svg, "mask", act, mask=True, oy=y)
    return svg.text(TILE * 2 + 200, y + 10)


# ---- buttons -----------------------------------------------------------------------

GLYPHS = {
    "minimize": lambda w, h: f'<rect x="{w / 2 - 5}" y="{h / 2 + 2}" width="10" height="2.4"/>',
    "maximize": lambda w, h: (f'<path fill-rule="evenodd" d="M{w / 2 - 5.5},{h / 2 - 4.5} h11 v9 h-11 Z '
                              f'M{w / 2 - 3.8},{h / 2 - 2} h7.6 v5.8 h-7.6 Z"/>'),
    "restore": lambda w, h: (f'<path fill-rule="evenodd" d="M{w / 2 - 2.5},{h / 2 - 5.5} h8 v7 h-2 v-4.6 h-6 Z"/>'
                             f'<path fill-rule="evenodd" d="M{w / 2 - 5.5},{h / 2 - 2.5} h8 v7 h-8 Z '
                             f'M{w / 2 - 3.8},{h / 2 - 0.3} h4.6 v3.1 h-4.6 Z"/>'),
    "close": lambda w, h: (f'<path d="M{w / 2 - 4.6},{h / 2 - 4.6} l9.2,9.2 M{w / 2 + 4.6},{h / 2 - 4.6} l-9.2,9.2" '
                           f'stroke-width="2.6" stroke-linecap="round" fill="none"/>'),
    "alldesktops": lambda w, h: f'<circle cx="{w / 2}" cy="{h / 2}" r="3.4"/>',
    "keepabove": lambda w, h: f'<path d="M{w / 2 - 4.5},{h / 2 + 2.5} l4.5,-5 l4.5,5 Z"/>',
    "keepbelow": lambda w, h: f'<path d="M{w / 2 - 4.5},{h / 2 - 2.5} l4.5,5 l4.5,-5 Z"/>',
    "shade": lambda w, h: f'<rect x="{w / 2 - 5}" y="{h / 2 - 4}" width="10" height="2.4"/>',
    "help": lambda w, h: (f'<text x="{w / 2}" y="{h / 2 + 4.5}" font-size="12" font-weight="bold" '
                          f'text-anchor="middle" font-family="sans-serif">?</text>'),
}


def button_svg(kind: str, tint: str) -> str:
    w = BTN_CLOSE_W if kind == "close" else BTN_W
    h = BTN_H
    svg = _Svg()
    base = "#c8402c" if kind == "close" else tint
    states = {
        # prefix: (base colour, gloss, glow, glyph opacity)
        "active": (base, 0.55, 0.0, 1.0),
        "hover": (_mix(base, "#ffffff", 0.18) if kind != "close" else "#e8553a", 0.65, 0.55, 1.0),
        "pressed": (_mix(base, "#000000", 0.35), 0.30, 0.25, 0.95),
        "inactive": (_mix(base, "#6d7b76", 0.55), 0.30, 0.0, 0.7),
        "hover-inactive": (_mix(base, "#ffffff", 0.1), 0.55, 0.4, 0.95),
        "pressed-inactive": (_mix(base, "#000000", 0.35), 0.30, 0.2, 0.9),
        "deactivated": (_mix(base, "#6d7b76", 0.7), 0.2, 0.0, 0.35),
        "deactivated-inactive": (_mix(base, "#6d7b76", 0.8), 0.15, 0.0, 0.3),
    }
    y = 0
    for prefix, (col, gloss, glow, gop) in states.items():
        r = 4
        inner = []
        body = svg.lin(0, 1, 0, h - 1, [(0, _mix(col, "#ffffff", 0.25), 0.92), (0.5, col, 0.88),
                                         (0.52, _mix(col, "#000000", 0.25), 0.9), (1, _mix(col, "#000000", 0.05), 0.95)])
        inner.append(f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="{r}" fill="{body}" '
                     f'stroke="#000" stroke-opacity="0.7"/>')
        if glow:
            gl = svg.rad(w / 2, h - 1, w * 0.62, [(0, "#ffffff" if kind != "close" else "#ffd0a0", glow),
                                                   (1, "#ffffff", 0)])
            inner.append(f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r - 1}" fill="{gl}"/>')
        gl2 = svg.lin(0, 1, 0, h / 2, [(0, "#ffffff", gloss), (1, "#ffffff", gloss * 0.25)])
        inner.append(f'<rect x="1.5" y="1.5" width="{w - 3}" height="{h / 2 - 1.5:.1f}" rx="{r - 1.5}" fill="{gl2}"/>')
        inner.append(f'<rect x="1.5" y="1.5" width="{w - 3}" height="{h - 3}" rx="{r - 1}" fill="none" '
                     f'stroke="#fff" stroke-opacity="{0.35 * gop:.2f}"/>')
        g = GLYPHS.get(kind, GLYPHS["alldesktops"])(w, h)
        inner.append(f'<g fill="#000" stroke="#000" stroke-opacity="0.55" fill-opacity="0.55" '
                     f'transform="translate(0.6,0.8)" stroke-width="1.6">{g}</g>')
        inner.append(f'<g fill="#fff" stroke="#fff" fill-opacity="{gop}" stroke-opacity="{gop}">{g}</g>')
        svg.element(f"{prefix}-center", 0, y, w, h, inner)
        y += h + 4
    return svg.text(w, y)


# ---- the theme package ---------------------------------------------------------------

def rc(text_active: str = "255,255,255", text_inactive: str = "214,224,219") -> str:
    return (
        "[General]\n"
        f"ActiveTextColor={text_active}\nInactiveTextColor={text_inactive}\n"
        "TitleAlignment=Left\nTitleVerticalAlignment=Center\nAnimation=160\nShadow=true\n"
        "DecorationPosition=0\n\n"
        "[Layout]\n"
        f"BorderLeft={BORDER}\nBorderRight={BORDER}\nBorderBottom={BORDER}\n"
        f"TitleEdgeTop={TITLE_EDGE_T}\nTitleEdgeBottom={TITLE_EDGE_B}\nTitleEdgeLeft=8\nTitleEdgeRight=6\n"
        f"TitleEdgeTopMaximized={TITLE_EDGE_T}\nTitleEdgeBottomMaximized={TITLE_EDGE_B}\n"
        "TitleEdgeLeftMaximized=6\nTitleEdgeRightMaximized=4\n"
        "TitleBorderLeft=6\nTitleBorderRight=6\n"
        f"TitleHeight={TITLE_H}\n"
        f"ButtonWidth={BTN_W}\nButtonWidthClose={BTN_CLOSE_W}\nButtonHeight={BTN_H}\n"
        "ButtonSpacing=2\nButtonMarginTop=0\nButtonMarginTopMaximized=0\nExplicitButtonSpacer=8\n"
        f"PaddingLeft={PAD_L}\nPaddingRight={PAD_R}\nPaddingTop={PAD_T}\nPaddingBottom={PAD_B}\n"
    )


def metadata() -> str:
    return ("[Desktop Entry]\nName=AIWS Glass\nComment=Frosted glass window frames (AIWS)\n"
            "X-KDE-PluginInfo-Author=OpenSUSE AIWS\nX-KDE-PluginInfo-Name=AIWSGlass\n"
            "X-KDE-PluginInfo-Version=1.0\nX-KDE-PluginInfo-License=MIT\n")


def write_theme(dest_root: Path, tint: str, alpha: float) -> Path:
    """Write the Aurorae theme to dest_root/AIWSGlass (e.g. ~/.local/share/aurorae/themes)."""
    d = dest_root / NAME
    d.mkdir(parents=True, exist_ok=True)
    (d / "metadata.desktop").write_text(metadata())
    (d / f"{NAME}rc").write_text(rc())
    (d / "decoration.svg").write_text(decoration_svg(tint, alpha))
    for kind in GLYPHS:
        (d / f"{kind}.svg").write_text(button_svg(kind, tint))
    return d

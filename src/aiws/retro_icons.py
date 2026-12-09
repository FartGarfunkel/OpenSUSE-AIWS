"""AIWS Retro: every app's icon as a phosphor line icon.

Apps bring their own colourful icons (hicolor, Breeze, pixmaps). In AIWS Retro each one
is redrawn the way an 80s workstation would have drawn it: a 1-bit line drawing on a
pixel grid - the outline of its shape plus the edges between its colours - in the colour
scheme's text colour, so KDE draws it in the phosphor (green, amber, any colour) like the
hand-drawn retro icons. The drawings go into the AIWS-Retro icon theme under the app's own
icon name, so the launcher, bar, Dolphin, dialogs and the tray show them; apps installed
later get theirs within seconds (aiws-retro-icons.path watches the app folders).

`aiws retro icons` (re)draws what changed; nothing is drawn while Plasma's look is in use.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import paths, util

VERSION = 5                    # bump when the drawing changes: everything is redrawn
GEN = "gen"                    # the theme's folder for drawn icons
# (theme folder, display size, grid the lines are found on, stroke in grid units): drawn as
# smooth strokes, one scalable drawing for 17 px and up (1 px lines at 22 px, like Breeze)
# and a coarser one for 16 px so small icons stay clean
SIZES = (("16", 16, 22, 1.45), ("scalable", 32, 32, 1.5))
ALPHA_IN = 128                 # 0-255: a pixel belongs to the shape from here
EDGE_STEP = 80                 # 0-255: a colour change this big inside the shape draws a line
RIDGE = 70                     # 0-255: a stroke this much lighter / darker than both sides
PREFIX = "aiws-gen-"           # names for icons given as file paths (Icon=/opt/x/icon.png)
OWN = "aiws-retro-"            # the hand-drawn set: never redrawn


def theme_dir() -> Path:
    from . import retro_art
    return paths.USER_HOME / ".local" / "share" / "icons" / retro_art.ICON_THEME


def manifest_file() -> Path:
    return paths.USER_HOME / ".cache" / "aiws" / "retro-icons.json"


def app_dirs() -> list[Path]:
    home = Path(os.environ.get("XDG_DATA_HOME") or paths.USER_HOME / ".local" / "share")
    dirs = [home / "applications", home / "flatpak" / "exports" / "share" / "applications"]
    for d in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "applications")
    dirs += [Path("/var/lib/flatpak/exports/share/applications"), Path("/etc/xdg/autostart"),
             Path(os.environ.get("XDG_CONFIG_HOME") or paths.USER_HOME / ".config") / "autostart"]
    return list(dict.fromkeys(dirs))


def path_name(path: str) -> str:
    """The theme name an icon given as a file path is drawn under."""
    return PREFIX + hashlib.sha1(path.encode()).hexdigest()[:12]


_ICON = re.compile(r"^Icon\s*=\s*(.+?)\s*$", re.M)


def wanted() -> dict[str, str]:
    """{theme name: source} for every icon an app's .desktop file names (also hidden and
    autostart entries: tray apps). Source is the name itself or a file path."""
    out: dict[str, str] = {}
    for d in app_dirs():
        if not d.is_dir():
            continue
        for f in d.rglob("*.desktop"):
            try:
                text = f.read_text(errors="replace")
            except OSError:
                continue
            for icon in _ICON.findall(text):
                icon = icon.strip()
                if not icon or icon.startswith(OWN) or icon.endswith("-symbolic"):
                    continue
                if icon.startswith("/"):
                    out.setdefault(path_name(icon), icon)
                elif "/" not in icon:
                    out.setdefault(re.sub(r"\.(png|svg|svgz|xpm)$", "", icon), icon)
    return out


# ---- the drawing ---------------------------------------------------------------------

def draw(rgba: bytes, stride: int, g: int) -> list[list[bool]]:
    """The line drawing (_draw); a busy picture is redrawn with only its stronger edges
    until at most a quarter of its inside is lines - a drawing, not a scribble."""
    step, ridge = EDGE_STEP, RIDGE
    for _ in range(4):
        on, inner, area = _draw(rgba, stride, g, step, ridge)
        if inner <= 0.25 * max(area, 1):
            break
        step, ridge = step + 45, ridge + 40
    return on


def _draw(rgba: bytes, stride: int, g: int, step: int, ridge: int) -> tuple[list[list[bool]], int, int]:
    """The line drawing of a g x g RGBA picture: the outline of its shape; a line where
    its colour changes, placed only where the change peaks (one pixel wide even across
    soft, anti-aliased edges); and thin strokes lighter or darker than both sides (the
    lines on a page, a logo's rays). Lone specks are dropped."""
    inside = [[rgba[y * stride + x * 4 + 3] >= ALPHA_IN for x in range(g)] for y in range(g)]
    col = [[tuple(rgba[y * stride + x * 4: y * stride + x * 4 + 3]) for x in range(g)] for y in range(g)]
    lum = [[0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] for c in row] for row in col]

    def at(x: int, y: int, fx: int, fy: int):
        """(colour, luma) at x, y - or at fx, fy where x, y is outside the shape."""
        if 0 <= x < g and 0 <= y < g and inside[y][x]:
            return col[y][x], lum[y][x]
        return col[fy][fx], lum[fy][fx]

    def dist(a, b) -> int:
        return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))

    on = [[False] * g for _ in range(g)]
    for y in range(g):
        for x in range(g):
            if inside[y][x] and (x in (0, g - 1) or y in (0, g - 1) or not (
                    inside[y][x - 1] and inside[y][x + 1] and inside[y - 1][x] and inside[y + 1][x])):
                on[y][x] = True
    outline = [row[:] for row in on]
    for y in range(g):
        for x in range(g):
            if not inside[y][x] or on[y][x]:
                continue
            c0, l0 = col[y][x], lum[y][x]
            hit = False
            for dx, dy in ((1, 0), (0, 1)):
                cm = at(x - dx, y - dy, x, y)[0]
                c1 = at(x + dx, y + dy, x, y)[0]
                n1 = (x + dx, y + dy) if 0 <= x + dx < g and 0 <= y + dy < g and inside[y + dy][x + dx] else (x, y)
                c2 = at(x + 2 * dx, y + 2 * dy, *n1)[0]
                d0, d1, d2 = dist(cm, c0), dist(c0, c1), dist(c1, c2)
                if d1 >= d0 and d1 > d2 and max(dist(cm, c2), d1) > step:
                    hit = True
                    break
            if not hit:
                for dx, dy in ((1, 0), (0, 1), (1, 1), (1, -1)):
                    a = at(x - dx, y - dy, x, y)[1]
                    b = at(x + dx, y + dy, x, y)[1]
                    if l0 - max(a, b) > ridge or min(a, b) - l0 > ridge:
                        hit = True
                        break
            on[y][x] = hit
    for y in range(g):              # a lone dot inside is noise, not a line
        for x in range(g):
            if on[y][x] and not outline[y][x] and not any(
                    on[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                    if (dx or dy) and 0 <= y + dy < g and 0 <= x + dx < g):
                on[y][x] = False
    area = sum(v for row in inside for v in row)
    inner = sum(1 for y in range(g) for x in range(g) if on[y][x] and not outline[y][x])
    return on, inner, area


Point = tuple[float, float]


def trace(bits: list[list[bool]]) -> list[tuple[list[Point], bool]]:
    """The drawing's pixels as strokes: chains of neighbouring pixels between ends and
    crossings, and closed loops. ([(x, y) pixel centres], closed) each."""
    g = len(bits)
    on = {(x, y) for y in range(g) for x in range(g) if bits[y][x]}

    def nbrs(p: tuple[int, int]) -> list[tuple[int, int]]:
        x, y = p
        out = [q for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if q in on]
        # a diagonal step only where no straight step already joins the two
        out += [(x + dx, y + dy) for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1))
                if (x + dx, y + dy) in on and (x + dx, y) not in on and (x, y + dy) not in on]
        return out

    adj = {p: nbrs(p) for p in on}
    used: set = set()

    def edge(a, b):
        return (a, b) if a < b else (b, a)

    def walk(a, b) -> list:
        path = [a, b]
        used.add(edge(a, b))
        prev, cur = a, b
        while len(adj[cur]) == 2:
            n = adj[cur][1] if adj[cur][0] == prev else adj[cur][0]
            if edge(cur, n) in used:
                break
            used.add(edge(cur, n))
            path.append(n)
            prev, cur = cur, n
        return path

    paths: list[tuple[list[Point], bool]] = []
    for p in sorted(on):
        if not adj[p]:
            paths.append(([(p[0] + 0.5, p[1] + 0.5)], False))     # a dot
        elif len(adj[p]) != 2:
            for q in adj[p]:
                if edge(p, q) not in used:
                    paths.append(([(x + 0.5, y + 0.5) for x, y in walk(p, q)], False))
    for p in sorted(on):                                           # what is left: loops
        for q in adj[p]:
            if edge(p, q) not in used:
                pts = walk(p, q)
                closed = len(pts) > 2 and pts[0] == pts[-1]
                pts = pts[:-1] if closed else pts
                paths.append(([(x + 0.5, y + 0.5) for x, y in pts], closed))
    return paths


def _simplify(pts: list[Point], eps: float) -> list[Point]:
    """Ramer-Douglas-Peucker: the staircase of pixels becomes straight runs."""
    if len(pts) < 3:
        return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5
    best, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * px - dx * py + x1 * y0 - y1 * x0) / n if n else ((px - x0) ** 2 + (py - y0) ** 2) ** 0.5
        if d > best:
            best, idx = d, i
    if best <= eps:
        return [pts[0], pts[-1]]
    return _simplify(pts[:idx + 1], eps)[:-1] + _simplify(pts[idx:], eps)


def _smooth(pts: list[Point], closed: bool, rounds: int = 2) -> list[Point]:
    """Chaikin corner cutting: straight runs joined by soft curves, like a drawn line."""
    for _ in range(rounds):
        if len(pts) < 3:
            return pts
        out = [] if closed else [pts[0]]
        seq = pts + [pts[0]] if closed else pts
        for (ax, ay), (bx, by) in zip(seq, seq[1:]):
            out += [(0.75 * ax + 0.25 * bx, 0.75 * ay + 0.25 * by), (0.25 * ax + 0.75 * bx, 0.25 * ay + 0.75 * by)]
        if not closed:              # the ends stay where the line ends
            out = [pts[0]] + out[1:-1] + [pts[-1]]
        pts = out
    return pts


def svg(bits: list[list[bool]], size: int, color: str, stroke: float = 1.5) -> str:
    """The drawing as smooth strokes in the colour scheme's text colour, the weight of
    the hand-drawn and Breeze line icons (KDE recolours it; GTK shows `color`)."""
    g = len(bits)
    d = []
    paths = trace(bits)
    longest = max((len(pts) for pts, _ in paths), default=0)
    for pts, closed in paths:
        # specks and stubs make a drawing look scratchy: only lines that carry the shape
        if len(pts) < 4 and len(pts) < longest:
            continue
        if len(pts) == 1:
            x, y = pts[0]
            d.append(f"M{x:g} {y:g}h0")
            continue
        if closed and len(pts) < 4:
            pts = pts + [pts[0]]
            closed = False
        pts = _smooth(_simplify(pts + ([pts[0]] if closed else []), 0.55)[:-1] if closed
                      else _simplify(pts, 0.55), closed)
        d.append("M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + ("Z" if closed else ""))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {g} {g}" width="{size}" height="{size}">'
            f'<defs><style type="text/css" id="current-color-scheme">.ColorScheme-Text {{ color: {color}; }}</style></defs>'
            f'<path class="ColorScheme-Text" style="fill:none;stroke:currentColor;stroke-width:{stroke};'
            f'stroke-linecap:round;stroke-linejoin:round" d="{"".join(d)}"/></svg>\n')


# ---- the run ---------------------------------------------------------------------------

def _qt():
    """Offscreen Qt with the stock icon themes (never the session's own: that would find
    the drawings themselves)."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.pop("QT_QPA_PLATFORMTHEME", None)
    from PySide6.QtGui import QGuiApplication, QIcon
    app = QGuiApplication.instance() or QGuiApplication([])
    QIcon.setThemeSearchPaths([str(paths.USER_HOME / ".local" / "share" / "icons"),
                               "/usr/local/share/icons", "/usr/share/icons",
                               "/var/lib/flatpak/exports/share/icons",
                               str(paths.USER_HOME / ".local" / "share" / "flatpak" / "exports" / "share" / "icons")])
    QIcon.setFallbackSearchPaths(["/usr/share/pixmaps", "/usr/local/share/pixmaps"])
    QIcon.setThemeName("breeze")
    QIcon.setFallbackThemeName("hicolor")
    return app


def _picture(icon, g: int) -> tuple[bytes, int] | None:
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QImage, QPainter
    img = icon.pixmap(QSize(g, g)).toImage()
    if img.isNull():
        return None
    if img.width() != g or img.height() != g:       # centre what the icon gave in a g x g square
        img = img.scaled(g, g, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        sq = QImage(g, g, QImage.Format.Format_RGBA8888)
        sq.fill(Qt.GlobalColor.transparent)
        p = QPainter(sq)
        p.drawImage((g - img.width()) // 2, (g - img.height()) // 2, img)
        p.end()
        img = sq
    img = img.convertToFormat(QImage.Format.Format_RGBA8888)
    return bytes(img.constBits())[: img.bytesPerLine() * g], img.bytesPerLine()


def refresh_caches() -> None:
    """Tell running apps their icons changed (KDE's icon cache and loaders)."""
    for f in (paths.USER_HOME / ".cache").glob("icon-cache.kcache*"):
        f.unlink(missing_ok=True)
    if shutil.which("dbus-send"):
        for group in range(6):
            subprocess.call(["dbus-send", "--session", "--type=signal", "/KIconLoader",
                             "org.kde.KIconLoader.iconChanged", f"int32:{group}"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def generate(force: bool = False, quiet: bool = False) -> int:
    """Draw every app icon that is new or changed; drop drawings of removed apps.
    Returns how many were drawn."""
    from . import retro
    color = retro.tint()
    root = theme_dir()
    try:
        old = json.loads(manifest_file().read_text())
    except (OSError, ValueError):
        old = {}
    if old.get("version") != VERSION:
        force = True
    seen = old.get("icons", {}) if not force else {}
    want = wanted()
    try:
        _qt()
        from PySide6.QtGui import QIcon
    except Exception as e:  # noqa: BLE001 - without Qt the apps keep their own icons
        if not quiet:
            util.warn(f"retro icons: Qt is not available ({e})")
        return 0
    done: dict[str, str] = {}
    drawn = 0
    from . import retro_art
    for name, src in sorted(want.items()):
        hand = retro_art.app_icon(src.rsplit("/", 1)[-1].rsplit(".", 1)[0] if src.startswith("/") else src)
        if hand:                                   # a well-known app: its hand-drawn line icon
            out_svg = hand.replace(retro_art.ICON_DEFAULT, color)
            done[name] = "hand:" + hashlib.sha1(out_svg.encode()).hexdigest()
            if seen.get(name) != done[name] or not (root / GEN / "scalable" / f"{name}.svg").is_file():
                for folder, *_ in SIZES:
                    _write(root / GEN / folder / f"{name}.svg", out_svg)
                drawn += 1
            continue
        icon = QIcon(src) if src.startswith("/") else QIcon.fromTheme(src)
        if icon.isNull():
            continue
        pics = {}
        for _folder, _size, g, _w in SIZES:
            if g not in pics:
                pics[g] = _picture(icon, g)
        if any(v is None for v in pics.values()):
            continue
        sig = hashlib.sha1(b"".join(pics[g][0] for g in sorted(pics)) + color.encode()).hexdigest()
        done[name] = sig
        if seen.get(name) == sig and (root / GEN / "scalable" / f"{name}.svg").is_file():
            continue
        bits = {g: draw(pics[g][0], pics[g][1], g) for g in pics}
        for folder, size, g, w in SIZES:
            _write(root / GEN / folder / f"{name}.svg", svg(bits[g], size, color, w))
        drawn += 1
    for folder in [f for f, *_ in SIZES]:           # apps that are gone
        d = root / GEN / folder
        if d.is_dir():
            for f in d.glob("*.svg"):
                if f.stem not in done:
                    f.unlink(missing_ok=True)
    for folder in ("22", "32", "48", "64"):         # sizes of the first, pixel-grid drawings
        shutil.rmtree(root / GEN / folder, ignore_errors=True)
    manifest_file().parent.mkdir(parents=True, exist_ok=True)
    manifest_file().write_text(json.dumps({"version": VERSION, "color": color, "icons": done}))
    if drawn:
        refresh_caches()
    if not quiet:
        util.say(f"retro icons: {drawn} drawn, {len(done)} apps")
    return drawn


def outdated() -> bool:
    """Drawn by an older version of the drawing (or never): a full redraw is due."""
    try:
        return json.loads(manifest_file().read_text()).get("version") != VERSION
    except (OSError, ValueError):
        return True


def _write(out: Path, text: str) -> None:
    """Replace atomically: the folder's timestamp changes, so KDE's icon cache notices."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.tmp")
    tmp.write_text(text)
    os.replace(tmp, out)


def start_background() -> None:
    """Draw in the background (login, colour change): the desktop never waits for it."""
    exe = shutil.which("aiws")
    if exe:
        subprocess.Popen([exe, "retro", "icons", "--quiet"], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

"""The start-menu chameleon emblem as terminal art for the desktop shell greeting.

Each character cell shows two pixels with "▀" (top pixel = foreground colour,
bottom pixel = background colour) in 24-bit colour, so a 26 px emblem takes
26 columns x 13 rows. The pixels are made once from data/branding/start-icon-256.png
(`python3 -m aiws.termlogo` regenerates data/branding/start-icon-term.json);
the banner only reads that JSON, so it stays instant.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import paths

JSON = "start-icon-term.json"
SIZES = (30, 26, 22)
ALPHA_MIN = 110            # 0-255: softer edge pixels count as background
ASPECT = 1.0               # square pixel grid: the emblem a touch taller and narrower (the look the user picked)


def _pixels(png: Path, n: int) -> list[list[str]]:
    """n wide x (n*ASPECT, even) tall grid of '#rrggbb' or '' (transparent), so the
    round emblem stays round in the terminal; via ImageMagick's raw RGBA output."""
    h = max(2, round(n * ASPECT / 2) * 2)
    raw = subprocess.run(["magick", str(png), "-filter", "Box", "-resize", f"{n}x{h}!", "-depth", "8", "rgba:-"],
                         capture_output=True, check=True).stdout
    if len(raw) != n * h * 4:
        raise ValueError(f"unexpected image data ({len(raw)} bytes for {n}x{h})")
    grid = [["" for _ in range(n)] for _ in range(h)]
    for i in range(n * h):
        r, g, b, a = raw[i * 4: i * 4 + 4]
        if a >= ALPHA_MIN:
            grid[i // n][i % n] = "#%02x%02x%02x" % (r, g, b)
    return grid


def build(png: Path | None = None, dest: Path | None = None) -> Path:
    png = png or paths.DATA / "branding" / "start-icon-256.png"
    dest = dest or paths.DATA / "branding" / JSON
    data = {str(n): _pixels(png, n) for n in SIZES}
    dest.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    return dest


def _sgr(hex_: str, bg: bool) -> str:
    r, g, b = int(hex_[1:3], 16), int(hex_[3:5], 16), int(hex_[5:7], 16)
    return f"\033[{48 if bg else 38};2;{r};{g};{b}m"


def render(grid: list[list[str]]) -> list[str]:
    """Pairs of pixel rows -> terminal lines of equal visible width."""
    lines = []
    for y in range(0, len(grid), 2):
        top = grid[y]
        bot = grid[y + 1] if y + 1 < len(grid) else [""] * len(top)
        s = []
        for t, b in zip(top, bot):
            if t and b:
                s.append(_sgr(t, False) + _sgr(b, True) + "▀\033[0m")
            elif t:
                s.append(_sgr(t, False) + "▀\033[0m")
            elif b:
                s.append(_sgr(b, False) + "▄\033[0m")
            else:
                s.append(" ")
        lines.append("".join(s))
    return lines


def truecolor() -> bool:
    ct = os.environ.get("COLORTERM", "").lower()
    term = os.environ.get("TERM", "")
    return ct in ("truecolor", "24bit") or "kitty" in term or "ghostty" in term or "foot" in term \
        or bool(os.environ.get("KONSOLE_VERSION")) or bool(os.environ.get("WEZTERM_EXECUTABLE"))


def phosphor(grid: list[list[str]], bright: str, dim: str) -> list[list[str]]:
    """AIWS Retro: the emblem in two phosphor shades, like 80s pixel art (bright where
    the artwork is light, dim where it is mid-tone, nothing where it is dark)."""
    def tone(c: str) -> str:
        if not c:
            return ""
        r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
        lum = max(r, g, b)
        return bright if lum > 0.55 else dim if lum > 0.25 else ""
    return [[tone(c) for c in row] for row in grid]


def ascii_art(grid: list[list[str]], bright: str, dim: str) -> list[str]:
    """AIWS Retro: the emblem as ASCII art, the way an 80s terminal had to draw it: each
    character cell stands for two pixels, '@' where both are lit, '"' / ',' where only
    the upper / lower one is, '+' . ' for the dim mid-tones - in two phosphor shades."""
    lit = phosphor(grid, "B", "D")
    b, d = _sgr(bright, False), _sgr(dim, False)
    lines = []
    for y in range(0, len(lit), 2):
        top = lit[y]
        bot = lit[y + 1] if y + 1 < len(lit) else [""] * len(top)
        s = []
        for t, u in zip(top, bot):
            if t and u:
                s.append(b + "@" if "B" in (t, u) else d + "+")
            elif t:
                s.append(b + '"' if t == "B" else d + "'")
            elif u:
                s.append(b + "," if u == "B" else d + ".")
            else:
                s.append(" ")
        lines.append("".join(s) + "\033[0m")
    return lines


def logo(max_cols: int) -> tuple[list[str], int] | None:
    """(lines, width) of the biggest emblem that fits in max_cols, or None."""
    if not truecolor():
        return None
    try:
        data = json.loads((paths.DATA / "branding" / JSON).read_text())
    except (OSError, ValueError):
        return None
    for n in SIZES:
        if str(n) in data and n <= max_cols:
            grid = data[str(n)]
            try:
                from . import retro
                if retro.active():
                    p = retro.palette()["ui"]
                    return ascii_art(grid, p["fg"], p["fg_dim"]), n
            except Exception:  # noqa: BLE001 - the greeting never fails over its picture
                pass
            return render(grid), n
    return None


if __name__ == "__main__":
    if not shutil.which("magick"):
        sys.exit("needs ImageMagick (magick)")
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else None))

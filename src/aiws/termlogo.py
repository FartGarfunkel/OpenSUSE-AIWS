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


def _pixels(png: Path, n: int) -> list[list[str]]:
    """n x n grid of '#rrggbb' or '' (transparent), via ImageMagick."""
    out = subprocess.run(["magick", str(png), "-filter", "Box", "-resize", f"{n}x{n}!", "-depth", "8", "txt:-"],
                         capture_output=True, text=True, check=True).stdout
    grid = [["" for _ in range(n)] for _ in range(n)]
    for line in out.splitlines():
        if line.startswith("#"):
            continue
        pos, _, rest = line.partition(":")
        try:
            x, y = (int(v) for v in pos.split(","))
            vals = rest.split("(")[1].split(")")[0].split(",")
            r, g, b = (round(float(v)) for v in vals[:3])
            a = round(float(vals[3])) if len(vals) > 3 else 255
        except (ValueError, IndexError):
            continue
        if a >= ALPHA_MIN:
            grid[y][x] = "#%02x%02x%02x" % (r, g, b)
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
            return render(data[str(n)]), n
    return None


if __name__ == "__main__":
    if not shutil.which("magick"):
        sys.exit("needs ImageMagick (magick)")
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else None))

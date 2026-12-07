"""AIWS Geeko wallpaper, generated as SVG for any resolution.

Original artwork: tapered logarithmic-spiral ribbons in geeko green and
teal over a faint hex grid and a soft glow. Rendered to PNG with
rsvg-convert (or ImageMagick) at the real screen size, so it is sharp on
every monitor and needs no binary assets in git.
"""
from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path


def _ribbon(cx, cy, a, b, phi, t0, t1, wmax, steps=220, flip=1) -> str:
    """Closed path between two offsets of a log spiral r = a*e^(b*t)."""
    outer, inner = [], []
    for i in range(steps + 1):
        u = i / steps
        t = t0 + (t1 - t0) * u
        r = a * math.exp(b * t)
        ang = flip * t + phi
        x, y = cx + r * math.cos(ang), cy + r * math.sin(ang)
        # taper: thin at the core, fullest at ~70%, sharp tip at the end
        w = wmax * (math.sin(math.pi * u ** 0.75) ** 1.2) * (0.25 + 0.75 * u)
        nx, ny = math.cos(ang), math.sin(ang)
        outer.append((x + nx * w / 2, y + ny * w / 2))
        inner.append((x - nx * w / 2, y - ny * w / 2))
    pts = outer + inner[::-1]
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z"


def _spiral_line(cx, cy, a, b, phi, t0, t1, steps=200, flip=1) -> str:
    pts = []
    for i in range(steps + 1):
        t = t0 + (t1 - t0) * i / steps
        r = a * math.exp(b * t)
        ang = flip * t + phi
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def svg(width: int = 1920, height: int = 1080, palette: dict | None = None) -> str:
    ui = (palette or {}).get("ui", {})
    g1 = ui.get("accent_bright", "#8ce032")
    g2 = ui.get("accent", "#73ba25")
    g3 = ui.get("accent_dark", "#3d7a14")
    teal = ui.get("accent2", "#35b9ab")
    W, H = width, height
    s = min(W, H) / 1080.0                   # scale everything off the short side
    cx, cy = W * 0.80, H * 0.64              # swirl centre, lower right
    hexr = 26 * s
    hw, hh = hexr * math.sqrt(3), hexr * 3   # pointy-top hex tiling
    hexpath = " ".join(
        f"M{x:.1f},{y:.1f} " + " ".join(
            f"L{x + hexr * math.cos(math.radians(60 * k - 90)):.1f},{y + hexr * math.sin(math.radians(60 * k - 90)):.1f}"
            for k in range(7))
        for x, y in ((hw / 2, hexr), (0, hexr * 2.5), (hw, hexr * 2.5))
    )

    # (a, b, phase, t0, t1, width, opacity, gradient, flip)
    ribbons = [
        (9, 0.300, 0.30, 5.0, 15.6, 150, 0.92, "rib1", 1),
        (7, 0.310, 2.35, 5.2, 14.9, 96, 0.72, "rib2", 1),
        (6, 0.320, 4.30, 5.6, 14.3, 58, 0.58, "rib3", 1),
        (12, 0.290, 1.30, 6.8, 15.9, 30, 0.40, "rib2", 1),
        (5, 0.335, 5.55, 6.0, 13.8, 22, 0.35, "rib1", 1),
    ]
    paths = []
    for a, b, phi, t0, t1, w, op, grad, flip in ribbons:
        paths.append(f'<path d="{_ribbon(cx, cy, a * s, b, phi, t0, t1, w * s, flip=flip)}" '
                     f'fill="url(#{grad})" opacity="{op}"/>')
    lines = []
    for a, b, phi, t0, t1, op in ((10, 0.295, 0.95, 6.0, 16.2, 0.34), (8, 0.305, 3.30, 6.2, 15.6, 0.26),
                                  (16, 0.280, 5.20, 7.0, 16.4, 0.18), (6, 0.33, 1.9, 6.5, 14.8, 0.2)):
        lines.append(f'<path d="{_spiral_line(cx, cy, a * s, b, phi, t0, t1)}" fill="none" '
                     f'stroke="{g1}" stroke-width="{1.4 * s:.2f}" opacity="{op}" stroke-linecap="round"/>')
    # the "eye" of the swirl
    core = (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{30 * s:.1f}" fill="url(#coreglow)"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{7 * s:.1f}" fill="{g1}" opacity="0.85"/>')

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#0d1512"/>
      <stop offset="0.55" stop-color="#080c0a"/>
      <stop offset="1" stop-color="#040605"/>
    </linearGradient>
    <radialGradient id="glow" cx="{cx / W:.3f}" cy="{cy / H:.3f}" r="0.55" gradientTransform="translate({cx / W:.3f} {cy / H:.3f}) scale({H / W:.4f} 1) translate({-cx / W:.3f} {-cy / H:.3f})">
      <stop offset="0" stop-color="{g2}" stop-opacity="0.30"/>
      <stop offset="0.45" stop-color="{g3}" stop-opacity="0.10"/>
      <stop offset="1" stop-color="{g3}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="coreglow">
      <stop offset="0" stop-color="{g1}" stop-opacity="0.55"/>
      <stop offset="1" stop-color="{g1}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="hexfade" cx="{cx / W:.3f}" cy="{cy / H:.3f}" r="0.75" gradientTransform="translate({cx / W:.3f} {cy / H:.3f}) scale({H / W:.4f} 1) translate({-cx / W:.3f} {-cy / H:.3f})">
      <stop offset="0" stop-color="#fff" stop-opacity="1"/>
      <stop offset="1" stop-color="#fff" stop-opacity="0.15"/>
    </radialGradient>
    <linearGradient id="rib1" x1="0" y1="1" x2="1" y2="0">
      <stop offset="0" stop-color="{g3}"/><stop offset="0.5" stop-color="{g2}"/><stop offset="1" stop-color="{g1}"/>
    </linearGradient>
    <linearGradient id="rib2" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{g1}"/><stop offset="1" stop-color="{teal}"/>
    </linearGradient>
    <linearGradient id="rib3" x1="1" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{teal}"/><stop offset="1" stop-color="{g3}"/>
    </linearGradient>
    <pattern id="hex" width="{hw:.2f}" height="{hh:.2f}" patternUnits="userSpaceOnUse">
      <path d="{hexpath}" fill="none" stroke="{g2}" stroke-width="{max(0.8, 0.9 * s):.2f}"/>
    </pattern>
    <mask id="hexmask"><rect width="{W}" height="{H}" fill="url(#hexfade)"/></mask>
    <filter id="soft" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur stdDeviation="{10 * s:.1f}"/></filter>
    <linearGradient id="vignette" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#000" stop-opacity="0.35"/>
      <stop offset="0.2" stop-color="#000" stop-opacity="0"/>
      <stop offset="0.85" stop-color="#000" stop-opacity="0"/>
      <stop offset="1" stop-color="#000" stop-opacity="0.45"/>
    </linearGradient>
  </defs>
  <rect width="{W}" height="{H}" fill="url(#bg)"/>
  <rect width="{W}" height="{H}" fill="url(#hex)" opacity="0.10" mask="url(#hexmask)"/>
  <rect width="{W}" height="{H}" fill="url(#glow)"/>
  <g filter="url(#soft)" opacity="0.55">{"".join(paths[:2])}</g>
  {"".join(lines)}
  {"".join(paths)}
  {core}
  <rect width="{W}" height="{H}" fill="url(#vignette)"/>
</svg>
'''


def render(width: int, height: int, out_png: Path, palette: dict | None = None) -> Path:
    """Write <out>.svg and, when a renderer exists, <out>.png. Returns the best file."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    out_svg = out_png.with_suffix(".svg")
    out_svg.write_text(svg(width, height, palette))
    if shutil.which("rsvg-convert"):
        cmd = ["rsvg-convert", "-w", str(width), "-h", str(height), "-o", str(out_png), str(out_svg)]
    elif shutil.which("magick"):
        cmd = ["magick", "-background", "none", "-density", "96", str(out_svg), str(out_png)]
    else:
        return out_svg
    if subprocess.call(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0 and out_png.exists():
        return out_png
    return out_svg

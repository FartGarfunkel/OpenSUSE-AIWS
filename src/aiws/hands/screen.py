"""Screenshots and OCR.

KDE: Spectacle in background mode (`spectacle -b -n -o FILE` with -f full
desktop, -m current monitor, -a active window). Spectacle is authorised for
KWin's ScreenShot2 D-Bus interface; a Python process is not, so we go through
it. Hyprland and other wlroots desktops: grim. Regions and specific windows
are cut out of a full capture.

Every capture records how image pixels map back to screen coordinates
(logical, the space window geometry and the mouse tools use), so the mouse
tools can take coordinates read off the last screenshot directly.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
from dataclasses import dataclass

from .. import desktop, settings
from . import guard

MAX_EDGE = 1568            # what vision models look at without resampling
MAX_PIXELS = 1_150_000


@dataclass
class Shot:
    """Maps image pixels to logical screen coordinates: sx = ox + px * k."""
    ox: float = 0.0
    oy: float = 0.0
    k: float = 1.0
    width: int = 0
    height: int = 0

    def to_screen(self, px: float, py: float) -> tuple[int, int]:
        return round(self.ox + px * self.k), round(self.oy + py * self.k)


last_shot: Shot | None = None


def _pil():
    try:
        from PIL import Image
    except ImportError:
        raise RuntimeError("screenshots need python3-Pillow (zypper in python313-Pillow)") from None
    return Image


def parse_region(region: str) -> tuple[int, int, int, int]:
    parts = [p for p in region.replace("x", ",").replace(" ", ",").split(",") if p]
    if len(parts) != 4:
        raise ValueError("region must be 'x,y,width,height' in screen coordinates")
    x, y, w, h = (int(float(p)) for p in parts)
    if w <= 0 or h <= 0:
        raise ValueError("region width and height must be positive")
    return x, y, w, h


def _bbox(screens: list[dict]) -> tuple[int, int, int, int]:
    if not screens:
        return 0, 0, 0, 0
    x0 = min(s["x"] for s in screens)
    y0 = min(s["y"] for s in screens)
    x1 = max(s["x"] + s["w"] for s in screens)
    y1 = max(s["y"] + s["h"] for s in screens)
    return x0, y0, x1 - x0, y1 - y0


def _grab(argv: list[str], path: str) -> None:
    rc, out, err = guard.run(argv, timeout=20)
    if rc != 0 or not os.path.exists(path) or os.path.getsize(path) == 0:
        raise RuntimeError(f"screenshot failed ({' '.join(argv[:2])}): {(err or out or '').strip()[:300]}")


def capture(target: str = "screen", region: str = ""):
    """-> (PIL image at full resolution, Shot mapping for it before any downscale).

    target: 'screen' (all monitors), 'monitor' (the one with the cursor/focus),
    'active' (focused window), or a window id/title (cut from the full desktop).
    region: 'x,y,w,h' in screen coordinates, cut from the full desktop.
    """
    Image = _pil()
    from . import windows
    de = desktop.current()
    fd, path = tempfile.mkstemp(prefix="aiws-shot-", suffix=".png")
    os.close(fd)
    os.unlink(path)
    try:
        try:
            wb = windows.backend()
            screens = wb.screens()
        except Exception:  # noqa: BLE001 - mapping falls back to 1:1
            wb, screens = None, []
        crop = None                    # logical rect to cut out of a full capture
        if region:
            crop = parse_region(region)
            target = "screen"
        elif target not in ("screen", "monitor", "active", "full", "all", ""):
            if not wb:
                raise RuntimeError("picking a window needs window support (KDE or Hyprland)")
            w = windows.resolve(target, wb)
            crop = (w.x, w.y, w.w, w.h)
            target = "screen"
        mode = {"monitor": "monitor", "active": "active"}.get(target, "screen")
        if mode == "monitor" and wb and screens:
            # the monitor showing the focused window, cut from the full desktop
            act = wb.active()
            s = next((s for s in screens if act and s["name"] == act.screen), screens[0])
            crop, mode = (s["x"], s["y"], s["w"], s["h"]), "screen"
        logical: tuple[int, int, int, int] | None = None
        if de == "hyprland" or (de != "kde" and shutil.which("grim")):
            if not shutil.which("grim"):
                raise RuntimeError("grim is not installed")
            argv = ["grim"]
            if mode == "active" and wb:
                a = wb.active()
                if a:
                    argv += ["-g", f"{a.x},{a.y} {a.w}x{a.h}"]
                    logical = (a.x, a.y, a.w, a.h)
            _grab(argv + [path], path)
        else:
            if not shutil.which("spectacle"):
                raise RuntimeError("spectacle is not installed (zypper in spectacle)")
            flag = {"screen": "-f", "monitor": "-m", "active": "-a"}[mode]
            _grab(["spectacle", "-b", "-n", flag, "-o", path], path)
            if mode == "active" and wb:
                a = wb.active()
                if a:
                    logical = (a.x, a.y, a.w, a.h)
        img = Image.open(path)
        img.load()
    finally:
        if os.path.exists(path):
            os.unlink(path)
    if logical is None:
        logical = _bbox(screens) if screens else (0, 0, img.width, img.height)
    ox, oy, lw, _lh = logical
    k = (lw / img.width) if lw and img.width else 1.0
    shot = Shot(ox, oy, k, img.width, img.height)
    if crop:
        cx, cy, cw, ch = crop
        box = (round((cx - ox) / k), round((cy - oy) / k), round((cx - ox + cw) / k), round((cy - oy + ch) / k))
        box = (max(0, box[0]), max(0, box[1]), min(img.width, box[2]), min(img.height, box[3]))
        if box[2] <= box[0] or box[3] <= box[1]:
            raise ValueError("that region/window is outside the screen")
        img = img.crop(box)
        shot = Shot(ox + box[0] * k, oy + box[1] * k, k, img.width, img.height)
    return img, shot


def encode(img, shot: Shot, max_edge: int | None = None) -> tuple[bytes, str, Shot]:
    """Downscale for the model; returns (bytes, 'png'|'jpeg', mapping for the encoded image)."""
    max_edge = max_edge or int(settings.get("hands.screenshot_max_edge", MAX_EDGE) or MAX_EDGE)
    w, h = img.size
    scale = min(1.0, max_edge / max(w, h), (MAX_PIXELS / (w * h)) ** 0.5)
    if scale < 1.0:
        img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), _pil().Resampling.LANCZOS)
    mapped = Shot(shot.ox, shot.oy, shot.k * (w / img.width), img.width, img.height)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG", optimize=False)
    fmt = "png"
    if buf.tell() > 1_200_000:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, "JPEG", quality=85)
        fmt = "jpeg"
    return buf.getvalue(), fmt, mapped


def describe(shot: Shot) -> str:
    return (f"Image {shot.width}x{shot.height}. Screen point = ({shot.ox:g} + px*{shot.k:.4g}, "
            f"{shot.oy:g} + py*{shot.k:.4g}). The mouse tools accept pixel positions in this image "
            "directly (space='image', the default) until the next screenshot.")


# ---- OCR ------------------------------------------------------------------------

def ocr(img, shot: Shot, lang: str = "") -> str:
    """Lines of text with their screen boxes: '[x,y,w,h] text'."""
    if not shutil.which("tesseract"):
        raise RuntimeError("tesseract is not installed (zypper in tesseract-ocr tesseract-ocr-traineddata-eng)")
    up = 1
    if img.width < 1000:              # small crops read much better at 2x
        up = 2
        img = img.resize((img.width * 2, img.height * 2), _pil().Resampling.LANCZOS)
    fd, path = tempfile.mkstemp(prefix="aiws-ocr-", suffix=".png")
    os.close(fd)
    try:
        img.convert("RGB").save(path)
        argv = ["tesseract", path, "stdout"] + (["-l", lang] if lang else []) + ["tsv"]
        rc, out, err = guard.run(argv, timeout=60)
    finally:
        os.unlink(path)
    if rc != 0:
        raise RuntimeError(f"tesseract failed: {(err or '').strip()[:300]}")
    return format_tsv(out, shot, up)


def format_tsv(tsv: str, shot: Shot, up: int = 1) -> str:
    lines: dict[tuple, dict] = {}
    rows = tsv.splitlines()
    for row in rows[1:]:
        c = row.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        key = (c[2], c[3], c[4])
        x, y, w, h = (int(v) / up for v in c[6:10])
        ln = lines.setdefault(key, {"words": [], "x0": x, "y0": y, "x1": x + w, "y1": y + h})
        ln["words"].append(c[11])
        ln["x0"], ln["y0"] = min(ln["x0"], x), min(ln["y0"], y)
        ln["x1"], ln["y1"] = max(ln["x1"], x + w), max(ln["y1"], y + h)
    out = []
    for ln in lines.values():
        sx, sy = shot.to_screen(ln["x0"], ln["y0"])
        sw, sh = round((ln["x1"] - ln["x0"]) * shot.k), round((ln["y1"] - ln["y0"]) * shot.k)
        out.append((sy, sx, f"[{sx},{sy},{sw},{sh}] {' '.join(ln['words'])}"))
    out.sort()
    return "\n".join(o[2] for o in out) or "(no text found)"

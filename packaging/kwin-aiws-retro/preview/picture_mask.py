"""Python mirror of the picture mask (shaders/mask.frag, morph.frag; retro.cpp
buildPictureMask), for offline tuning: where the pictures are (r, each one's whole
rectangle), how light each block is (g: each window's background, winlight.frag), how much
of it is page (b). No colour depends on r or b (retro.frag colourWeight is the same for
every pixel). Feed it what the tube is given (kwinrc DebugMask=7 shows exactly that).

    python3 -I picture_mask.py raw.png mask.png [x0,y0,x1,y1 ...]   (browser windows)
GPL-2.0-or-later.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))      # paper_model, beside this file (python3 -I)
from paper_model import TINT, smoothstep  # noqa: E402

WALL = 0.4          # morph.frag: this much page in a block stops a picture


def _tint_dir(tint=TINT):
    ch = np.array([tint[0] - tint[1], 0.5 * (tint[0] + tint[1]) - tint[2]])
    n = np.linalg.norm(ch)
    return ch / n if n > 0.05 else np.zeros(2)


def _sample(img, ys, xs):
    """GL_LINEAR at pixel positions (texel centres at k + 0.5), clamped to the edge."""
    H, W = img.shape[:2]
    y0 = np.floor(ys - 0.5); x0 = np.floor(xs - 0.5)
    fy = (ys - 0.5 - y0)[..., None]; fx = (xs - 0.5 - x0)[..., None]
    y0 = np.clip(y0.astype(int), 0, H - 1); x0 = np.clip(x0.astype(int), 0, W - 1)
    y1 = np.clip(y0 + 1, 0, H - 1); x1 = np.clip(x0 + 1, 0, W - 1)
    a = img[y0, x0] * (1 - fx) + img[y0, x1] * fx
    b = img[y1, x0] * (1 - fx) + img[y1, x1] * fx
    return a * (1 - fy) + b * fy


def mask(srgb, webrects=(), tint=TINT):
    """mask.frag: one texel per 8 x 8 block -> dict of r, g, b, a (block arrays)."""
    H, W = srgb.shape[:2]
    h, w = (H + 7) // 8, (W + 7) // 8
    td = _tint_dir(tint)
    cy, cx = np.mgrid[0:h, 0:w].astype(np.float64)
    web = np.zeros((h, w), bool)
    for (x0, y0, x1, y1) in webrects:
        ccx, ccy = (cx + 0.5) * 8, (cy + 0.5) * 8
        web |= (ccx >= x0) & (ccx < x1) & (ccy >= y0) & (ccy < y1)
    S = np.zeros((h, w, 3)); S2 = np.zeros((h, w, 3))
    sat = np.zeros((h, w)); page = np.zeros((h, w))
    for j in range(4):
        for i in range(4):
            py = (cy + (j + 0.5) / 4) * 8; px = (cx + (i + 0.5) / 4) * 8
            c = _sample(srgb, py, px)
            ch = np.stack([c[..., 0] - c[..., 1], 0.5 * (c[..., 0] + c[..., 1]) - c[..., 2]], -1)
            ch = ch - np.maximum((ch * td).sum(-1), 0)[..., None] * td
            y = c @ np.array([0.299, 0.587, 0.114])
            v = np.concatenate([y[..., None], ch], -1)
            S += v; S2 += v * v
            sat += np.linalg.norm(ch, axis=-1)
            dm = np.maximum(np.abs(_sample(srgb, py, px + 2) - c), np.abs(_sample(srgb, py + 2, px) - c)).max(-1)
            flat = dm < 2.5 / 255
            grey = np.linalg.norm(ch, axis=-1) < 0.04
            web_page = (y < 0.15) | (grey & ((y < 0.35) | (dm < 1.0 / 255)))
            page += flat & np.where(web, web_page, grey | (y < 0.15))
    S /= 16; S2 /= 16; sat /= 16; page /= 16
    var = np.maximum(S2 - S * S, 0)
    tex = var[..., 1] + var[..., 2] + 0.3 * var[..., 0]
    pic = smoothstep(0.000005, 0.0004, tex) * smoothstep(0.02, 0.08, sat)
    sg = smoothstep(0.0000015, 0.00002, var[..., 0]) * (1 - smoothstep(0.004, 0.02, var[..., 0])) \
        * smoothstep(0.015, 0.03, sat)
    pic = np.maximum(pic, sg) * (1 - smoothstep(0.35, 0.5, page))
    pic = smoothstep(0.3, 0.7, pic)
    return {"r": pic, "g": S[..., 0], "b": page}


def _shift(a, k, axis):
    n = a.shape[axis]
    return np.take(a, np.clip(np.arange(n) + k, 0, n - 1), axis=axis)


def morph(m, fill_reach=64):
    """retro.cpp's passes over morph.frag: shrink 2, grow 2, fill each picture's rectangle
    (rows, columns, twice), grow 1."""
    r, b = m["r"].copy(), m["b"]
    wall = b >= WALL

    def minmax(r, radius, grow):
        for axis in (1, 0):
            acc = np.full_like(r, 0.0 if grow else 1.0)
            for k in range(-radius, radius + 1):
                acc = np.maximum(acc, _shift(r, k, axis)) if grow else np.minimum(acc, _shift(r, k, axis))
            r = acc
        return r

    def region(r):
        for axis in (1, 0):
            best = r.copy()
            bef = np.maximum(_shift(r, -1, axis), _shift(r, -2, axis))
            aft = np.maximum(_shift(r, 1, axis), _shift(r, 2, axis))
            wallbest = np.maximum(r, np.minimum(bef, aft))
            for sgn in (1, -1):
                alive = np.ones_like(r, bool)
                for i in range(1, fill_reach + 1):
                    alive &= ~_shift(wall, sgn * i, axis)
                    best = np.where(alive, np.maximum(best, _shift(r, sgn * i, axis)), best)
                    if not alive.any():
                        break
            r = np.where(wall, wallbest, best)
        return r

    r = minmax(r, 2, False)
    r = minmax(r, 2, True)
    r = region(region(r))
    return minmax(r, 1, True)


def at_pixels(blocks, H, W):
    """retro.frag maskAt: a tent over 3 x 3 blocks, bilinear to the pixels."""
    k = np.array([1, 2, 1]) / 4
    p = np.pad(blocks, 1, mode="edge"); blocks = p[:, :-2] * k[0] + p[:, 1:-1] * k[1] + p[:, 2:] * k[2]
    p = np.pad(blocks, ((1, 1), (0, 0)), mode="edge"); blocks = p[:-2] * k[0] + p[1:-1] * k[1] + p[2:] * k[2]
    h, w = blocks.shape
    up = np.asarray(Image.fromarray(blocks.astype(np.float32), mode="F").resize((w * 8, h * 8), Image.BILINEAR))
    return up[:H, :W]


def pictures(srgb, webrects=()):
    """Where the pictures are, at every pixel (the debug view, DebugMask=1)."""
    m = mask(srgb, webrects)
    H, W = srgb.shape[:2]
    return at_pixels(morph(m), H, W)


if __name__ == "__main__":
    im = np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(np.float64) / 255.0
    rects = [tuple(float(v) for v in a.split(",")) for a in sys.argv[3:]]
    pic = pictures(im, rects)
    vis = im * 0.4
    vis[..., 0] += 0.6 * pic
    Image.fromarray((np.clip(vis, 0, 1) * 255 + 0.5).astype(np.uint8)).save(sys.argv[2])

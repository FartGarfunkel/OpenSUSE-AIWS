"""AIWS Retro colour model, offline: the maths of shaders/retro.frag (paperModel), run on raw captures.

Oklab (Bjorn Ottosson 2020) separates lightness L, chroma C and hue h perceptually, so:
  - "is this a colour?" is perceptual chroma (pastels are colours, dark bluish greys are not)
  - paper muting scales chroma and keeps hue exactly (NXTPAPER: accurate hue; e-paper:
    low chroma), and compresses lightness like a reflective screen (soft ink, paper white)
"""
import sys
import numpy as np
from PIL import Image


def s2l(x):
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def l2s(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)


M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
               [0.2119034982, 0.6806995451, 0.1073969566],
               [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
               [1.9779984951, -2.4285922050, 0.4505937099],
               [0.0259040371, 0.7827717662, -0.8086757660]])
M2i = np.linalg.inv(M2)
M1i = np.linalg.inv(M1)


def oklab(lin):
    lms = lin @ M1.T
    return np.cbrt(np.maximum(lms, 0)) @ M2.T


def lin_from_oklab(lab):
    lms = (lab @ M2i.T) ** 3
    return lms @ M1i.T


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


TINT = np.array([51, 255, 102]) / 255.0


def luma(c):
    return c @ np.array([0.2126, 0.7152, 0.0722])


def phosphor(l, tl, lt):
    k = l / lt
    p = tl * k[..., None]
    over = np.maximum(k * tl.max() - 1, 0)
    return np.minimum(p, 1) + np.minimum(over, 1)[..., None] * 0.35 * (1 - tl)


def model(lin, neutral_pull, mono=0.4, fade=0.42, tint=TINT):
    """lin: HxWx3 linear sRGB. neutral_pull: HxW (1 interface/background, mono in pictures)."""
    tl = s2l(tint)
    lt = max(luma(tl), 0.05)
    l = np.clip(luma(lin), 0, 1)
    lab = oklab(lin)
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    C = np.hypot(a, b)
    h = np.arctan2(b, a)
    tlab = oklab(tl)
    th = np.arctan2(tlab[2], tlab[1])
    d = np.abs(np.angle(np.exp(1j * (h - th))))
    # a colour: perceptual chroma, and not the phosphor's own hue (its text is the phosphor)
    w = smoothstep(0.025, 0.06, C) * smoothstep(np.radians(15), np.radians(35), d)
    ph = oklab(phosphor(l, tl, lt))
    # greys -> the phosphor (all of it on an interface / background, a tint in a picture)
    np_ = np.maximum(neutral_pull, 1 - smoothstep(0.03, 0.08, l))
    np_ = np.minimum(np_, min(1.0, mono / 0.3))
    grey = lab + (ph - lab) * np_[..., None]
    # colours: keep the hue, chroma like paper; a touch of the phosphor (all of it at mono 1)
    paper_c = min(1.0, 2.0 * fade)
    k = 1 - 0.5 * paper_c                      # ~0.58 at the default: NXTPAPER-soft, e-paper-like
    col = lab.copy()
    col[..., 1:] *= k
    col = col + (ph - col) * (mono ** 3)
    out = grey + (col - grey) * w[..., None]
    # neutrals/phosphor: a little matte softening of the phosphor's chroma
    out[..., 1:] *= (1 - 0.25 * fade * (1 - w))[..., None]
    # paper lightness: soft ink blacks, paper white below full (reflective, never glaring)
    Lb, Lw = 0.22, 0.95
    pL = fade * (1 - w) + paper_c * w
    out[..., 0] = out[..., 0] + ((Lb + (Lw - Lb) * out[..., 0]) - out[..., 0]) * pL
    # NXTPAPER: less deep blue, no yellow cast (trim only the blue side of b)
    bb = out[..., 2]
    out[..., 2] = np.where(bb < 0, bb * (1 - 0.15 * pL), bb)
    return np.clip(lin_from_oklab(out), 0, 1)


def run(src, dst, rects=(), everything_picture=False, mono=0.4, fade=0.42):
    im = np.asarray(Image.open(src).convert("RGB")).astype(np.float64) / 255.0
    lin = s2l(im)
    npull = np.ones(lin.shape[:2])
    if everything_picture:
        npull[:] = mono
    for x0, y0, x1, y1 in rects:
        npull[y0:y1, x0:x1] = mono
    out = l2s(model(lin, npull, mono, fade))
    Image.fromarray((out * 255 + 0.5).astype(np.uint8)).save(dst)


# python3 -I paper_model.py raw.png preview.png   (the whole image as an interface)
if __name__ == "__main__":
    run(*sys.argv[1:3])

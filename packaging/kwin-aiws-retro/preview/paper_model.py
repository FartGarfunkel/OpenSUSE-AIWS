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


SEE_THROUGH = 0.0035     # retro.frag: the background of AIWS's own windows (linear)


def colour_weight(lab, tlab, l, region):
    """retro.frag colourWeight: perceptual chroma, not the phosphor's own hue, not near-black;
    a faint colour in a colourful area (region) follows the area, a pure grey never does."""
    C = np.hypot(lab[..., 1], lab[..., 2])
    away = np.ones_like(C)
    if np.hypot(tlab[1], tlab[2]) > 0.05:
        d = np.abs(np.angle(np.exp(1j * (np.arctan2(lab[..., 2], lab[..., 1]) - np.arctan2(tlab[2], tlab[1])))))
        away = smoothstep(0.2618, 0.6109, d)
    w = smoothstep(0.012, 0.04, C) * away * smoothstep(0.004, 0.02, l)
    wr = smoothstep(0.02, 0.05, region) * smoothstep(0.004, 0.015, C) * away
    return np.maximum(w, wr)


def region_colourfulness(lin, tlab):
    """mask.frag alpha: each 8 x 8 block's mean colourfulness, upsampled smoothly."""
    lab = oklab(lin)
    C = np.hypot(lab[..., 1], lab[..., 2])
    if np.hypot(tlab[1], tlab[2]) > 0.05:
        d = np.abs(np.angle(np.exp(1j * (np.arctan2(lab[..., 2], lab[..., 1]) - np.arctan2(tlab[2], tlab[1])))))
        C = C * smoothstep(0.2618, 0.6109, d)
    H, W = C.shape
    h8, w8 = H // 8, W // 8
    blk = C[:h8 * 8, :w8 * 8].reshape(h8, 8, w8, 8).mean(axis=(1, 3)).astype(np.float32)
    up = np.asarray(Image.fromarray(blk, mode="F").resize((w8 * 8, h8 * 8), Image.BILINEAR))
    out = np.zeros_like(C)
    out[:h8 * 8, :w8 * 8] = up
    return out


def paper_model(x, w, neutral_pull, mono, fade, tl, lt, contrast=0.0):
    """retro.frag paperModel, line for line."""
    l = np.clip(luma(x), 0, 1)
    lab = oklab(x)
    ph = oklab(phosphor(l, tl, lt))
    np_ = np.minimum(np.maximum(neutral_pull, 1 - smoothstep(0.03, 0.08, l)), min(1.0, mono / 0.3))
    grey = lab + (ph - lab) * np.asarray(np_)[..., None]
    paper = min(1.0, 2.0 * fade)
    col = lab.copy()
    col[..., 1:] *= 1 - 0.5 * paper
    col = col + (ph - col) * mono ** 3
    o = grey + (col - grey) * w[..., None]
    o[..., 1:] *= (1 - 0.45 * paper * (1 - w))[..., None]
    ink, white = 0.22 * (1 - contrast), 0.95 + 0.05 * contrast
    o[..., 0] = o[..., 0] + ((ink + (white - ink) * o[..., 0]) - o[..., 0]) * paper
    o[..., 2] = np.where(o[..., 2] < 0, o[..., 2] * (1 - 0.15 * paper), o[..., 2])
    return np.maximum(lin_from_oklab(o), 0)


def model(lin, picture_window=False, background=None, mono=0.4, fade=0.42, tint=TINT,
          brightness=1.0, contrast=0.0, gamma=1.0):
    """What the CRT draws for one window (retro.frag main): background - the window's
    background level (sRGB block lightness, winlight.frag g), shifted to the see-through tone;
    picture_window - a game / a player or viewer that declares its content; brightness,
    contrast, gamma - the picture controls."""
    tl = s2l(tint)
    lt = max(luma(tl), 0.05)
    tlab = oklab(tl)
    c = lin.copy()
    if background is not None and background < 0.35:
        d = max(background ** 2.2 - SEE_THROUGH, 0.0)
        c = np.maximum(c - d, 0) / (1 - d)
    l = np.clip(luma(c), 0, 1)
    w = colour_weight(oklab(c), tlab, l, region_colourfulness(lin, tlab))
    if picture_window:
        out = paper_model(c, w, mono, mono, fade, tl, lt, contrast)
    else:
        li = np.minimum(l, lt)
        x = phosphor(li, tl, lt) * (1 - w[..., None]) + c * w[..., None]
        out = paper_model(x, w, 1.0, mono, fade, tl, lt, contrast)
    return np.clip(np.maximum(out, 0) ** gamma * brightness, 0, 1)


def run(src, dst, picture_window=False, background=None, mono=0.4, fade=0.42):
    im = np.asarray(Image.open(src).convert("RGB")).astype(np.float64) / 255.0
    out = l2s(model(s2l(im), picture_window, background, mono, fade))
    Image.fromarray((out * 255 + 0.5).astype(np.uint8)).save(dst)


# python3 -I paper_model.py raw.png preview.png   (the whole image as an interface)
if __name__ == "__main__":
    run(*sys.argv[1:3])

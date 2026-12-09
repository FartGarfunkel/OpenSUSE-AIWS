"""AIWS Retro audit: measure what the CRT effect draws, per window, instead of judging by eye.

    python3 -I retro_audit.py [screenshot.png]      (no argument: captures the screen now)

For every normal window on the current desktop (from KWin) it prints its background tone
(its most common dark level - the page around pictures and video, sRGB) and how far that is from the see-through tone of AIWS's own
windows (the Control Center, the desk): dE is the Oklab distance x 100 - under ~3 looks the
same, above ~6 the window reads as a solid panel instead of see-through.
(An 8 px block score was tried and dropped: the mask is upsampled smoothly, so its patches
don't show as steps on a grid. Blotches are ruled out by design instead: no pixel's colour
depends on the picture finder.)
"""
import json
import os
import subprocess
import sys
import tempfile
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from paper_model import l2s, lin_from_oklab, oklab, s2l  # noqa: E402

JS = r"""
var out = [];
workspace.windowList().forEach(function (w) {
    if (!w.normalWindow || w.minimized) return;
    var cur = workspace.currentDesktop.id;
    if (!w.onAllDesktops && !w.desktops.some(function (d) { return d.id === cur; })) return;
    var g = w.frameGeometry;
    out.push({cls: String(w.resourceClass), title: String(w.caption).substring(0, 34),
              x: Math.round(g.x), y: Math.round(g.y), w: Math.round(g.width), h: Math.round(g.height),
              full: w.fullScreen, stack: workspace.stackingOrder.indexOf(w)});
});
print("AIWSAUDIT " + JSON.stringify(out));
"""


def windows() -> list[dict]:
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(JS)
        path = f.name
    q = ["qdbus6", "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting."]
    since = time.strftime("%Y-%m-%d %H:%M:%S")
    for args in (["unloadScript", "aiwsaudit"], ["loadScript", path, "aiwsaudit"], ["start"]):
        subprocess.run(q[:3] + [q[3] + args[0]] + args[1:], capture_output=True)
    time.sleep(0.8)
    subprocess.run(q[:3] + [q[3] + "unloadScript", "aiwsaudit"], capture_output=True)
    os.unlink(path)
    log = subprocess.run(["journalctl", "--user", "--since", since, "--no-pager", "-o", "cat"],
                         capture_output=True, text=True).stdout
    lines = [ln for ln in log.splitlines() if "AIWSAUDIT " in ln]
    return json.loads(lines[-1].split("AIWSAUDIT ", 1)[1]) if lines else []


def visible_mask(wins, shape):
    """For each window, the pixels where it is on top (later in the stacking order wins)."""
    owner = np.full(shape, -1, dtype=np.int32)
    for i, w in sorted(enumerate(wins), key=lambda t: t[1]["stack"]):
        owner[max(w["y"], 0):w["y"] + w["h"], max(w["x"], 0):w["x"] + w["w"]] = i
    return owner


def background(lab, sel):
    """The window's background as the shader finds it: the most common dark level (Oklab L
    below 0.5, in 0.01 steps) - the page around a video or a picture, not the picture."""
    L = lab[..., 0][sel]
    if L.size < 500:
        return None
    dark = L[L < 0.5]
    if dark.size < 0.15 * L.size:
        return None                         # a light window (e-paper) or all picture
    hist, edges = np.histogram(dark, bins=50, range=(0.0, 0.5))
    k = int(np.argmax(hist))
    pick = sel & (lab[..., 0] >= edges[max(k - 1, 0)]) & (lab[..., 0] < edges[min(k + 2, 50)])
    return np.median(lab[pick], axis=0)


def capture() -> str:
    shot = os.path.join(tempfile.mkdtemp(), "audit.png")
    subprocess.run(["spectacle", "-b", "-n", "-f", "-o", shot], check=True)
    for _ in range(30):
        if os.path.exists(shot) and os.path.getsize(shot) > 0:
            break
        time.sleep(0.1)
    time.sleep(0.5)
    return shot


def main():
    shot = sys.argv[1] if len(sys.argv) > 1 else capture()
    # a second capture: a window that changes between the two plays a video (or animates),
    # and its "background" is then the video's, not the window's - marked, not judged
    again = None if len(sys.argv) > 1 else capture()
    img = np.asarray(Image.open(shot).convert("RGB")).astype(np.float64) / 255.0
    img2 = np.asarray(Image.open(again).convert("RGB")).astype(np.float64) / 255.0 if again else None
    lab = oklab(s2l(img))
    wins = windows()
    owner = visible_mask(wins, img.shape[:2])
    rows = []
    for i, w in enumerate(wins):
        sel = owner == i
        # leave out the frame and title bar
        inner = np.zeros_like(sel)
        inner[max(w["y"] + 30, 0):w["y"] + w["h"] - 4, max(w["x"] + 4, 0):w["x"] + w["w"] - 4] = True
        sel &= inner
        moving = img2 is not None and sel.sum() > 0 and \
            (np.abs(img2 - img).max(axis=2)[sel] > 0.08).mean() > 0.05
        rows.append((w, None if moving else background(lab, sel), int(sel.sum())))
    own = [bg for w, bg, n in rows if bg is not None and w["cls"].startswith("aiws-") and n > 20000]
    rows = [(w, bg, n) for w, bg, n in rows]
    ref = np.median(np.array(own), axis=0) if own else None
    print(f"{'window':46} {'shown px':>9} {'background (sRGB)':>18} {'dE to see-through':>18}")
    worst = 0.0
    for w, bg, n in rows:
        name = f"{w['cls'][:22]} {w['title']}"[:46]
        if bg is None:
            print(f"{name:46} {n:9d} {'(covered)' if n < 500 else '(video playing)':>18}")
            continue
        srgb = tuple(int(v) for v in np.round(255 * l2s(lin_from_oklab(bg[None, None, :]))[0, 0]))
        de = float("nan") if ref is None else 100 * float(np.linalg.norm(bg - ref))
        if not w["cls"].startswith("aiws-") and de == de:
            worst = max(worst, de)
        flag = "  <- solid, not see-through" if de == de and de > 6 else ""
        print(f"{name:46} {n:9d} {str(srgb):>18} {de:18.1f}{flag}")
    print(f"worst app background: dE {worst:.1f}  ({'OK' if worst <= 6 else 'needs work'})")


if __name__ == "__main__":
    main()

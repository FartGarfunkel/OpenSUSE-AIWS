// AIWS Desk: pins the desktop shell (left) and the live HUD (right) to the
// desktop layer, sized from the real screen, so it works at any resolution
// and follows monitor changes. Windows are matched by app id / class:
//   aiws-desktop-shell   the pinned terminal
//   aiws-hud             `aiws monitor --hud`
// Tunables (kwinrc [Script-aiws-desk]): shellRatio (0.5-0.85), gap (px).

const SHELL = "aiws-desktop-shell";
const HUD = "aiws-hud";

function ours(w) {
    const c = String(w.resourceClass || "");
    return c === SHELL || c === HUD;
}

function place(w) {
    if (!w || !ours(w)) return;
    const cls = String(w.resourceClass);
    const a = workspace.clientArea(KWin.PlacementArea, w.output, workspace.currentDesktop);
    const gap = Number(readConfig("gap", 12));
    let ratio = Number(readConfig("shellRatio", 0.68));
    ratio = Math.min(0.85, Math.max(0.5, ratio));
    const split = Math.round(a.width * ratio);

    w.keepBelow = true;
    w.noBorder = true;
    w.onAllDesktops = true;
    w.skipPager = true;
    w.skipSwitcher = cls === HUD;
    w.skipTaskbar = cls === HUD;      // the shell stays in the taskbar so it can be raised
    if (cls === SHELL) {
        w.frameGeometry = { x: a.x + gap, y: a.y + gap,
                            width: split - Math.round(gap * 1.5), height: a.height - 2 * gap };
    } else {
        w.frameGeometry = { x: a.x + split + Math.round(gap / 2), y: a.y + gap,
                            width: a.width - split - Math.round(gap * 1.5), height: a.height - 2 * gap };
    }
}

function placeAll() {
    workspace.windowList().forEach(place);
}

workspace.windowAdded.connect(place);
workspace.screensChanged.connect(placeAll);
workspace.virtualScreenSizeChanged.connect(placeAll);
placeAll();

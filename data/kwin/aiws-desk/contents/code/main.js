// AIWS Desk: the user's pre-divided layout, pinned to the desktop layer and
// sized from the real screen (any resolution, follows monitor changes), locked in
// place on its desktop (only the layout settings move it).
//
//   aiws-desktop-shell   left, shellRatio of the width (pre-split kitty window)
//   aiws-hud-cpu         right column, top    (~26%)
//   aiws-hud-gpu         right column, middle (~24%)
//   aiws-hud-mem         right column, bottom (rest)
//   aiws-hud             legacy single HUD column (whole right column)
// Tunables (kwinrc [Script-aiws-desk]): shellRatio (0.55-0.85), gap (px),
// desktop (which virtual desktop the desk lives on, default 1), frame.

const ROLES = {
    "aiws-desktop-shell": "shell",
    "aiws-desk-strata": "strata",       // AIWS Retro: every pane its own titled window
    "aiws-desk-core": "core",
    "aiws-hud-cpu": "cpu",
    "aiws-hud-gpu": "gpu",
    "aiws-hud-mem": "mem",
    "aiws-hud": "hud",
};

function role(w) {
    return ROLES[String(w.resourceClass || "")];
}

// Several monitors: the desk lives on the main one, the screen with the taskbar
// (Plasma puts its panel on the primary display), whatever screen its windows
// opened on; the other screens stay free space. kwinrc [Script-aiws-desk]
// output=<name> (e.g. DP-1) picks a monitor instead.
function deskOutput(w) {
    const screens = workspace.screens || [];
    const name = String(readConfig("output", "") || "");
    if (name) {
        for (let i = 0; i < screens.length; i++) {
            if (String(screens[i].name) === name) return screens[i];
        }
    }
    const docks = workspace.windowList().filter(function (x) { return x.dock && x.output; });
    // the taskbar: the widest panel (a top bar sits on the same screen anyway)
    docks.sort(function (a, b) { return b.frameGeometry.width - a.frameGeometry.width; });
    return docks.length ? docks[0].output : w.output;
}

function place(w) {
    const r = w ? role(w) : undefined;
    if (!r) return;
    const a = workspace.clientArea(KWin.PlacementArea, deskOutput(w), workspace.currentDesktop);
    const gap = Number(readConfig("gap", 12));
    const ratio = Math.min(0.85, Math.max(0.55, Number(readConfig("shellRatio", 0.77))));
    const split = Math.round(a.width * ratio);
    const colX = a.x + split + Math.round(gap / 2);
    const colW = a.width - split - Math.round(gap * 1.5);
    const colH = a.height - 2 * gap;
    const cpuH = Math.round(colH * 0.26);
    const gpuH = Math.round(colH * 0.24);

    // The desk IS the desktop of virtual desktop 1 ("AIWS Workstation"): always
    // beneath every app, not a taskbar / Alt+Tab entry, absent from desktops 2-4
    // (those show the normal desktop with its icons).
    w.keepBelow = true;
    w.keepAbove = false;
    w.noBorder = String(readConfig("frame", "bezel")) !== "titlebar";
    w.skipPager = true;
    w.skipSwitcher = true;
    w.skipTaskbar = true;
    const home = workspace.desktops[Math.max(0, Number(readConfig("desktop", 1)) - 1)] || workspace.desktops[0];
    if (w.onAllDesktops || w.desktops.length !== 1 || w.desktops[0] !== home) {
        w.desktops = [home];
    }

    let g;
    if (String(readConfig("layout", "classic")) === "windows") {
        // three columns, like a workstation's screen: shell | STRATA over CORE | CPU, GPU, MEM
        const w1 = Math.round(a.width * 0.38), w2 = Math.round(a.width * 0.37);
        const x2 = a.x + gap + w1 + gap, x3 = x2 + w2 + gap;
        const w3 = a.x + a.width - gap - x3;
        const top = a.y + gap, h = colH;
        const sH = Math.round(h * 0.48);
        const cH = Math.round(h * 0.36), gH = Math.round(h * 0.26);
        const G = {
            shell: { x: a.x + gap, y: top, width: w1, height: h },
            strata: { x: x2, y: top, width: w2, height: sH },
            core: { x: x2, y: top + sH + gap, width: w2, height: h - sH - gap },
            cpu: { x: x3, y: top, width: w3, height: cH },
            gpu: { x: x3, y: top + cH + gap, width: w3, height: gH },
            mem: { x: x3, y: top + cH + gH + 2 * gap, width: w3, height: h - cH - gH - 2 * gap },
            hud: { x: x3, y: top, width: w3, height: h },
        };
        g = G[r];
    } else if (r === "shell") {
        g = { x: a.x + gap, y: a.y + gap, width: split - Math.round(gap * 1.5), height: colH };
    } else if (r === "cpu") {
        g = { x: colX, y: a.y + gap, width: colW, height: cpuH };
    } else if (r === "gpu") {
        g = { x: colX, y: a.y + gap * 2 + cpuH, width: colW, height: gpuH };
    } else if (r === "mem") {
        const y = a.y + gap * 3 + cpuH + gpuH;
        g = { x: colX, y: y, width: colW, height: a.y + a.height - gap - y };
    } else {
        g = { x: colX, y: a.y + gap, width: colW, height: colH };
    }
    const f = w.frameGeometry;
    if (f.x !== g.x || f.y !== g.y || f.width !== g.width || f.height !== g.height) {
        w.frameGeometry = g;
    }
}

function placeAll() {
    workspace.windowList().forEach(place);
}

// A panel that moves, resizes or hides takes its new strut (the space it keeps free)
// a moment after its new geometry: placing only at once used the old usable area, and
// moving the taskbar to the top and back left the desk shifted down, under the bar.
// So: place now, and again once the area has settled (twice, for a slow plasmashell).
const settleSoon = new QTimer();
settleSoon.singleShot = true;
settleSoon.interval = 400;
settleSoon.timeout.connect(placeAll);
const settleLate = new QTimer();
settleLate.singleShot = true;
settleLate.interval = 1500;
settleLate.timeout.connect(placeAll);
function placeAllSettled() {
    placeAll();
    settleSoon.start();
    settleLate.start();
}

// `aiws desk place`, the Control Center's "Put panels back" (and any key you bind to it in
// System Settings > Shortcuts > KWin): the desk's windows back in place, nothing closed
registerShortcut("AIWS Desk: put the panels back", "AIWS Desk: put the panels back in place", "", placeAllSettled);

// The usable area changes after the desk windows appear: at login Plasma's
// panel registers its strut later, so placing once would run the desk under
// the taskbar and off the screen. Re-place whenever a panel comes, goes or
// moves, and when something other than the user resizes a desk window.
// whether the desk desktop's icons are hidden now (null: not known yet); see syncIcons
let iconsHidden = null;
function watch(w) {
    if (!w) return;
    if (w.dock) {
        iconsHidden = null;     // plasmashell is up (it may not have been at login)
        syncIcons();
        placeAllSettled();
        w.frameGeometryChanged.connect(placeAllSettled);
    } else if (role(w)) {
        // Locked in place: the desk is where its layout puts it (Control Center > Desktop:
        // the desk's settings), never where a drag, a resize, maximise, minimise, fullscreen
        // or a move to another desktop put it - each is undone at once (a drag or a resize
        // snaps back when it ends)
        w.frameGeometryChanged.connect(function () {
            if (!w.move && !w.resize) place(w);
        });
        w.interactiveMoveResizeFinished.connect(function () { place(w); });
        w.desktopsChanged.connect(function () { place(w); });
        w.keepBelowChanged.connect(function () { place(w); });
        w.minimizedChanged.connect(function () { if (w.minimized) w.minimized = false; });
        w.maximizedChanged.connect(function () {
            if (w.maximizeMode !== 0) w.setMaximize(false, false);
            place(w);
        });
        w.fullScreenChanged.connect(function () {
            if (w.fullScreen) w.fullScreen = false;
            place(w);
        });
        w.outputChanged.connect(function () { place(w); });
        place(w);
    }
}

// Desktop icons: Plasma has one icon layer for all virtual desktops. The desk
// desktop shows none (not even while the desk starts or is being reset);
// the others show them. Done with Folder View's own filter (no files move);
// a filter the user set themselves is never touched.
const MARK = "aiws-desk-no-icons";
function iconsScript(hide) {
    return "desktops().forEach(function (d) {" +
        " if (d.type !== 'org.kde.plasma.folder') return;" +
        " d.currentConfigGroup = ['General'];" +
        " var mode = Number(d.readConfig('filterMode', 0)), pat = String(d.readConfig('filterPattern', ''));" +
        " if (mode !== 0 && pat !== '" + MARK + "') return;" +
        (hide ? " if (mode === 1 && pat === '" + MARK + "') return;" +
                " d.writeConfig('filterMode', 1); d.writeConfig('filterPattern', '" + MARK + "');"
              : " if (mode === 0) return;" +
                " d.writeConfig('filterMode', 0); d.writeConfig('filterPattern', '');") +
        " d.reloadConfig(); });";
}
function syncIcons() {
    const home = workspace.desktops[Math.max(0, Number(readConfig("desktop", 1)) - 1)] || workspace.desktops[0];
    const hide = readConfig("hideIcons", true) !== false && String(readConfig("hideIcons", "true")) !== "false"
                 && workspace.currentDesktop === home;
    if (hide === iconsHidden) return;
    iconsHidden = hide;
    callDBus("org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "evaluateScript", iconsScript(hide));
}
workspace.currentDesktopChanged.connect(syncIcons);
syncIcons();

workspace.windowAdded.connect(watch);
workspace.windowRemoved.connect(function (w) { if (w && w.dock) placeAllSettled(); });
workspace.screensChanged.connect(placeAllSettled);
workspace.virtualScreenSizeChanged.connect(placeAllSettled);
workspace.windowList().forEach(watch);
placeAllSettled();

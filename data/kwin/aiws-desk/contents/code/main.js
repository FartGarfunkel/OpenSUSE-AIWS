// AIWS Desk: the user's pre-divided layout, pinned to the desktop layer and
// sized from the real screen (any resolution, follows monitor changes).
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
    if (r === "shell") {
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
        placeAll();
        w.frameGeometryChanged.connect(placeAll);
    } else if (role(w)) {
        w.frameGeometryChanged.connect(function () {
            if (!w.move && !w.resize) place(w);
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
workspace.windowRemoved.connect(function (w) { if (w && w.dock) placeAll(); });
workspace.screensChanged.connect(placeAll);
workspace.virtualScreenSizeChanged.connect(placeAll);
workspace.windowList().forEach(watch);
placeAll();

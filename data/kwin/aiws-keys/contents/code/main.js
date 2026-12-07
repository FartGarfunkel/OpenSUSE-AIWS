// AIWS Keys: the parts of Omarchy's keyboard workflow KWin has no built-in
// action for. The keys themselves are assigned by `aiws keys apply` (all
// shortcuts here register with no default, so `aiws keys reset` unbinds them).
//
//   AIWS Window to Desktop N   move the active window to desktop N and follow it
//                              (Omarchy Super+Shift+N; KWin's own "Window to
//                              Desktop N" stays behind and is bound to Super+Shift+Alt+N)
//   AIWS Pop Window            float-and-pin: keep above + on all desktops (Super+O)
//
// It also places two AIWS windows by class:
//   aiws-console   the drop-down agent console (kitty fallback when yakuake is
//                  missing): pinned to the top edge, full width, 60% height
//   aiws-keys      the keybinding cheat sheet: centered, above everything

function desktopNumber(n) {
    const all = workspace.desktops;
    return n >= 1 && n <= all.length ? all[n - 1] : null;
}

function moveAndFollow(n) {
    const w = workspace.activeWindow;
    const d = desktopNumber(n);
    if (!d) return;
    if (w && !w.specialWindow && !w.onAllDesktops) {
        w.desktops = [d];
    }
    workspace.currentDesktop = d;
    if (w) workspace.activeWindow = w;
}

for (let i = 1; i <= 9; i++) {
    const n = i;
    registerShortcut("AIWS Window to Desktop " + n, "AIWS: Move Window to Desktop " + n + " and Follow", "",
                     function () { moveAndFollow(n); });
}

registerShortcut("AIWS Pop Window", "AIWS: Pop Window Out (keep above, all desktops)", "", function () {
    const w = workspace.activeWindow;
    if (!w || w.specialWindow) return;
    const pop = !(w.keepAbove && w.onAllDesktops);
    w.keepAbove = pop;
    w.onAllDesktops = pop;
});

function place(w) {
    if (!w) return;
    const cls = String(w.resourceClass || "");
    if (cls !== "aiws-console" && cls !== "aiws-keys") return;
    const a = workspace.clientArea(KWin.MaximizeArea, w.output, workspace.currentDesktop);
    w.keepAbove = true;
    w.skipTaskbar = true;
    w.skipPager = true;
    w.skipSwitcher = cls === "aiws-console";
    w.onAllDesktops = true;
    if (cls === "aiws-console") {
        const share = Math.min(0.9, Math.max(0.3, Number(readConfig("consoleHeight", 60)) / 100));
        w.noBorder = true;
        w.frameGeometry = { x: a.x, y: a.y, width: a.width, height: Math.round(a.height * share) };
    } else {
        const width = Math.min(a.width - 40, Math.max(900, Math.round(a.width * 0.86)));
        const height = Math.min(a.height - 40, Math.max(600, Math.round(a.height * 0.82)));
        w.frameGeometry = { x: a.x + Math.round((a.width - width) / 2), y: a.y + Math.round((a.height - height) / 2),
                            width: width, height: height };
    }
    workspace.activeWindow = w;
}

workspace.windowAdded.connect(place);
workspace.windowList().forEach(place);

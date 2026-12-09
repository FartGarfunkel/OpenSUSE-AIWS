// AIWS Glass: the original Breeze windows, see-through (the frosted blur behind
// them comes from the blur effect). Usable on purpose:
//   - fullscreen windows (games, videos, presentations) are fully solid
//   - media / creative / 3D apps stay solid; the AIWS desk keeps full window opacity
//     (its see-through background comes from kitty itself, so the text stays crisp)
//   - only normal windows and dialogs; menus, panels, popups are left alone
// Tunables (kwinrc [Script-aiws-glass]): activeOpacity, inactiveOpacity (percent),
// solidClasses (comma-separated window classes, added to the built-in list).

const BUILTIN_SOLID = [
    "aiws-desktop-shell", "aiws-hud", "aiws-hud-cpu", "aiws-hud-gpu", "aiws-hud-mem",
    "vlc", "mpv", "haruna", "smplayer", "celluloid", "totem", "org.kde.haruna", "dragonplayer",
    "obs", "com.obsproject.studio", "kdenlive", "org.kde.kdenlive", "shotcut", "org.shotcut.shotcut",
    "blender", "krita", "org.kde.krita", "gimp", "gimp-2.99", "gimp-3.0", "org.gimp.gimp", "inkscape",
    "org.inkscape.inkscape", "darktable", "digikam", "org.kde.digikam", "gwenview", "org.kde.gwenview",
    "okular", "org.kde.okular", "godot", "org.godotengine.godot", "gamescope", "lutris",
    "virtualbox", "virtualboxvm", "virt-manager", "remmina", "org.remmina.remmina", "freecad",
    "kicad", "openscad", "photocraft", "vectorcraft", "filmcraft", "artcraft", "anicraft", "effectcraft",
    "lightcraft", "designcraft", "texturecraft", "materialcraft", "cadcraft", "blockbench",
    "org.kde.spectacle", "spectacle", "xwaylandvideobridge"
];

function pct(key, def) {
    const v = Number(readConfig(key, def));
    return Math.min(100, Math.max(30, isNaN(v) ? def : v)) / 100;
}

function solid(w) {
    const extra = String(readConfig("solidClasses", "")).toLowerCase().split(",").map(s => s.trim()).filter(s => s);
    const cls = String(w.resourceClass || "").toLowerCase();
    const name = String(w.resourceName || "").toLowerCase();
    const df = String(w.desktopFileName || "").toLowerCase();
    const list = BUILTIN_SOLID.concat(extra);
    // Steam's games stay solid; the Steam client itself is see-through like any app
    if (cls.startsWith("steam_app_") || cls.startsWith("steam_proton")) return true;
    return list.some(c => c === cls || c === name || c === df);
}

function apply(w) {
    if (!w || !(w.normalWindow || w.dialog) || w.specialWindow) return;
    let o = w.active ? pct("activeOpacity", 90) : pct("inactiveOpacity", 80);
    if (w.fullScreen || solid(w)) o = 1.0;
    if (Math.abs(w.opacity - o) > 0.001) w.opacity = o;
}

function watch(w) {
    if (!w) return;
    w.activeChanged.connect(function () { apply(w); });
    w.fullScreenChanged.connect(function () { apply(w); });
    apply(w);
}

workspace.windowAdded.connect(watch);
workspace.windowList().forEach(watch);

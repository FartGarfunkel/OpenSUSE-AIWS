// AIWS Retro: the retro desktop's first start (and "Reset layout").
// One bar along the bottom, like the workstations it is modelled on:
//   ☰ APPS | 1 2 / 3 4 | launchers + text task buttons | AIWS | tray | MEM  OK  clock
// (the AIWS button on the right, as in Plasma: its panel opens bottom-right)
var known = [];
try { known = knownWidgetTypes(); } catch (e) { known = []; }
function has(t) { return !known.length || known.indexOf(t) >= 0; }

var term = defaultApplication("terminal", true) || "org.kde.konsole.desktop";
var launchers = ["preferred://filemanager", "applications:" + term, "preferred://browser",
                 "applications:systemsettings.desktop"];

var panel = new Panel("org.kde.panel");
panel.location = "bottom";
panel.height = Math.round(gridUnit * 2);
panel.hiding = "none";
try { panel.floating = false; } catch (e) {}
try { panel.lengthMode = "fill"; } catch (e) {}

function add(t) {
    if (!has(t)) return null;
    try { var w = panel.addWidget(t); return (w && w.type) ? w : null; } catch (e) { return null; }
}
add("org.opensuse.aiws.retro.apps");
var d = add("org.opensuse.aiws.desktops");
if (d) {
    d.currentConfigGroup = ["General"];
    d.writeConfig("style", "retro");
    d.writeConfig("layout", "row");        // one row of numbered boxes, like the bar's other boxes
}
var t = add("org.opensuse.aiws.retro.tasks");
if (t) {
    t.currentConfigGroup = ["General"];
    t.writeConfig("launchers", launchers);
}
add("org.opensuse.aiws");
add("org.kde.plasma.systemtray");
add("org.opensuse.aiws.retro.status");

// the screen: phosphor-black (aiws retro env draws it for this screen and colour)
var wp = userDataPath("data", "aiws/retro/wallpaper.png");
var ds = desktops();
for (var i = 0; i < ds.length; i++) {
    if (fileExists(wp)) {
        ds[i].wallpaperPlugin = "org.kde.image";
        ds[i].currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
        ds[i].writeConfig("Image", "file://" + wp);
    } else {
        ds[i].wallpaperPlugin = "org.kde.color";
        ds[i].currentConfigGroup = ["Wallpaper", "org.kde.color", "General"];
        ds[i].writeConfig("Color", "#050b06");
    }
}

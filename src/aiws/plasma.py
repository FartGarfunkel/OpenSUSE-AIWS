"""KDE Plasma integration: put the AIWS widget on the panel.

`ensure_panel()` talks to the running plasmashell through its scripting
D-Bus API (org.kde.PlasmaShell.evaluateScript) and is idempotent:

  a) adds the org.opensuse.aiws widget to every panel that has a system
     tray, just before the tray (or at the end of the first panel when no
     panel has a tray), unless that panel already has one;
  b) points the Kickoff/Kicker start button at the AIWS Geeko icon, but
     only while it still shows a stock icon (a user's own choice stays);
  c) gives the widget the global shortcut Meta+Alt+Space (Omarchy's menu key)
     unless some AIWS widget already has it.

`add_favorites()` puts the default apps on Kickoff's favourites (apps.py
picks them: browser, Discover, Myrlyn, Zed, VS Code, Claude, terminal, Dolphin).
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from . import paths, settings

PLUGIN = "org.opensuse.aiws"
SHORTCUT = "Meta+Alt+Space"
START_ICON_NAME = "aiws-start"
START_ICON_FILE = Path("/usr/share/icons/hicolor/256x256/apps/aiws-start.png")
LAUNCHERS = ("org.kde.plasma.kickoff", "org.kde.plasma.kicker", "org.kde.plasma.kickerdash")
STOCK_ICONS = ("", "start-here", "start-here-kde", "start-here-kde-plasma", "start-here-kde-symbolic",
               "start-here-kde-plasma-symbolic", "start-here-branding", "start-here-symbolic",
               "distributor-logo", "distributor-logo-opensuse")

SCRIPT = r"""
var PLUGIN = %(plugin)s, PERF = %(perf)s, SHORTCUT = %(shortcut)s, ICON = %(icon)s;
var LAUNCHERS = %(launchers)s, STOCK = %(stock)s;
var out = {added: 0, perf: 0, panels: 0, icon: 0, shortcut: "", errors: []};
function norm(k) { return String(k || "").toLowerCase().split("+").sort().join("+"); }
var ps = panels();
var withTray = ps.filter(function (p) { return p.widgets("org.kde.plasma.systemtray").length > 0; });
var targets = withTray.length ? withTray : ps.slice(0, 1);
out.panels = ps.length;
targets.forEach(function (p) {
    try {
        if (p.widgets(PLUGIN).length) return;
        var w = p.addWidget(PLUGIN);
        if (!w || !w.type) { out.errors.push("could not create " + PLUGIN); return; }
        out.added++;
        var tray = p.widgets("org.kde.plasma.systemtray")[0];
        if (tray && tray.index >= 0) w.index = tray.index;
    } catch (e) { out.errors.push(String(e)); }
});
// the AI Performance toggle, right after the AIWS widget (one per panel)
targets.forEach(function (p) {
    try {
        if (!PERF || p.widgets(PERF).length) return;
        var w = p.addWidget(PERF);
        if (!w || !w.type) { out.errors.push("could not create " + PERF); return; }
        out.perf++;
        var tray = p.widgets("org.kde.plasma.systemtray")[0];
        if (tray && tray.index >= 0) w.index = tray.index;
    } catch (e) { out.errors.push(String(e)); }
});
// AI Performance and AIWS side by side (they belong together), wherever AIWS sits
ps.forEach(function (p) {
    try {
        var a = p.widgets(PLUGIN)[0], f = PERF ? p.widgets(PERF)[0] : null;
        if (a && f && a.index >= 0 && Math.abs(f.index - a.index) !== 1) {
            f.index = a.index;
            out.moved = (out.moved || 0) + 1;
        }
    } catch (e) { out.errors.push(String(e)); }
});
ps.forEach(function (p) {
    p.widgets().forEach(function (w) {
        if (LAUNCHERS.indexOf(w.type) < 0) return;
        w.currentConfigGroup = ["General"];
        var cur = String(w.readConfig("icon", ""));
        var ours = /\/branding\/start-icon-256\.png$/.test(cur);  // the dev-tree fallback
        if (cur === ICON || (STOCK.indexOf(cur) < 0 && !ours)) return;
        w.writeConfig("icon", ICON);
        w.reloadConfig();
        out.icon++;
    });
});
var all = [];
ps.forEach(function (p) { all = all.concat(p.widgets(PLUGIN)); });
var has = all.filter(function (w) { return norm(w.globalShortcut) === norm(SHORTCUT); });
if (has.length) out.shortcut = "kept";
else if (all.length) { all[0].globalShortcut = SHORTCUT; out.shortcut = "set"; }
print(JSON.stringify(out));
"""


def _qdbus() -> str | None:
    return shutil.which("qdbus6") or shutil.which("qdbus-qt6") or shutil.which("qdbus")


def start_icon() -> str:
    """Theme icon name once packaged; the branding file itself in a dev tree."""
    if START_ICON_FILE.exists():
        return START_ICON_NAME
    return str((paths.DATA / "branding" / "start-icon-256.png").resolve())


def script() -> str:
    return SCRIPT % {
        "plugin": json.dumps(PLUGIN), "perf": json.dumps(PERF_PLUGIN if perf_installed() else ""),
        "shortcut": json.dumps(SHORTCUT), "icon": json.dumps(start_icon()),
        "launchers": json.dumps(list(LAUNCHERS)), "stock": json.dumps(list(STOCK_ICONS)),
    }


PERF_PLUGIN = "org.opensuse.aiws.perf"


def perf_installed() -> bool:
    return any((Path(d) / "plasma" / "plasmoids" / PERF_PLUGIN / "metadata.json").exists()
               for d in ("/usr/share", str(Path.home() / ".local" / "share")))


def widget_installed() -> bool:
    return any((Path(d) / "plasma" / "plasmoids" / PLUGIN / "metadata.json").exists()
               for d in ("/usr/share", str(Path.home() / ".local" / "share")))


def ensure_panel() -> list[str]:
    """Returns short notes for `aiws setup`. Never raises."""
    q = _qdbus()
    if not q:
        return ["qdbus6 not found; add the AIWS widget from 'Add Widgets…'"]
    if not widget_installed():
        return [f"the {PLUGIN} widget is not installed (/usr/share/plasma/plasmoids)"]
    try:
        r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script()],
                           capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        return [f"plasmashell scripting failed: {e}"]
    if r.returncode != 0:
        return [f"plasmashell is not reachable ({(r.stderr or r.stdout).strip()[:160]})"]
    line = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "")
    try:
        res = json.loads(line)
    except ValueError:
        return [f"unexpected plasmashell reply: {r.stdout.strip()[:160]}"]
    notes = []
    if res.get("added"):
        notes.append(f"AIWS widget added to {res['added']} panel(s)")
    if res.get("perf"):
        notes.append("AI Performance toggle added to the panel")
    if res.get("icon"):
        notes.append("start button uses the AIWS icon")
    if res.get("shortcut") == "set":
        notes.append(f"{SHORTCUT} opens the AIWS panel")
    notes += [f"error: {e}" for e in res.get("errors", [])]
    return notes or ["panel already set up"]


SESSION_PLUGIN = "org.opensuse.aiws.session"
SESSION_SCRIPT = r"""
var P = %(plugin)s, AIWS = %(aiws)s, out = {added: 0, present: 0, errors: []};
panels().forEach(function (p) {
    try {
        var a = p.widgets(AIWS);
        if (!a.length) return;                       // next to the AIWS button only
        if (p.widgets(P).length) { out.present++; return; }
        var w = p.addWidget(P);
        if (!w || !w.type) { out.errors.push("could not create " + P); return; }
        w.index = a[0].index + 1;
        out.added++;
    } catch (e) { out.errors.push(String(e)); }
});
print(JSON.stringify(out));
"""


def ensure_session_widget() -> list[str]:
    """The Switch Desktop button next to the AIWS button, once (removing it is respected),
    when both desktops are installed. Runs at every login, so updates bring it."""
    if settings.get("plasma.session_widget_added"):
        return []
    from . import session
    if len(session.available()) < 2:
        return []
    q = _qdbus()
    if not q or not any((Path(d) / "plasma" / "plasmoids" / SESSION_PLUGIN / "metadata.json").exists()
                        for d in ("/usr/share", str(Path.home() / ".local" / "share"))):
        return []
    try:
        r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                            SESSION_SCRIPT % {"plugin": json.dumps(SESSION_PLUGIN), "aiws": json.dumps(PLUGIN)}],
                           capture_output=True, text=True, timeout=20)
        res = json.loads(next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "{}"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    if res.get("added") or res.get("present"):
        settings.set("plasma.session_widget_added", True)
    return ["Switch Desktop button added next to AIWS"] if res.get("added") else []


DESKTOPS_PLUGIN = "org.opensuse.aiws.desktops"
STOCK_PAGER = "org.kde.plasma.pager"
DESKTOP_STYLES = ("boxes", "dots", "numbers", "pager")
DESKTOPS_SCRIPT = r"""
var STYLE = %(style)s, OURS = %(ours)s, STOCK = %(stock)s, out = {swapped: 0, styled: 0, errors: []};
panels().forEach(function (p) {
    try {
        var stock = p.widgets(STOCK), ours = p.widgets(OURS);
        if (STYLE === "pager") {                     // back to openSUSE's pager, same spot
            ours.forEach(function (w) {
                var n = p.addWidget(STOCK);
                if (!n || !n.type) { out.errors.push("could not create " + STOCK); return; }
                n.index = w.index;
                if (p.location === "top") {          // the slim top bar: one row, numbers
                    n.currentConfigGroup = ["General"];
                    n.writeConfig("displayedText", "Number");
                    n.writeConfig("showWindowIcons", false);
                }
                w.remove(); out.swapped++;           // (not touched again after remove)
            });
            return;
        }
        stock.forEach(function (w) {                 // the compact row where the pager was
            var n = p.addWidget(OURS);
            if (!n || !n.type) { out.errors.push("could not create " + OURS); return; }
            n.index = w.index;
            w.remove(); ours.push(n); out.swapped++;
        });
        ours.forEach(function (w) {
            w.currentConfigGroup = ["General"];
            w.writeConfig("style", STYLE);
            w.reloadConfig();
            out.styled++;
        });
    } catch (e) { out.errors.push(String(e)); }
});
print(JSON.stringify(out));
"""


def desktops_installed() -> bool:
    return any((Path(d) / "plasma" / "plasmoids" / DESKTOPS_PLUGIN / "metadata.json").exists()
               for d in ("/usr/share", str(Path.home() / ".local" / "share")))


def desktops_style(style: str | None = None) -> list[str]:
    """How the panels show the virtual desktops: "boxes" (default), "dots" or "numbers"
    in one compact row (the AIWS Desktops widget, like Omarchy's workspaces), or
    "pager", openSUSE's stock pager with window outlines."""
    style = style or str(settings.get("plasma.desktops", "boxes"))
    if style not in DESKTOP_STYLES:
        return [f"error: desktops style is one of {', '.join(DESKTOP_STYLES)}"]
    q = _qdbus()
    if not q:
        return ["error: qdbus6 not found"]
    if style != "pager" and not desktops_installed():
        return [f"error: the {DESKTOPS_PLUGIN} widget is not installed"]
    script_ = DESKTOPS_SCRIPT % {"style": json.dumps(style), "ours": json.dumps(DESKTOPS_PLUGIN),
                                 "stock": json.dumps(STOCK_PAGER)}
    try:
        r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script_],
                           capture_output=True, text=True, timeout=20)
        res = json.loads(next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "{}"))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return [f"error: plasmashell scripting failed: {e}"]
    if not res:
        return ["error: plasmashell is not reachable"]
    settings.set("plasma.desktops", style)
    settings.set("plasma.desktops_applied", True)
    notes = [f"error: {e}" for e in res.get("errors", [])]
    names = {"boxes": "small boxes in a row", "dots": "dots (a pill for the current one)",
             "numbers": "numbers like Omarchy's bar", "pager": "openSUSE's pager"}
    notes.append(f"desktops in the panel: {names[style]}")
    return notes


def ensure_desktops_widget() -> list[str]:
    """Once per account (at login, so updates bring it): the compact desktops row
    instead of the stock pager. A later choice (`aiws desktop desktops ...`) stays."""
    if settings.get("plasma.desktops_applied") or not desktops_installed():
        return []
    notes = desktops_style()
    return [] if any(n.startswith("error") for n in notes) else notes


TOP_BAR_SCRIPT = r"""
var ON = %(on)s, ID = %(id)s, HIDE = %(hide)s, out = {id: ID, created: false, removed: false, taskbars: 0};
// the bottom taskbar(s) first: hidden until pointed at, or back to always shown.
// (Before adding/removing the top bar: touching a panel that was just removed in the
// same script crashes plasmashell.)
panels().forEach(function (q) {
    if (q.id === ID || q.location !== "bottom") return;
    q.hiding = HIDE ? "autohide" : "none";
    out.taskbars++;
});
var old = ID >= 0 ? panelById(ID) : null;
if (!ON && old) { old.remove(); out.removed = true; out.id = -1; }
if (ON && !old) {
    // Omarchy's Waybar, the Plasma way: workspaces | clock + AIWS + Switch Desktop | tray
    var p = new Panel("org.kde.panel");
    p.location = "top";
    p.height = Math.round(gridUnit * 1.6);
    p.hiding = "none";
    try { p.floating = false; } catch (e) {}
    if (%(desktops)s === "pager") {
        var pager = p.addWidget("org.kde.plasma.pager");
        pager.currentConfigGroup = ["General"];
        pager.writeConfig("displayedText", "Number");
        pager.writeConfig("showWindowIcons", false);
    } else {
        var d = p.addWidget("org.opensuse.aiws.desktops");
        d.currentConfigGroup = ["General"];
        d.writeConfig("style", %(desktops)s);
    }
    p.addWidget("org.kde.plasma.panelspacer");
    var clock = p.addWidget("org.kde.plasma.digitalclock");
    clock.currentConfigGroup = ["Appearance"];
    clock.writeConfig("showDate", false);
    p.addWidget("org.opensuse.aiws");
    if (%(session)s) p.addWidget("org.opensuse.aiws.session");
    p.addWidget("org.kde.plasma.panelspacer");
    p.addWidget("org.kde.plasma.systemtray");
    out.id = p.id; out.created = true;
}
print(JSON.stringify(out));
"""


def omarchy_bar(on: bool | None = None, hide_taskbar: bool | None = None) -> list[str]:
    """Omarchy-style options for Plasma (Control Center > Appearance & Desk): a slim top
    bar like Waybar, and the taskbar hidden until you point at it."""
    on = bool(settings.get("plasma.top_bar", False)) if on is None else on
    hide = bool(settings.get("plasma.taskbar_autohide", False)) if hide_taskbar is None else hide_taskbar
    q = _qdbus()
    if not q:
        return ["qdbus6 not found"]
    from . import session
    script = TOP_BAR_SCRIPT % {"on": json.dumps(on), "id": int(settings.get("plasma.top_bar_id", -1) or -1),
                               "hide": json.dumps(hide), "session": json.dumps(len(session.available()) > 1),
                               "desktops": json.dumps(str(settings.get("plasma.desktops", "boxes"))
                                                      if desktops_installed() else "pager")}
    try:
        r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", script],
                           capture_output=True, text=True, timeout=20)
        res = json.loads(next((x for x in reversed(r.stdout.splitlines()) if x.startswith("{")), "{}"))
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return [f"plasmashell scripting failed: {e}"]
    settings.set("plasma.top_bar", on)
    settings.set("plasma.taskbar_autohide", hide)
    if res:                      # (no reply: plasmashell gone; keep what we knew)
        settings.set("plasma.top_bar_id", res.get("id", -1))
    notes = []
    if res.get("created"):
        notes.append("top bar added (workspaces · clock · AIWS · tray)")
    if res.get("removed"):
        notes.append("top bar removed")
    notes.append("taskbar hidden until you point at it" if hide else "taskbar always shown")
    return notes


def omarchy_style(on: bool) -> list[str]:
    """One switch for the Omarchy feel in Plasma: auto-tiling with gaps and no title bars
    on tiled windows, the top bar, the taskbar out of the way (and back)."""
    from . import keys
    settings.set("keys.tiling", "auto" if on else "off")
    settings.set("plasma.tile_no_titlebars", on)
    notes = keys.apply(with_hotkeys=False, quiet=True)
    return notes + omarchy_bar(on, on)


FAVORITES_SCRIPT = r"""
var FAVES = %(faves)s, LAUNCHERS = %(launchers)s, n = 0;
panels().forEach(function (p) {
    p.widgets().forEach(function (w) {
        if (LAUNCHERS.indexOf(w.type) < 0) return;
        w.currentConfigGroup = ["General"];
        w.writeConfig("favoritesPortedToKAstats", false);   // Kickoff re-imports this list
        w.writeConfig("favorites", FAVES);
        w.reloadConfig();
        n++;
    });
});
print(JSON.stringify({launchers: n}));
"""


def add_favorites(ids: list[str], *, replace: bool = False) -> list[str]:
    """Kickoff favourites (apps.py decides which). replace=True sets the whole
    ordered list (first run for a user); otherwise ids are appended through
    KActivities, so favourites the user arranged or removed stay that way."""
    q = _qdbus()
    if not q:
        return ["error: qdbus6 not found"]
    notes = []
    if replace:
        script_ = FAVORITES_SCRIPT % {"faves": json.dumps(ids), "launchers": json.dumps(list(LAUNCHERS))}
        try:
            r = subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                                script_], capture_output=True, text=True, timeout=20)
            if r.returncode != 0:
                return [f"error: plasmashell is not reachable ({(r.stderr or r.stdout).strip()[:120]})"]
        except (OSError, subprocess.SubprocessError) as e:
            return [f"error: {e}"]
    for i in ids:
        res = i if "://" in i else f"applications:{i}"
        try:
            subprocess.call([q, "org.kde.ActivityManager", "/ActivityManager/Resources/Linking",
                             "org.kde.ActivityManager.ResourcesLinking.LinkResourceToActivity",
                             "org.kde.plasma.favorites.applications", res, ":global"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.SubprocessError):
            notes.append(f"error: could not link {i}")
    notes.append("Kickoff favourites: " + ", ".join(x.removesuffix(".desktop") for x in ids))
    return notes


if __name__ == "__main__":  # python3 -m aiws.plasma
    for n in ensure_panel():
        print(n)

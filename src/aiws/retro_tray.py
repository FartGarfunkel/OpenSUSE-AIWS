"""AIWS Retro: every app's tray icon in the retro line style.

Most apps give the tray an icon *name*, which the AIWS-Retro icon theme answers with its
line drawing. Some (Electron, Tauri, Rust and Go apps) send a picture instead, which no
icon theme reaches. For those AIWS stands in: it registers a tray entry of its own with
the app's drawn icon, forwards everything to the app (clicks, scrolling, its menu), and
asks the retro bar's tray to leave out the app's own entry (Plasma's
disabledStatusNotifiers setting, in AIWS Retro's layout only). When the app's entry goes,
so does ours; when this service stops, the app's own entries come back.

Runs as aiws-retro-tray.service (`aiws retro tray`), inside AIWS Retro only.
"""
from __future__ import annotations

import json
import os
import re
import signal
import subprocess
from pathlib import Path

SNI = "org.kde.StatusNotifierItem"
WATCHER = "org.kde.StatusNotifierWatcher"
MENU = "com.canonical.dbusmenu"
PROPS = "org.freedesktop.DBus.Properties"
OURS = "aiws-retro-"                     # our entries' Id prefix (and never proxied again)
GENERIC = "aiws-retro-app"


# ---- which app is it, and its drawn icon ------------------------------------------------

def _exec_name(line: str) -> str:
    """The program of a .desktop Exec= line (env and quotes stripped)."""
    import shlex
    try:
        words = shlex.split(line)
    except ValueError:
        words = line.split()
    while words and (words[0] == "env" or "=" in words[0]):
        words.pop(0)
    return os.path.basename(words[0]) if words else ""


def desktop_icon(item_id: str, title: str, exe: str) -> str:
    """The icon name (in the AIWS-Retro theme) of the app behind a tray entry."""
    from . import retro_icons
    keys = {k.lower() for k in (item_id, title) if k}
    best = ""
    for d in retro_icons.app_dirs():
        if not d.is_dir():
            continue
        for f in d.rglob("*.desktop"):
            try:
                text = f.read_text(errors="replace")
            except OSError:
                continue
            entry = dict(re.findall(r"^(Exec|Icon|Name|StartupWMClass|TryExec)\s*=\s*(.*?)\s*$", text, re.M))
            icon = entry.get("Icon", "")
            if not icon:
                continue
            progs = {_exec_name(entry.get("Exec", "")), os.path.basename(entry.get("TryExec", ""))} - {""}
            names = {f.stem.lower(), entry.get("Name", "").lower(), entry.get("StartupWMClass", "").lower()} - {""}
            if exe and exe in progs:
                best = icon
                break
            if not best and (keys & names or any(k and k in f.stem.lower() for k in keys)):
                best = icon
        if best and exe:
            break
    if best.startswith("/"):
        return retro_icons.path_name(best)
    return best or GENERIC


# ---- the retro bar's tray: which entries it leaves out -----------------------------------

TRAY_JS = """
var want = %s, drop = %s, out = [];
panels().forEach(function (p) {
    p.widgets("org.kde.plasma.systemtray").forEach(function (t) {
        // Plasma 6: the tray holds its entries itself; older ones in a containment of their own
        t.currentConfigGroup = [];
        var id = Number(t.readConfig("SystrayContainmentId", 0));
        var c = id ? desktopById(id) : t;
        if (!c) return;
        c.currentConfigGroup = ["General"];
        var l = c.readConfig("disabledStatusNotifiers", []);
        if (typeof l === "string") l = l ? l.split(",") : [];
        want.forEach(function (i) { if (l.indexOf(i) < 0) l.push(i); });
        l = l.filter(function (i) { return drop.indexOf(i) < 0; });
        c.writeConfig("disabledStatusNotifiers", l);
        out.push(l.join(","));
    });
});
print(out.join(";"));
"""


def tray_disable(add: list[str], remove: list[str]) -> None:
    q = subprocess.run(["sh", "-c", "command -v qdbus6 || command -v qdbus"], capture_output=True,
                       text=True).stdout.strip()
    if q:
        subprocess.run([q, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript",
                        TRAY_JS % (json.dumps(add), json.dumps(remove))],
                       capture_output=True, text=True, timeout=20)


# ---- the stand-in ----------------------------------------------------------------------

def run() -> int:
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib

    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    loop = GLib.MainLoop()
    proxies: dict[str, object] = {}        # "service/path" of the app's entry -> our stand-in
    hidden: set[str] = set()               # app entry Ids the bar leaves out (while we run)
    counter = [0]

    def remote_props(service: str, path: str) -> dict:
        obj = bus.get_object(service, path, introspect=False)
        return dict(obj.GetAll(SNI, dbus_interface=PROPS, timeout=5))

    class Menu(dbus.service.Object):
        """com.canonical.dbusmenu, forwarded to the app's own menu."""

        def __init__(self, name, path, service):
            super().__init__(name, path)
            self.remote = dbus.Interface(bus.get_object(service, path, introspect=False), MENU)
            self.props = dbus.Interface(bus.get_object(service, path, introspect=False), PROPS)
            for sig in ("ItemsPropertiesUpdated", "LayoutUpdated", "ItemActivationRequested"):
                bus.add_signal_receiver(getattr(self, "_" + sig), signal_name=sig, dbus_interface=MENU,
                                        bus_name=service, path=path)

        @dbus.service.method(MENU, in_signature="iias", out_signature="u(ia{sv}av)")
        def GetLayout(self, parent, depth, names):
            return self.remote.GetLayout(parent, depth, names, signature="iias", timeout=5)

        @dbus.service.method(MENU, in_signature="aias", out_signature="a(ia{sv})")
        def GetGroupProperties(self, ids, names):
            return self.remote.GetGroupProperties(ids, names, signature="aias", timeout=5)

        @dbus.service.method(MENU, in_signature="is", out_signature="v")
        def GetProperty(self, item, name):
            return self.remote.GetProperty(item, name, signature="is", timeout=5)

        @dbus.service.method(MENU, in_signature="isvu", out_signature="")
        def Event(self, item, event, data, stamp):
            self.remote.Event(item, event, data, stamp, signature="isvu", timeout=5)

        @dbus.service.method(MENU, in_signature="a(isvu)", out_signature="ai")
        def EventGroup(self, events):
            return self.remote.EventGroup(events, signature="a(isvu)", timeout=5)

        @dbus.service.method(MENU, in_signature="i", out_signature="b")
        def AboutToShow(self, item):
            return self.remote.AboutToShow(item, signature="i", timeout=5)

        @dbus.service.method(MENU, in_signature="ai", out_signature="aiai")
        def AboutToShowGroup(self, ids):
            return self.remote.AboutToShowGroup(ids, signature="ai", timeout=5)

        @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
        def Get(self, iface, prop):
            return self.props.Get(iface, prop, timeout=5)

        @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
        def GetAll(self, iface):
            return self.props.GetAll(iface, timeout=5)

        @dbus.service.signal(MENU, signature="a(ia{sv})a(ias)")
        def ItemsPropertiesUpdated(self, updated, removed):
            pass

        @dbus.service.signal(MENU, signature="ui")
        def LayoutUpdated(self, revision, parent):
            pass

        @dbus.service.signal(MENU, signature="iu")
        def ItemActivationRequested(self, item, stamp):
            pass

        def _ItemsPropertiesUpdated(self, a, b):
            self.ItemsPropertiesUpdated(a, b)

        def _LayoutUpdated(self, a, b):
            self.LayoutUpdated(a, b)

        def _ItemActivationRequested(self, a, b):
            self.ItemActivationRequested(a, b)

    class Item(dbus.service.Object):
        """org.kde.StatusNotifierItem: the app's entry, with the app's drawn icon."""

        def __init__(self, service, path, props, icon):
            counter[0] += 1
            self.busname = dbus.service.BusName(f"org.kde.StatusNotifierItem-{os.getpid()}-{counter[0]}", bus)
            super().__init__(self.busname, "/StatusNotifierItem")
            self.service, self.path, self.icon = service, path, icon
            self.app = dbus.Interface(bus.get_object(service, path, introspect=False), SNI)
            self.cache = props
            self.menu = None
            mp = str(props.get("Menu", "") or "")
            if mp and mp != "/":
                try:
                    self.menu = Menu(self.busname, mp, service)
                except Exception:  # noqa: BLE001 - no menu then
                    self.menu = None
            for sig in ("NewTitle", "NewIcon", "NewAttentionIcon", "NewOverlayIcon", "NewToolTip", "NewMenu"):
                bus.add_signal_receiver(lambda *a, s=sig: self._changed(s), signal_name=sig,
                                        dbus_interface=SNI, bus_name=service, path=path)
            bus.add_signal_receiver(lambda st: self._status(st), signal_name="NewStatus",
                                    dbus_interface=SNI, bus_name=service, path=path)

        def _changed(self, sig):
            try:
                self.cache = remote_props(self.service, self.path)
            except dbus.DBusException:
                return
            getattr(self, sig)()

        def _status(self, st):
            self.cache["Status"] = st
            self.NewStatus(st)

        def view(self) -> dict:
            p = dict(self.cache)
            p["Id"] = dbus.String(OURS + str(p.get("Id", "") or "app"))
            for k in ("IconPixmap", "AttentionIconPixmap", "OverlayIconPixmap"):
                p[k] = dbus.Array([], signature="(iiay)")
            p["IconName"] = dbus.String(self.icon)
            p["AttentionIconName"] = dbus.String(self.icon)
            p["OverlayIconName"] = dbus.String("")
            p["IconThemePath"] = dbus.String("")
            tip = p.get("ToolTip")
            if tip and len(tip) == 4:
                p["ToolTip"] = dbus.Struct((dbus.String(self.icon), dbus.Array([], signature="(iiay)"),
                                            tip[2], tip[3]), signature="sa(iiay)ss")
            if not self.menu:
                p["Menu"] = dbus.ObjectPath("/NO_DBUSMENU")
            return p

        @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
        def Get(self, iface, prop):
            return self.view().get(prop, "")

        @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
        def GetAll(self, iface):
            return self.view()

        @dbus.service.method(SNI, in_signature="ii", out_signature="")
        def Activate(self, x, y):
            self.app.Activate(x, y, signature="ii", timeout=5)

        @dbus.service.method(SNI, in_signature="ii", out_signature="")
        def SecondaryActivate(self, x, y):
            self.app.SecondaryActivate(x, y, signature="ii", timeout=5)

        @dbus.service.method(SNI, in_signature="ii", out_signature="")
        def ContextMenu(self, x, y):
            self.app.ContextMenu(x, y, signature="ii", timeout=5)

        @dbus.service.method(SNI, in_signature="is", out_signature="")
        def Scroll(self, delta, orientation):
            self.app.Scroll(delta, orientation, signature="is", timeout=5)

        @dbus.service.signal(SNI, signature="")
        def NewTitle(self):
            pass

        @dbus.service.signal(SNI, signature="")
        def NewIcon(self):
            pass

        @dbus.service.signal(SNI, signature="")
        def NewAttentionIcon(self):
            pass

        @dbus.service.signal(SNI, signature="")
        def NewOverlayIcon(self):
            pass

        @dbus.service.signal(SNI, signature="")
        def NewToolTip(self):
            pass

        @dbus.service.signal(SNI, signature="")
        def NewMenu(self):
            pass

        @dbus.service.signal(SNI, signature="s")
        def NewStatus(self, status):
            pass

        def close(self):
            try:
                if self.menu:
                    self.menu.remove_from_connection()
                self.remove_from_connection()
            except Exception:  # noqa: BLE001
                pass
            del self.busname

    def watcher():
        return bus.get_object(WATCHER, "/StatusNotifierWatcher", introspect=False)

    def split(entry: str) -> tuple[str, str]:
        if "/" in entry:
            i = entry.index("/")
            return entry[:i], entry[i:]
        return entry, "/StatusNotifierItem"

    def consider(entry: str) -> None:
        if entry in proxies:
            return
        service, path = split(str(entry))
        if service.startswith(f"org.kde.StatusNotifierItem-{os.getpid()}-"):
            return
        try:
            props = remote_props(service, path)
        except dbus.DBusException:
            return
        item_id = str(props.get("Id", "") or "")
        if item_id.startswith(OURS) or str(props.get("IconName", "") or ""):
            return                         # named icons: the icon theme draws them already
        try:
            pid = int(bus.call_blocking("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                        "GetConnectionUnixProcessID", "s", [service]))
            exe = os.path.basename(os.readlink(f"/proc/{pid}/exe"))
        except (dbus.DBusException, OSError, ValueError):
            exe = ""
        icon = desktop_icon(item_id, str(props.get("Title", "") or ""), exe)
        try:
            item = Item(service, path, props, icon)
            watcher().RegisterStatusNotifierItem(item.busname.get_name(), dbus_interface=WATCHER, timeout=5)
        except dbus.DBusException:
            return
        proxies[entry] = item
        if item_id and item_id not in hidden:
            hidden.add(item_id)
            tray_disable([item_id], [])

    def gone(entry: str) -> None:
        item = proxies.pop(str(entry), None)
        if item:
            item.close()

    bus.add_signal_receiver(lambda e: GLib.timeout_add(600, lambda: consider(str(e)) and False),
                            signal_name="StatusNotifierItemRegistered", dbus_interface=WATCHER)
    bus.add_signal_receiver(lambda e: gone(str(e)), signal_name="StatusNotifierItemUnregistered",
                            dbus_interface=WATCHER)
    try:
        for e in watcher().Get(WATCHER, "RegisteredStatusNotifierItems", dbus_interface=PROPS, timeout=5):
            consider(str(e))
    except dbus.DBusException:
        pass

    def stop(*_a):
        if hidden:                         # the apps' own entries come back
            tray_disable([], sorted(hidden))
        loop.quit()

    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, stop)
    loop.run()
    return 0


def main() -> int:
    from . import retro
    if not retro.running():
        return 0                           # Plasma: the tray as it is
    if not Path("/usr/bin/qdbus6").exists() and not Path("/usr/bin/qdbus").exists():
        return 0
    return run()

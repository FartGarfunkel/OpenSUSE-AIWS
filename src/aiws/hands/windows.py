"""Windows: list them, find the active one, focus/move/resize/close.

KDE Plasma 6 (Wayland): a throwaway KWin script is loaded through
org.kde.KWin /Scripting; it sends its answer back with callDBus() to a small
object this process exports on the session bus (Gio from python3-gobject).
Hyprland: hyprctl -j. Other desktops: not supported (use read_ui/screenshot).
"""
from __future__ import annotations

import itertools
import json
import os
import shutil
import tempfile
import threading
from dataclasses import asdict, dataclass, field

from .. import desktop


@dataclass
class Window:
    id: str
    title: str
    app: str
    pid: int = 0
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    client: list[int] = field(default_factory=list)   # [x, y, w, h] of the content area
    desktop: str = ""
    screen: str = ""
    active: bool = False
    minimized: bool = False

    def line(self) -> str:
        flags = "".join([" ACTIVE" if self.active else "", " minimized" if self.minimized else ""])
        return (f"{self.id} | {self.app} | {json.dumps(self.title, ensure_ascii=False)} | pid {self.pid} | "
                f"{self.x},{self.y} {self.w}x{self.h} | desktop {self.desktop or '-'}{flags}")

    def as_dict(self) -> dict:
        return asdict(self)


class Unsupported(RuntimeError):
    pass


# ---- KWin ---------------------------------------------------------------------

_KWIN_PRELUDE = r"""
function aiwsInfo(w) {
  var g = w.frameGeometry, c = w.clientGeometry;
  var d = [];
  try { d = w.onAllDesktops ? ["all"] : w.desktops.map(function (x) { return x.name; }); } catch (e) {}
  return {id: String(w.internalId), title: w.caption, app: w.resourceClass || w.desktopFileName || "",
          pid: w.pid, x: Math.round(g.x), y: Math.round(g.y), w: Math.round(g.width), h: Math.round(g.height),
          client: [Math.round(c.x), Math.round(c.y), Math.round(c.width), Math.round(c.height)],
          desktop: d.join(","), screen: w.output ? w.output.name : "",
          active: w === workspace.activeWindow, minimized: !!w.minimized};
}
function aiwsUseful(w) { return (w.normalWindow || w.dialog || w.utility) && !w.skipTaskbar; }
function aiwsFind(id) {
  var l = workspace.windowList();
  for (var i = 0; i < l.length; i++) if (String(l[i].internalId) === id) return l[i];
  return null;
}
"""

_KWIN_SEND = """
callDBus(%(svc)s, "/org/opensuse/aiws/Hands", "org.opensuse.aiws.Hands", "Result",
         JSON.stringify({token: %(token)s, out: out}));
"""

def compose_js(body: str, service: str, token: str) -> str:
    """The full one-shot KWin script: helpers, `body` (assigns `out`), and the callDBus reply."""
    return (_KWIN_PRELUDE + "var out = null;\ntry {\n" + body + "\n} catch (e) { out = {error: String(e)}; }\n"
            + _KWIN_SEND % {"svc": json.dumps(service), "token": json.dumps(token)})


_IFACE = ("<node><interface name='org.opensuse.aiws.Hands'><method name='Result'>"
          "<arg type='s' name='json' direction='in'/></method></interface></node>")


class KWin:
    """Run small JS snippets inside KWin and get their `out` value back."""

    def __init__(self) -> None:
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio, GLib
        except (ImportError, ValueError) as e:
            raise Unsupported(f"KWin control needs python3-gobject ({e})") from None
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            raise Unsupported("no session bus (DBUS_SESSION_BUS_ADDRESS is unset)")
        self.Gio, self.GLib = Gio, GLib
        self.results: dict[str, object] = {}
        self.cv = threading.Condition()
        self.counter = itertools.count(1)
        ready = threading.Event()
        err: list[Exception] = []

        def loop() -> None:
            ctx = GLib.MainContext.new()
            ctx.push_thread_default()
            try:
                self.conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                info = Gio.DBusNodeInfo.new_for_xml(_IFACE).interfaces[0]
                self.conn.register_object("/org/opensuse/aiws/Hands", info, self._on_call, None, None)
            except Exception as e:  # noqa: BLE001
                err.append(e)
                ready.set()
                return
            ready.set()
            GLib.MainLoop.new(ctx, False).run()

        threading.Thread(target=loop, daemon=True, name="aiws-hands-dbus").start()
        ready.wait(5)
        if err or not hasattr(self, "conn"):
            raise Unsupported(f"could not set up D-Bus: {err[0] if err else 'timeout'}")
        self.name = self.conn.get_unique_name()

    def _on_call(self, conn, sender, path, iface, method, params, invocation) -> None:  # noqa: ANN001
        invocation.return_value(None)
        try:
            msg = json.loads(params.unpack()[0])
        except (ValueError, TypeError, IndexError):
            return
        with self.cv:
            self.results[str(msg.get("token"))] = msg.get("out")
            self.cv.notify_all()

    def _call(self, path: str, iface: str, method: str, sig: str | None, args: tuple, reply: str | None):
        GLib, Gio = self.GLib, self.Gio
        v = GLib.Variant(sig, args) if sig else None
        r = self.conn.call_sync("org.kde.KWin", path, iface, method, v,
                                GLib.VariantType.new(reply) if reply else None,
                                Gio.DBusCallFlags.NONE, 5000, None)
        return r.unpack() if r is not None else None

    def eval(self, body: str, timeout: float = 5) -> object:
        """`body` must assign `out`. Returns whatever it assigned (JSON round-trip)."""
        token = f"{os.getpid()}-{next(self.counter)}"
        js = compose_js(body, self.name, token)
        fd, f = tempfile.mkstemp(prefix="aiws-hands-", suffix=".js")
        with os.fdopen(fd, "w") as fh:
            fh.write(js)
        plugin = f"aiws-hands-{token}"
        try:
            sid = self._call("/Scripting", "org.kde.kwin.Scripting", "loadScript", "(ss)", (f, plugin), "(i)")[0]
            if sid < 0:
                raise RuntimeError("KWin refused to load the script")
            self._call(f"/Scripting/Script{sid}", "org.kde.kwin.Script", "run", None, (), None)
            with self.cv:
                self.cv.wait_for(lambda: token in self.results, timeout)
                if token not in self.results:
                    raise RuntimeError("KWin did not answer (is this a Plasma 6 Wayland session?)")
                out = self.results.pop(token)
        finally:
            try:
                self._call("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (plugin,), "(b)")
            except Exception:  # noqa: BLE001
                pass
            os.unlink(f)
        if isinstance(out, dict) and "error" in out and len(out) == 1:
            raise RuntimeError(f"KWin script error: {out['error']}")
        return out


class KWinBackend:
    name = "kwin"

    def __init__(self, kwin: KWin | None = None) -> None:
        self.k = kwin or KWin()

    def list(self) -> list[Window]:
        out = self.k.eval("out = workspace.windowList().filter(aiwsUseful).map(aiwsInfo);")
        return [Window(**w) for w in (out or [])]

    def active(self) -> Window | None:
        out = self.k.eval("var w = workspace.activeWindow; out = w ? aiwsInfo(w) : null;")
        return Window(**out) if out else None

    def screens(self) -> list[dict]:
        return self.k.eval("out = workspace.screens.map(function (s) { var g = s.geometry; "
                           "return {name: s.name, x: g.x, y: g.y, w: g.width, h: g.height, "
                           "scale: s.devicePixelRatio}; });") or []

    def _act(self, wid: str, js: str) -> str:
        out = self.k.eval(f"var w = aiwsFind({json.dumps(wid)}); if (!w) {{ out = 'no such window'; }} "
                          f"else {{ {js} out = 'ok'; }}")
        if out != "ok":
            raise RuntimeError(str(out))
        return out

    def focus(self, wid: str) -> None:
        self._act(wid, "w.minimized = false; if (w.desktops.length && !w.onAllDesktops) "
                       "workspace.currentDesktop = w.desktops[0]; workspace.activeWindow = w;")

    def close(self, wid: str) -> None:
        self._act(wid, "w.closeWindow();")

    def move(self, wid: str, x: int, y: int) -> None:
        self._act(wid, f"var q = w.frameGeometry; q.x = {int(x)}; q.y = {int(y)}; w.frameGeometry = q;")

    def resize(self, wid: str, width: int, height: int) -> None:
        self._act(wid, f"var q = w.frameGeometry; q.width = {int(width)}; q.height = {int(height)}; "
                       "w.frameGeometry = q;")


# ---- Hyprland -------------------------------------------------------------------

class HyprBackend:
    name = "hyprland"

    def __init__(self, run=None) -> None:  # noqa: ANN001
        from . import guard
        self.run = run or guard.run
        if not shutil.which("hyprctl"):
            raise Unsupported("hyprctl not found")

    def _j(self, what: str):
        rc, out, err = self.run(["hyprctl", "-j", what], timeout=5)
        if rc != 0:
            raise RuntimeError(err or out)
        return json.loads(out or "null")

    def _dispatch(self, *args: str) -> None:
        rc, out, err = self.run(["hyprctl", "dispatch", *args], timeout=5)
        if rc != 0 or (out or "").strip() not in ("ok", ""):
            raise RuntimeError((out or err or "").strip())

    def _win(self, c: dict, active_addr: str) -> Window:
        x, y = c.get("at", [0, 0])
        w, h = c.get("size", [0, 0])
        return Window(id=c["address"], title=c.get("title", ""), app=c.get("class", ""), pid=c.get("pid", 0),
                      x=x, y=y, w=w, h=h, client=[x, y, w, h],
                      desktop=str((c.get("workspace") or {}).get("name", "")), screen=str(c.get("monitor", "")),
                      active=c["address"] == active_addr, minimized=bool(c.get("hidden")))

    def list(self) -> list[Window]:
        act = (self._j("activewindow") or {}).get("address", "")
        return [self._win(c, act) for c in self._j("clients") if c.get("mapped", True)]

    def active(self) -> Window | None:
        a = self._j("activewindow") or {}
        return self._win(a, a["address"]) if a.get("address") else None

    def screens(self) -> list[dict]:
        out = []
        for m in self._j("monitors"):
            s = float(m.get("scale", 1) or 1)
            w, h = m["width"], m["height"]
            if m.get("transform", 0) % 2:
                w, h = h, w
            out.append({"name": m["name"], "x": m["x"], "y": m["y"], "w": round(w / s), "h": round(h / s), "scale": s})
        return out

    def focus(self, wid: str) -> None:
        self._dispatch("focuswindow", f"address:{wid}")

    def close(self, wid: str) -> None:
        self._dispatch("closewindow", f"address:{wid}")

    def _float(self, wid: str) -> None:
        c = next((c for c in self._j("clients") if c["address"] == wid), None)
        if c and not c.get("floating"):
            self._dispatch("setfloating", f"address:{wid}")

    def move(self, wid: str, x: int, y: int) -> None:
        self._float(wid)
        self._dispatch("movewindowpixel", f"exact {int(x)} {int(y)},address:{wid}")

    def resize(self, wid: str, width: int, height: int) -> None:
        self._float(wid)
        self._dispatch("resizewindowpixel", f"exact {int(width)} {int(height)},address:{wid}")


# ---- choose + resolve -----------------------------------------------------------

_backend = None
_block = threading.Lock()


def backend():
    """The window backend for this session (cached). Raises Unsupported."""
    global _backend
    with _block:
        if _backend is None:
            de = desktop.current()
            if de == "kde":
                _backend = KWinBackend()
            elif de == "hyprland":
                _backend = HyprBackend()
            else:
                raise Unsupported(f"window control is not available on '{de}' (KDE Plasma and Hyprland are "
                                  "supported). read_ui, screenshot and the input tools still work.")
        return _backend


def set_backend(b) -> None:  # noqa: ANN001 - tests
    global _backend
    _backend = b


def resolve(spec: str | None, b=None) -> Window:  # noqa: ANN001
    """'' / 'active' -> active window; else an exact id, or a case-insensitive
    piece of the title, then of the app/class."""
    b = b or backend()
    spec = (spec or "").strip()
    if spec.lower() in ("", "active", "focused", "current"):
        w = b.active()
        if not w:
            raise LookupError("no window has focus")
        return w
    wins = b.list()
    for w in wins:
        if w.id == spec:
            return w
    s = spec.lower()
    for key in (lambda w: w.title.lower() == s, lambda w: s in w.title.lower(),
                lambda w: w.app.lower() == s, lambda w: s in w.app.lower()):
        hits = [w for w in wins if key(w)]
        if hits:
            hits.sort(key=lambda w: not w.active)
            return hits[0]
    raise LookupError(f"no window matches {spec!r}. Use list_windows to see them.")

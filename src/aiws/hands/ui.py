"""The accessibility (AT-SPI) tree: what screen readers see.

Browsers (Zen/Firefox, Vivaldi/Chromium), Qt/KDE and GTK apps publish their
widgets here with role, name, value, state and position, which is far more
reliable for an agent than pixels. read_ui() prints a compact, indented tree
and gives every element an id (e12) that click_element/set_text accept.

On Wayland an app does not know where its window is, so element positions are
taken relative to the window and offset by the window's position from KWin or
Hyprland.

The tree is walked through a tiny Node interface, so tests use a fake tree.
"""
from __future__ import annotations

import itertools
import threading
from collections import OrderedDict

from . import guard

CONTAINER_ROLES = {"filler", "panel", "section", "grouping", "layered pane", "scroll pane", "viewport",
                   "split pane", "redundant object", "unknown", "invalid", "block quote", "form",
                   "internal frame", "tool bar", "landmark", "article", "static"}
TEXTY_ROLES = {"text", "entry", "password text", "paragraph", "heading", "label", "static", "document web",
               "terminal", "editbar", "spin button", "combo box"}
DEFAULT_ACTIONS = ("click", "press", "activate", "jump", "open", "toggle", "select", "expand or contract")


class Node:
    """What the walker needs from an accessible object."""
    name: str = ""
    role: str = ""
    description: str = ""

    def states(self) -> set[str]: ...
    def interfaces(self) -> set[str]: ...
    def children(self) -> list["Node"]: ...
    def extents(self, relative_to_window: bool) -> tuple[int, int, int, int] | None: ...
    def actions(self) -> list[str]: ...
    def do_action(self, i: int) -> bool: ...
    def text(self) -> str: ...
    def value(self) -> str: ...
    def set_text(self, s: str) -> bool: ...
    def focus(self) -> bool: ...
    def pid(self) -> int: ...


# ---- the real thing: gi.repository.Atspi ------------------------------------------

def _atspi():
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi
    except (ImportError, ValueError) as e:
        raise RuntimeError(f"reading apps needs AT-SPI (zypper in python313-gobject typelib-1_0-Atspi-2_0): {e}") \
            from None
    return Atspi


class AtspiNode(Node):
    def __init__(self, acc) -> None:  # noqa: ANN001
        self.acc = acc
        A = _atspi()
        self.A = A
        try:
            self.name = acc.get_name() or ""
        except Exception:  # noqa: BLE001 - apps vanish mid-walk
            self.name = ""
        try:
            self.role = acc.get_role_name() or ""
        except Exception:  # noqa: BLE001
            self.role = ""
        try:
            self.description = acc.get_description() or ""
        except Exception:  # noqa: BLE001
            self.description = ""

    def states(self) -> set[str]:
        try:
            return {s.value_nick for s in self.acc.get_state_set().get_states()}
        except Exception:  # noqa: BLE001
            return set()

    def interfaces(self) -> set[str]:
        try:
            return set(self.acc.get_interfaces())
        except Exception:  # noqa: BLE001
            return set()

    def children(self) -> list[Node]:
        out = []
        try:
            n = self.acc.get_child_count()
        except Exception:  # noqa: BLE001
            return out
        for i in range(min(n, 500)):
            try:
                c = self.acc.get_child_at_index(i)
            except Exception:  # noqa: BLE001
                continue
            if c is not None:
                out.append(AtspiNode(c))
        return out

    def extents(self, relative_to_window: bool):
        A = self.A
        try:
            e = A.Component.get_extents(self.acc, A.CoordType.WINDOW if relative_to_window else A.CoordType.SCREEN)
        except Exception:  # noqa: BLE001
            return None
        if e.width <= 0 or e.height <= 0:
            return None
        return e.x, e.y, e.width, e.height

    def actions(self) -> list[str]:
        A = self.A
        try:
            n = A.Action.get_n_actions(self.acc)
            return [A.Action.get_action_name(self.acc, i) or "" for i in range(n)]
        except Exception:  # noqa: BLE001
            return []

    def do_action(self, i: int) -> bool:
        return bool(self.A.Action.do_action(self.acc, i))

    def text(self) -> str:
        try:
            return self.A.Text.get_text(self.acc, 0, min(self.A.Text.get_character_count(self.acc), 4000)) or ""
        except Exception:  # noqa: BLE001
            return ""

    def value(self) -> str:
        try:
            return f"{self.A.Value.get_current_value(self.acc):g}"
        except Exception:  # noqa: BLE001
            return ""

    def set_text(self, s: str) -> bool:
        try:
            return bool(self.A.EditableText.set_text_contents(self.acc, s))
        except Exception:  # noqa: BLE001
            return False

    def focus(self) -> bool:
        try:
            return bool(self.A.Component.grab_focus(self.acc))
        except Exception:  # noqa: BLE001
            return False

    def pid(self) -> int:
        try:
            return int(self.acc.get_process_id())
        except Exception:  # noqa: BLE001
            return 0


LOCK = threading.RLock()      # libatspi is not thread-safe: one walk/action at a time


def desktop_root() -> Node:
    A = _atspi()
    try:
        A.set_timeout(1500, 15000)   # a hung app must not stall the whole walk
    except Exception:  # noqa: BLE001
        pass
    return AtspiNode(A.get_desktop(0))


# ---- element registry -------------------------------------------------------------

class Registry:
    """element id -> (node, window offset). Bounded; ids stay valid until evicted."""

    def __init__(self, cap: int = 20000) -> None:
        self.items: OrderedDict[str, tuple[Node, tuple[int, int] | None]] = OrderedDict()
        self.counter = itertools.count(1)
        self.cap = cap
        self.lock = threading.Lock()

    def add(self, node: Node, offset) -> str:  # noqa: ANN001
        with self.lock:
            eid = f"e{next(self.counter)}"
            self.items[eid] = (node, offset)
            while len(self.items) > self.cap:
                self.items.popitem(last=False)
            return eid

    def get(self, eid: str) -> tuple[Node, tuple[int, int] | None]:
        with self.lock:
            if eid not in self.items:
                raise LookupError(f"unknown element {eid!r}: call read_ui again (ids from older reads expire)")
            return self.items[eid]


REGISTRY = Registry()


# ---- finding the window ------------------------------------------------------------

def _frames(root: Node) -> list[tuple[Node, Node]]:
    """(application, top-level window) pairs."""
    out = []
    for app in root.children():
        for top in app.children():
            out.append((app, top))
    return out


def find_window(root: Node, spec: str = "", win=None) -> tuple[Node, str]:  # noqa: ANN001
    """The AT-SPI top-level for a window. `win` is a windows.Window when known."""
    pairs = _frames(root)
    if not pairs:
        raise LookupError("no application publishes an accessibility tree. Run `aiws hands setup` "
                          "(turns accessibility on), then restart the app.")
    if win is not None:
        same_pid = [(a, t) for a, t in pairs if win.pid and (a.pid() == win.pid or t.pid() == win.pid)]
        for cands in (same_pid, pairs):
            for a, t in cands:
                if t.name and (t.name == win.title or win.title.startswith(t.name) or t.name in win.title):
                    return t, a.name
            if cands is same_pid and same_pid:
                act = [(a, t) for a, t in same_pid if "active" in t.states()]
                a, t = (act or same_pid)[0]
                return t, a.name
        raise LookupError(f"{win.app} ({win.title!r}) publishes no accessibility tree. Run `aiws hands setup` "
                          "(turns accessibility on) and restart the app, or use screenshot/ocr.")
    s = (spec or "").lower().strip()
    if s in ("", "active", "focused", "current"):
        for a, t in pairs:
            if "active" in t.states():
                return t, a.name
        raise LookupError("no active window found in the accessibility tree")
    for test in (lambda a, t: t.name.lower() == s, lambda a, t: s in t.name.lower(), lambda a, t: s in a.name.lower()):
        for a, t in pairs:
            if test(a, t):
                return t, a.name
    raise LookupError(f"no window matching {spec!r} in the accessibility tree")


# ---- reading --------------------------------------------------------------------------

def _box(node: Node, offset) -> tuple[int, int, int, int] | None:  # noqa: ANN001
    if offset is not None:
        e = node.extents(True)
        if e:
            return e[0] + offset[0], e[1] + offset[1], e[2], e[3]
    return node.extents(False)


def describe(node: Node, eid: str, offset, with_text: bool = True) -> str:  # noqa: ANN001
    st = node.states()
    parts = [f"[{eid}] {node.role or '?'}"]
    if node.name:
        parts.append(repr(node.name[:150]))
    ifs = node.interfaces()
    if with_text and "Text" in ifs and node.role in TEXTY_ROLES:
        t = node.text().strip()
        if t and t != node.name:
            parts.append("text=" + repr(t[:300] + ("…" if len(t) > 300 else "")))
    if "Value" in ifs:
        v = node.value()
        if v:
            parts.append(f"value={v}")
    b = _box(node, offset)
    if b:
        parts.append(f"@{b[0]},{b[1]} {b[2]}x{b[3]}")
    flags = [f for f in ("focused", "checked", "selected", "pressed", "expanded", "editable") if f in st]
    if "enabled" not in st and "sensitive" not in st and node.role not in ("frame", "window"):
        flags.append("disabled")
    if flags:
        parts.append("{" + ",".join(flags) + "}")
    acts = [a for a in node.actions() if a]
    if acts:
        parts.append("actions=" + ",".join(acts[:5]))
    return " ".join(parts)


def _interesting(node: Node) -> bool:
    if node.name or node.actions():
        return True
    ifs = node.interfaces()
    if "EditableText" in ifs or "Value" in ifs:
        return True
    if "Text" in ifs and node.role in TEXTY_ROLES and node.text().strip():
        return True
    return node.role not in CONTAINER_ROLES


def read(top: Node, offset=None, *, max_depth: int = 30, max_nodes: int = 300, query: str = "",  # noqa: ANN001
         visible_only: bool = True) -> str:
    """Compact tree. Unnamed containers are folded away; `query` lists only matches."""
    lines: list[str] = []
    q = query.lower().strip()
    count = 0
    truncated = False

    def walk(node: Node, depth: int, indent: int) -> None:
        nonlocal count, truncated
        if count >= max_nodes:
            truncated = True
            return
        st = node.states()
        if visible_only and depth > 0 and st and "showing" not in st and "visible" not in st:
            return
        show = _interesting(node) or depth == 0
        if q:
            hay = " ".join([node.name, node.role, node.description]).lower()
            show = q in hay
        if show:
            eid = REGISTRY.add(node, offset)
            lines.append("  " * indent + describe(node, eid, offset))
            count += 1
        if depth >= max_depth:
            return
        for c in node.children():
            walk(c, depth + 1, indent + (0 if q else (1 if show else 0)))

    walk(top, 0, 0)
    if truncated:
        lines.append(f"… stopped at {max_nodes} elements. Narrow it with query='…' or raise max_nodes.")
    return "\n".join(lines) or "(nothing matched)"


# ---- acting -----------------------------------------------------------------------------

def click(eid: str, action: str = "") -> str:
    node, offset = REGISTRY.get(eid)
    acts = [a.lower() for a in node.actions()]
    if action:
        if action.lower() not in acts:
            raise ValueError(f"{eid} has no action {action!r}; it has: {', '.join(acts) or 'none'}")
        idx = acts.index(action.lower())
    else:
        idx = next((acts.index(a) for a in DEFAULT_ACTIONS if a in acts), -1)
    if idx >= 0:
        guard.check("input")
        if node.do_action(idx):
            return f"{eid}: did '{acts[idx]}' on {node.role} {node.name!r}"
    b = _box(node, offset)
    if not b:
        raise RuntimeError(f"{eid} has no usable action and no position on screen")
    from . import inputs
    cx, cy = b[0] + b[2] // 2, b[1] + b[3] // 2
    inputs.click(cx, cy, space="screen")
    return f"{eid}: clicked the centre of {node.role} {node.name!r} at screen {cx},{cy}"


def set_text(eid: str, text: str) -> str:
    node, offset = REGISTRY.get(eid)
    guard.check("input")
    if "EditableText" in node.interfaces() and node.set_text(text):
        got = node.text() if "Text" in node.interfaces() else text
        if got == text or not got:
            return f"{eid}: text set ({len(text)} characters)"
    # Fall back to the keyboard: focus, select all, type.
    from . import inputs
    if not node.focus():
        b = _box(node, offset)
        if not b:
            raise RuntimeError(f"{eid} cannot be focused")
        inputs.click(b[0] + b[2] // 2, b[1] + b[3] // 2, space="screen")
    inputs.key("ctrl+a")
    inputs.type_text(text)
    return f"{eid}: focused, selected all and typed {len(text)} characters"

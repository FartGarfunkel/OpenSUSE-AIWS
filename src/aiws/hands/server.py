"""`aiws hands serve`: the AIWS Hands MCP server (stdio).

Every tool runs through `_tool`, which applies the safety rails in guard.py:
the kill switch and settings gates first, then the visible indicator for
anything that touches the screen, input or a browser, and finally one audit
line per call. Blocking work runs in a worker thread so the server keeps
answering (and the kill switch keeps working) while a command runs.
"""
import functools
import signal
import threading
import time

import anyio
from mcp.server.fastmcp import FastMCP, Image
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import browser, guard, inputs, screen, system, ui, windows

INSTRUCTIONS = """\
AIWS Hands gives you the user's own desktop: openSUSE Tumbleweed with KDE Plasma 6 (Wayland) or
Hyprland. You can see the screen, read and operate any app, drive their real browser, and run
commands (as root when needed). The user asked for this and works alongside you.

How to work well:
- Prefer structure over pixels. Web pages: browser_* tools (if a browser has remote control on).
  Apps: read_ui, then click_element / set_text with the element ids it prints. Use screenshot +
  mouse only when those can't reach something; ocr reads text off the screen with positions.
- Coordinates: list_windows/read_ui/ocr give logical screen coordinates (use space='screen').
  The mouse tools default to space='image': pixel positions in your most recent screenshot.
- Before typing or pressing keys, make sure the right window has focus (focus_window, active_window).
- The user sees an "AI is using your desktop" notice and can press Meta+Ctrl+Esc at any time.
  If a tool answers STOPPED, stop at once, don't retry or work around it, and tell the user.
- Every call is logged to ~/.local/state/aiws/hands.log. Don't type passwords or confirm
  payments/deletions the user did not ask for.
"""

mcp = FastMCP("aiws-hands", instructions=INSTRUCTIONS)
IND: guard.Indicator | None = None
_client_name = ""


def _client() -> str:
    global _client_name
    if not _client_name:
        try:
            info = mcp.get_context().session.client_params.clientInfo
            _client_name = info.name
        except Exception:  # noqa: BLE001
            pass
    return _client_name


def _tool(cap: str | None, *, show: bool = False, read_only: bool = False, destructive: bool = False,
          world: bool = False, title: str = "", name: str = ""):
    """cap: None = only the kill switch/enabled gate; '-' = always allowed (status)."""
    def deco(fn):
        tname = name or fn.__name__

        @functools.wraps(fn)
        async def wrapper(**kwargs):
            t0 = time.monotonic()
            ok, note = False, ""
            client = _client()
            if IND is not None and client and not IND.client:
                IND.client = client
            try:
                if cap != "-":
                    guard.check(cap)
                if show and IND is not None:
                    IND.touch(tname)
                result = await anyio.to_thread.run_sync(functools.partial(fn, **kwargs), abandon_on_cancel=True)
                ok = True
                return result
            except guard.Blocked as e:
                note = str(e)
                raise ToolError(note) from None
            except ToolError as e:
                note = str(e)
                raise
            except Exception as e:  # noqa: BLE001 - every failure goes back to the model as text
                note = f"{type(e).__name__}: {e}" if not isinstance(e, (RuntimeError, LookupError, ValueError)) else str(e)
                raise ToolError(note) from None
            finally:
                guard.audit(tname, kwargs, ok, int((time.monotonic() - t0) * 1000), note, client)
        mcp.add_tool(wrapper, name=tname, title=title or None, description=fn.__doc__,
                     annotations=ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive,
                                                 openWorldHint=world),
                     structured_output=False)
        return fn
    return deco


# ---- seeing --------------------------------------------------------------------------

@_tool("screen", show=True, read_only=True, title="Screenshot")
def screenshot(target: str = "screen", region: str = "") -> list:
    """Take a screenshot and return it as an image.

    target: 'screen' (all monitors, default), 'monitor' (the monitor of the focused window),
    'active' (the focused window), or a window id/title from list_windows.
    region: optional 'x,y,width,height' in screen coordinates to capture just that area.
    The reply says how image pixels map to screen coordinates; mouse tools accept pixel
    positions in this image directly.
    """
    img, shot = screen.capture(target, region)
    data, fmt, mapped = screen.encode(img, shot)
    screen.last_shot = mapped
    return [Image(data=data, format=fmt), screen.describe(mapped)]


@_tool("screen", show=True, read_only=True, title="Read text on screen (OCR)")
def ocr(target: str = "screen", region: str = "", lang: str = "") -> str:
    """Read the text on screen with OCR (tesseract). Returns one line per text line:
    '[x,y,w,h] text' with screen coordinates (click the middle with space='screen').

    target/region: as for screenshot. lang: tesseract language(s), e.g. 'eng' or 'deu+eng'.
    Prefer read_ui or browser_read when the app/page exposes its text; OCR is for everything else.
    """
    img, shot = screen.capture(target, region)
    return screen.ocr(img, shot, lang)


@_tool("screen", read_only=True, title="List windows")
def list_windows() -> str:
    """List open windows: id | app | title | pid | x,y WxH (screen coordinates) | desktop | flags.
    Use the id (or part of the title) with focus_window, move_window, read_ui, screenshot, ..."""
    ws = windows.backend().list()
    return "\n".join(w.line() for w in ws) or "(no windows)"


@_tool("screen", read_only=True, title="Active window")
def active_window() -> str:
    """The focused window (same format as list_windows, plus its content area)."""
    w = windows.backend().active()
    if not w:
        return "no window has focus"
    c = w.client
    return w.line() + (f"\ncontent area: {c[0]},{c[1]} {c[2]}x{c[3]}" if c else "")


@_tool("screen", show=True, read_only=True, title="Read an app's UI (accessibility tree)")
def read_ui(window: str = "active", query: str = "", max_nodes: int = 300, max_depth: int = 30,
            visible_only: bool = True) -> str:
    """Read a window's widgets from the accessibility tree: role, name, text/value, position
    (@x,y WxH, screen coordinates), state and actions, each with an id like [e12] for
    click_element and set_text. Works for browsers (page content too), KDE/Qt and GTK apps.

    window: 'active' (default), a window id, or part of its title/app name.
    query: only list elements whose name/role/description contains this text (searches all).
    max_nodes/max_depth: limits. visible_only: skip what is scrolled away or hidden.
    """
    with ui.LOCK:
        root = ui.desktop_root()
        win = None
        try:
            win = windows.resolve(window, windows.backend())
        except (windows.Unsupported, LookupError):
            win = None
        top, app = ui.find_window(root, window, win)
        offset = (win.client[0], win.client[1]) if win and win.client else None
        head = f"{app or '?'} · window {top.name!r}" + (f" · {win.x},{win.y} {win.w}x{win.h}" if win else "")
        return head + "\n" + ui.read(top, offset, max_depth=max_depth, max_nodes=max_nodes, query=query,
                                     visible_only=visible_only)


# ---- acting: windows --------------------------------------------------------------------

@_tool("input", show=True, title="Focus window")
def focus_window(window: str) -> str:
    """Bring a window to the front and give it keyboard focus (id, or part of title/app)."""
    w = windows.resolve(window)
    windows.backend().focus(w.id)
    return f"focused {w.app} {w.title!r}"


@_tool("input", show=True, title="Move window")
def move_window(window: str, x: int, y: int) -> str:
    """Move a window so its top-left corner is at x,y (screen coordinates)."""
    w = windows.resolve(window)
    windows.backend().move(w.id, x, y)
    return f"moved {w.title!r} to {x},{y}"


@_tool("input", show=True, title="Resize window")
def resize_window(window: str, width: int, height: int) -> str:
    """Resize a window (frame size in screen coordinates)."""
    w = windows.resolve(window)
    windows.backend().resize(w.id, width, height)
    return f"resized {w.title!r} to {width}x{height}"


@_tool("input", show=True, destructive=True, title="Close window")
def close_window(window: str) -> str:
    """Ask a window to close (like clicking its X; the app may ask to save first)."""
    w = windows.resolve(window)
    windows.backend().close(w.id)
    return f"asked {w.app} {w.title!r} to close"


# ---- acting: keyboard, mouse, elements -----------------------------------------------------

@_tool("input", show=True, title="Type text")
def type_text(text: str, method: str = "auto") -> str:
    """Type text into the focused window. method: 'auto' (default: keystrokes for plain ASCII,
    paste for anything else), 'type' (keystrokes, US layout), or 'paste' (clipboard + Ctrl+V;
    best for long or non-English text; terminals may need key('ctrl+shift+v') instead).
    Newlines press Enter."""
    return inputs.type_text(text, method)


@_tool("input", show=True, title="Press keys")
def key(keys: str, repeat: int = 1) -> str:
    """Press a key or shortcut in the focused window. Combine with '+', separate a sequence with
    spaces: 'ctrl+c', 'alt+F4', 'super', 'ctrl+shift+t', 'Down Down Enter', 'ctrl+l'."""
    return inputs.key(keys, repeat)


@_tool("input", show=True, title="Move mouse")
def mouse_move(x: float, y: float, space: str = "image") -> str:
    """Move the pointer. space='image' (default): pixel position in your last screenshot;
    space='screen': logical screen coordinates (list_windows, read_ui, ocr)."""
    sx, sy = inputs.move(x, y, space)
    return f"pointer at screen {sx},{sy}"


@_tool("input", show=True, title="Click")
def mouse_click(x: float | None = None, y: float | None = None, button: str = "left", count: int = 1,
                space: str = "image") -> str:
    """Click (count=2 for a double click) at x,y, or where the pointer is if x,y are omitted.
    button: left, right, middle, back, forward. space: as for mouse_move."""
    return inputs.click(x, y, button, count, space)


@_tool("input", show=True, title="Scroll")
def mouse_scroll(direction: str = "down", amount: int = 3, x: float | None = None, y: float | None = None,
                 space: str = "image") -> str:
    """Scroll the wheel: direction up/down/left/right, amount in notches, optionally over x,y."""
    return inputs.scroll(direction, amount, x, y, space)


@_tool("input", show=True, title="Drag")
def mouse_drag(x1: float, y1: float, x2: float, y2: float, button: str = "left", space: str = "image") -> str:
    """Press at x1,y1, move to x2,y2 and release (drag and drop, selecting, sliders)."""
    return inputs.drag(x1, y1, x2, y2, button, space)


@_tool("input", show=True, title="Click a UI element")
def click_element(element_id: str, action: str = "") -> str:
    """Activate an element from read_ui (e.g. 'e12'): uses its accessibility action (press,
    click, jump, toggle, ...) or, if it has none, clicks its centre. action: a specific action
    name from the element's actions= list."""
    with ui.LOCK:
        return ui.click(element_id, action)


@_tool("input", show=True, title="Set an element's text")
def set_text(element_id: str, text: str) -> str:
    """Replace the text of an editable element from read_ui (text field, search box, editor)."""
    with ui.LOCK:
        return ui.set_text(element_id, text)


@_tool("screen", read_only=True, title="Read clipboard")
def clipboard_get(primary: bool = False) -> str:
    """The clipboard's text (primary=True: the middle-click selection)."""
    return inputs.clipboard_get(primary)


@_tool("input", title="Set clipboard")
def clipboard_set(text: str, primary: bool = False) -> str:
    """Put text on the clipboard (primary=True: the middle-click selection)."""
    return inputs.clipboard_set(text, primary)


@_tool("input", show=True, title="Open URL, file or app", name="open")
def open_target(target: str) -> str:
    """Open a URL (default browser), a file or folder (default app), or start an app by its
    desktop id or menu name ('org.kde.dolphin', 'Zen Browser', 'konsole')."""
    return system.open_target(target)


@_tool(None, title="Desktop notification")
def notify(title: str, body: str = "") -> str:
    """Show the user a desktop notification."""
    return system.notify(title, body)


# ---- browser ------------------------------------------------------------------------------

@_tool("browser", show=True, read_only=True, world=True, title="Browser tabs")
def browser_tabs(browser_name: str = "auto") -> str:
    """List tabs of the user's browser (remote control must be on: `aiws hands browser enable
    zen|vivaldi|...`). browser_name: auto, zen, firefox, vivaldi, chrome, chromium, brave.
    The first tab listed is the one in front."""
    c = browser.client(browser_name)
    tabs = c.tabs()
    return "\n".join(f"{i}: [{t['id']}] {t['title']!r} {t['url']}" for i, t in enumerate(tabs)) or "(no tabs)"


@_tool("browser", show=True, read_only=True, world=True, title="Read a web page")
def browser_read(tab: str = "", mode: str = "text", max_chars: int = 20000, offset: int = 0,
                 browser_name: str = "auto") -> str:
    """Read a page. tab: index, id or part of title/URL (default: front tab).
    mode: 'text' (visible text), 'interactive' (links, buttons and fields, each with a CSS
    selector for browser_click/browser_type), or 'html'. Long pages: continue with offset."""
    c = browser.client(browser_name)
    t = browser.pick_tab(c, tab)
    js = {"text": browser.JS_TEXT, "html": browser.JS_HTML, "interactive": browser.JS_INTERACTIVE}.get(mode)
    if not js:
        raise ValueError("mode must be text, interactive or html")
    s = str(c.evaluate(t, js) or "")
    part = s[offset:offset + max_chars]
    more = len(s) - offset - len(part)
    return part + (f"\n…[{more} more characters: offset={offset + len(part)}]" if more > 0 else "")


@_tool("browser", show=True, world=True, title="Navigate")
def browser_navigate(url: str, tab: str = "", new_tab: bool = False, browser_name: str = "auto") -> str:
    """Go to a URL in a tab (default: front tab), or open it in a new tab."""
    c = browser.client(browser_name)
    if new_tab:
        t = c.new_tab(url)
        return f"opened {url} in new tab {t['id']}"
    t = browser.pick_tab(c, tab)
    c.navigate(t, url)
    return f"tab {t['id']}: navigating to {url}"


@_tool("browser", show=True, world=True, title="Run JavaScript in a page")
def browser_eval(script: str, tab: str = "", browser_name: str = "auto") -> str:
    """Run JavaScript in a page and return the result as JSON. script: an expression
    (document.title) or statements that `return` a value; `await` works."""
    c = browser.client(browser_name)
    t = browser.pick_tab(c, tab)
    import json
    return json.dumps(c.evaluate(t, script), ensure_ascii=False)[:50000]


@_tool("browser", show=True, world=True, title="Click in a page")
def browser_click(selector: str, tab: str = "", browser_name: str = "auto") -> str:
    """Click an element by CSS selector (from browser_read mode='interactive', e.g. '[data-aiws="7"]')."""
    c = browser.client(browser_name)
    t = browser.pick_tab(c, tab)
    return str(c.evaluate(t, browser.js_click(selector)))


@_tool("browser", show=True, world=True, title="Type in a page")
def browser_type(selector: str, text: str, submit: bool = False, tab: str = "", browser_name: str = "auto") -> str:
    """Fill a field (input, textarea, contenteditable) by CSS selector; submit=True submits its form."""
    c = browser.client(browser_name)
    t = browser.pick_tab(c, tab)
    return str(c.evaluate(t, browser.js_type(selector, text, submit)))


@_tool("browser", show=True, read_only=True, world=True, title="Screenshot a page")
def browser_screenshot(tab: str = "", browser_name: str = "auto") -> list:
    """Screenshot a tab's visible page (brings the tab to the front). Its pixels are page
    coordinates, not screen ones: take a screenshot before using the mouse tools."""
    c = browser.client(browser_name)
    t = browser.pick_tab(c, tab)
    raw = c.screenshot(t)
    from io import BytesIO
    try:
        from PIL import Image as PILImage
        img = PILImage.open(BytesIO(raw))
        data, fmt, _ = screen.encode(img, screen.Shot(width=img.width, height=img.height))
    except ImportError:
        data, fmt = raw, "png"
    screen.last_shot = screen.Shot(k=0)        # page pixels: not usable as mouse coordinates
    return [Image(data=data, format=fmt), f"tab {t['id']} {t.get('url', '')}"]


# ---- system --------------------------------------------------------------------------------

@_tool(None, destructive=True, world=True, title="Run a command")
def run(command: str, as_root: bool = False, timeout: float = 120, cwd: str = "") -> str:
    """Run a bash command and return exit code, stdout and stderr. as_root=True runs it with
    sudo -n (no prompt). timeout in seconds (max 3600). cwd defaults to the home folder.
    For GUI apps use open() instead (run waits for the command to finish)."""
    return system.run(command, as_root, timeout, cwd)


@_tool(None, read_only=True, title="Read a file")
def read_file(path: str, as_root: bool = False, max_bytes: int = 200000, offset: int = 0) -> str:
    """Read a text file (as_root for files only root can read). Long files: continue with offset."""
    return system.read_file(path, as_root, max_bytes, offset)


@_tool(None, destructive=True, title="Write a file")
def write_file(path: str, content: str, as_root: bool = False, append: bool = False) -> str:
    """Write (or append=True: add to) a text file; as_root for system files like /etc/..."""
    return system.write_file(path, content, as_root, append)


@_tool(None, read_only=True, title="System status")
def system_status() -> str:
    """AIWS snapshot as JSON: hardware, account mode, agents, local models (Ollama), power
    profile, AIWS Core health, pending updates, and whether the AI is in control."""
    return system.system_status()


@_tool(None, title="aiws command")
def aiws(args: str = "status", timeout: float = 900) -> str:
    """Run the AIWS CLI: 'models list', 'models pull qwen3:4b', 'agent list', 'agent install
    codex', 'update -y', 'doctor', 'settings get hands', 'power eco', 'hands status', ..."""
    return system.aiws(args, timeout)


@_tool("-", read_only=True, title="Hands status")
def hands_status() -> str:
    """What AIWS Hands can do right now: switches, kill-switch state, desktop backends,
    browsers with remote control, and which agents have these tools."""
    from .cli import report
    return report()


# ---- run ----------------------------------------------------------------------------------

def _watch_stop() -> None:
    was = guard.stopped()
    while True:
        time.sleep(0.5)
        now = guard.stopped()
        if now and not was:
            guard.cancel_all()
            if IND:
                IND.release()
        was = now


def serve() -> int:
    global IND
    IND = guard.Indicator(client="")

    def on_usr1(_sig, _frm) -> None:  # `aiws hands stop` from another process
        guard.cancel_all()
        if IND:
            threading.Thread(target=IND.release, daemon=True).start()

    signal.signal(signal.SIGUSR1, on_usr1)
    threading.Thread(target=_watch_stop, daemon=True).start()
    try:
        mcp.run("stdio")
    finally:
        IND.shutdown()
    return 0

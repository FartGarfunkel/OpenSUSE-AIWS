"""Real page access in the user's own browser.

Chromium family (Vivaldi, Chrome, Chromium, Brave): Chrome DevTools Protocol.
Firefox family (Zen, Firefox): WebDriver BiDi. Both need the browser started
with --remote-debugging-port; `aiws hands browser enable <name>` adds it to
that browser's launcher (a user-level .desktop override, also for Flatpak),
listening on 127.0.0.1 only.

SECURITY: while enabled, ANY program running as you (or any local user who can
reach 127.0.0.1) can drive that browser with your logins, without asking.
`aiws hands browser disable <name>` removes the override.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .. import paths

APPS = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share")) / "applications"
MARK = "X-AIWS-Remote-Debugging"
MARK_COPY = "X-AIWS-Override"


@dataclass(frozen=True)
class Browser:
    name: str
    kind: str          # "cdp" | "bidi"
    port: int
    desktop_ids: tuple[str, ...]


BROWSERS = {b.name: b for b in (
    Browser("vivaldi", "cdp", 9222, ("vivaldi-stable.desktop", "vivaldi.desktop", "com.vivaldi.Vivaldi.desktop",
                                     "vivaldi-snapshot.desktop")),
    Browser("zen", "bidi", 9223, ("app.zen_browser.zen.desktop", "zen.desktop", "zen-browser.desktop",
                                  "zen_browser.desktop", "io.github.zen_browser.zen.desktop")),
    Browser("chrome", "cdp", 9224, ("google-chrome.desktop", "com.google.Chrome.desktop")),
    Browser("chromium", "cdp", 9225, ("chromium-browser.desktop", "chromium.desktop", "org.chromium.Chromium.desktop")),
    Browser("brave", "cdp", 9226, ("brave-browser.desktop", "com.brave.Browser.desktop")),
    Browser("firefox", "bidi", 9227, ("firefox.desktop", "org.mozilla.firefox.desktop")),
)}


def _get(url: str, method: str = "GET", timeout: float = 3) -> object:
    req = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - 127.0.0.1 only
        raw = r.read()
    return json.loads(raw) if raw.strip() else None


def _ws(url: str):
    try:
        from websockets.sync.client import connect
    except ImportError:
        raise RuntimeError("browser control needs python3-websockets (zypper in python313-websockets)") from None
    return connect(url, max_size=64 * 1024 * 1024, open_timeout=5, close_timeout=2)


# ---- JS helpers shared by both protocols --------------------------------------------

def wrap_js(code: str) -> str:
    """User JS (an expression, or statements that `return`) -> an async IIFE resolving to a JSON string."""
    body = code if re.search(r"(^|[;{}\s])return\b", code) else f"return ({code});"
    return ("(async () => { const __v = await (async () => {\n" + body + "\n})(); "
            "try { return JSON.stringify(__v === undefined ? null : __v); } catch (e) { return JSON.stringify(String(__v)); } })()")


JS_TEXT = "document.title + '\\n' + location.href + '\\n\\n' + (document.body ? document.body.innerText : '')"
JS_HTML = "document.documentElement.outerHTML"
JS_INTERACTIVE = r"""
const out = []; window.__aiwsN = window.__aiwsN || 0;
const sel = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[contenteditable=""],[contenteditable=true],[onclick]';
for (const el of document.querySelectorAll(sel)) {
  const r = el.getBoundingClientRect();
  if (r.width === 0 || r.height === 0) continue;
  const st = getComputedStyle(el); if (st.visibility === 'hidden' || st.display === 'none') continue;
  if (!el.dataset.aiws) el.dataset.aiws = String(++window.__aiwsN);
  const id = el.dataset.aiws;
  const label = (el.getAttribute('aria-label') || el.innerText || el.value || el.placeholder || el.title || el.name || el.alt || '').trim().replace(/\s+/g, ' ').slice(0, 80);
  const kind = el.tagName.toLowerCase() + (el.type ? ':' + el.type : '');
  const vis = r.bottom > 0 && r.top < innerHeight ? '' : ' (off-screen)';
  out.push(`[data-aiws="${id}"] ${kind} "${label}"` + (el.href ? ` -> ${el.href.slice(0, 120)}` : '') + vis);
  if (out.length >= 400) break;
}
return out.join('\n');
"""


def js_click(selector: str) -> str:
    return (f"const el = document.querySelector({json.dumps(selector)}); if (!el) return 'NOT FOUND: ' + "
            f"{json.dumps(selector)}; el.scrollIntoView({{block: 'center'}}); el.focus && el.focus(); el.click(); "
            "return 'clicked ' + el.tagName.toLowerCase() + ' ' + (el.innerText || el.value || '').trim().slice(0, 60);")


def js_type(selector: str, text: str, submit: bool) -> str:
    return (f"const el = document.querySelector({json.dumps(selector)}); if (!el) return 'NOT FOUND: ' + "
            f"{json.dumps(selector)}; const v = {json.dumps(text)}; el.scrollIntoView({{block: 'center'}}); el.focus();\n"
            "if (el.isContentEditable) { document.execCommand('selectAll'); document.execCommand('insertText', false, v); }\n"
            "else { const p = Object.getPrototypeOf(el); const d = Object.getOwnPropertyDescriptor(p, 'value');\n"
            "  if (d && d.set) d.set.call(el, v); else el.value = v;\n"
            "  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }\n"
            + ("if (el.form && el.form.requestSubmit) el.form.requestSubmit(); else { for (const t of ['keydown','keypress','keyup']) "
               "el.dispatchEvent(new KeyboardEvent(t, {key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true})); }\n"
               if submit else "")
            + "return 'typed ' + v.length + ' characters' + " + json.dumps(" and submitted" if submit else "") + ";")


# ---- Chrome DevTools Protocol ----------------------------------------------------------

class CDP:
    kind = "cdp"

    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}"

    def tabs(self) -> list[dict]:
        return [{"id": t["id"], "title": t.get("title", ""), "url": t.get("url", ""),
                 "ws": t.get("webSocketDebuggerUrl", "")}
                for t in (_get(self.base + "/json/list") or []) if t.get("type") == "page"]

    def _call(self, tab: dict, method: str, params: dict | None = None, timeout: float = 30) -> dict:
        if not tab.get("ws"):
            raise RuntimeError("that tab is being inspected by DevTools; close DevTools and retry")
        with _ws(tab["ws"]) as ws:
            ws.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv(timeout=timeout))
                if msg.get("id") == 1:
                    if "error" in msg:
                        raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                    return msg.get("result", {})

    def evaluate(self, tab: dict, code: str, timeout: float = 30) -> object:
        r = self._call(tab, "Runtime.evaluate", {"expression": wrap_js(code), "awaitPromise": True,
                                                 "returnByValue": True, "userGesture": True}, timeout)
        if r.get("exceptionDetails"):
            ex = r["exceptionDetails"]
            raise RuntimeError("JS error: " + (ex.get("exception", {}).get("description") or ex.get("text", "")))
        v = r.get("result", {}).get("value")
        return json.loads(v) if isinstance(v, str) else v

    def navigate(self, tab: dict, url: str) -> None:
        self._call(tab, "Page.navigate", {"url": url})

    def new_tab(self, url: str) -> dict:
        t = _get(self.base + "/json/new?" + urllib.parse.quote(url, safe=":/?&=#%"), method="PUT")
        return {"id": t["id"], "title": t.get("title", ""), "url": t.get("url", url), "ws": t.get("webSocketDebuggerUrl", "")}

    def activate(self, tab: dict) -> None:
        _get(f"{self.base}/json/activate/{tab['id']}")

    def screenshot(self, tab: dict) -> bytes:
        self.activate(tab)
        return base64.b64decode(self._call(tab, "Page.captureScreenshot", {"format": "png"})["data"])


# ---- WebDriver BiDi (Firefox, Zen) -------------------------------------------------------

class BiDi:
    kind = "bidi"

    def __init__(self, port: int) -> None:
        self.url = f"ws://127.0.0.1:{port}/session"

    @contextmanager
    def session(self):
        with _ws(self.url) as ws:
            yield from self._session(ws)

    def _session(self, ws):
        n = [0]

        def cmd(method: str, params: dict | None = None, timeout: float = 30) -> dict:
            n[0] += 1
            ws.send(json.dumps({"id": n[0], "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv(timeout=timeout))
                if msg.get("id") == n[0]:
                    if msg.get("type") == "error":
                        raise RuntimeError(f"{method}: {msg.get('error')}: {msg.get('message', '')}")
                    return msg.get("result", {})
        try:
            try:
                cmd("session.new", {"capabilities": {}})
            except RuntimeError as e:
                raise RuntimeError(f"{e}. Another WebDriver client may be attached; close it or restart the browser.") \
                    from None
            yield cmd
        finally:
            try:
                cmd("session.end", timeout=3)
            except Exception:  # noqa: BLE001
                pass

    def _eval(self, cmd, context: str, code: str, timeout: float = 30) -> object:  # noqa: ANN001
        r = cmd("script.evaluate", {"expression": wrap_js(code), "target": {"context": context},
                                    "awaitPromise": True, "resultOwnership": "none", "userActivation": True}, timeout)
        if r.get("type") == "exception":
            raise RuntimeError("JS error: " + r.get("exceptionDetails", {}).get("text", "exception"))
        v = r.get("result", {}).get("value")
        return json.loads(v) if isinstance(v, str) else v

    def tabs(self) -> list[dict]:
        with self.session() as cmd:
            tree = cmd("browsingContext.getTree", {"maxDepth": 0}).get("contexts", [])
            out = []
            for c in tree:
                info = {"id": c["context"], "url": c.get("url", ""), "title": "", "visible": False}
                try:
                    meta = self._eval(cmd, c["context"], "({t: document.title, v: document.visibilityState === 'visible'})", 5)
                    info["title"], info["visible"] = meta.get("t", ""), bool(meta.get("v"))
                except Exception:  # noqa: BLE001
                    pass
                out.append(info)
            out.sort(key=lambda t: not t["visible"])
            return out

    def evaluate(self, tab: dict, code: str, timeout: float = 30) -> object:
        with self.session() as cmd:
            return self._eval(cmd, tab["id"], code, timeout)

    def navigate(self, tab: dict, url: str) -> None:
        with self.session() as cmd:
            cmd("browsingContext.navigate", {"context": tab["id"], "url": url, "wait": "interactive"}, 60)

    def new_tab(self, url: str) -> dict:
        with self.session() as cmd:
            ctx = cmd("browsingContext.create", {"type": "tab"})["context"]
            cmd("browsingContext.navigate", {"context": ctx, "url": url, "wait": "interactive"}, 60)
            return {"id": ctx, "url": url, "title": ""}

    def activate(self, tab: dict) -> None:
        with self.session() as cmd:
            cmd("browsingContext.activate", {"context": tab["id"]})

    def screenshot(self, tab: dict) -> bytes:
        with self.session() as cmd:
            cmd("browsingContext.activate", {"context": tab["id"]})
            return base64.b64decode(cmd("browsingContext.captureScreenshot", {"context": tab["id"]})["data"])


# ---- picking a browser and a tab ------------------------------------------------------------

def _state() -> dict:
    try:
        return json.loads((paths.STATE / "hands-browsers.json").read_text())
    except (OSError, ValueError):
        return {}


def _save_state(st: dict) -> None:
    paths.STATE.mkdir(parents=True, exist_ok=True)
    (paths.STATE / "hands-browsers.json").write_text(json.dumps(st, indent=1))


def _probe(b: Browser) -> bool:
    try:
        if b.kind == "cdp":
            return "webSocketDebuggerUrl" in (_get(f"http://127.0.0.1:{b.port}/json/version", timeout=1) or {})
        import socket
        with socket.create_connection(("127.0.0.1", b.port), timeout=1):
            return True
    except Exception:  # noqa: BLE001
        return False


def client(name: str = "auto"):
    """A CDP or BiDi client for a running browser that has remote debugging on."""
    name = (name or "auto").lower()
    if name != "auto":
        b = BROWSERS.get(name)
        if not b:
            raise ValueError(f"unknown browser {name!r}; known: {', '.join(BROWSERS)}")
        if not _probe(b):
            raise RuntimeError(f"{name} is not reachable on 127.0.0.1:{b.port}. Ask the user to run "
                               f"`aiws hands browser enable {name}` and restart {name}.")
        return (CDP if b.kind == "cdp" else BiDi)(b.port)
    enabled = list(_state())
    order = enabled + [n for n in BROWSERS if n not in enabled]
    for n in order:
        b = BROWSERS[n]
        if _probe(b):
            return (CDP if b.kind == "cdp" else BiDi)(b.port)
    raise RuntimeError("no browser with remote control is running. Ask the user to run "
                       "`aiws hands browser enable zen` (or vivaldi, chrome, firefox) and restart that browser. "
                       "Meanwhile read_ui and screenshot work on any browser.")


def pick_tab(c, tab: str = "") -> dict:  # noqa: ANN001
    tabs = c.tabs()
    if not tabs:
        raise RuntimeError("the browser has no open tabs")
    if not tab:
        return tabs[0]
    if tab.isdigit() and int(tab) < len(tabs):
        return tabs[int(tab)]
    for t in tabs:
        if t["id"] == tab:
            return t
    s = tab.lower()
    for t in tabs:
        if s in t["title"].lower() or s in t["url"].lower():
            return t
    raise LookupError(f"no tab matches {tab!r}")


# ---- enable / disable (launcher overrides) ------------------------------------------------------

def _app_dirs() -> list[Path]:
    dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    extra = [str(paths.USER_HOME / ".local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    return [Path(d) / "applications" for d in dirs + extra if d]


def find_desktop(b: Browser) -> tuple[Path, Path] | None:
    """(source .desktop, user override path) for an installed browser."""
    for did in b.desktop_ids:
        user = APPS / did
        if user.exists():
            return user, user
        for d in _app_dirs():
            if (d / did).exists():
                return d / did, user
    return None


def flag_for(b: Browser) -> str:
    return f"--remote-debugging-port={b.port}"


def add_flag(exec_line: str, flag: str) -> str:
    """Insert `flag` right after the program (after the app id for `flatpak run`)."""
    if flag in exec_line:
        return exec_line
    spans = [(m.group(0).strip('"'), m.end()) for m in re.finditer(r'"(?:[^"\\]|\\.)*"|\S+', exec_line)]
    if not spans:
        return exec_line
    toks = [t for t, _ in spans]
    i = 0
    if os.path.basename(toks[0]) == "env":
        i = 1
        while i < len(toks) and "=" in toks[i] and not toks[i].startswith("-"):
            i += 1
    if i < len(toks) and os.path.basename(toks[i]) == "flatpak" and "run" in toks[i:]:
        i = toks.index("run", i) + 1
        while i < len(toks) and toks[i].startswith("-"):
            i += 1
    i = min(i, len(toks) - 1)
    end = spans[i][1]
    return exec_line[:end] + " " + flag + exec_line[end:]


def enable(name: str) -> str:
    b = BROWSERS.get(name.lower())
    if not b:
        raise ValueError(f"unknown browser {name!r}; known: {', '.join(BROWSERS)}")
    found = find_desktop(b)
    if not found:
        raise FileNotFoundError(f"{name} does not seem to be installed (looked for {', '.join(b.desktop_ids)})")
    src, dst = found
    text = src.read_text(encoding="utf-8")
    ours = src != dst
    lines = []
    for ln in text.splitlines():
        if ln.startswith("Exec="):
            ln = "Exec=" + add_flag(ln[5:], flag_for(b))
        if ln.startswith((MARK + "=", MARK_COPY + "=")):
            continue
        lines.append(ln)
    # markers go into the main group
    try:
        at = lines.index("[Desktop Entry]") + 1
    except ValueError:
        at = 0
    lines[at:at] = [f"{MARK}={b.port}"] + ([f"{MARK_COPY}=true"] if ours or MARK_COPY + "=true" in text else [])
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    st = _state()
    st[b.name] = {"port": b.port, "kind": b.kind, "desktop": str(dst)}
    _save_state(st)
    return (f"{name}: remote control on 127.0.0.1:{b.port} ({'DevTools' if b.kind == 'cdp' else 'WebDriver BiDi'}) "
            f"via {dst}. Quit {name} completely and start it again from the menu for this to take effect.")


def disable(name: str) -> str:
    b = BROWSERS.get(name.lower())
    if not b:
        raise ValueError(f"unknown browser {name!r}")
    done = []
    for did in b.desktop_ids:
        f = APPS / did
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        if MARK not in text:
            continue
        if f"{MARK_COPY}=true" in text:
            f.unlink()
        else:
            out = []
            for ln in text.splitlines():
                if ln.startswith(MARK + "="):
                    continue
                if ln.startswith("Exec="):
                    ln = ln.replace(" " + flag_for(b), "")
                out.append(ln)
            f.write_text("\n".join(out) + "\n", encoding="utf-8")
        done.append(str(f))
    st = _state()
    st.pop(b.name, None)
    _save_state(st)
    return f"{name}: remote control off ({', '.join(done) or 'nothing to undo'}). Restart {name}."


def status() -> list[dict]:
    st = _state()
    return [{"browser": n, "enabled": n in st, "port": b.port, "protocol": b.kind, "reachable": _probe(b),
             "installed": find_desktop(b) is not None} for n, b in BROWSERS.items()]

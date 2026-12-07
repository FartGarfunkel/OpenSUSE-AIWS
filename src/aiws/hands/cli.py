"""`aiws hands ...`: serve, status, stop/resume (kill switch), setup, register, browser, log."""
from __future__ import annotations

import getpass
import json
import os
import shutil
import subprocess
from pathlib import Path

from .. import desktop, paths, settings, util
from . import guard

USAGE = """aiws hands serve                     MCP server on stdio (agents start this)
aiws hands status [--json]           what works, what is switched off, who has the tools
aiws hands stop                      KILL SWITCH (Meta+Ctrl+Esc): cancel and block until resume
aiws hands resume                    allow AI desktop control again
aiws hands setup                     input daemon, accessibility, agent registration, hotkey
aiws hands register [agent...]       add aiws-hands to agents' MCP config (default: all installed)
aiws hands unregister [agent...]
aiws hands browser enable|disable NAME   remote control for zen, firefox, vivaldi, chrome, chromium, brave
aiws hands browser status
aiws hands log [N]                   last N audit-log entries"""

A11Y_ENV = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "environment.d" / "90-aiws-hands.conf"
TOOL_MODELS = ("qwen3", "qwen2.5", "llama3.1", "llama3.2", "llama3.3", "mistral", "gpt-oss", "granite", "devstral",
               "command-r", "hermes", "functionary", "firefunction", "smollm2", "phi4-mini", "deepseek-v3", "glm4")


# ---- report -------------------------------------------------------------------------

def _tool_capable_models() -> tuple[list[str], list[str]]:
    """(tool-capable, not) among installed Ollama models, from Ollama's own capability list."""
    from .. import models
    try:
        if not models.ollama_up():
            return [], []
        names = [n for n in models.installed() if "embed" not in n][:30]
    except Exception:  # noqa: BLE001
        return [], []
    yes, no = [], []
    for n in names:
        caps = None
        try:
            caps = models._json("POST", "/api/show", {"model": n}, timeout=3).get("capabilities")
        except Exception:  # noqa: BLE001
            pass
        if caps is None:
            ok = any(n.startswith(p) for p in TOOL_MODELS)
        else:
            ok = "tools" in caps
        (yes if ok else no).append(n)
    return yes, no


def checks() -> dict:
    from . import inputs
    de = desktop.current()
    try:
        import gi  # noqa: F401
        gi_ok = True
    except ImportError:
        gi_ok = False
    try:
        import mcp  # noqa: F401
        mcp_ok = True
    except ImportError:
        mcp_ok = False
    atspi = False
    if gi_ok:
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            atspi = True
        except (ImportError, ValueError):
            pass
    sock = inputs.socket_path()
    try:
        from PIL import Image  # noqa: F401
        pil = True
    except ImportError:
        pil = False
    try:
        import websockets  # noqa: F401
        ws = True
    except ImportError:
        ws = False
    shooter = "spectacle" if de == "kde" else "grim"
    return {
        "desktop": de,
        "mcp_sdk": mcp_ok,
        "screenshot": bool(shutil.which(shooter)) and pil,
        "screenshot_tool": shooter,
        "ocr": bool(shutil.which("tesseract")),
        "windows": de in ("kde", "hyprland") and (gi_ok if de == "kde" else bool(shutil.which("hyprctl"))),
        "accessibility": atspi,
        "accessibility_env": A11Y_ENV.exists(),
        "input": bool(shutil.which("ydotool")) and bool(sock),
        "input_socket": sock,
        "clipboard": bool(shutil.which("wl-copy")),
        "browser_lib": ws,
        "root": util.can_sudo_silently(),
    }


def report(as_json: bool = False) -> str:
    from . import browser, register
    st = guard.summary()
    ck = checks()
    reg = register.registered()
    br = browser.status()
    yes, no = _tool_capable_models()
    if as_json:
        return json.dumps({"state": st, "checks": ck, "registered": reg, "browsers": br,
                           "local_models": {"tool_capable": yes, "no_tools": no}})
    on = lambda b: "on " if b else "OFF"  # noqa: E731
    ok = lambda b: "ok " if b else "-- "  # noqa: E731
    L = [f"AIWS Hands: {'STOPPED by the kill switch (aiws hands resume)' if st['stopped'] else ('enabled' if st['enabled'] else 'switched off')}"
         + (f" · AI in control now ({', '.join(st['in_control_by'])})" if st["in_control"] else ""),
         "access:  " + "  ".join(f"{c}={on(v).strip()}" for c, v in st["access"].items())
         + "   (aiws settings set hands.<name> false)",
         f"desktop: {ck['desktop']}",
         f"  {ok(ck['screenshot'])} screenshots ({ck['screenshot_tool']})   {ok(ck['ocr'])} OCR (tesseract)",
         f"  {ok(ck['windows'])} window control   {ok(ck['accessibility'])} accessibility (AT-SPI)"
         + ("" if ck["accessibility_env"] else "  [run `aiws hands setup` to turn it on for all apps]"),
         f"  {ok(ck['input'])} keyboard/mouse (ydotool)" + ("" if ck["input"] else
                                                          "  [run `aiws hands setup` to start the input daemon]"),
         f"  {ok(ck['clipboard'])} clipboard   {ok(ck['root'])} root without a prompt (sudo -n)",
         f"  {ok(ck['mcp_sdk'])} MCP SDK (python3-mcp)",
         "browsers (remote control, 127.0.0.1 only):"]
    for b in br:
        if b["installed"] or b["enabled"]:
            L.append(f"  {b['browser']:9} {'enabled' if b['enabled'] else 'off    '} port {b['port']} "
                     f"{'(running, reachable)' if b['reachable'] else ''}"
                     + ("" if b["enabled"] else f"   aiws hands browser enable {b['browser']}"))
    L.append("agents with these tools: " + (", ".join(a for a, v in reg.items() if v) or "none yet (aiws hands register)"))
    L.append("local models (OpenCode + Ollama) need tool calling:")
    if yes or no:
        if yes:
            L.append("  can use tools: " + ", ".join(yes))
        if no:
            L.append("  no tool support (won't see the tools): " + ", ".join(no))
    else:
        L.append("  none installed; pick a tool-capable one, e.g. aiws models pull qwen3:8b (or llama3.1:8b)")
    L.append(f"audit log: {guard.AUDIT_LOG}   kill switch: Meta+Ctrl+Esc / aiws hands stop")
    return "\n".join(L)


# ---- setup ----------------------------------------------------------------------------

def enable_accessibility() -> list[str]:
    """Make every toolkit publish its AT-SPI tree: env for new sessions + the bus switch now."""
    notes = []
    A11Y_ENV.parent.mkdir(parents=True, exist_ok=True)
    body = ("# AIWS Hands: apps publish their accessibility tree so your AI can read and operate them\n"
            "# (aiws hands setup). Remove this file to turn it off; it costs a little memory per app.\n"
            "QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1\nACCESSIBILITY_ENABLED=1\nGNOME_ACCESSIBILITY=1\n")
    if not A11Y_ENV.exists() or A11Y_ENV.read_text() != body:
        A11Y_ENV.write_text(body)
        notes.append(f"accessibility on for new sessions ({A11Y_ENV})")
    if shutil.which("busctl") and os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        r = subprocess.run(["busctl", "--user", "set-property", "org.a11y.Bus", "/org/a11y/bus", "org.a11y.Status",
                            "IsEnabled", "b", "true"], capture_output=True, text=True, timeout=5)
        if r.returncode == 0:
            notes.append("accessibility bus switched on (apps started from now on publish their UI)")
    for v in ("QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1", "ACCESSIBILITY_ENABLED=1"):
        subprocess.run(["systemctl", "--user", "set-environment", v], capture_output=True, check=False)
    return notes


def flat_pointer_for_ydotool() -> list[str]:
    """KDE: no pointer acceleration on the ydotoold device, so absolute moves land exactly.
    Applied live over KWin's D-Bus and saved in kcminputrc (the device is re-created on restart)."""
    if desktop.current() != "kde" or not shutil.which("busctl"):
        return []

    def prop(path: str, iface: str, name: str) -> str:
        r = subprocess.run(["busctl", "--user", "get-property", "org.kde.KWin", path, iface, name],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""

    names = [n.strip('"') for n in prop("/org/kde/KWin/InputDevice", "org.kde.KWin.InputDeviceManager",
                                        "devicesSysNames").split()[2:]]
    done = []
    for n in names:
        path = f"/org/kde/KWin/InputDevice/{n}"
        dev = "org.kde.KWin.InputDevice"
        name = prop(path, dev, "name")
        if "ydotoold" not in name:
            continue
        subprocess.run(["busctl", "--user", "set-property", "org.kde.KWin", path, dev,
                        "pointerAccelerationProfileFlat", "b", "true"], capture_output=True, timeout=5)
        vendor, product = prop(path, dev, "vendor").split()[-1:], prop(path, dev, "product").split()[-1:]
        w = shutil.which("kwriteconfig6")
        if w and vendor and product:
            subprocess.run([w, "--file", "kcminputrc", "--group", "Libinput", "--group", vendor[0], "--group",
                            product[0], "--group", name.split(" ", 1)[-1].strip('"'), "--key",
                            "PointerAccelerationProfile", "1"], capture_output=True, timeout=5)
        done.append(n)
    return [f"flat pointer acceleration for the ydotoold device ({', '.join(done)})"] if done else []


def start_input_daemon() -> list[str]:
    from . import inputs
    if inputs.socket_path():
        return flat_pointer_for_ydotool()
    user = getpass.getuser()
    if not Path("/usr/lib/systemd/system/aiws-ydotoold@.service").exists():
        return ["input daemon: aiws-ydotoold@.service is not installed (zypper in aiws-hands)"]
    if util.privileged("hands-input-enable", user, check=False) != 0:
        return [f"input daemon: could not start it. Run: sudo systemctl enable --now aiws-ydotoold@{user}.service"]
    import time
    for _ in range(20):
        if inputs.socket_path():
            break
        time.sleep(0.25)
    return [f"input daemon running (aiws-ydotoold@{user}.service)"] + flat_pointer_for_ydotool()


def setup(quiet: bool = False, hotkeys: bool = True) -> int:
    """Per-user setup; also called from `aiws setup`."""
    from . import register
    notes: list[str] = []
    graphical = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
    if settings.get("hands.enabled", True):
        if settings.get("hands.input", True):
            try:
                notes += start_input_daemon()
            except Exception as e:  # noqa: BLE001
                notes.append(f"input daemon: {e}")
        if settings.get("hands.screen", True):
            try:
                notes += enable_accessibility()
            except Exception as e:  # noqa: BLE001
                notes.append(f"accessibility: {e}")
        reg = register.register(quiet=True)
        added = [a for a, m in reg.items() if m.startswith(("added", "already"))]
        notes.append("MCP tools registered with: " + (", ".join(added) or "no agents installed yet"))
    if hotkeys and graphical and settings.get("desktop.hotkeys", True):
        notes += desktop.install_hotkeys()
        notes.append(f"kill switch: {settings.get('desktop.hotkey_hands_stop', 'Meta+Ctrl+Escape')}")
    if not quiet:
        for n in notes:
            util.say(n)
    return 0


# ---- entry ------------------------------------------------------------------------------

def main(args: list[str]) -> int:
    sub = args[0] if args else "status"
    rest = args[1:]
    if sub == "serve":
        try:
            from . import server
        except ImportError as e:
            util.die(f"aiws hands serve needs the MCP SDK ({e}). Install: zypper in python313-mcp")
        return server.serve()
    if sub == "status":
        print(report(as_json="--json" in rest))
        return 0
    if sub == "stop":
        n = guard.stop_everything()
        util.notify("AI stopped", "AIWS Hands: all AI desktop control is cancelled and blocked. "
                    "Run `aiws hands resume` to allow it again.")
        util.say(f"AI desktop control stopped ({n} agent connection{'s' if n != 1 else ''} signalled). "
                 "Resume with: aiws hands resume")
        return 0
    if sub in ("resume", "start"):
        guard.resume()
        util.say("AI desktop control allowed again")
        return 0
    if sub == "setup":
        return setup()
    if sub in ("register", "unregister"):
        res = register_cmd(rest, remove=sub == "unregister")
        return 0 if not any(m.startswith("failed") for m in res.values()) else 1
    if sub == "browser":
        from . import browser
        verb = rest[0] if rest else "status"
        if verb == "status":
            for b in browser.status():
                print(f"{b['browser']:9} installed={b['installed']!s:5} enabled={b['enabled']!s:5} "
                      f"port={b['port']} {b['protocol']:4} reachable={b['reachable']}")
            return 0
        if verb in ("enable", "disable") and len(rest) > 1:
            try:
                msg = (browser.enable if verb == "enable" else browser.disable)(rest[1])
            except (ValueError, FileNotFoundError) as e:
                util.die(str(e))
            util.say(msg)
            if verb == "enable":
                util.warn("While this is on, any program running as you can control this browser "
                          "(your logged-in sites included). Turn it off: aiws hands browser disable " + rest[1])
            return 0
        util.die("aiws hands browser enable|disable NAME | aiws hands browser status")
    if sub == "log":
        n = int(rest[0]) if rest and rest[0].isdigit() else 30
        for e in guard.tail(n):
            import time
            ts = time.strftime("%H:%M:%S", time.localtime(e.get("t", 0)))
            print(f"{ts} {'ok ' if e.get('ok') else 'ERR'} {e.get('client', ''):12} {e.get('tool', ''):18} "
                  f"{json.dumps(e.get('args', {}), ensure_ascii=False)[:120]} {e.get('note', '')[:80]}")
        return 0
    print(USAGE)
    return 0 if sub in ("help", "-h", "--help") else 1


def register_cmd(ids: list[str], remove: bool = False) -> dict[str, str]:
    from . import register
    return register.register(ids or None, remove=remove, only_installed=not ids)

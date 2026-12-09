"""Desktop adapters: the same AIWS features on every desktop Tumbleweed offers.

The installer lets people pick KDE, GNOME, Hyprland, Sway (openSUSEway),
XFCE, LXQt or a basic desktop. AIWS never replaces the desktop; it adds
launchers, global hotkeys and a terminal through each desktop's own
mechanism, so everything stays native and survives desktop updates.
"""
from __future__ import annotations

import html
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

from . import paths, settings, util

APPS = Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share")) / "applications"

# AIWS actions that get a hotkey: settings key -> (id, label, command)
HOTKEYS = {
    "hotkey_agent": ("aiws-agent", "AIWS: Default agent", "aiws agent --window"),
    "hotkey_console": ("aiws-console", "AIWS: Agent console", "aiws console"),
    "hotkey_monitor": ("aiws-monitor", "AIWS: Monitor", "aiws monitor --window"),
    "hotkey_models": ("aiws-models", "AIWS: Local models", "aiws models ui --window"),
    "hotkey_control": ("aiws-control-center", "AIWS: Control Center", "aiws control"),
    "hotkey_look": ("aiws-look", "AIWS: Ask AI about a screen area", "aiws look"),
    "hotkey_ocr": ("aiws-ocr", "AIWS: Copy text from a screen area", "aiws look --ocr"),
    "hotkey_dictate": ("aiws-dictate", "AIWS: Dictation (press, speak, press again)", "aiws dictate"),
    # AIWS Hands kill switch: cancel and block all AI desktop control (aiws hands resume)
    "hotkey_hands_stop": ("aiws-hands-stop", "AIWS: Stop the AI (kill switch)", "aiws hands stop"),
}


# Icons: the AIWS "AI" logo for the AI tools (agents, models, monitor, Control Center),
# the user's chameleon in the AIWS hexagon for plain terminals and system utilities.
AI_ICON = "aiws"
TERMINAL_ICON = "aiws-terminal"


def current() -> str:
    raw = (os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION") or "").lower()
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") or "hyprland" in raw:
        return "hyprland"
    if os.environ.get("SWAYSOCK") or "sway" in raw:
        return "sway"
    for key, name in (("kde", "kde"), ("plasma", "kde"), ("gnome", "gnome"), ("xfce", "xfce"),
                      ("lxqt", "lxqt"), ("icewm", "icewm")):
        if key in raw:
            return name
    return "other"


# ---- terminal ---------------------------------------------------------------

TERMINALS = ["ghostty", "kitty", "konsole", "ptyxis", "gnome-terminal", "xfce4-terminal",
             "qterminal", "foot", "alacritty", "wezterm", "xterm"]
PREFERRED = {"kde": "konsole", "gnome": "ptyxis", "xfce": "xfce4-terminal", "lxqt": "qterminal",
             "sway": "foot", "hyprland": "kitty"}


def terminal() -> str:
    want = settings.get("desktop.terminal", "auto")
    if want and want != "auto" and shutil.which(want):
        return want
    order = TERMINALS
    if shutil.which("kitty"):          # the AIWS terminal (AIWS Shell features live in kitty)
        return "kitty"
    if shutil.which("ghostty"):
        return "ghostty"
    pref = PREFERRED.get(current())
    if pref and shutil.which(pref):
        return pref
    return next((t for t in order if shutil.which(t)), "xterm")


def terminal_argv(argv: list[str], *, cwd: str | None = None, title: str = "AIWS",
                  app_id: str = "aiws") -> list[str]:
    t = terminal()
    cmd = shlex.join(argv)
    cwd = cwd or os.getcwd()
    return {
        "ghostty": ["ghostty", f"--working-directory={cwd}", f"--title={title}", "-e", *argv],
        "kitty": ["kitty", "--class", app_id, "--title", title, "--directory", cwd, *argv],
        "konsole": ["konsole", "--workdir", cwd, "-p", f"tabtitle={title}", "-e", *argv],
        "ptyxis": ["ptyxis", "--new-window", f"--working-directory={cwd}", "-x", cmd],
        "gnome-terminal": ["gnome-terminal", f"--working-directory={cwd}", f"--title={title}", "--", *argv],
        "xfce4-terminal": ["xfce4-terminal", f"--working-directory={cwd}", f"--title={title}", "-x", *argv],
        "qterminal": ["qterminal", "-w", cwd, "-e", cmd],
        "foot": ["foot", "--app-id", app_id, "--title", title, "--working-directory", cwd, *argv],
        "alacritty": ["alacritty", "--class", app_id, "--title", title, "--working-directory", cwd, "-e", *argv],
        "wezterm": ["wezterm", "start", "--class", app_id, "--cwd", cwd, "--", *argv],
    }.get(t, ["xterm", "-T", title, "-e", *argv])


def open_terminal(argv: list[str], *, cwd: str | None = None, title: str = "AIWS",
                  app_id: str = "aiws") -> int:
    full = terminal_argv(argv, cwd=cwd, title=title, app_id=app_id)
    subprocess.Popen(full, cwd=cwd, start_new_session=True, env=util.desktop_env(),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


# ---- .desktop launchers -----------------------------------------------------

def _desktop_entry(name: str, comment: str, exec_: str, icon: str, *, terminal: bool = False,
                   categories: str = "Development;", keywords: str = "") -> str:
    return (
        "[Desktop Entry]\nType=Application\n"
        f"Name={name}\nComment={comment}\nExec={exec_}\nIcon={icon}\n"
        f"Terminal={'true' if terminal else 'false'}\nCategories={categories}\n"
        + (f"Keywords={keywords}\n" if keywords else "")
        + "X-AIWS=true\n"
    )


def write_agent_launcher(agent) -> None:
    APPS.mkdir(parents=True, exist_ok=True)
    (APPS / f"aiws-agent-{agent.id}.desktop").write_text(_desktop_entry(
        agent.name, f"{agent.vendor} coding agent", f"aiws agent --window {agent.id}",
        AI_ICON, keywords=f"ai;agent;{agent.command};",
    ))


def remove_agent_launcher(agent) -> None:
    (APPS / f"aiws-agent-{agent.id}.desktop").unlink(missing_ok=True)


def write_model_launcher(model_id: str) -> None:
    APPS.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^a-z0-9]+", "-", model_id.lower()).strip("-")
    (APPS / f"aiws-model-{safe}.desktop").write_text(_desktop_entry(
        f"{model_id} (local)", "Chat with a local model", f"aiws models run --window {model_id}",
        AI_ICON, keywords="ai;llm;local;ollama;",
    ))


# ---- global hotkeys -----------------------------------------------------------

def _parts(combo: str) -> tuple[list[str], str]:
    bits = [b.strip() for b in combo.split("+") if b.strip()]
    return [b.lower() for b in bits[:-1]], bits[-1]


def _kde(combo: str) -> str:
    return combo  # KDE already uses Meta+Ctrl+Shift+A


def _gnome(combo: str) -> str:
    mods, key = _parts(combo)
    m = {"meta": "<Super>", "super": "<Super>", "ctrl": "<Control>", "control": "<Control>",
         "shift": "<Shift>", "alt": "<Alt>"}
    k = {"`": "grave"}.get(key, key.lower())
    return "".join(m.get(x, "") for x in mods) + k


def _hypr(combo: str) -> str:
    """Hyprland Lua key string: Meta+Ctrl+Shift+A -> "SUPER + CTRL + SHIFT + A"."""
    mods, key = _parts(combo)
    m = {"meta": "SUPER", "super": "SUPER", "ctrl": "CTRL", "control": "CTRL", "shift": "SHIFT", "alt": "ALT"}
    # ` by key position (code:49, as Omarchy does), so it is the key above Tab on any layout
    return " + ".join([m.get(x, x.upper()) for x in mods] + [{"`": "code:49"}.get(key, key.upper())])


HYPR_AIWS = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "hypr" / "aiws"


def _sway(combo: str) -> str:
    mods, key = _parts(combo)
    m = {"meta": "Mod4", "super": "Mod4", "ctrl": "Ctrl", "control": "Ctrl", "shift": "Shift", "alt": "Mod1"}
    return "+".join([m.get(x, x) for x in mods] + [{"`": "grave"}.get(key, key.lower())])


def _xfce(combo: str) -> str:
    mods, key = _parts(combo)
    m = {"meta": "<Super>", "super": "<Super>", "ctrl": "<Primary>", "control": "<Primary>",
         "shift": "<Shift>", "alt": "<Alt>"}
    return "".join(m.get(x, "") for x in mods) + {"`": "grave"}.get(key, key.lower())


def install_hotkeys() -> list[str]:
    """Register AIWS hotkeys with the running desktop. Returns notes for the user."""
    binds = {}
    for key, (aid, label, cmd) in HOTKEYS.items():
        combo = settings.get(f"desktop.{key}", "")
        if combo:
            binds[aid] = (label, cmd, combo)
    de = current()
    notes: list[str] = []
    if de == "kde":
        w = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        APPS.mkdir(parents=True, exist_ok=True)
        for aid, (label, cmd, combo) in binds.items():
            f = APPS / f"{aid}.desktop"
            if not f.exists() or "X-AIWS=true" in f.read_text():
                f.write_text(_desktop_entry(label, label, cmd, AI_ICON) + f"X-KDE-Shortcuts={_kde(combo)}\n")
            if w:
                subprocess.call([w, "--file", "kglobalshortcutsrc", "--group", "services",
                                 "--group", f"{aid}.desktop", "--key", "_launch", _kde(combo)])
        # Push them into the running kglobalaccel too (see keys.KGlobalAccel), so
        # they work now instead of after the next login.
        from . import keys
        kga = keys.KGlobalAccel()
        if kga.ok:
            if shutil.which("kbuildsycoca6"):
                subprocess.call(["kbuildsycoca6"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for aid, (label, cmd, combo) in binds.items():
                if kga.ensure_service(f"{aid}.desktop"):
                    kga.set(f"{aid}.desktop", "_launch", [(keys.qt_key(_kde(combo)), 0, 0, 0)])
        else:
            notes.append("KDE: hotkeys are active after your next login (or System Settings > Shortcuts).")
    elif de == "gnome" and shutil.which("gsettings"):
        base = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
        cur = util.capture(["gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys",
                            "custom-keybindings"]).strip()
        existing = re.findall(r"'([^']+)'", cur)
        for aid, (label, cmd, combo) in binds.items():
            p = f"{base}{aid}/"
            if p not in existing:
                existing.append(p)
            schema = f"org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:{p}"
            for k, v in (("name", label), ("command", cmd), ("binding", _gnome(combo))):
                subprocess.call(["gsettings", "set", schema, k, v])
        subprocess.call(["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys",
                         "custom-keybindings", str(existing)])
    elif de == "hyprland":
        _write_hypr_hotkeys(binds)
    elif de == "sway":
        d = paths.USER_HOME / ".config" / "sway" / "config.d"
        d.mkdir(parents=True, exist_ok=True)
        lines = ["# Managed by AIWS"]
        for aid, (label, cmd, combo) in binds.items():
            lines.append(f"bindsym {_sway(combo)} exec {cmd}")
        lines.append('for_window [app_id="aiws-console"] floating enable, resize set 80 ppt 60 ppt, move position center')
        (d / "50-aiws.conf").write_text("\n".join(lines) + "\n")
        if shutil.which("swaymsg"):
            subprocess.call(["swaymsg", "reload"], stdout=subprocess.DEVNULL)
        notes.append("Sway: make sure your config has `include ~/.config/sway/config.d/*`.")
    elif de == "xfce" and shutil.which("xfconf-query"):
        for aid, (label, cmd, combo) in binds.items():
            subprocess.call(["xfconf-query", "-c", "xfce4-keyboard-shortcuts", "-p",
                             f"/commands/custom/{_xfce(combo)}", "-n", "-t", "string", "-s", cmd])
    else:
        notes.append(f"{de}: no automatic hotkey support yet; launchers are in the app menu.")
    # Changed from Plasma/GNOME/...: keep the AIWS Hyprland session in step too.
    if de != "hyprland" and HYPR_AIWS.is_dir():
        _write_hypr_hotkeys(binds)
    return notes


def _write_hypr_hotkeys(binds: dict) -> None:
    """Hyprland 0.53+ config is Lua. The AIWS Hyprland session loads this file instead
    of its fallback hotkeys (data/hypr/default/bindings/aiws.lua); a plain Hyprland
    session with its own hyprland.lua gets a guarded dofile() line."""
    conf = HYPR_AIWS / "hotkeys.lua"
    conf.parent.mkdir(parents=True, exist_ok=True)
    lines = ["-- Managed by AIWS (aiws desktop hotkeys). Change keys in the Control Center."]
    for aid, (label, cmd, combo) in binds.items():
        chord = json.dumps(_hypr(combo))
        lines.append(f"hl.unbind({chord})")   # an AIWS hotkey wins over any default on that chord
        lines.append(f"hl.bind({chord}, hl.dsp.exec_cmd({json.dumps(cmd)}), "
                     f"{{ description = {json.dumps(label)} }})")
    lines.append('hl.window_rule({ match = { class = "aiws-console" }, float = true, center = true })')
    conf.write_text("\n".join(lines) + "\n")
    main = conf.parent.parent / "hyprland.lua"
    hook = f"pcall(dofile, {json.dumps(str(conf))})  -- AIWS hotkeys"
    if main.exists() and hook not in main.read_text():
        with open(main, "a") as f:
            f.write(f"\n{hook}\n")
    if shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        subprocess.call(["hyprctl", "reload"], stdout=subprocess.DEVNULL)


# ---- waybar (AIWS Hyprland session) ---------------------------------------------

def waybar_status() -> dict:
    """The AIWS module in the Hyprland session's waybar (`aiws desktop waybar`):
    default agent, models Ollama has loaded, and a PASSWORDLESS badge."""
    from . import agents, models, security
    agent = agents.default_id()
    loaded = models.running()          # {} when Ollama is stopped
    nopass = security.is_passwordless()
    esc = html.escape
    parts = [f"󰚩 {esc(agent) if agent else 'no agent'}"]
    if loaded:
        names = list(loaded)
        parts.append(f"󰧑 {esc(names[0])}" + (f" +{len(names) - 1}" if len(names) > 1 else ""))
    if nopass:
        parts.append("<span background='#3d7a14' foreground='#ffffff' weight='bold'> PASSWORDLESS </span>")
    try:   # AIWS Hands: an agent is using the screen/keyboard right now
        from .hands import guard as _hg
        if _hg.summary().get("in_control"):
            parts.append("<span background='#c0392b' foreground='#ffffff' weight='bold'> AI IN CONTROL </span>")
    except Exception:  # noqa: BLE001 - optional package
        pass
    tip = [f"Default agent: {esc(agent) if agent else 'none (aiws agent default <id>)'}"]
    if loaded:
        tip.append("Loaded models:")
        tip += [f"  {esc(n)}  {util.human_bytes(i.get('size', 0))}" for n, i in loaded.items()]
    else:
        tip.append("Loaded models: none")
    tip.append("Passwordless mode: " + ("on (no sudo or lock-screen passwords)" if nopass else "off"))
    tip.append("\nClick: Control Center · Right click: agent console · Middle: monitor")
    classes = ["passwordless"] if nopass else []
    classes.append("models-loaded" if loaded else "idle")
    if not agent:
        classes.append("no-agent")
    return {"text": "  ".join(parts), "tooltip": "\n".join(tip), "class": classes}

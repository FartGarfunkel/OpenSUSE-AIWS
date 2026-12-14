"""aiws: one command for the AI side of OpenSUSE AIWS."""
from __future__ import annotations

import argparse
import json
import shutil
import os
import subprocess
import sys

from . import __version__, agents, desktop, hw, models, paths, security, settings, update, util

G, T, D, B, R = util.GREEN, util.TEAL, util.DIM, util.BOLD, util.RESET


# ---- status -------------------------------------------------------------------

def cmd_status(_a) -> int:
    if getattr(_a, "json", False):
        from . import status
        return status.main_json()
    print(f"{G}{B}OpenSUSE AIWS{R} {D}{__version__}{R}\n")
    print(hw.summary())
    st = security.status()
    print(f"\n{B}Account{R}  {st['user']}  passwordless={'on' if st['passwordless'] else 'off'}"
          f"  autologin={'on' if st['autologin'] else 'off'}  desktop={st['desktop']}")
    d = agents.default_id()
    inst = [a for a in agents.catalog() if a.installed]
    print(f"{B}Agents{R}   default={d or '—'}  installed: {', '.join(a.id for a in inst) or 'none'}")
    if models.ollama_up():
        inst_m, run_m = models.installed(), models.running()
        print(f"{B}Models{R}   Ollama {models.ollama_version()}  {len(inst_m)} installed, "
              f"{len(run_m)} loaded{': ' + ', '.join(run_m) if run_m else ''}")
    else:
        print(f"{B}Models{R}   Ollama {'stopped' if models.ollama_installed() else 'not installed'}"
              f"  (first `aiws models pull` sets it up)")
    best = models.best_for_machine()
    if best:
        print(f"         best fit for this PC: {best.id} ({best.size_gb:.1f} GB)")
    return 0


# ---- agents -------------------------------------------------------------------

AGENT_SUBS = {"usage", "list", "ls", "install", "add", "remove", "rm", "update", "default", "run",
              "instructions", "skills", "local"}


def cmd_agent(a) -> int:
    rest = a.rest
    if not rest or rest[0] not in AGENT_SUBS:
        # `aiws agent [--window] [id] [prompt...]` = launch
        aid = rest[0] if rest else None
        prompt = " ".join(rest[1:]) or None
        return agents.launch(aid, prompt, window=a.window)
    sub, args = rest[0], rest[1:]
    if sub == "usage":
        from . import usage
        return usage.main(args)
    if sub in ("list", "ls"):
        cat = agents.catalog()
        vers = agents.versions(cat)
        d = agents.default_id()
        print(f"{B}{'':2}{'ID':14}{'NAME':22}{'VENDOR':15}{'VERSION':14}{R}")
        for ag in cat:
            star = f"{G}★{R} " if ag.id == d else "  "
            v = vers.get(ag.id)
            ver = f"{G}{v[:13]}{R}" if v else f"{D}not installed{R}"
            print(f"{star}{ag.id:14}{ag.name:22}{ag.vendor:15}{ver}")
        print(f"\n{D}aiws agent install <id> · aiws agent default <id> · aiws agent run [id]{R}")
        return 0
    if sub in ("install", "add"):
        if a.window and args:  # e.g. from the Plasma widget: show progress + sign-in in a terminal
            return desktop.open_terminal(["sh", "-c", 'aiws agent install "$@"; echo; printf "Press Enter to close"; read _',
                                          "sh", *args], title="AIWS: install agent", app_id="aiws-agent")
        return max([agents.install(i) for i in args] or [util.die("which agent? aiws agent list")])
    if sub in ("remove", "rm"):
        return max([agents.remove(i) for i in args] or [1])
    if sub == "update":
        return agents.update(args or None)
    if sub == "default":
        if not args:
            print(agents.default_id() or "(none)")
            return 0
        agents.set_default(args[0])
        return 0
    if sub == "run":
        return agents.launch(args[0] if args else None, " ".join(args[1:]) or None, window=a.window)
    if sub == "instructions":
        agents.link_instructions(args or None)
        if a.edit:
            return subprocess.call([os.environ.get("EDITOR", "nano"), str(paths.AGENTS_MD)])
        return 0
    if sub == "skills":
        agents.link_skills()
        return 0
    if sub == "local":
        return cmd_agent_local(args, a.window)
    return 1


def cmd_agent_local(args: list[str], window: bool) -> int:
    """Open a coding agent on a local model: aiws agent local [model] [agent]."""
    models.ensure_ollama()
    model = args[0] if args else None
    if not model:
        inst = [n for n in models.installed() if "embed" not in n]
        best = models.best_for_machine()
        model = (best.id if best and best.id in inst else (inst[0] if inst else None))
        if not model:
            util.die("no local model yet. Try: aiws models pull " + (best.id if best else "qwen3:4b"))
    harness = args[1] if len(args) > 1 else "opencode"
    models.sync_agents()
    ol_help = util.capture(["ollama", "--help"])
    if " launch" in ol_help and harness in ("claude", "codex", "opencode"):
        argv = ["ollama", "launch", harness, "--model", model]
    elif harness == "opencode":
        ag = agents.get("opencode")
        if not ag.installed:
            agents.install("opencode")
        argv = [agents.get("opencode").path, "--model", f"ollama/{model}"]
    else:
        util.die(f"{harness} on a local model needs `ollama launch` (Ollama ≥0.15); use opencode")
    if window:
        return desktop.open_terminal(argv, title=f"{harness} · {model}", app_id="aiws-agent")
    os.execvp(argv[0], argv)


# ---- models -------------------------------------------------------------------

FIT = {"fits": f"{G}●{R}", "slow": f"{T}◐{R}", "tight": f"{util.YELLOW}●{R}",
       "too-big": f"{util.RED}●{R}", "needs-gpu": f"{D}○{R}"}


def cmd_models(a) -> int:
    sub = a.rest[0] if a.rest else "list"
    args = a.rest[1:]
    if sub in ("list", "ls"):
        sections, rows = models.rows()
        only_installed = "--installed" in args
        mach = hw.machine()
        print(f"{D}{mach.cpu} · {mach.ram_gib:.0f} GiB RAM · accel={mach.accel} · "
              f"budget ≈ {mach.model_budget_gib:.1f} GiB   "
              f"{FIT['fits']} fits {FIT['slow']} fits but slow on CPU {FIT['tight']} tight "
              f"{FIT['too-big']} too big {FIT['needs-gpu']} needs GPU{R}")
        for sec in sections:
            items = [m for m in rows if m.section == sec["id"] and (m.installed or not only_installed)]
            if not items:
                continue
            print(f"\n{T}{B}{sec['title']}{R}")
            for m in items:
                state = f"{G}✔ installed{R}" if m.installed else ""
                if m.running:
                    state = f"{G}▶ running{R}"
                rec = f" {G}★{R}" if m.recommended else ""
                note = f" {D}{m.note}{R}" if m.note else ""
                print(f"  {FIT.get(m.fit, ' ')} {m.id:40} {m.size_gb:6.1f} GB  {m.kind:7} {state}{rec}{note}")
        print(f"\n{D}aiws models pull <id> · aiws models ui · any Ollama tag or hf.co/<user>/<repo> works{R}")
        return 0
    if sub == "ui":
        return _tui("models", a.window)
    if sub == "pull":
        if not args:
            util.die("what to pull? e.g. aiws models pull qwen3:4b")
        if a.window:
            return desktop.open_terminal(["sh", "-c", 'aiws models pull "$@"; echo; printf "Press Enter to close"; read _',
                                          "sh", *args], title="AIWS: get model", app_id="aiws-models")
        for n in args:
            models.pull(n)
            if settings.get("desktop.hotkeys", True):
                desktop.write_model_launcher(n)
        models.sync_agents()
        return 0
    if sub in ("rm", "remove", "delete"):
        for n in args:
            models.delete(n)
            util.say(f"removed {n}")
        models.sync_agents()
        return 0
    if sub == "run":
        if not args:
            util.die("which model? aiws models run qwen3:4b")
        if a.window:
            return desktop.open_terminal(["ollama", "run", args[0]], title=args[0], app_id="aiws-chat")
        return models.run_chat(args[0])
    if sub == "stop":
        for n in args or list(models.running()):
            models.stop(n)
            util.say(f"unloaded {n}")
        return 0
    if sub == "ps":
        for n, info in models.running().items():
            print(f"{n:40} {util.human_bytes(info.get('size', 0)):>10}  vram {util.human_bytes(info.get('size_vram', 0))}")
        return 0
    if sub == "import":
        if not args:
            util.die("aiws models import <file.gguf> [name]")
        name = models.import_gguf(args[0], args[1] if len(args) > 1 else None)
        util.say(f"imported as {name}")
        models.sync_agents()
        return 0
    if sub == "search":
        for r in models.hf_search(" ".join(args)):
            print(f"  {r['id']:60} ↓{r['downloads']:>9,}  aiws models pull {r['pull']}")
        return 0
    if sub == "best":
        b = models.best_for_machine()
        print(b.id if b else "")
        return 0
    if sub == "strata":
        return models.strata(args or ["launch"])
    if sub == "sync":
        models.sync_agents()
        return 0
    util.die(f"unknown: aiws models {sub}")


# ---- the rest -----------------------------------------------------------------

def _tui(which: str, window: bool) -> int:
    if window:
        return desktop.open_terminal(util.aiws_argv("monitor") if which == "monitor" else
                                     util.aiws_argv("models", "ui"), title=f"AIWS {which}", app_id=f"aiws-{which}")
    try:
        if which == "monitor":
            from .tui.monitor import main
        else:
            from .tui.models_ui import main
    except ImportError as e:
        util.die(f"the {which} UI needs python3-textual ({e}). Install: zypper in python313-textual")
    return main() or 0


def cmd_monitor(a) -> int:
    if a.hud:
        os.environ["AIWS_MONITOR_HUD"] = "1"
    if getattr(a, "panel", None):
        os.environ["AIWS_MONITOR_PANEL"] = a.panel
    return _tui("monitor", a.window)


def cmd_update(a) -> int:
    if a.window:
        flags = " ".join(f for f, on in (("--agents-only", a.agents_only), ("--system-only", a.system_only)) if on)
        return desktop.open_terminal(
            ["sh", "-c", f"aiws update {flags}; echo; printf 'Press Enter to close'; read _"],
            title="AIWS Update", app_id="aiws-update")
    if a.check:
        return update.check_and_notify()
    return update.run(do_system=not a.agents_only, do_agents=not a.system_only, yes=a.yes,
                      triggered=a.triggered)


def cmd_security(a) -> int:
    sub = a.rest[0] if a.rest else "status"
    if sub == "status":
        st = security.status()
        if a.json:
            print(json.dumps(st))
        else:
            for k, v in st.items():
                print(f"  {k:24} {v}")
        return 0
    if sub == "password" and len(a.rest) > 1 and a.rest[1] == "set":
        import getpass as _gp
        p1 = _gp.getpass("New password: ")
        if not p1 or p1 != _gp.getpass("Again: "):
            util.die("the passwords are empty or do not match")
        security.set_password(p1)
        util.say("password set")
        return 0
    if sub == "password" and len(a.rest) > 1 and a.rest[1] == "on" and security.has_password() is False:
        util.say("Your account has no password yet: set one first.")
        import getpass as _gp
        p1 = _gp.getpass("New password: ")
        if not p1 or p1 != _gp.getpass("Again: "):
            util.die("the passwords are empty or do not match")
        security.set_password(p1)
    if sub == "password" and len(a.rest) > 1 and a.rest[1] in ("on", "off"):
        # "password off" = passwordless mode on
        security.set_passwordless(a.rest[1] == "off", autologin=not a.keep_login,
                                  lockscreen=not a.keep_login)
        return 0
    util.die("aiws security status | aiws security password on|off|set [--keep-login]")


def cmd_settings(a) -> int:
    sub = a.rest[0] if a.rest else "list"
    if sub == "list":
        print(json.dumps(settings.load(), indent=2))
    elif sub == "get" and len(a.rest) > 1:
        v = settings.get(a.rest[1])
        print(json.dumps(v) if not isinstance(v, str) else v)
    elif sub == "set" and len(a.rest) > 2:
        settings.set(a.rest[1], " ".join(a.rest[2:]), raw=True)
    elif sub == "reset" and len(a.rest) > 1:
        settings.reset(a.rest[1])
    elif sub == "edit":
        paths.CONFIG.mkdir(parents=True, exist_ok=True)
        if not paths.USER_SETTINGS.exists():
            settings.save_user({})
        return subprocess.call([os.environ.get("EDITOR", "nano"), str(paths.USER_SETTINGS)])
    else:
        util.die("aiws settings list|get KEY|set KEY VALUE|reset KEY|edit")
    return 0


def cmd_control(_a) -> int:
    try:
        from .gui.control_center import main
    except ImportError as e:
        util.die(f"Control Center needs python3-PySide6 ({e}). Install: zypper in python313-pyside6")
    return main()


def cmd_console(_a) -> int:
    """Drop-down style agent console: default agent in its own terminal window."""
    if desktop.current() == "kde":          # yakuake (or a pinned kitty), toggled
        from . import keys
        return keys.console()
    if desktop.current() == "hyprland" and _hypr_console_toggle():
        return 0
    argv = agents.command_line(None)
    from . import shared
    if shared.enabled():          # the same console (and running agent) on both desktops
        import shlex
        login = os.environ.get("SHELL") or "/bin/bash"
        argv = shlex.split(shared.command("console", f"{shlex.join(argv)}; exec {shlex.quote(login)} -l"))
    return desktop.open_terminal(argv, cwd=agents._start_dir(), title="AIWS Console", app_id="aiws-console")


def _hypr_console_toggle() -> bool:
    """Omarchy's Quake console on Hyprland: the AIWS console lives on the special
    workspace qconsole (windows.lua); with one running, the key shows / hides it.
    False = none yet, so the caller starts one (the rule puts it there, shown)."""
    try:
        out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=5).stdout
        running = any(c.get("class") == "aiws-console" for c in json.loads(out or "[]"))
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    if running:
        subprocess.call(["hyprctl", "dispatch", 'hl.dsp.workspace.toggle_special("qconsole")'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return running


def cmd_desktop(a) -> int:
    sub = a.rest[0] if a.rest else "info"
    if sub == "hotkeys":
        for n in desktop.install_hotkeys():
            util.say(n)
        util.say(f"hotkeys registered for {desktop.current()}")
    elif sub == "waybar":  # the AIWS module in the Hyprland session's waybar
        print(json.dumps(desktop.waybar_status()))
    elif sub in ("style", "topbar", "desktops"):   # Omarchy-style options for KDE Plasma
        from . import plasma
        arg = a.rest[1] if len(a.rest) > 1 else ""
        if desktop.current() != "kde":
            util.die("these are options for KDE Plasma (the Hyprland desktop is Omarchy's own)")
        if sub == "style" and arg in ("omarchy", "opensuse"):
            notes = plasma.omarchy_style(arg == "omarchy")
        elif sub == "topbar" and arg in ("on", "off"):
            notes = plasma.omarchy_bar(arg == "on")
        elif sub == "desktops" and arg in plasma.DESKTOP_STYLES:
            notes = plasma.desktops_style(arg)
        else:
            util.die("aiws desktop style omarchy|opensuse  ·  aiws desktop topbar on|off"
                     "  ·  aiws desktop desktops boxes|dots|numbers|pager")
        for n in notes:
            util.say(n)
    else:
        print(f"desktop={desktop.current()} terminal={desktop.terminal()}")
    return 0


def cmd_doctor(a) -> int:
    from . import doctor
    crash = getattr(a, "crash", None)
    if a.agent:
        return doctor.run("agent", window=a.window, crash=crash)
    if a.local is not None:
        return doctor.run("local", model=a.local or None, crash=crash)
    if a.window:  # the report in a terminal (Plasma widget's Doctor button)
        return desktop.open_terminal(["sh", "-c", "aiws doctor | less -R"], title="AIWS Doctor", app_id="aiws-doctor")
    return doctor.run("print", crash=crash)


def cmd_core(a) -> int:
    from . import doctor
    sub = a.rest[0] if a.rest else "status"
    if sub == "status":
        return doctor.status()
    if sub == "watch":
        return doctor.watch()
    if sub == "events":
        for e in doctor.core_events(100):
            print(json.dumps(e))
        return 0
    util.die("aiws core status|watch|events")


def cmd_theme(a) -> int:
    from . import theme
    sub = a.rest[0] if a.rest else "apply"
    if sub == "apply":
        for item in theme.apply(a.rest[1:] or None):
            util.say(item)
        return 0
    if sub == "wallpaper":
        p = theme.make_wallpaper(theme.palette())
        print(p)
        return 0
    if sub == "glass":
        from . import glass
        arg = a.rest[1] if len(a.rest) > 1 else "status"
        if arg == "toggle":
            arg = "off" if glass.plasma_enabled() else "on"
        if arg in ("on", "off"):
            for item in glass.set_glass(arg == "on"):
                util.say(item)
            return 0
        print(f"glass: {'on' if glass.plasma_enabled() else 'off'} (title bars {glass.frame_opacity():.0%}, "
              f"terminals {glass.terminal_opacity():.0%})")
        return 0
    if sub == "list":
        cur = __import__("aiws.settings", fromlist=["get"]).get("theme.name", "aiws-geeko")
        for t in theme.themes():
            print(f"{'●' if t['id'] == cur else '○'} {t['id']:28} {t['name']}{'  (light)' if t['mode'] == 'light' else ''}")
        return 0
    if sub == "set" and len(a.rest) > 1:
        tid = a.rest[1] if a.rest[1].startswith(("aiws-", "omarchy-")) else f"omarchy-{a.rest[1]}"
        for item in theme.set_theme(tid):
            util.say(item)
        return 0
    if sub == "pick":
        return theme.pick()
    if sub == "icons":           # the AIWS icons (KDE Store), when the first login was offline
        for item in theme.fetch_store_icons():
            util.say(item)
        return 0
    util.die("aiws theme list | set NAME | pick | apply [wallpaper|desktop|terminals|btop|editors|agents|hyprland]"
             " | wallpaper | glass on|off|toggle | icons")


def cmd_desk(a) -> int:
    from . import desk
    sub = a.rest[0] if a.rest else "start"
    return {"start": desk.start, "stop": desk.stop,
            "restart": desk.restart, "reset": desk.reset, "place": desk.place,
            "fresh": lambda: desk.fresh(yes="--yes" in a.rest),
            "on": lambda: desk.enable(True), "off": lambda: desk.enable(False),
            "logout-watch": desk.logout_watch}.get(
        sub, lambda: util.die("aiws desk start|stop|restart|reset|place|fresh|on|off"))()


def cmd_power(a) -> int:
    from . import power
    if not power.available():
        util.die("power-profiles-daemon is not installed")
    if not a.rest:
        cur = power.get()
        for p in power.profiles():
            print(f"{'*' if p == cur else ' '} {p}")
        return 0
    if power.set(a.rest[0]):
        util.say(f"power profile: {power.get()}")
        return 0
    util.die(f"could not set '{a.rest[0]}' (choices: max, balanced, eco)")


def cmd_perf(a) -> int:
    """AI Performance mode: everything at full speed for local AI, or back to normal."""
    from . import perfmode
    rest = [x for x in a.rest if x != "--json"]
    as_json = "--json" in a.rest
    sub = rest[0] if rest else "status"
    if sub == "toggle":
        sub = "off" if perfmode.is_on() else "on"
    if sub in ("on", "off"):
        on = sub == "on"
        graphical = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
        if util.privileged("perf-mode", sub, gui=graphical and not sys.stdin.isatty(), check=False) != 0:
            util.die("could not switch AI Performance mode (see the message above)")
        # per-user part: the file indexer competes for disk and CPU
        if shutil.which("balooctl6"):
            subprocess.call(["balooctl6", "suspend" if on else "resume"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        st = perfmode.status()
        if not as_json:
            util.say("AI Performance mode ON" if on else "AI Performance mode OFF: normal settings")
            for n in st["notes"]:
                print(f"  · {n}")
        util.notify("AI Performance mode " + ("ON" if on else "OFF"),
                    "Full speed for local AI. Memory limits stay on." if on else "Back to normal settings.",
                    icon="power-profile-performance-symbolic" if on else "power-profile-balanced-symbolic")
    elif sub != "status":
        util.die("aiws perf [on|off|toggle|status] [--json]")
    st = perfmode.status()
    if as_json:
        print(json.dumps(st))
    elif sub == "status":
        print(f"AI Performance mode: {'ON' if st['on'] else 'off'}")
        for n in st["notes"]:
            print(f"  · {n}")
    return 0


def cmd_apps(a) -> int:
    from . import apps
    rest = [x for x in a.rest if x != "--json"]
    return apps.cli(rest, as_json=a.json or "--json" in a.rest)


def _login_tasks() -> None:
    """Every login: app integration (ArtCraft tray, Kickoff favourites, default
    browser) and the agents.preinstall retry. Never blocks setup on errors."""
    _notifications_router()
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
        try:
            from . import welcome
            if welcome.should_autostart():     # off by default (welcome.on_first_login)
                subprocess.Popen(["aiws", "welcome"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:  # noqa: BLE001
            util.warn(f"welcome: {e}")
        try:
            from . import glass
            for item in glass.sync():
                util.say(f"glass: {item}")
        except Exception as e:  # noqa: BLE001 - the look must never block a login
            util.warn(f"glass: {e}")
    try:
        from . import session
        session.login_done()           # a desktop switch logged straight in: back to normal
    except Exception as e:  # noqa: BLE001
        util.warn(f"session: {e}")
    try:
        from . import workstick              # an install stick with your AIWS work: restore it (once)
        if not workstick.DONE.exists() and subprocess.run(
                ["lsblk", "-no", "LABEL"], capture_output=True, text=True, timeout=5).stdout.split().count(workstick.LABEL):
            subprocess.Popen(["aiws", "work", "restore", "--auto"], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # noqa: BLE001
        util.warn(f"work: {e}")
    try:
        from . import phone
        for n in phone.ensure_watch_service():
            util.say(n)
    except Exception as e:  # noqa: BLE001
        util.warn(f"phone: {e}")
    if desktop.current() == "kde":
        try:
            from . import theme
            if theme.store_icons_pending():     # first login was offline: fetch them now, in the background
                subprocess.Popen(["aiws", "theme", "icons"], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:  # noqa: BLE001
            util.warn(f"icons: {e}")
        try:
            from . import plasma
            for n in plasma.ensure_session_widget() + plasma.ensure_desktops_widget():
                util.say(f"plasma: {n}")
        except Exception as e:  # noqa: BLE001
            util.warn(f"plasma: {e}")
    try:
        # cheap and idempotent: AIWS updates reach existing accounts without `aiws theme apply`
        from . import theme
        theme._terminal_icons()
        theme.apply_agents(theme.palette())
        theme.apply_omarchy_apps(theme.palette())
        from . import wave
        wave.apply_theme(theme.palette())
        from . import omarchy_apps
        omarchy_apps.hyprland_defaults()
        if desktop.current() == "hyprland":
            # new Waybar pieces reach your own copy of its config (each once)
            if theme._waybar_session_button() | theme._waybar_minimized():
                subprocess.call(["pkill", "-SIGUSR2", "-u", str(os.getuid()), "-x", "waybar"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if theme._hypridle_screensaver() and subprocess.call(
                    ["pkill", "-u", str(os.getuid()), "-x", "hypridle"], stdout=subprocess.DEVNULL) == 0:
                subprocess.Popen(["hypridle", "-c", str(theme.HYPR_AIWS / "hypridle.conf")],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception as e:  # noqa: BLE001
        util.warn(f"theme: {e}")
    from . import apps
    try:
        apps.user_login()
    except Exception as e:  # noqa: BLE001
        util.warn(f"apps: {e}")
    try:
        agents.preinstall_pending()
    except Exception as e:  # noqa: BLE001
        util.warn(f"agents: {e}")


def _notifications_router() -> None:
    """Make D-Bus start the notification daemon that fits the session (Plasma's
    in Plasma, mako in Hyprland) instead of whichever activation file it read
    first (mako's: notifications that never closed in Plasma)."""
    from pathlib import Path
    src = paths.DATA / "dbus" / "org.freedesktop.Notifications.service"
    if not src.is_file() or not Path("/usr/libexec/aiws/aiws-notifications").exists():
        return
    home = Path(os.environ.get("XDG_DATA_HOME") or paths.USER_HOME / ".local" / "share")
    dst = home / "dbus-1" / "services" / "org.freedesktop.Notifications.service"
    try:
        if dst.is_file() and dst.read_bytes() == src.read_bytes():
            return
        if dst.exists() and "AIWS" not in dst.read_text(errors="replace"):
            return                      # the user's own override wins
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        subprocess.call(["busctl", "--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus",
                         "org.freedesktop.DBus", "ReloadConfig"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        util.warn(f"notifications: {e}")


def _hands_setup() -> None:
    """AIWS Hands (aiws-hands package): input daemon, accessibility, MCP registration
    with every installed agent. Hotkeys (incl. the kill switch) come from install_hotkeys."""
    try:
        from .hands import cli as hands_cli
    except ImportError:
        return
    try:
        hands_cli.setup(hotkeys=False)
    except Exception as e:  # noqa: BLE001 - never block setup
        util.warn(f"hands: {e}")


def cmd_hands(a) -> int:
    try:
        from .hands import cli as hands_cli
    except ImportError as e:
        util.die(f"AIWS Hands is not installed ({e}). Install: zypper in aiws-hands")
    return hands_cli.main(a.rest)


def cmd_setup(a) -> int:
    """First-run per-user setup (also run by the installer for each user)."""
    paths.ensure_user_dirs()
    marker = paths.STATE / "setup-done"
    if a.once and marker.exists():
        _login_tasks()
        return 0
    marker.touch()
    agents.link_instructions(quiet=True)
    agents.link_skills(quiet=True)
    graphical = bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))
    if settings.get("desktop.hotkeys", True) and graphical:
        for n in desktop.install_hotkeys():
            util.say(n)
    if graphical and settings.get("theme.apply_on_setup", True):
        from . import theme
        try:
            for item in theme.apply():
                util.say(f"theme: {item}")
        except Exception as e:  # noqa: BLE001 - theming must never block setup
            util.warn(f"theme: {e}")
    if graphical and desktop.current() == "kde" and settings.get("keys.omarchy", True):
        from . import keys
        try:
            for item in keys.apply(with_hotkeys=False):
                util.say(f"keys: {item}")
        except Exception as e:  # noqa: BLE001 - shortcuts must never block setup
            util.warn(f"keys: {e}")
    if graphical and security.is_passwordless():
        # first boot turned passwordless mode on as root; the lock screen is per
        # user: no automatic locking (Meta+L still locks, unlock is a click)
        security.set_lockscreen(False)
        util.say("passwordless: screen does not lock by itself")
    if graphical and settings.get("desktop.desk", True):
        from . import desk
        desk.enable(True)
    if subprocess.call(["systemctl", "--user", "enable", "--now", "aiws-agents-update.timer",
                        "aiws-update-check.timer"], stderr=subprocess.DEVNULL) != 0:
        util.warn("could not enable the AIWS user timers (are the unit files installed?)")
    if graphical and desktop.current() == "kde":
        from . import plasma
        for note in plasma.ensure_panel():
            util.say(f"plasma: {note}")
    _hands_setup()
    _login_tasks()
    util.say("AIWS user setup done. Next: aiws agent list · aiws models list · aiws control")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aiws", description="OpenSUSE AIWS: agents, local models, updates, security.")
    p.add_argument("--version", action="version", version=f"aiws {__version__}")
    sp = p.add_subparsers(dest="cmd")

    def sub(name, fn, help_, *aliases):
        s = sp.add_parser(name, help=help_, aliases=list(aliases))
        s.set_defaults(fn=fn)
        return s

    s = sub("status", cmd_status, "machine, agents, models, account at a glance", "st")
    s.add_argument("--json", action="store_true", help="one JSON snapshot (used by the Plasma widget)")
    sub("hw", lambda a: print(hw.summary()) or 0, "hardware and what it can run")
    s = sub("agent", cmd_agent, "coding agents: list|install|remove|update|default|run|instructions|skills|local", "agents")
    s.add_argument("--window", "-w", action="store_true", help="open in a new terminal window")
    s.add_argument("--edit", action="store_true", help="with 'instructions': open AGENTS.md in $EDITOR")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("apps", cmd_apps, "default apps: list|status|install|remove|update [--json]", "app")
    s.add_argument("--json", action="store_true", help="machine-readable output (list/status)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("models", cmd_models, "local models: list|ui|pull|rm|run|stop|ps|import|search|best|strata", "model", "m")
    s.add_argument("--window", "-w", action="store_true")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("update", cmd_update, "update Tumbleweed + agents + models (alias: up)", "up")
    s.add_argument("-y", "--yes", action="store_true", help="non-interactive zypper dup")
    s.add_argument("--agents-only", action="store_true")
    s.add_argument("--system-only", action="store_true")
    s.add_argument("--check", action="store_true", help="count pending system updates and notify")
    s.add_argument("--window", "-w", action="store_true", help="run in a new terminal window")
    s.add_argument("--triggered", action="store_true", help=argparse.SUPPRESS)
    s = sub("security", cmd_security, "passwordless mode: status | password on|off", "account")
    s.add_argument("--keep-login", action="store_true", help="don't touch autologin / lock screen")
    s.add_argument("--json", action="store_true")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("settings", cmd_settings, "list|get|set|reset|edit settings", "config")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("monitor", cmd_monitor, "live system + AI monitor", "top")
    s.add_argument("--window", "-w", action="store_true")
    s.add_argument("--hud", action="store_true", help="narrow sidebar layout")
    s.add_argument("--panel", choices=["cpu", "gpu", "mem", "ai", "core"], help="one desk panel only")
    sub("control", cmd_control, "open the AIWS Control Center (settings app)", "settings-gui", "cc")
    sub("console", cmd_console, "open the agent console window")
    s = sub("keys", lambda a: __import__("aiws.keys", fromlist=["main"]).main(a.rest),
            "Omarchy keybindings on KDE: apply | list | reset | show")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("desktop", cmd_desktop, "desktop integration: info | hotkeys | waybar")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("doctor", cmd_doctor, "diagnose problems: report | --agent | --local [model]")
    s.add_argument("--agent", action="store_true", help="hand the report to your default agent")
    s.add_argument("--local", nargs="?", const="", default=None, metavar="MODEL", help="offline summary by a local model")
    s.add_argument("--window", "-w", action="store_true")
    s.add_argument("--crash", metavar="PID|PROGRAM", help="diagnose one crash (from a crash notification)")
    s = sub("core", cmd_core, "AIWS Core (self-healing): status | watch | events")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("theme", cmd_theme, "AIWS Geeko theme: apply [targets] | wallpaper | glass on|off")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("desk", cmd_desk, "the AIWS Workstation desk: start|stop|restart|reset|place|fresh|on|off")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("power", cmd_power, "power profile: max|balanced|eco (no arg: list)")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("look", lambda a: __import__("aiws.look", fromlist=["main"]).main((["--ocr"] if a.ocr else []) + a.image),
            "ask AI about a screen area (--ocr: copy its text) [IMAGE]")
    s.add_argument("--ocr", action="store_true", help="only copy the text of the area to the clipboard")
    s.add_argument("image", nargs="*", help="an image file instead of selecting an area")
    s = sub("dictate", lambda a: __import__("aiws.dictate", fromlist=["main"]).main(
        [x for x, on in (("--cancel", a.cancel), ("--model", a.model), ("--start", a.start), ("--stop", a.stop)) if on]),
            "push-to-talk dictation, offline: press, speak, press again (Meta+Shift+D)")
    s.add_argument("--cancel", action="store_true", help="stop listening, type nothing")
    s.add_argument("--model", action="store_true", help="download the speech model now")
    s.add_argument("--start", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--stop", action="store_true", help=argparse.SUPPRESS)
    sub("welcome", lambda a: __import__("aiws.welcome", fromlist=["main"]).main(),
        "the welcome tour (keys, agent sign-in, local AI, AI Hands)")
    s = sub("term-attach", lambda a: __import__("aiws.shared", fromlist=["attach"]).attach(a.name, a.command),
            "(internal) show a terminal shared live between the two desktops")
    s.add_argument("name")
    s.add_argument("command")
    s = sub("session", lambda a: __import__("aiws.session", fromlist=["main"]).main(a.rest),
            "switch desktop: KDE Plasma, AIWS Retro, AIWS Hyprland: status | switch [plasma|retro|hyprland]")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("retro", lambda a: __import__("aiws.retro", fromlist=["main"]).main(a.rest + (["--json"] if a.json else [])),
            "AIWS Retro, the 80s/90s workstation desktop: status | on | off | color | crt")
    s.add_argument("--json", action="store_true", help="status as JSON")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("screensaver", lambda a: __import__("aiws.screensaver", fromlist=["main"]).main(a.rest),
            "the screensaver: status | on | off | MINUTES | screens all|primary | videos on|off | preview",
            "saver")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("plugins", lambda a: __import__("aiws.plugins", fromlist=["main"]).main(a.rest),
            "Omarchy plugins on every desktop (OmaStats, AI Usage...): list | search | add | on | off | remove",
            "plugin")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("game", lambda a: __import__("aiws.gaming", fromlist=["main"]).main(a.rest + (["--json"] if a.json else [])),
            "gaming, SteamOS style: status | mode (Steam Game Mode) | desktop | driver (NVIDIA)", "gaming")
    s.add_argument("--json", action="store_true", help="status as JSON")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("phone", lambda a: __import__("aiws.phone", fromlist=["main"]).main(a.rest + (["--json"] if a.json else [])),
            "your phone: status (KDE Connect) | messages (Google Messages, RCS) | firewall")
    s.add_argument("--json", action="store_true", help="status as JSON")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("work", lambda a: __import__("aiws.workstick", fromlist=["main"]).main(a.rest),
            "your AIWS work from the install stick (AIWS-WORK partition): status | restore")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("backup", lambda a: __import__("aiws.backup", fromlist=["main"]).main(a.rest),
            "home folder backups (off by default): on PATH | off | now | status | list | restore")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("wallet", lambda a: __import__("aiws.wallet", fromlist=["main"]).main(a.rest),
            "KDE wallet without a password in passwordless mode: status | ensure")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s = sub("files", lambda a: __import__("aiws.look", fromlist=["files_main"]).files_main(a.action, a.files),
            "Dolphin's Ask AI menu: summarize|explain|agent FILE...")
    s.add_argument("action", choices=["summarize", "explain", "agent"])
    s.add_argument("files", nargs="+")
    s = sub("perf", cmd_perf, "AI Performance mode: on|off|toggle|status [--json]", "performance")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    sub("banner", lambda a: __import__("aiws.banner", fromlist=["main"]).main(), "the desktop-shell greeting")
    s = sub("setup", cmd_setup, "per-user first-run setup")
    s.add_argument("--once", action="store_true", help="skip if it already ran for this user")
    s = sub("hands", cmd_hands, "AI desktop control (MCP): status|stop|resume|setup|register|browser|log|serve")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    # AIWS Shell (Wave's ideas in kitty + fish): ai, view, edit, ws, ssh, shell
    from . import ai, connections, shell, view, workspaces
    for mod in (ai, view, workspaces, connections, shell):
        mod.register(sp)

    a = p.parse_args(argv)
    # `aiws models run --window ID`: REMAINDER swallows flags after the verb
    if hasattr(a, "window") and isinstance(getattr(a, "rest", None), list) and "--window" in a.rest:
        a.rest = [x for x in a.rest if x != "--window"]
        a.window = True
    if not getattr(a, "fn", None):
        return cmd_status(a)
    try:
        return a.fn(a) or 0
    except KeyboardInterrupt:
        print()
        return 130

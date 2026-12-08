"""`aiws shell`: the AIWS Shell (fish by default) and its small helpers.

    aiws shell                 what's set up: login shell, fish integration, kitty remote control
    aiws shell fish|bash       make it your login shell (via the audited root helper)
    aiws shell completions     print the fish completions (data/shell/completions/aiws.fish)
    aiws shell prompt-refresh  rewrite the prompt cache (the fish prompt runs this in the background)

The fish right prompt shows a ● while a local model is loaded (and the default agent's
name with `aiws settings set shell.prompt_agent true`). It only *reads* ~/.cache/aiws/prompt (one line: agent<TAB>loaded);
this module and `aiws status --json` write it, so the prompt never waits for
the network.
"""
from __future__ import annotations

import argparse
import json
import os
import pwd
import shutil
import sys
from pathlib import Path

from . import paths, util

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", paths.USER_HOME / ".cache")) / "aiws"
PROMPT_CACHE = CACHE_DIR / "prompt"
SHELLS = {"fish": ("/usr/bin/fish", "/bin/fish"), "bash": ("/bin/bash", "/usr/bin/bash")}


# ---- prompt cache -----------------------------------------------------------------

def write_prompt_cache(agent: str, loaded: list[str] | dict) -> None:
    """agent<TAB>●|<TAB>first loaded model. Atomic; never raises. The agent's name only with
    shell.prompt_agent on (off by default: the same name on every line was noise)."""
    from . import settings
    if not settings.get("shell.prompt_agent", False):
        agent = ""
    names = list(loaded)
    line = f"{agent or ''}\t{'●' if names else ''}\t{names[0] if names else ''}\n"
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = PROMPT_CACHE.with_name(f".prompt.{os.getpid()}")
        tmp.write_text(line)
        os.replace(tmp, PROMPT_CACHE)
    except OSError:
        pass


def prompt_refresh() -> int:
    """Cheap: settings + one Ollama /api/ps with a short timeout."""
    from . import agents, models
    loaded: list[str] = []
    try:
        loaded = list(models._json("GET", "/api/ps", timeout=1.0).get("models", []))
        loaded = [m.get("name", "") for m in loaded if isinstance(m, dict)]
    except Exception:  # noqa: BLE001 - Ollama down/missing: no dot
        loaded = []
    write_prompt_cache(agents.default_id(), loaded)
    return 0


# ---- login shell -------------------------------------------------------------------

def login_shell(user: str | None = None) -> str:
    try:
        return (pwd.getpwnam(user) if user else pwd.getpwuid(os.getuid())).pw_shell or "/bin/bash"
    except KeyError:
        return os.environ.get("SHELL", "/bin/bash")


def shell_path(name: str) -> str | None:
    for p in SHELLS.get(name, ()):
        if os.path.exists(p):
            return p
    return shutil.which(name)


def set_login_shell(name: str) -> int:
    if name not in SHELLS:
        util.die("aiws shell fish|bash")
    path = shell_path(name)
    if not path:
        util.say(f"{name} is not installed; installing it")
        util.privileged("pkg-install", name)
        path = shell_path(name) or util.die(f"{name} still not found")
    user = pwd.getpwuid(os.getuid()).pw_name
    if login_shell() == path:
        util.say(f"{name} is already your login shell ({path})")
    else:
        util.privileged("set-shell", user, name)
        util.say(f"login shell: {path} (new terminals now; the desktop session after your next login)")
    # kitty starts the login shell from its AIWS file: rewrite it so new kitty windows follow
    from . import settings
    if settings.get("theme.applied"):
        from . import theme
        try:
            theme.apply(["terminals"])
        except Exception as e:  # noqa: BLE001 - theming must not block the shell switch
            util.warn(f"theme: {e}")
    return 0


def status() -> int:
    from . import kitty, settings
    G, D, R = util.GREEN, util.DIM, util.RESET
    sh = login_shell()
    fish_conf = Path("/usr/share/fish/vendor_conf.d/aiws.fish")
    comp = Path("/usr/share/fish/vendor_completions.d/aiws.fish")
    rows = [
        ("login shell", sh + ("" if sh.endswith("fish") else f"  {D}(aiws shell fish){R}")),
        ("fish integration", "installed" if fish_conf.exists() else f"dev tree: {paths.DATA / 'shell' / 'aiws.fish'}"),
        ("fish completions", "installed" if comp.exists() else "not installed"),
        ("kitty remote control", "on" if kitty.available() else
         ("off: open a new kitty window after `aiws theme apply terminals`" if kitty.inside() else "not in kitty")),
        ("AI backend", f"{settings.get('ai.backend', 'auto')}  model={settings.get('ai.model', '') or 'auto'}"),
        ("workspace autosave", "on" if settings.get("shell.ws_autosave", True) else "off"),
    ]
    for k, v in rows:
        print(f"  {G}{k:22}{R} {v}")
    print(f"\n{D}Alt+A ask/fix · Alt+Shift+A English→command · in kitty: Ctrl+Shift+A AI panel, "
          f"Ctrl+Shift+E view, Ctrl+Shift+W workspaces, Ctrl+Shift+S ssh{R}")
    return 0


# ---- completions (generated from the argparse tree) ----------------------------------

# Verbs of the subcommands that take a free-form REMAINDER (argparse can't see them).
VERBS: dict[str, list[tuple[str, str]]] = {
    "agent": [("list", "all agents"), ("install", "install an agent"), ("remove", "remove an agent"),
              ("update", "update agents"), ("default", "set the default agent"), ("run", "launch an agent"),
              ("instructions", "link the shared AGENTS.md"), ("skills", "link AIWS skills"),
              ("local", "agent on a local model")],
    "models": [("list", "catalog with fit for this PC"), ("ui", "model manager"), ("pull", "download a model"),
               ("rm", "delete a model"), ("run", "chat with a model"), ("stop", "unload"), ("ps", "loaded models"),
               ("import", "register a GGUF"), ("search", "search Hugging Face"), ("best", "best fit"),
               ("strata", "Strata engine"), ("sync", "tell agents about models")],
    "security": [("status", "account mode"), ("password", "on|off")],
    "settings": [("list", "all settings"), ("get", "one key"), ("set", "KEY VALUE"), ("reset", "back to default"),
                 ("edit", "open in $EDITOR")],
    "keys": [("apply", "set up the keys"), ("list", "cheat sheet"), ("reset", "KDE defaults"), ("show", "Super+K window")],
    "desktop": [("info", "desktop and terminal"), ("hotkeys", "register hotkeys"), ("waybar", "waybar JSON")],
    "core": [("status", "self-healing status"), ("watch", "live"), ("events", "recent events")],
    "theme": [("apply", "apply the theme"), ("wallpaper", "render the wallpaper")],
    "desk": [("start", ""), ("stop", ""), ("restart", ""), ("on", "start at login"), ("off", "")],
    "power": [("max", "performance"), ("balanced", ""), ("eco", "power saver")],
    "ai": [("fix", "explain + fix the last failed command"), ("cmd", "English → one command"),
           ("chat", "chat in this terminal"), ("panel", "chat in a kitty split")],
    "ws": [("save", "save this kitty window"), ("open", "restore / switch"), ("list", "saved workspaces"),
           ("rm", "delete"), ("pick", "picker"), ("autosave", "save the layout now")],
    "shell": [("fish", "fish as login shell"), ("bash", "bash as login shell"), ("status", "what's set up"),
              ("completions", "print fish completions")],
}
# Second-level dynamic arguments: (subcommand, verbs) -> fish expression
DYNAMIC = [
    ("agent", "install add remove rm update default run", "(aiws shell complete agents)"),
    ("models", "pull rm remove delete run stop", "(aiws shell complete models)"),
    ("ws", "open go rm remove delete", "(aiws shell complete ws)"),
    ("security", "password", "on off"),
    ("theme", "apply", "wallpaper desktop terminals btop hyprland"),
    ("settings", "get set reset", "(aiws shell complete settings)"),
]


def _capture_parser():
    """The real parser from cli.main, without running anything."""
    import argparse as ap
    from . import cli
    box: dict = {}
    orig = ap.ArgumentParser.parse_args

    def grab(self, *a, **k):
        box["p"] = self
        raise SystemExit(0)

    ap.ArgumentParser.parse_args = grab
    try:
        try:
            cli.main([])
        except SystemExit:
            pass
    finally:
        ap.ArgumentParser.parse_args = orig
    return box.get("p")


def _q(s: str) -> str:
    return "'" + (s or "").replace("\\", "\\\\").replace("'", "\\'") + "'"


def fish_completions() -> str:
    p = _capture_parser()
    if p is None:
        raise RuntimeError("could not read the aiws argument parser")
    subs = next(a for a in p._actions if isinstance(a, argparse._SubParsersAction))
    helps = {c.dest: c.help or "" for c in subs._choices_actions}
    groups: dict[int, list[str]] = {}
    parsers: dict[int, argparse.ArgumentParser] = {}
    for name, sp in subs.choices.items():
        groups.setdefault(id(sp), []).append(name)
        parsers[id(sp)] = sp
    out = ["# fish completions for aiws (generated by `aiws shell completions`; do not edit)",
           "# Installed to /usr/share/fish/vendor_completions.d/aiws.fish",
           "",
           "# The positional words after `aiws` (options skipped): __aiws_pos N prints word N (1-based),",
           "# __aiws_npos prints how many there are, __aiws_is N WORD.. tests word N.",
           "function __aiws_words",
           "    set -l t (commandline -xpc)",
           "    for w in $t[2..]",
           "        string match -q -- '-*' $w; or echo $w",
           "    end",
           "end",
           "function __aiws_npos; count (__aiws_words); end",
           "function __aiws_is",
           "    set -l w (__aiws_words)",
           "    set -q w[$argv[1]]; and contains -- $w[$argv[1]] $argv[2..]",
           "end",
           "",
           "complete -c aiws -f",
           "complete -c aiws -n __fish_use_subcommand -l version -d 'show the version'"]
    for key, names in groups.items():
        primary = names[0]
        sp = parsers[key]
        cond_names = " ".join(names)
        out.append(f"complete -c aiws -n __fish_use_subcommand -a {primary} -d {_q(helps.get(primary, ''))}")
        for alias in names[1:]:
            out.append(f"complete -c aiws -n __fish_use_subcommand -a {alias} -d {_q('alias of ' + primary)}")
        cond = f"'__aiws_is 1 {cond_names}'"
        for act in sp._actions:
            if isinstance(act, argparse._HelpAction) or act.help == argparse.SUPPRESS:
                continue
            longs = [o[2:] for o in act.option_strings if o.startswith("--")]
            shorts = [o[1:] for o in act.option_strings if o.startswith("-") and not o.startswith("--")]
            if not act.option_strings:
                if act.choices and not isinstance(act.choices, dict):
                    out.append(f"complete -c aiws -n {cond} -a {_q(' '.join(map(str, act.choices)))}")
                continue
            flags = " ".join([f"-l {x}" for x in longs] + [f"-s {x}" for x in shorts])
            req = " -r" if act.nargs not in (0,) and not isinstance(act, (argparse._StoreTrueAction,
                                                                      argparse._StoreFalseAction,
                                                                      argparse._StoreConstAction,
                                                                      argparse._CountAction)) else ""
            ch = f" -a {_q(' '.join(map(str, act.choices)))}" if act.choices else ""
            fil = " -F" if act.metavar in ("PATH", "FILE") else ""
            out.append(f"complete -c aiws -n {cond} {flags}{req}{ch}{fil} -d {_q(act.help or '')}")
        verbs = VERBS.get(primary)
        if verbs:
            vcond = f"'__aiws_is 1 {cond_names}; and test (__aiws_npos) -eq 1'"
            for v, d in verbs:
                out.append(f"complete -c aiws -n {vcond} -a {v} -d {_q(d)}")
    for sub, verbs, expr in DYNAMIC:
        names = next((n for n in groups.values() if sub in n), [sub])
        out.append(f"complete -c aiws -n '__aiws_is 1 {' '.join(names)}; and __aiws_is 2 {verbs}' -a {_q(expr)}")
    # free arguments with their own completers
    out += [
        "complete -c aiws -n '__aiws_is 1 view edit' -F",
        "complete -c aiws -n '__aiws_is 1 ssh conn; and test (__aiws_npos) -eq 1' -a '(aiws ssh --list 2>/dev/null)'",
        "complete -c aiws -n '__aiws_is 1 agent agents; and test (__aiws_npos) -eq 1' -a '(aiws shell complete agents)'",
        "complete -c aiws -n '__aiws_is 1 ws workspace; and test (__aiws_npos) -eq 1' -a '(aiws shell complete ws)'",
    ]
    return "\n".join(out) + "\n"


def complete(what: str) -> int:
    """Fast lists for completions."""
    if what == "agents":
        try:
            with open(paths.CATALOG / "agents.json", encoding="utf-8") as f:
                for a in json.load(f)["agents"]:
                    print(f"{a['id']}\t{a.get('name', '')}")
        except (OSError, ValueError, KeyError):
            pass
    elif what == "models":
        from . import models
        inst = list(models.installed())
        if inst:
            print("\n".join(f"{n}\tinstalled" for n in inst))
        try:
            with open(paths.CATALOG / "models.json", encoding="utf-8") as f:
                for m in json.load(f)["models"]:
                    if m["id"] not in inst:
                        print(f"{m['id']}\t{m.get('size_gb', '')} GB")
        except (OSError, ValueError, KeyError):
            pass
    elif what == "ws":
        from . import workspaces
        print("\n".join(workspaces.names()))
    elif what == "settings":
        from . import settings

        def walk(d: dict, pre: str = "") -> None:
            for k, v in d.items():
                if isinstance(v, dict):
                    walk(v, f"{pre}{k}.")
                else:
                    print(f"{pre}{k}")
        walk(settings.load())
    return 0


def register(sp) -> None:
    s = sp.add_parser("shell", help="AIWS Shell: fish|bash (login shell) | status | completions")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s.set_defaults(fn=main)


def main(a) -> int:
    rest = a.rest or []
    sub = rest[0] if rest else "status"
    if sub in SHELLS:
        return set_login_shell(sub)
    if sub == "status":
        return status()
    if sub == "completions":
        sys.stdout.write(fish_completions())
        return 0
    if sub == "prompt-refresh":
        return prompt_refresh()
    if sub == "complete":
        return complete(rest[1] if len(rest) > 1 else "")
    util.die("aiws shell fish|bash|status|completions")

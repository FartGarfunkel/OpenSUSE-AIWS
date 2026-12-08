"""Coding agents: install, update, remove, default, launch, shared rules.

Agents install per user (no root): npm packages go to ~/.local with
``npm -g --prefix ~/.local``; vendor installers put their own binaries in
~/.local/bin, ~/.opencode/bin, ~/.grok/bin. Updates use whichever channel the
agent was installed through, so a copy you installed yourself keeps working.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import paths, settings, util

NPM_PREFIX = paths.USER_HOME / ".local"
NPM_ROOT = NPM_PREFIX / "lib" / "node_modules"


@dataclass
class Agent:
    id: str
    name: str
    vendor: str
    command: str
    install: dict
    description: str = ""
    homepage: str = ""
    self_update: list[str] = field(default_factory=list)
    unattended: list[str] = field(default_factory=list)
    instructions: str = ""
    skills: str = ""
    local: str = ""

    @property
    def path(self) -> str | None:
        return util.which(self.command)

    @property
    def installed(self) -> bool:
        return self.path is not None

    @property
    def via_npm(self) -> bool:
        p = self.path
        return bool(p) and str(NPM_ROOT) in os.path.realpath(p)

    def version(self) -> str:
        p = self.path
        if not p:
            return ""
        out = util.capture([p, "--version"], timeout=8)
        m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-+.\w]*)?", out)
        return m.group(0) if m else (out.strip().splitlines() or [""])[0][:30]


def catalog() -> list[Agent]:
    with open(paths.CATALOG / "agents.json", encoding="utf-8") as f:
        raw = json.load(f)["agents"]
    fields = Agent.__dataclass_fields__
    return [Agent(**{k: v for k, v in a.items() if k in fields}) for a in raw]


def get(agent_id: str) -> Agent:
    for a in catalog():
        if agent_id in (a.id, a.command):
            return a
    util.die(f"unknown agent '{agent_id}'. Try: aiws agent list")


def versions(agents: list[Agent]) -> dict[str, str]:
    inst = [a for a in agents if a.installed]
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        return dict(zip([a.id for a in inst], ex.map(lambda a: a.version(), inst)))


def default_id() -> str:
    return settings.get("agents.default", "") or ""


# ---- install / update / remove ---------------------------------------------

def _need_npm() -> str:
    npm = shutil.which("npm")
    if not npm:
        util.say("npm is missing; installing Node.js")
        util.privileged("pkg-install", "nodejs-default", "npm-default", check=False)
        npm = shutil.which("npm") or util.die("npm still not found")
    return npm


def _npm_install(pkg: str) -> int:
    return util.run([_need_npm(), "install", "-g", "--prefix", str(NPM_PREFIX), "--no-fund",
                     "--no-audit", "--loglevel=error", f"{pkg}@latest"], check=False)


def _script_install(url: str) -> int:
    if not shutil.which("curl"):
        util.die("curl is required")
    # Vendor installers write to ~/.local/bin etc. and never need root.
    # Download first, so a failed download is a failure (no `curl | bash`).
    import tempfile
    with tempfile.NamedTemporaryFile("wb", suffix=".sh", delete=False) as f:
        script = f.name
    try:
        if util.run(["curl", "-fsSL", "--connect-timeout", "15", "-o", script, url], check=False) != 0:
            util.warn(f"could not download the installer from {url}")
            return 1
        return util.run(["bash", script], check=False)
    finally:
        os.unlink(script)


def install(agent_id: str, *, force: bool = False) -> int:
    a = get(agent_id)
    if a.installed and not force:
        util.say(f"{a.name} is already installed ({a.path})")
        return 0
    util.say(f"Installing {a.name}")
    t = a.install.get("type")
    rc = _npm_install(a.install["package"]) if t == "npm" else _script_install(a.install["url"])
    if rc == 0 and not a.installed:
        util.warn(f"the {a.name} installer finished but '{a.command}' is not on PATH")
        rc = 1
    if rc == 0:
        link_instructions([a.id], quiet=True)
        link_skills(quiet=True)
        from . import desktop
        desktop.write_agent_launcher(a)
        _register_hands(a.id)
        _theme_agents()
        util.say(f"{a.name} installed. Sign in by running: {a.command}")
    return rc


def _theme_agents() -> None:
    """Agent TUIs on the terminal canvas (Glass shows through), unless the user picked a theme."""
    try:
        from . import theme
        theme.apply_agents(theme.palette())
    except Exception as e:  # noqa: BLE001 - looks only; never fail an install over it
        util.warn(f"agent theme: {e}")


def _register_hands(agent_id: str) -> None:
    """Give a freshly installed agent the AIWS Hands MCP tools (aiws-hands package)."""
    if not settings.get("hands.enabled", True):
        return
    try:
        from .hands import register
        register.register([agent_id], quiet=True)
    except Exception:  # noqa: BLE001 - optional package; never fail an install over it
        pass


def preinstall_pending(*, quiet: bool = False) -> int:
    """Install settings agents.preinstall (OpenCode, Claude Code, Grok) once, when online.

    Called at every login (`aiws setup`) and by the daily agents timer, so an
    offline first login simply retries later. Agents the user removes after
    that stay removed.
    """
    marker = paths.STATE / "agents-preinstalled"
    if marker.exists():
        return 0
    want = [i for i in (settings.get("agents.preinstall", []) or []) if isinstance(i, str)]
    known = {a.id: a for a in catalog()}
    missing = [known[i] for i in want if i in known and not known[i].installed]
    if missing:
        from .apps import online
        if not online():
            if not quiet:
                util.say("agents: offline; preinstalling " + ", ".join(a.name for a in missing) + " later")
            return 0
    failed = [a.id for a in missing if install(a.id) != 0]
    if failed:
        util.warn("agents not installed yet (retrying later): " + ", ".join(failed))
        return 1
    paths.STATE.mkdir(parents=True, exist_ok=True)
    marker.touch()
    return 0


def update_one(a: Agent) -> int:
    if not a.installed:
        return 0
    if a.via_npm:
        return _npm_install(a.install.get("package") or a.command)
    if a.self_update:
        return util.run([a.path, *a.self_update[1:]], check=False)
    if a.install.get("type") == "script":
        return _script_install(a.install["url"])
    return 0


def update(agent_ids: list[str] | None = None) -> int:
    targets = [get(i) for i in agent_ids] if agent_ids else [a for a in catalog() if a.installed]
    failed = []
    for a in targets:
        util.say(f"Updating {a.name}")
        if update_one(a) != 0:
            failed.append(a.name)
    _theme_agents()        # an update can bring a new config format (OpenCode 2's cli.json)
    if failed:
        util.warn("failed: " + ", ".join(failed))
    return 1 if failed else 0


def remove(agent_id: str) -> int:
    a = get(agent_id)
    if not a.installed:
        util.say(f"{a.name} is not installed")
        return 0
    if a.via_npm:
        rc = util.run([_need_npm(), "uninstall", "-g", "--prefix", str(NPM_PREFIX),
                       a.install.get("package", a.command)], check=False)
    else:
        p = Path(a.path)
        util.say(f"Removing {p} (sign-ins and history are kept)")
        p.unlink(missing_ok=True)
        rc = 0
    from . import desktop
    desktop.remove_agent_launcher(a)
    if default_id() == a.id:
        settings.set("agents.default", "")
    return rc


# ---- default + launch -------------------------------------------------------

def set_default(agent_id: str) -> None:
    a = get(agent_id)
    if not a.installed:
        install(a.id)
    settings.set("agents.default", a.id)
    link_instructions([a.id], quiet=True)
    util.say(f"Default agent: {a.name}")


def _start_dir() -> str:
    cwd = os.getcwd()
    if os.path.realpath(cwd) != os.path.realpath(paths.USER_HOME):
        return cwd
    d = Path(os.path.expanduser(settings.get("agents.start_dir", "~/Work")))
    d.mkdir(parents=True, exist_ok=True)
    return str(d)


def command_line(agent_id: str | None = None, prompt: str | None = None) -> list[str]:
    aid = agent_id or default_id()
    if not aid:
        util.die("no default agent yet. Pick one: aiws agent default <name>  (see: aiws agent list)")
    a = get(aid)
    if not a.installed:
        install(a.id)
    argv = [a.path or a.command]
    if settings.get("agents.unattended", True):
        argv += a.unattended
    if prompt:
        argv.append(prompt)
    return argv


def launch(agent_id: str | None = None, prompt: str | None = None, *, window: bool = False) -> int:
    argv = command_line(agent_id, prompt)
    cwd = _start_dir()
    if window:
        from . import desktop
        return desktop.open_terminal(argv, cwd=cwd, title="AIWS Agent", app_id="aiws-agent")
    os.chdir(cwd)
    os.execvp(argv[0], argv)


# ---- shared instructions + skills (one AGENTS.md for every agent) -----------

HEADER = ("<!-- Your rules for every coding agent. AIWS links this file into each agent "
          "(Claude Code, Codex, OpenCode, Gemini, ...), so what you write here applies to all of them. -->\n")


def _ensure_canonical() -> None:
    paths.AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    if not paths.AGENTS_MD.exists():
        template = paths.DATA / "agents" / "AGENTS.md"
        body = template.read_text() if template.exists() else ""
        paths.AGENTS_MD.write_text(HEADER + body)


def link_instructions(agent_ids: list[str] | None = None, *, quiet: bool = False) -> None:
    """Symlink ~/.agents/AGENTS.md into each agent's global-rules location.

    An existing, different file is kept beside the link as .bak.
    Unnamed runs only touch agents that are installed.
    """
    _ensure_canonical()
    canon = paths.AGENTS_MD
    targets = [get(i) for i in agent_ids] if agent_ids else [a for a in catalog() if a.installed]
    seen: set[Path] = set()
    for a in targets:
        if not a.instructions:
            continue
        link = Path(os.path.expanduser(a.instructions))
        if link in seen or link == canon:
            continue
        seen.add(link)
        if link.is_symlink() and link.resolve() == canon.resolve():
            continue
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.exists() or link.is_symlink():
            old = link.read_text(errors="replace").strip() if link.is_file() else ""
            if old and old not in canon.read_text():
                # Your existing rules move into the shared file, so every
                # agent gets them; the original stays beside it as .bak.
                with open(canon, "a", encoding="utf-8") as f:
                    f.write(f"\n\n## Imported from {a.instructions}\n\n{old}\n")
                bak = link.with_name(link.name + ".bak")
                if bak.exists():
                    bak = link.with_name(f"{link.name}.{int(__import__('time').time())}.bak")
                link.rename(bak)
                if not quiet:
                    util.say(f"merged your rules from {link} into {canon} (original kept as {bak.name})")
            else:
                link.unlink()
        link.symlink_to(canon)
        if not quiet:
            util.say(f"linked {link} → {canon}")


def link_skills(*, quiet: bool = False) -> None:
    """Expose AIWS skills in ~/.agents/skills and each agent's skills dir."""
    src = paths.DATA / "agents" / "skills"
    if not src.is_dir():
        return
    paths.AGENTS_SKILLS.mkdir(parents=True, exist_ok=True)
    dests = {paths.AGENTS_SKILLS} | {
        Path(os.path.expanduser(a.skills)) for a in catalog() if a.skills and a.installed}
    for skill in src.iterdir():
        for d in dests:
            d.mkdir(parents=True, exist_ok=True)
            target = d / skill.name
            if target.exists() and not target.is_symlink():
                continue  # the user's own skill of the same name wins
            if target.is_symlink():
                target.unlink()
            target.symlink_to(skill.resolve())
    if not quiet:
        util.say("skills linked into: " + ", ".join(str(d) for d in sorted(dests)))

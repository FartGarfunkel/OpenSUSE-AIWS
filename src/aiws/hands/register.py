"""Register `aiws hands serve` as an MCP server with every installed agent.

Merges into each agent's own config; never rewrites what the user has.
Formats (checked against each vendor's docs, see docs/HANDS.md):

  claude    `claude mcp add --scope user aiws-hands -- aiws hands serve` (~/.claude.json)
  opencode  $XDG_CONFIG_HOME/opencode/opencode.json  "mcp": {name: {type: local, command: [...]}}
  codex     ~/.codex/config.toml                     [mcp_servers.aiws-hands] command/args
  grok      ~/.grok/config.toml (or $GROK_HOME)      [mcp_servers.aiws-hands] command/args
  gemini    ~/.gemini/settings.json                  "mcpServers": {name: {command, args}}
  qwen      ~/.qwen/settings.json                    same as gemini (Qwen Code is a fork)
  copilot   ~/.copilot/mcp-config.json               "mcpServers": {name: {type: local, command, args, tools}}
  cursor    ~/.cursor/mcp.json                       "mcpServers": {name: {command, args}}

Local models: OpenCode's Ollama provider (models.sync_agents) lives in the same
opencode.json, so a local model in OpenCode gets the same tools.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .. import paths, util

NAME = "aiws-hands"
COMMAND = "aiws"
ARGS = ["hands", "serve"]
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config"))


def _command() -> str:
    """Absolute path when we have one, so agents with a reduced PATH still find it."""
    return shutil.which(COMMAND) or "/usr/bin/aiws"


def _load_json(p: Path) -> dict | None:
    """{} for a missing file; None if it exists but isn't plain JSON (never clobber it)."""
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8") or "{}")
    except (ValueError, OSError):
        return None
    return d if isinstance(d, dict) else None


def _save_json(p: Path, d: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.aiws-tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if p.exists():
        os.chmod(tmp, p.stat().st_mode & 0o777)
    os.replace(tmp, p)


def _json_entry(p: Path, key: str, entry: dict, remove: bool = False) -> str:
    d = _load_json(p)
    if d is None:
        return f"skipped: {p} is not plain JSON (add {NAME} by hand)"
    servers = d.get(key)
    if not isinstance(servers, dict):
        servers = {}
    if remove:
        if NAME not in servers:
            return "not registered"
        servers.pop(NAME)
        d[key] = servers
        _save_json(p, d)
        return f"removed from {p}"
    if servers.get(NAME) == entry:
        return f"already in {p}"
    servers[NAME] = entry
    d[key] = servers
    _save_json(p, d)
    return f"added to {p}"


def _toml_entry(p: Path, remove: bool = False, extra: str = "") -> str:
    """[mcp_servers.aiws-hands] in a TOML config (Codex, Grok): append, never rewrite."""
    import tomllib
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return f"skipped: {p} does not parse as TOML (add {NAME} by hand)"
    present = NAME in (data.get("mcp_servers") or {})
    header = f'[mcp_servers.{NAME}]'
    if remove:
        if not present:
            return "not registered"
        if header not in text:
            return f"skipped: {NAME} in {p} is not in the form AIWS wrote; remove it by hand"
        lines, out, skip = text.splitlines(), [], False
        for ln in lines:
            s = ln.strip()
            if s == header or s.startswith(f"[mcp_servers.{NAME}."):
                skip = True
                if out and out[-1].startswith("# AIWS Hands"):
                    out.pop()
                continue
            if skip and s.startswith("["):
                skip = False
            if not skip:
                out.append(ln)
        p.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
        return f"removed from {p}"
    if present:
        return f"already in {p}"
    block = (f"\n# AIWS Hands: lets the agent see and use the desktop (aiws hands status)\n{header}\n"
             f"command = {json.dumps(_command())}\nargs = {json.dumps(ARGS)}\n{extra}")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:
        if text and not text.endswith("\n"):
            f.write("\n")
        f.write(block)
    return f"added to {p}"


# ---- per agent -----------------------------------------------------------------

def _claude(remove: bool) -> str:
    exe = util.which("claude")
    if not exe:
        return "not installed"
    cfg = _load_json(paths.USER_HOME / ".claude.json") or {}
    present = NAME in (cfg.get("mcpServers") or {})
    if remove:
        if not present:
            return "not registered"
        argv = [exe, "mcp", "remove", "--scope", "user", NAME]
    else:
        if present:
            return "already in ~/.claude.json"
        argv = [exe, "mcp", "add", "--scope", "user", NAME, "--", _command(), *ARGS]
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return f"failed: {e}"
    if r.returncode != 0:
        return f"failed: {(r.stderr or r.stdout).strip()[:200]}"
    return ("removed" if remove else "added") + " (claude mcp, user scope)"


def _opencode(remove: bool) -> str:
    return _json_entry(CONFIG_HOME / "opencode" / "opencode.json", "mcp",
                       {"type": "local", "command": [_command(), *ARGS], "enabled": True}, remove)


def _gemini(remove: bool) -> str:
    return _json_entry(paths.USER_HOME / ".gemini" / "settings.json", "mcpServers",
                       {"command": _command(), "args": ARGS, "timeout": 900000}, remove)


def _qwen(remove: bool) -> str:
    return _json_entry(paths.USER_HOME / ".qwen" / "settings.json", "mcpServers",
                       {"command": _command(), "args": ARGS, "timeout": 900000}, remove)


def _copilot(remove: bool) -> str:
    return _json_entry(paths.USER_HOME / ".copilot" / "mcp-config.json", "mcpServers",
                       {"type": "local", "command": _command(), "args": ARGS, "tools": ["*"]}, remove)


def _cursor(remove: bool) -> str:
    return _json_entry(paths.USER_HOME / ".cursor" / "mcp.json", "mcpServers",
                       {"command": _command(), "args": ARGS}, remove)


def _codex(remove: bool) -> str:
    # Codex documents both timeouts; its default tool timeout (60 s) is too short for `run`/`aiws update`.
    return _toml_entry(Path(os.environ.get("CODEX_HOME", paths.USER_HOME / ".codex")) / "config.toml", remove,
                       "startup_timeout_sec = 30\ntool_timeout_sec = 900\n")


def _grok(remove: bool) -> str:
    return _toml_entry(Path(os.environ.get("GROK_HOME", paths.USER_HOME / ".grok")) / "config.toml", remove)


HANDLERS = {"claude": _claude, "opencode": _opencode, "codex": _codex, "grok": _grok, "gemini": _gemini,
            "qwen": _qwen, "copilot": _copilot, "cursor-agent": _cursor}


def _installed(aid: str) -> bool:
    from .. import agents
    try:
        return agents.get(aid).installed
    except SystemExit:
        return False


def register(agent_ids: list[str] | None = None, *, remove: bool = False, quiet: bool = False,
             only_installed: bool = True) -> dict[str, str]:
    """Add (or remove) aiws-hands for the given agents (default: every installed one)."""
    ids = agent_ids or list(HANDLERS)
    out: dict[str, str] = {}
    for aid in ids:
        h = HANDLERS.get(aid)
        if not h:
            out[aid] = "no MCP config support known for this agent (skipped)"
            continue
        if only_installed and not remove and aid != "opencode" and not _installed(aid):
            out[aid] = "not installed"
            continue
        if aid == "opencode" and only_installed and not remove and not _installed(aid) \
                and not (CONFIG_HOME / "opencode").exists():
            out[aid] = "not installed"
            continue
        try:
            out[aid] = h(remove)
        except Exception as e:  # noqa: BLE001 - one broken config must not stop the rest
            out[aid] = f"failed: {e}"
    if not quiet:
        for aid, msg in out.items():
            util.say(f"{aid:13} {msg}")
    return out


def registered() -> dict[str, bool]:
    """Which agents have aiws-hands configured (read-only)."""
    import tomllib
    res: dict[str, bool] = {}
    for aid, p, key in (("claude", paths.USER_HOME / ".claude.json", "mcpServers"),
                        ("opencode", CONFIG_HOME / "opencode" / "opencode.json", "mcp"),
                        ("gemini", paths.USER_HOME / ".gemini" / "settings.json", "mcpServers"),
                        ("qwen", paths.USER_HOME / ".qwen" / "settings.json", "mcpServers"),
                        ("copilot", paths.USER_HOME / ".copilot" / "mcp-config.json", "mcpServers"),
                        ("cursor-agent", paths.USER_HOME / ".cursor" / "mcp.json", "mcpServers")):
        d = _load_json(p) or {}
        res[aid] = NAME in (d.get(key) or {})
    for aid, p in (("codex", Path(os.environ.get("CODEX_HOME", paths.USER_HOME / ".codex")) / "config.toml"),
                   ("grok", Path(os.environ.get("GROK_HOME", paths.USER_HOME / ".grok")) / "config.toml")):
        try:
            res[aid] = NAME in (tomllib.loads(p.read_text()).get("mcp_servers") or {})
        except (OSError, ValueError):
            res[aid] = False
    return res

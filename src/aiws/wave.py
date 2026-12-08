"""Wave Terminal (waveterm) with AIWS.

* Inside a Wave terminal, AIWS's shell features use Wave's own `wsh`: the last command's
  output (`wsh termscrollback --lastcommand`) for Alt+A and the AI chat, and `aiws view` /
  `aiws edit` open Wave's preview and editor blocks, as kitty splits do elsewhere.
* Wave AI gets a mode for every local Ollama model (~/.config/waveterm/waveai.json, keys
  "aiws-..."; Wave's docs: Wave AI (Local Models + BYOK)); refreshed whenever models change
  (models.sync_agents). Modes you add yourself are left alone.
* Terminal colours: an "aiws" theme from the current AIWS palette (termthemes.json), made
  Wave's default terminal theme once if you have not picked one (settings.json term:theme).
Every file is merged, never replaced, and left alone if it is not valid JSON.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import paths

KEY_PREFIX = "aiws-"
THEME_KEY = "aiws"


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or paths.USER_HOME / ".config") / "waveterm"


def installed() -> bool:
    return bool(shutil.which("waveterm") or shutil.which("wave") or config_dir().is_dir()
                or Path("/usr/share/applications/waveterm.desktop").is_file()
                or Path("/opt/Wave/waveterm").exists())


# ---- inside a Wave terminal ---------------------------------------------------------

def inside() -> bool:
    return (os.environ.get("TERM_PROGRAM") == "waveterm" or "WAVETERM_BLOCKID" in os.environ) \
        and shutil.which("wsh") is not None


def _wsh(args: list[str], timeout: float = 10) -> str:
    try:
        r = subprocess.run(["wsh", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.rstrip() if r.returncode == 0 else ""


def last_output() -> str:
    """The last command's output (Wave's shell integration)."""
    return _wsh(["termscrollback", "--lastcommand"])


def screen_text(lines: int = 1000) -> str:
    text = _wsh(["termscrollback"])
    return "\n".join(text.splitlines()[-lines:]) if text else ""


def view(target: str) -> bool:
    """Wave's preview block for a file, directory or URL; False when wsh can't."""
    return subprocess.call(["wsh", "view", target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


def edit(path: str) -> bool:
    return subprocess.call(["wsh", "edit", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0


# ---- config ---------------------------------------------------------------------------

def _load(f: Path) -> dict | None:
    """The file as a dict; {} when missing; None when it is not JSON we can merge into."""
    try:
        text = f.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError:
        return None
    if not text.strip():
        return {}
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _save(f: Path, d: dict) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f.suffix + ".aiws-tmp")
    tmp.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
    tmp.replace(f)


def mode_key(model: str) -> str:
    return KEY_PREFIX + re.sub(r"[^a-z0-9.-]+", "-", model.lower()).strip("-")


def ai_modes(models: list[str], host: str = "http://localhost:11434") -> dict[str, dict]:
    out = {}
    for n, m in enumerate(sorted(x for x in models if "embed" not in x)):
        out[mode_key(m)] = {
            "display:name": f"Local · {m}",
            "display:order": 100 + n,
            "display:icon": "microchip",
            "display:description": f"{m} on this computer (Ollama, through AIWS)",
            "ai:apitype": "openai-chat",
            "ai:model": m,
            "ai:endpoint": host.rstrip("/") + "/v1/chat/completions",
            "ai:apitoken": "ollama",
        }
    return out


def sync_ai_modes(models: list[str], host: str = "http://localhost:11434") -> list[str]:
    """waveai.json: one AIWS mode per installed Ollama model (others untouched)."""
    if not installed():
        return []
    f = config_dir() / "waveai.json"
    cur = _load(f)
    if cur is None:
        return []
    new = {k: v for k, v in cur.items() if not k.startswith(KEY_PREFIX)}
    new.update(ai_modes(models, host))
    if new == cur:
        return []
    _save(f, new)
    return [f"Wave AI: {len([k for k in new if k.startswith(KEY_PREFIX)])} local model mode(s)"]


def term_theme(p: dict) -> dict:
    a, t = p["ansi"], p["terminal"]
    return {
        "display:name": f"AIWS · {p.get('name', 'AIWS Geeko')}",
        "display:order": 0,
        "black": a["black"], "red": a["red"], "green": a["green"], "yellow": a["yellow"],
        "blue": a["blue"], "magenta": a["magenta"], "cyan": a["cyan"], "white": a["white"],
        "brightBlack": a["bright_black"], "brightRed": a["bright_red"], "brightGreen": a["bright_green"],
        "brightYellow": a["bright_yellow"], "brightBlue": a["bright_blue"],
        "brightMagenta": a["bright_magenta"], "brightCyan": a["bright_cyan"], "brightWhite": a["bright_white"],
        "gray": a["bright_black"], "cmdtext": t["foreground"], "foreground": t["foreground"],
        "selectionBackground": t.get("selection_bg", ""),
        # a little see-through, like AIWS's other terminals (Wave blends it with its own background)
        "background": t["background"] + "dd",
        "cursorAccent": t.get("cursor", ""),
    }


def apply_theme(p: dict) -> list[str]:
    """termthemes.json "aiws" = the current palette; Wave's default terminal theme once."""
    if not installed():
        return []
    done = []
    tf = config_dir() / "termthemes.json"
    themes = _load(tf)
    if themes is not None and themes.get(THEME_KEY) != term_theme(p):
        themes[THEME_KEY] = term_theme(p)
        _save(tf, themes)
        done.append(f"Wave Terminal: {p.get('name', 'AIWS')} colours")
    sf = config_dir() / "settings.json"
    st = _load(sf)
    if st is not None and "term:theme" not in st:
        st["term:theme"] = THEME_KEY
        _save(sf, st)
        done.append("Wave Terminal: AIWS terminal theme by default")
    return done

"""Where AIWS keeps things.

AIWS_HOME is the install tree: the git checkout during development, or
/usr/lib/aiws once packaged. Everything per-user follows XDG.
"""
from __future__ import annotations

import os
from pathlib import Path

_here = Path(__file__).resolve()
# src/aiws/paths.py -> repo root (dev) or /usr/lib/aiws (installed)
HOME = Path(os.environ.get("AIWS_HOME", _here.parent.parent.parent))
DATA = HOME / "data"
CATALOG = DATA / "catalog"
LIBEXEC = HOME / "system" / "libexec"
PRIVILEGED = Path(os.environ.get("AIWS_PRIVILEGED", "/usr/libexec/aiws/aiws-privileged"))
if not PRIVILEGED.exists():
    PRIVILEGED = LIBEXEC / "aiws-privileged"

USER_HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", USER_HOME / ".config")) / "aiws"
STATE = Path(os.environ.get("XDG_STATE_HOME", USER_HOME / ".local" / "state")) / "aiws"
SHARE = Path(os.environ.get("XDG_DATA_HOME", USER_HOME / ".local" / "share")) / "aiws"
USER_BIN = USER_HOME / ".local" / "bin"

SYSTEM_SETTINGS = Path("/etc/aiws/settings.json")
USER_SETTINGS = CONFIG / "settings.json"
DEFAULT_SETTINGS = DATA / "settings-default.json"

# Shared agent instructions and skills (same convention Omarchy uses)
AGENTS_DIR = USER_HOME / ".agents"
AGENTS_MD = AGENTS_DIR / "AGENTS.md"
AGENTS_SKILLS = AGENTS_DIR / "skills"

UPDATE_LOG = STATE / "update.log"


def ensure_user_dirs() -> None:
    for d in (CONFIG, STATE, SHARE, USER_BIN):
        d.mkdir(parents=True, exist_ok=True)

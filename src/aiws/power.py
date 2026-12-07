"""Power profiles (power-profiles-daemon): one place for CLI, GUI and banner."""
from __future__ import annotations

import shutil
import subprocess

ALIASES = {"max": "performance", "perf": "performance", "performance": "performance",
           "balanced": "balanced", "eco": "power-saver", "saver": "power-saver", "power-saver": "power-saver"}


def available() -> bool:
    return shutil.which("powerprofilesctl") is not None


def _run(*args: str) -> tuple[int, str]:
    try:
        p = subprocess.run(["powerprofilesctl", *args], capture_output=True, text=True, timeout=5)
        return p.returncode, p.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def get() -> str:
    return _run("get")[1] if available() else ""


def profiles() -> list[str]:
    if not available():
        return []
    rc, out = _run("list")
    # profile headers are "  name:" or "* name:"; detail lines are indented 4
    return [line.strip(" *:") for line in out.splitlines()
            if line.rstrip().endswith(":") and not line.startswith("    ")]


def set(profile: str) -> bool:  # noqa: A001
    prof = ALIASES.get(profile, profile)
    return available() and _run("set", prof)[0] == 0

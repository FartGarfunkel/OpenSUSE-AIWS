"""One update for everything: Tumbleweed, Flatpaks, coding agents, Strata,
local models.

`aiws update` runs it all. A plain `zypper dup` (or YaST/Discover) also
pulls the AI side along: the libzypp commit plugin starts the per-user
aiws-agents-update service when a package transaction finishes. A daily user
timer catches agent releases between Tumbleweed snapshots.
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
import subprocess
import sys
import time

from . import agents, models, paths, settings, util


@contextlib.contextmanager
def _lock():
    """One AIWS update at a time; the zypper-triggered run skips if one is going."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    fh = open(paths.STATE / "update.lock", "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        yield False
        return
    try:
        yield True
    finally:
        fcntl.flock(fh, fcntl.LOCK_UN)
        fh.close()


def _log(msg: str) -> None:
    paths.STATE.mkdir(parents=True, exist_ok=True)
    with open(paths.UPDATE_LOG, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def system(yes: bool = False) -> int:
    util.say("Tumbleweed: zypper refresh + dist-upgrade (snapper takes a snapshot first)")
    # Both go through the helper: it keeps one unreachable add-on repository from
    # blocking the whole update (zypper dup refuses to run otherwise).
    if yes or not sys.stdin.isatty():
        return util.privileged("system-update", check=False)
    return util.privileged("system-update", "--interactive", check=False)


def better_blur() -> int:
    """The frosted-Glass KWin effect: matched to KWin, newest upstream release."""
    from pathlib import Path
    if not Path("/usr/share/kwin6-effect-better-blur-dx/built-for").exists() and \
            not Path("/var/lib/aiws/better-blur/quarantine").is_dir():
        return 0
    util.say("Glass blur effect (Better Blur DX)")
    return util.privileged("better-blur", "update", check=False)


def retro_effect() -> int:
    """AIWS Retro's CRT (a KWin effect): matched to KWin, the version AIWS ships."""
    from pathlib import Path
    if not Path("/usr/share/kwin6-effect-aiws-retro/built-for").exists() and \
            not Path("/var/lib/aiws/retro-effect/quarantine").is_dir():
        return 0
    util.say("AIWS Retro CRT effect")
    return util.privileged("retro-effect", "update", check=False)


def flatpak() -> int:
    if not shutil.which("flatpak"):
        return 0
    util.say("Flatpak apps")
    rc = util.run(["flatpak", "update", "--user", "-y", "--noninteractive"], check=False, quiet=True)
    if util.can_sudo_silently():
        rc |= util.run(["sudo", "-n", "flatpak", "update", "--system", "-y", "--noninteractive"],
                       check=False, quiet=True)
    return rc


def strata() -> int:
    b = models.strata_bin()
    if not b:
        return 0
    helptext = util.capture([b, "--help"], timeout=10)
    if "update" not in helptext:
        return 0
    util.say("Strata engine")
    return util.run([b, "update"], check=False)


def local_models() -> int:
    if not models.ollama_up():
        return 0
    names = list(models.installed())
    if not names:
        return 0
    util.say(f"Local models: refreshing {len(names)} (only changed layers download)")
    rc = 0
    for n in names:
        if n.startswith("hf.co/"):
            continue
        try:
            for _ in models.pull_stream(n):
                pass
        except Exception as e:  # noqa: BLE001 - keep going for the rest
            util.warn(f"{n}: {e}")
            rc = 1
    models.sync_agents()
    return rc


APPS_STAMP = "apps-checked"


def _apps_due(hours: float = 20) -> bool:
    """Triggered runs (daily timer, zypper hook) check apps at most once a day."""
    try:
        return time.time() - (paths.STATE / APPS_STAMP).stat().st_mtime > hours * 3600
    except OSError:
        return True


def _stamp_apps() -> None:
    paths.STATE.mkdir(parents=True, exist_ok=True)
    (paths.STATE / APPS_STAMP).touch()


# The zypp commit plugin (system/zypp/aiws-commit-plugin) reads this one's age from
# ~/.local/state/aiws: no new agents update for a few hours after one ran.
AGENTS_STAMP = "agents-checked"


def _stamp_agents() -> None:
    paths.STATE.mkdir(parents=True, exist_ok=True)
    (paths.STATE / AGENTS_STAMP).touch()


def run(*, do_system: bool = True, do_agents: bool = True, yes: bool = False,
        triggered: bool = False) -> int:
    s = settings.load()["updates"]
    with _lock() as got:
        if not got:
            if not triggered:
                util.warn("another AIWS update is running")
            return 0
        _log(f"update start system={do_system} agents={do_agents} triggered={triggered}")
        if do_agents:
            # first: this run's own zypper dup must not queue a second agents update
            _stamp_agents()
        results: dict[str, int] = {}
        if do_system:
            results["system"] = system(yes)
            results["better-blur"] = better_blur()
            results["retro-effect"] = retro_effect()
            if s.get("flatpak", True):
                results["flatpak"] = flatpak()
        if settings.get("apps.auto_update", True) and (do_system or (triggered and _apps_due())):
            # Vendor repos already came with zypper dup; this checks Claude Desktop and
            # the GitHub RPMs, and finishes first-boot installs that are still pending.
            from . import apps
            results["apps"] = apps.update(triggered=triggered)
            _stamp_apps()
        if do_agents and (not triggered or settings.get("agents.auto_update", True)):
            agents.preinstall_pending(quiet=True)
            results["agents"] = agents.update()
            results["strata"] = strata()
            if s.get("ollama_models", False):
                results["models"] = local_models()
            agents.link_instructions(quiet=True)
            agents.link_skills(quiet=True)
        failed = [k for k, v in results.items() if v]
        if do_system and results.get("system") == 0:
            from . import status
            status.write_updates(0)
        _log(f"update end results={results}")
        if s.get("notify", True) and (failed or not triggered):
            if failed:
                util.notify("AIWS update finished with problems", "Failed: " + ", ".join(failed) +
                            f"\nLog: {paths.UPDATE_LOG}", icon="dialog-warning")
            else:
                util.notify("AIWS is up to date", "Tumbleweed, agents and models are current.")
        if failed:
            util.warn("problems with: " + ", ".join(failed))
        else:
            util.say("Everything is up to date.")
        return 1 if failed else 0


def pending_system_updates() -> int:
    """Count of package updates per the local metadata cache (no root)."""
    out = util.capture(["zypper", "--no-refresh", "-q", "list-updates", "--all"], timeout=60)
    return sum(1 for line in out.splitlines() if line.startswith("v "))


def check_and_notify() -> int:
    n = pending_system_updates()
    from . import status
    status.write_updates(n)  # the Plasma widget reads this; it never runs zypper itself
    if n and settings.get("updates.system", "notify") == "notify":
        util.notify(f"{n} Tumbleweed updates available", "Run `aiws update` or click Update in Control Center.",
                    icon="system-software-update")
    print(n)
    return 0

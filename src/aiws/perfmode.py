"""AI Performance mode: one switch for maximum local-AI speed, and back.

Root side (AIWS Core applies it, `aiws-privileged perf-mode on|off` flips it).
Every change records the value it replaced first, so OFF restores exactly what
was there. What it NEVER changes: the inference slice's memory caps and AIWS
Core's memory guard. Full speed must still not be able to freeze the machine.

  ON   power profile "performance" (power-profiles-daemon), or the CPU
       "performance" governor where there is no daemon; turbo allowed
       AMD GPU held at high clocks, NVIDIA persistence mode
       inference slice gets 2x CPU / IO weight over the desktop (was 0.4x)
       Ollama keeps models loaded and runs at normal priority
       background disk maintenance (btrfs balance/scrub/trim, fstrim) paused
  OFF  all of it put back

The switch lives in /var/lib/aiws/core/ai-performance (survives reboots: Core
re-applies it at boot); what was changed is in /run/aiws/perf.json.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

FLAG = Path("/var/lib/aiws/core/ai-performance")
RUN = Path("/run/aiws")
SAVED = RUN / "perf.json"
LOCK = RUN / "perf.lock"
SLICE = "aiws-inference.slice"
OLLAMA_DROPIN = Path("/run/systemd/system/ollama.service.d/60-aiws-performance.conf")
PAUSE_TIMERS = ("btrfs-balance.timer", "btrfs-scrub.timer", "btrfs-trim.timer", "btrfs-defrag.timer",
                "fstrim.timer")
SLICE_WEIGHT = "200"


def _sh(*cmd: str, timeout: float = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def _read(p: Path) -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return ""


def _write(p: Path, v: str) -> bool:
    try:
        p.write_text(v)
        return True
    except OSError:
        return False


@contextmanager
def _locked():
    RUN.mkdir(parents=True, exist_ok=True)
    os.chmod(RUN, 0o755)
    with open(LOCK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _load() -> dict:
    try:
        return json.loads(SAVED.read_text())
    except (OSError, ValueError):
        return {}


def _store(d: dict) -> None:
    tmp = SAVED.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o644)
    os.replace(tmp, SAVED)


def is_on() -> bool:
    return FLAG.exists()


def status() -> dict:
    """World-readable summary for `aiws perf`, the bar widget and the HUD."""
    s = _load()
    on = is_on()
    try:            # the bar widget draws itself like the desktop it is on
        from . import retro
        in_retro = retro.running()
    except Exception:  # noqa: BLE001
        in_retro = False
    return {"on": on, "applied": bool(s) and on, "since": s.get("since") if on else None,
            "notes": s.get("notes", []) if on else [], "retro": in_retro}


# ---- the individual tunings: each returns a note, saves what it replaced ---------

def _power(saved: dict) -> str | None:
    if shutil.which("powerprofilesctl"):
        rc, profs = _sh("powerprofilesctl", "list", timeout=5)
        if rc == 0 and "performance:" in profs:
            cur = _sh("powerprofilesctl", "get", timeout=5)[1]
            saved.setdefault("ppd", cur)
            if cur != "performance":
                _sh("powerprofilesctl", "set", "performance", timeout=5)
            return "power profile: performance"
    govs = sorted(Path("/sys/devices/system/cpu/cpufreq").glob("policy*/scaling_governor"))
    changed = {}
    for g in govs:
        avail = _read(g.parent / "scaling_available_governors").split()
        cur = _read(g)
        if "performance" in avail and cur != "performance" and _write(g, "performance"):
            changed[str(g)] = cur
    if changed:
        saved.setdefault("governors", {}).update(changed)
    if govs:
        return "CPU governor: performance"
    return None


def _turbo(saved: dict) -> str | None:
    nt = Path("/sys/devices/system/cpu/intel_pstate/no_turbo")
    if _read(nt) == "1" and _write(nt, "0"):
        saved["no_turbo"] = "1"
        return "turbo boost on"
    boost = Path("/sys/devices/system/cpu/cpufreq/boost")
    if _read(boost) == "0" and _write(boost, "1"):
        saved["boost"] = "0"
        return "turbo boost on"
    return None


def _gpus(saved: dict) -> list[str]:
    notes = []
    for lvl in Path("/sys/class/drm").glob("card[0-9]*/device/power_dpm_force_performance_level"):
        cur = _read(lvl)
        if cur and cur != "high" and _write(lvl, "high"):
            saved.setdefault("amd_dpm", {})[str(lvl)] = cur
            notes.append("AMD GPU: high clocks")
    if shutil.which("nvidia-smi"):
        rc, out = _sh("nvidia-smi", "--query-gpu=persistence_mode", "--format=csv,noheader", timeout=10)
        if rc == 0 and "Disabled" in out and _sh("nvidia-smi", "-pm", "1", timeout=10)[0] == 0:
            saved["nvidia_pm"] = True
            notes.append("NVIDIA GPU: persistence mode")
    return notes


def _slice(saved: dict) -> str | None:
    rc, out = _sh("systemctl", "show", SLICE, "-p", "CPUWeight", "-p", "IOWeight", "-p", "LoadState")
    if rc != 0 or "LoadState=loaded" not in out:
        return None
    vals = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    saved.setdefault("slice", {"CPUWeight": vals.get("CPUWeight", "40"), "IOWeight": vals.get("IOWeight", "40")})
    _sh("systemctl", "set-property", "--runtime", SLICE, f"CPUWeight={SLICE_WEIGHT}", f"IOWeight={SLICE_WEIGHT}")
    return "local AI gets priority over the desktop (memory caps unchanged)"


def _ollama_idle() -> bool:
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as r:
            return not json.loads(r.read() or b"{}").get("models")
    except Exception:  # noqa: BLE001 - not running: nothing to restart anyway
        return True


def _ollama(saved: dict, on: bool) -> str | None:
    if not Path("/usr/lib/systemd/system/ollama.service").exists() and not shutil.which("ollama"):
        return None
    if on:
        OLLAMA_DROPIN.parent.mkdir(parents=True, exist_ok=True)
        OLLAMA_DROPIN.write_text(
            "# AIWS AI Performance mode (runtime; removed when the mode is switched off)\n"
            "[Service]\n"
            "# keep models in memory between requests (AIWS Core still unloads idle\n"
            "# models when memory runs short)\n"
            "Environment=OLLAMA_KEEP_ALIVE=-1\n"
            "Nice=0\n")
        saved["ollama"] = True
    else:
        OLLAMA_DROPIN.unlink(missing_ok=True)
    _sh("systemctl", "daemon-reload")
    if _sh("systemctl", "is-active", "--quiet", "ollama.service")[0] == 0:
        if _ollama_idle():
            _sh("systemctl", "try-restart", "ollama.service", timeout=60)
            return "Ollama: models stay loaded" if on else None
        return "Ollama: models stay loaded (from the next model start)" if on else None
    return "Ollama: models stay loaded" if on else None


def _timers(saved: dict) -> str | None:
    stopped = []
    for t in PAUSE_TIMERS:
        if _sh("systemctl", "is-active", "--quiet", t)[0] == 0 and _sh("systemctl", "stop", t)[0] == 0:
            stopped.append(t)
    if stopped:
        saved.setdefault("timers", []).extend(x for x in stopped if x not in saved.get("timers", []))
    return "background disk maintenance paused" if saved.get("timers") else None


# ---- apply / revert ----------------------------------------------------------------

def apply() -> list[str]:
    """Switch everything to full speed (idempotent: re-running keeps the first saved values)."""
    with _locked():
        saved = _load()
        saved.setdefault("since", int(time.time()))
        notes = []
        for fn in (_power, _turbo):
            n = fn(saved)
            if n:
                notes.append(n)
        notes += _gpus(saved)
        for n in (_slice(saved), _ollama(saved, True), _timers(saved)):
            if n:
                notes.append(n)
        if not any(n.startswith(("power profile", "CPU governor")) for n in notes):
            notes.insert(0, "no CPU speed control on this machine (virtual machine?)")
        saved["notes"] = notes
        _store(saved)
        return notes


def revert() -> list[str]:
    """Put back exactly what apply() changed."""
    with _locked():
        s = _load()
        notes = []
        if "ppd" in s and shutil.which("powerprofilesctl"):
            _sh("powerprofilesctl", "set", s["ppd"] or "balanced", timeout=5)
            notes.append(f"power profile: {s['ppd'] or 'balanced'}")
        for path, gov in s.get("governors", {}).items():
            _write(Path(path), gov)
        if s.get("governors"):
            notes.append("CPU governor restored")
        if s.get("no_turbo"):
            _write(Path("/sys/devices/system/cpu/intel_pstate/no_turbo"), s["no_turbo"])
        if s.get("boost"):
            _write(Path("/sys/devices/system/cpu/cpufreq/boost"), s["boost"])
        for path, lvl in s.get("amd_dpm", {}).items():
            _write(Path(path), lvl)
        if s.get("nvidia_pm"):
            _sh("nvidia-smi", "-pm", "0", timeout=10)
        if s.get("slice"):
            _sh("systemctl", "set-property", "--runtime", SLICE,
                f"CPUWeight={s['slice']['CPUWeight']}", f"IOWeight={s['slice']['IOWeight']}")
            notes.append("desktop priority restored")
        if s.get("ollama") or OLLAMA_DROPIN.exists():
            _ollama(s, False)
        for t in s.get("timers", []):
            _sh("systemctl", "start", t)
        if s.get("timers"):
            notes.append("background maintenance resumed")
        SAVED.unlink(missing_ok=True)
        return notes


def set_mode(on: bool, by: str = "root") -> list[str]:
    if on:
        FLAG.parent.mkdir(parents=True, exist_ok=True)
        FLAG.write_text(json.dumps({"on": True, "by": by, "t": int(time.time())}) + "\n")
        os.chmod(FLAG, 0o644)
        return apply()
    FLAG.unlink(missing_ok=True)
    return revert()

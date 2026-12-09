"""`aiws status --json`: one fast snapshot for panels and widgets.

The Plasma widget (data/plasma/plasmoids/org.opensuse.aiws) polls this every
15-60 s, so it has to stay cheap:

* agent versions are cached in ~/.cache/aiws/status-cache.json for 10 minutes
  (keyed by binary path + mtime, so an update shows at once); misses run in
  parallel with a short timeout;
* Ollama, the power profile and the /proc scan for running agents happen
  concurrently;
* pending system updates come from a cache file that `aiws update --check`
  (the aiws-update-check timer) writes; zypper is never run here.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import __version__, agents, hw, models, paths, security, util

CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", paths.USER_HOME / ".cache")) / "aiws"
STATUS_CACHE = CACHE_DIR / "status-cache.json"
UPDATES_CACHE = CACHE_DIR / "updates.json"
VERSION_TTL = 600


# ---- small caches -------------------------------------------------------------

def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(p: Path, data: dict) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{os.getpid()}")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, p)
    except OSError:
        pass


def write_updates(pending: int) -> None:
    """Called by `aiws update --check` (timer) and after `aiws update`."""
    _write_json(UPDATES_CACHE, {"pending": int(pending), "t": int(time.time())})


def updates() -> dict:
    d = _read_json(UPDATES_CACHE)
    t = d.get("t")
    return {"pending": int(d.get("pending", 0) or 0), "checked": t,
            "age_s": int(time.time() - t) if t else None}


def _agent_versions(installed: list[agents.Agent]) -> dict[str, str]:
    cache = _read_json(STATUS_CACHE).get("versions", {})
    now = time.time()
    out: dict[str, str] = {}
    todo: list[tuple[agents.Agent, str, float]] = []
    for a in installed:
        p = a.path or ""
        try:
            mtime = os.stat(p).st_mtime
        except OSError:
            mtime = 0
        c = cache.get(a.id) or {}
        if c.get("path") == p and c.get("mtime") == mtime and now - c.get("t", 0) < VERSION_TTL:
            out[a.id] = c.get("version", "")
        else:
            todo.append((a, p, mtime))
    if todo:
        def ver(a: agents.Agent) -> str:
            raw = util.capture([a.path, "--version"], timeout=4)
            m = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-+.\w]*)?", raw)
            return m.group(0) if m else (raw.strip().splitlines() or [""])[0][:30]
        with cf.ThreadPoolExecutor(max_workers=min(8, len(todo))) as ex:
            got = list(ex.map(lambda x: ver(x[0]), todo))
        for (a, p, mtime), v in zip(todo, got):
            out[a.id] = v
            cache[a.id] = {"path": p, "mtime": mtime, "t": now, "version": v}
        keep = {a.id for a in installed}
        _write_json(STATUS_CACHE, {"versions": {k: v for k, v in cache.items() if k in keep}})
    return out


def _running_commands(commands: set[str]) -> set[str]:
    """Which agent commands have a live process of this user (argv[0] or a
    node/bun script in argv[1])."""
    found: set[str] = set()
    uid = os.getuid()
    try:
        pids = [d for d in os.listdir("/proc") if d.isdigit()]
    except OSError:
        return found
    for pid in pids:
        try:
            if os.stat(f"/proc/{pid}").st_uid != uid:
                continue
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")[:2]
        except OSError:
            continue
        for a in argv:
            name = os.path.basename(a.decode(errors="replace"))
            if name in commands:
                found.add(name)
                break
    return found


def _power() -> tuple[str, list[str]]:
    """(active profile, available profiles). busctl is a C binary;
    powerprofilesctl is Python and costs ~150 ms."""
    if shutil.which("busctl"):
        for svc, obj in (("org.freedesktop.UPower.PowerProfiles", "/org/freedesktop/UPower/PowerProfiles"),
                         ("net.hadess.PowerProfiles", "/net/hadess/PowerProfiles")):
            try:
                r = subprocess.run(["busctl", "--system", "get-property", svc, obj, svc, "ActiveProfile", "Profiles"],
                                   capture_output=True, text=True, timeout=1.5)
            except (OSError, subprocess.SubprocessError):
                break
            m = re.match(r's "([^"]*)"', r.stdout.strip())
            if r.returncode == 0 and m:
                return m.group(1), re.findall(r'"Profile" s "([^"]+)"', r.stdout)
    from . import power
    return power.get(), power.profiles()


def _desk_window() -> str:
    """KWin's id of the Desktop Shell window (Plasma), for the AIWS button's live
    preview: KWin's window search (the KRunner windows runner) knows every window."""
    if not os.environ.get("WAYLAND_DISPLAY") or "KDE" not in os.environ.get("XDG_CURRENT_DESKTOP", ""):
        return ""
    try:
        r = subprocess.run(["busctl", "--user", "call", "org.kde.KWin", "/WindowsRunner", "org.kde.krunner1",
                            "Match", "s", "Desktop Shell", "--json=short"], capture_output=True, text=True, timeout=2)
        for m in json.loads(r.stdout or "{}").get("data", [[]])[0]:
            if m[1] == "Desktop Shell" and "{" in m[0]:
                return m[0][m[0].index("{"):]
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    return ""


def _hands() -> dict:
    """AIWS Hands chip for the widget: in_control = an agent is using the screen/input right now."""
    try:
        from .hands import guard
    except ImportError:
        return {"installed": False, "in_control": False}
    try:
        return guard.summary()
    except Exception:  # noqa: BLE001 - the widget poll must never fail on this
        return {"installed": True, "in_control": False}


# ---- the snapshot -------------------------------------------------------------

POWER_SHORT = {"performance": "max", "balanced": "balanced", "power-saver": "eco"}


def collect() -> dict:
    from . import doctor

    t0 = time.monotonic()
    cat = agents.catalog()
    inst = [a for a in cat if a.installed]
    commands = {a.command for a in inst}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        f_vers = ex.submit(_agent_versions, inst)
        f_run = ex.submit(_running_commands, commands)
        f_up = ex.submit(models.ollama_up)
        f_power = ex.submit(_power)
        f_mach = ex.submit(hw.machine)
        f_pw = ex.submit(security.is_passwordless)
        up = f_up.result()
        f_inst = ex.submit(models.installed) if up else None
        f_ps = ex.submit(models.running) if up else None
        vers, running_cmds, mach = f_vers.result(), f_run.result(), f_mach.result()
        m_inst = f_inst.result() if f_inst else {}
        m_run = f_ps.result() if f_ps else {}
        prof, profs = f_power.result()
        passwordless = f_pw.result()

    default = agents.default_id()
    try:
        from . import usage
        use = usage.collect()
    except Exception:  # noqa: BLE001 - meters are optional
        use = {}
    agent_rows = [{
        "id": a.id, "name": a.name, "vendor": a.vendor, "command": a.command,
        "description": a.description, "homepage": a.homepage,
        "installed": a.installed, "version": vers.get(a.id, "") if a.installed else "",
        "default": a.id == default, "running": a.command in running_cmds,
        "usage": use.get(a.id),
    } for a in cat]

    # Models: installed Ollama models with their fit for this PC.
    _, catalog_models = models.catalog()
    by_id = {m.id: m for m in catalog_models}
    norm = lambda n: n if ":" in n.split("/")[-1] else n + ":latest"  # noqa: E731
    by_norm = {norm(k): v for k, v in by_id.items()}
    run_norm = {norm(k) for k in m_run}
    model_rows = []
    for name, info in sorted(m_inst.items()):
        m = by_id.get(name) or by_norm.get(norm(name))
        det = info.get("details", {})
        size_gb = round(info.get("size", 0) / 1e9, 2)
        probe = m or models.Model(name, name, "installed", "chat", size_gb)
        r = m_run.get(name) or next((v for k, v in m_run.items() if norm(k) == norm(name)), None)
        model_rows.append({
            "id": name, "name": m.name if m else name, "kind": m.kind if m else "chat",
            "size_gb": size_gb, "params": det.get("parameter_size", ""), "quant": det.get("quantization_level", ""),
            "fit": models.fit_for(probe, mach), "loaded": norm(name) in run_norm,
            "vram_gb": round((r or {}).get("size_vram", 0) / 1e9, 2),
            "embedding": "embed" in name or (m is not None and m.kind == "embed"),
        })
    best = models.best_for_machine()
    loaded = [x["id"] for x in model_rows if x["loaded"]] or sorted(m_run)
    from .shell import write_prompt_cache   # the fish right prompt reads this, never the network
    write_prompt_cache(default, loaded)

    st = doctor.core_state()
    age = int(time.time()) - int(st.get("t", 0)) if st else None
    failed = st.get("failed_units") or []
    events = doctor.core_events(5)
    recent_bad = [e for e in events if e.get("level") in ("warn", "error")
                  and time.time() - e.get("t", 0) < 3600]
    core_running = bool(st) and age is not None and age < 180
    psi_some = float(st.get("psi_some", 0) or 0)
    core_ok = core_running and not failed and psi_some < 20 and not recent_bad
    problems = []
    if not core_running:
        problems.append("AIWS Core is not running" if not st else f"Core state is stale ({age}s old)")
    if failed:
        problems.append(f"{len(failed)} failed unit{'s' if len(failed) != 1 else ''}: {', '.join(failed[:3])}")
    if psi_some >= 20:
        problems.append(f"memory pressure {psi_some:.0f}%")
    if recent_bad:
        problems.append(f"{recent_bad[-1].get('kind', '')}: {recent_bad[-1].get('msg', '')}")

    gpu = mach.best_gpu
    upd = updates()
    return {
        "version": __version__,
        "t": int(time.time()),
        "agents": agent_rows,
        "default_agent": default,
        "agents_running": sorted(a["id"] for a in agent_rows if a["running"]),
        "models": {
            "ollama_installed": models.ollama_installed(),
            "ollama_up": up,
            "installed": model_rows,
            "loaded": loaded,
            "best": ({"id": best.id, "name": best.name, "size_gb": best.size_gb, "kind": best.kind,
                      "note": best.note} if best else None),
        },
        "account": {"user": os.environ.get("USER") or paths.USER_HOME.name, "passwordless": passwordless},
        "power": {"profile": prof, "short": POWER_SHORT.get(prof, prof), "available": bool(prof),
                  "choices": [POWER_SHORT.get(x, x) for x in ("performance", "balanced", "power-saver")
                              if x in profs] or ([POWER_SHORT.get(prof, prof)] if prof else [])},
        "perf": _perf(),
        "core": {
            "running": core_running, "ok": core_ok, "age_s": age,
            "psi_some": psi_some, "psi_full": float(st.get("psi_full", 0) or 0),
            "failed_units": len(failed), "failed_unit_names": failed,
            "disk_free_pct": st.get("disk_free_pct"),
            "problems": problems,
            "events": [{"t": e.get("t"), "level": e.get("level"), "kind": e.get("kind"), "msg": e.get("msg")}
                       for e in events],
        },
        "machine": {
            "cpu": mach.cpu, "cores": mach.cores, "threads": mach.threads, "ram_gib": round(mach.ram_gib, 1),
            "gpu": gpu.name if gpu else "", "vram_gib": round(gpu.vram_gib, 1) if gpu else 0,
            "accel": mach.accel, "model_budget_gib": round(mach.model_budget_gib, 1),
            "strata_capable": mach.strata_capable,
        },
        "updates": upd,
        "hands": _hands(),
        "desk_window": _desk_window(),
        # the AIWS panel widget draws itself as a phosphor terminal inside AIWS Retro
        "retro": {"running": os.environ.get("AIWS_DESKTOP") == "retro"},
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
    }


def main_json() -> int:
    print(json.dumps(collect(), ensure_ascii=False))
    return 0


def _perf() -> dict:
    try:
        from . import perfmode
        return perfmode.status()
    except Exception:  # noqa: BLE001 - status must always answer
        return {"on": False, "applied": False, "since": None, "notes": []}

"""`aiws doctor`: collect what is wrong, then let AI explain it.

The report is facts only (failed units, errors this boot, Core events,
disk, memory, recent updates). `--agent` hands it to your default coding
agent with instructions to diagnose and ask before changing anything;
`--local [model]` asks a local model for an offline summary.
`aiws core watch` turns Core warnings into notifications with a
"Diagnose" button.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import agents, desktop, hw, models, paths, util

CORE_STATE = Path("/var/lib/aiws/core/state.json")
CORE_EVENTS = Path("/var/lib/aiws/core/events.jsonl")


def _cmd(cmd: list[str], timeout: float = 20, root: bool = False) -> str:
    if root and os.geteuid() != 0 and util.can_sudo_silently():
        cmd = ["sudo", "-n", *cmd]
    return util.capture(cmd, timeout=timeout).strip()


def core_state() -> dict:
    try:
        return json.loads(CORE_STATE.read_text())
    except (OSError, ValueError):
        return {}


def core_events(n: int = 20) -> list[dict]:
    try:
        return [json.loads(x) for x in CORE_EVENTS.read_text().splitlines()[-n:]]
    except (OSError, ValueError):
        return []


def report(crash: str | None = None) -> str:
    m = hw.machine()
    st = core_state()
    try:
        import psutil
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        mem = (f"RAM {util.human_bytes(vm.total - vm.available)} used of {util.human_bytes(vm.total)}, "
               f"swap {util.human_bytes(sw.used)} of {util.human_bytes(sw.total)}")
    except ImportError:
        mem = "?"
    sec = [
        "# AIWS doctor report",
        f"time: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"os: {_cmd(['sh', '-c', '. /etc/os-release; echo $PRETTY_NAME $VERSION_ID'])}, kernel {os.uname().release}",
        f"machine: {m.cpu}, {m.ram_gib:.0f} GiB RAM, gpus: {', '.join(g.name for g in m.gpus) or 'none'}",
        f"desktop: {desktop.current()}",
        f"memory: {mem}; PSI some={st.get('psi_some', '?')} full={st.get('psi_full', '?')}",
        f"disk: {_cmd(['df', '-h', '/', '/home'])}",
        "",
        "## Failed systemd units",
        _cmd(["systemctl", "--failed", "--no-legend", "--plain"]) or "none",
        "## Failed user units",
        _cmd(["systemctl", "--user", "--failed", "--no-legend", "--plain"]) or "none",
        "## Errors this boot (journal -p err, last 60)",
        _cmd(["journalctl", "-b", "-p", "err", "-n", "60", "--no-pager", "-q"], root=True, timeout=30) or "none",
        "## AIWS Core events (latest)",
        "\n".join(f"{time.strftime('%m-%d %H:%M', time.localtime(e['t']))} [{e['level']}] {e['kind']}: {e['msg']}"
                  for e in core_events()) or "none (is aiws-core.service running?)",
        "## Boot health",
        json.dumps(st.get("boot", {})) or "?",
        "## Recent package changes (zypp history)",
        _cmd(["sh", "-c", "grep -v '^#' /var/log/zypp/history | tail -n 25 | cut -d'|' -f1-4"], root=True)
        or "unavailable",
        "## Snapshots",
        _cmd(["snapper", "list", "--disable-used-space"], root=True, timeout=30)[-1500:] or "unavailable",
        "## AIWS update log",
        _cmd(["tail", "-n", "15", str(paths.UPDATE_LOG)]) or "none",
        "## Recent crashes",
        _cmd(["coredumpctl", "list", "--no-pager", "-q", "--since=-2d"])[-1200:] or "none",
        "## Ollama",
        f"{'up ' + models.ollama_version() if models.ollama_up() else 'not running'}; loaded: "
        f"{', '.join(models.running()) or 'none'}",
    ]
    if crash:   # one specific crash first: what the user clicked "Diagnose" on
        sec[1:1] = ["", f"## The crash to diagnose ({crash})",
                    _cmd(["coredumpctl", "info", "--no-pager", crash], root=True, timeout=60)[-6000:]
                    or "details unavailable", ""]
    return "\n".join(sec) + "\n"


PROMPT = """You are the AIWS doctor for this openSUSE Tumbleweed (AIWS) machine.
Read the report in {path}. Then:
1. Explain in plain words what is wrong (or say the system looks healthy).
2. Investigate with read-only commands first (journalctl -u, systemctl status, snapper list, zypper history).
3. Propose fixes, most likely first. For anything that changes the system, show the exact commands,
   take a snapper snapshot first (`sudo snapper create -d "doctor: <fix>"`), and ask me before running them.
Use the aiws skill for how this OS works."""


CRASH_PROMPT = """A program just crashed on this openSUSE Tumbleweed (AIWS) machine. Read the report in {path};
the section "The crash to diagnose" has its backtrace and log. Explain in plain words what crashed and the
most likely cause, check whether a pending update or a known bug fixes it (zypper, snapper, journalctl),
and propose fixes. Ask me before changing anything; take a snapper snapshot first. Use the aiws skill."""


def save_report(crash: str | None = None) -> Path:
    out = paths.STATE / "doctor" / time.strftime("report-%Y%m%d-%H%M%S.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(crash))
    return out


def run(mode: str = "print", model: str | None = None, window: bool = False, crash: str | None = None) -> int:
    if crash is not None and not re.fullmatch(r"[0-9]{1,10}|[A-Za-z0-9_.+/-]{1,200}", crash):
        util.die("--crash takes a PID or a program name/path")
    if mode == "print":
        print(report(crash))
        return 0
    path = save_report(crash)
    if mode == "agent":
        if not agents.default_id():
            util.die(f"report saved to {path}. Pick a default agent to diagnose it: aiws agent default <name>")
        argv = agents.command_line(None, (CRASH_PROMPT if crash else PROMPT).format(path=path))
        if window:
            return desktop.open_terminal(argv, cwd=str(path.parent), title="AIWS Doctor", app_id="aiws-doctor")
        os.chdir(path.parent)
        os.execvp(argv[0], argv)
    if mode == "local":
        if not models.ollama_up():
            util.die("Ollama is not running. Try: aiws models pull " + (getattr(models.best_for_machine(), "id", "qwen3:4b")))
        name = model or next(iter(models.installed()), None) or util.die("no local model installed")
        body = {"model": name, "stream": False, "prompt":
                "Diagnose this Linux system report. Be brief: problems first, then likely causes, "
                "then safe fixes with commands.\n\n" + path.read_text()[:12000]}
        import urllib.request
        req = urllib.request.Request(models.host() + "/api/generate", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        util.say(f"asking {name} (local, offline)…")
        with urllib.request.urlopen(req, timeout=900) as r:
            print(json.load(r).get("response", ""))
        print(f"\n{util.DIM}full report: {path}{util.RESET}")
        return 0
    return 1


# ---- notifications ------------------------------------------------------------

def watch() -> int:
    """User session: turn new Core warnings/errors into notifications."""
    seen = CORE_EVENTS.stat().st_size if CORE_EVENTS.exists() else 0
    have_actions = bool(shutil.which("notify-send"))
    tick = 0
    while True:
        time.sleep(5)
        tick += 1
        if tick % 3 == 0:   # every 15 s: the desk is part of the desktop, keep it there
            try:
                from . import desk
                desk.keepalive()
            except Exception:  # noqa: BLE001 - notifications must keep working
                pass
        try:
            size = CORE_EVENTS.stat().st_size
        except OSError:
            continue
        if size < seen:
            seen = 0
        if size == seen:
            continue
        with open(CORE_EVENTS, encoding="utf-8") as f:
            f.seek(seen)
            new = f.read()
        seen = size
        for line in new.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not have_actions:
                continue
            if e.get("level") not in ("warn", "error"):
                if e.get("notify"):   # plain news, e.g. first-boot apps installed
                    subprocess.Popen(["notify-send", "-a", "AIWS", "-i", "aiws", f"AIWS · {e.get('kind', '')}",
                                      e.get("msg", "")], start_new_session=True,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                continue
            urgency = "critical" if e["level"] == "error" else "normal"
            if e.get("kind") == "crash":
                if e.get("uid") not in (None, os.getuid()) and int(e.get("uid") or 0) >= 1000:
                    continue                     # another user's program: their session reports it
                target = str(e.get("pid") or e.get("exe") or "")
                subprocess.Popen(["sh", "-c",
                                  'r=$(notify-send -a "AIWS Core" -i tools-report-bug -u normal '
                                  '-A diagnose="Diagnose with AI" "$1" "$2"); '
                                  '[ "$r" = diagnose ] && aiws doctor --agent --window --crash "$3"',
                                  "sh", f"AIWS · {e['msg']}",
                                  "Your agent can read the crash report and suggest a fix.", target],
                                 start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                continue
            # notify-send --action blocks until clicked/closed, so run it detached
            subprocess.Popen(["sh", "-c",
                              'r=$(notify-send -a "AIWS Core" -i aiws -u "$1" -A diagnose="Diagnose with AI" '
                              '"$2" "$3"); [ "$r" = diagnose ] && aiws doctor --agent --window',
                              "sh", urgency, f"AIWS Core · {e['kind']}", e["msg"]],
                             start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def status() -> int:
    st = core_state()
    G, D, R = util.GREEN, util.DIM, util.RESET
    if not st:
        print("AIWS Core is not running (sudo systemctl enable --now aiws-core.service)")
        return 1
    age = int(time.time()) - st.get("t", 0)
    b = st.get("boot", {})
    print(f"{G}AIWS Core{R} {'running' if age < 60 else f'stale ({age}s old)'}")
    print(f"  memory pressure   some {st.get('psi_some', 0):.1f}%  full {st.get('psi_full', 0):.1f}%")
    print(f"  power             {st.get('power_profile', '?')}{' (boosted for inference)' if st.get('boosted') else ''}")
    print(f"  models loaded     {', '.join(st.get('models_loaded') or []) or 'none'}")
    print(f"  disk free         {st.get('disk_free_pct', '?')}%   btrfs errors {st.get('btrfs_errors', 0)}")
    print(f"  failed units      {', '.join(st.get('failed_units') or []) or 'none'}")
    print(f"  boot              snapshot {b.get('snapshot', '?')}, known good {b.get('known_good', '?')}, "
          f"failed boots {b.get('failed_boots', 0)}")
    ev = core_events(8)
    if ev:
        print(f"{D}  recent:{R}")
        for e in ev:
            print(f"   {time.strftime('%m-%d %H:%M', time.localtime(e['t']))} {e['level']:5} {e['kind']}: {e['msg']}")
    return 0

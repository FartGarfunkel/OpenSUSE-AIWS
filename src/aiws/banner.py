"""`aiws banner`: the greeting in the desktop shell. Real data only, fast."""
from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import time

from . import __version__, agents, hw, models, settings, util

G, T, D, B, R = util.GREEN, util.TEAL, util.DIM, util.BOLD, util.RESET
if not G and os.environ.get("TERM", "dumb") != "dumb":   # banner is always for a terminal
    G, T, D, B, R = ("\033[38;2;115;186;37m", "\033[38;2;53;185;171m", "\033[2m", "\033[1m", "\033[0m")

LOGO = [
    "     ▄▄████▄▄     ",
    "   ▄██▀▀  ▀▀██▄   ",
    "  ██▀  ▄██▄  ▀██  ",
    "  ██  ██  ██  ██  ",
    "  ██▄  ▀▀  ▄██▀   ",
    "   ▀██▄▄▄▄██▀  ●  ",
    "     ▀▀████▀▀     ",
]


def power_profile() -> str:
    from . import power
    return power.get()


def _uptime() -> str:
    with open("/proc/uptime") as f:
        s = int(float(f.read().split()[0]))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return (f"{d}d " if d else "") + f"{h}h {s // 60}m"


def lines() -> list[str]:
    m = hw.machine()
    g = m.best_gpu
    gpu = f"{g.name}" + (f" · {g.vram_gib:.0f} GiB" if g and g.vram_bytes else "") if g else "none"
    try:
        import psutil
        vm = psutil.virtual_memory()
        mem = f"{(vm.total - vm.available) / 2**30:.1f} / {vm.total / 2**30:.1f} GiB"
    except ImportError:
        mem = f"{m.ram_gib:.1f} GiB"
    from . import security
    nopass = security._in_group(os.environ.get("USER", ""), security.NOPASS_GROUP)
    d = settings.get("agents.default", "") or "none (aiws agent default <name>)"
    if models.ollama_up():
        run = list(models.running())
        mod = f"{len(models.installed())} local · " + (f"{G}▶ {', '.join(run)}{R}" if run else "idle")
    else:
        mod = f"{D}Ollama off · aiws models pull {getattr(models.best_for_machine(), 'id', 'qwen3:4b')}{R}"
    pp = power_profile()
    cpu = m.cpu.replace("(R)", "").replace("(TM)", "").replace(" CPU", "")
    kv = [
        ("host", f"{os.environ.get('USER', '')}@{socket.gethostname()}"),
        ("os", f"openSUSE Tumbleweed · AIWS {__version__}"),
        ("kernel", platform.release()),
        ("uptime", _uptime()),
        ("cpu", f"{cpu} · {m.threads}t"),
        ("gpu", f"{gpu} · accel {m.accel}"),
        ("memory", mem),
        ("account", f"{G}passwordless{R}" if nopass else "password prompts on"),
        ("power", (f"{G}⚡ performance{R}" if pp == "performance" else pp) or "n/a"),
        ("agent", d),
        ("models", mod),
    ]
    import re
    import shutil as _sh
    cols = _sh.get_terminal_size((100, 30)).columns
    show_logo = cols >= 72
    room = cols - (len(LOGO[0]) + 14 if show_logo else 12)

    def fit(v: str) -> str:
        plain = re.sub(r"\033\[[0-9;]*m", "", v)
        if len(plain) <= room:
            return v
        return plain[: max(room - 1, 8)] + "…"

    out = []
    for i in range(max(len(LOGO) if show_logo else 0, len(kv))):
        logo = (f"{G}{LOGO[i]}{R}" if i < len(LOGO) else " " * len(LOGO[0])) if show_logo else ""
        if i < len(kv):
            k, v = kv[i]
            out.append(f" {logo}{'  ' if show_logo else ''}{T}{B}{k:>8}{R}  {fit(v)}")
        else:
            out.append(f" {logo}")
    out.append("")
    hint = "a agent · Super+K keys · aiws models ui · aiws control · up update"
    out.append(f" {D}{hint if len(hint) < cols else 'Super+K: keys · aiws --help'}{R}")
    return out


def main() -> int:
    t = time.time()
    print("\n".join(lines()))
    if os.environ.get("AIWS_DEBUG"):
        print(f"{time.time() - t:.2f}s")
    return 0

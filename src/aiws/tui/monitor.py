"""AIWS monitor: a full-screen system + AI monitor for the terminal.

``aiws monitor`` replaces btop/htop on an AIWS machine. Besides CPU, memory,
GPU, disk, network and sensors it shows what matters on an AI workstation:
whether Ollama is up, which models sit in (V)RAM, and which coding agents are
running and what they cost.

Design notes
  * All sampling (psutil, /sys, nvidia-smi) runs in a worker thread through
    ``asyncio.to_thread``; the UI thread only formats and paints.
  * Ollama is polled in its own thread at most every 2 seconds, because its
    HTTP calls may wait for their timeout when the service is wedged.
  * Graphs are drawn here with braille cells (2x4 dots per character) and a
    vertical colour gradient. The history is resampled to the widget width,
    so a graph always spans ``monitor.history_seconds`` whatever its size.
"""
from __future__ import annotations

import asyncio
import math
import os
import platform
import re
import signal
import socket
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from typing import Iterable, Sequence

import psutil
from rich.style import Style
from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widget import Widget
from textual.widgets import Button, DataTable, Footer, Input, Label, Static

import aiws
from aiws import agents as agents_mod
from aiws import hw, models, settings

# ---- palette -----------------------------------------------------------------

GREEN = "#73ba25"      # geeko green
TEAL = "#35b9ab"
BLUE = "#21a4df"
PINE = "#173f4f"
BG = "#0d1117"
SURFACE = "#161b22"
TRACK = "#1c232c"
BORDER = "#2d333b"
MUTED = "#7d8590"
FAINT = "#3d444d"
TEXT = "#c9d1d9"
YELLOW = "#e3b341"
ORANGE = "#f0883e"
RED = "#f85149"
PURPLE = "#a371f7"
PINK = "#db61a2"

GRAD_CPU = (TEAL, GREEN, YELLOW, RED)
GRAD_LOAD = (GREEN, GREEN, YELLOW, ORANGE, RED)     # bars: by fill position
GRAD_MEM = ("#1a6a96", BLUE, TEAL, GREEN)
GRAD_GPU = ("#5a32a3", PURPLE, PINK)
GRAD_VRAM = ("#5a32a3", PURPLE)
GRAD_TEMP = (TEAL, GREEN, YELLOW, RED)
GRAD_DOWN = ("#2f5c10", GREEN, "#a5d86b")
GRAD_UP = ("#1b5e57", TEAL, "#7fe0d5")
GRAD_READ = ("#6b4a07", YELLOW)
GRAD_WRITE = ("#7a3510", ORANGE)

COMPACT_W = 120
COMPACT_H = 34


# ---- small helpers --------------------------------------------------------------

def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _mix(stops: tuple[str, ...], t: float) -> str:
    """Colour at position t (0..1) along a gradient of hex stops."""
    if len(stops) == 1:
        return stops[0]
    t = 0.0 if t != t else min(1.0, max(0.0, t))
    return _mix_q(stops, round(t * 255))


@lru_cache(maxsize=4096)
def _mix_q(stops: tuple[str, ...], q: int) -> str:
    pos = q / 255 * (len(stops) - 1)
    i = min(int(pos), len(stops) - 2)
    f = pos - i
    a, b = _rgb(stops[i]), _rgb(stops[i + 1])
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * f) for x, y in zip(a, b))


@lru_cache(maxsize=512)
def _style(fg: str, bg: str | None = None, bold: bool = False) -> Style:
    return Style(color=fg, bgcolor=bg, bold=bold)


@lru_cache(maxsize=256)
def _ramp(stops: tuple[str, ...], n: int) -> tuple[Style, ...]:
    return tuple(_style(_mix(stops, i / max(1, n - 1))) for i in range(n))


def hbytes(n: float, short: bool = False) -> str:
    units = ("B", "K", "M", "G", "T") if short else ("B", "KiB", "MiB", "GiB", "TiB")
    for u in units:
        if abs(n) < (1000 if short and u != "B" else 1024) or u == units[-1]:
            if u == "B":
                return f"{int(n)}{'' if short else ' '}{u}"
            return f"{n:.1f}{'' if short else ' '}{u}" if n < 100 else f"{n:.0f}{'' if short else ' '}{u}"
        n /= 1024
    return str(n)


def hrate(n: float) -> str:
    return hbytes(n) + "/s"


def hdur(sec: float) -> str:
    sec = int(max(0, sec))
    d, rem = divmod(sec, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    if m:
        return f"{m}m {s:02d}s" if m < 10 else f"{m}m"
    return f"{s}s"


def ellip(s: str, n: int) -> str:
    if n <= 0:
        return ""
    return s if len(s) <= n else s[: max(0, n - 1)] + "…"


def nice_ceiling(x: float) -> float:
    """Round a rate up to 1/2/5 x 2^k-ish steps so graph scales don't jitter."""
    if x <= 0:
        return 1.0
    e = math.floor(math.log10(x))
    for m in (1, 2, 2.5, 5, 10):
        if m * 10 ** e >= x:
            return m * 10 ** e
    return 10 ** (e + 1)


# ---- braille graphs ---------------------------------------------------------------

# Bit for dot (column, row) in a braille cell; rows counted from the top.
_DOTS = ((0x01, 0x02, 0x04, 0x40), (0x08, 0x10, 0x20, 0x80))


@dataclass
class Series:
    data: Sequence[float | None]       # values in 0..1, oldest first; None = no sample
    stops: tuple[str, ...] = GRAD_CPU  # gradient bottom -> top (area) or single colour (line)
    line: bool = False


def resample(data: Sequence[float | None], n: int, total: int) -> list[float | None]:
    """Map the last ``total`` samples (left-padded with None) onto n points.

    Upsampling interpolates linearly (smooth curves on wide graphs);
    downsampling takes the bucket maximum so short spikes stay visible."""
    buf = list(data)[-total:]
    # pad on the left with the earliest sample so a fresh graph is a flat
    # line across the full width instead of a cliff
    buf = [buf[0] if buf else None] * (total - len(buf)) + buf
    if n <= 0:
        return []
    if total <= 1:
        return [buf[-1] if buf else None] * n
    out: list[float | None] = []
    if n >= total:
        for p in range(n):
            x = p * (total - 1) / (n - 1) if n > 1 else total - 1
            i = int(x)
            f = x - i
            a = buf[i]
            b = buf[min(i + 1, total - 1)]
            if a is None and b is None:
                out.append(None)
            elif a is None:
                out.append(b if f > 0.5 else None)
            elif b is None:
                out.append(a)
            else:
                out.append(a + (b - a) * f)
    else:
        for p in range(n):
            lo = int(p * total / n)
            hi = max(lo + 1, int((p + 1) * total / n))
            vals = [v for v in buf[lo:hi] if v is not None]
            out.append(max(vals) if vals else None)
    return out


Cell = tuple[str, Style | None]


_LOWER = " ▁▂▃▄▅▆▇█"


def plot(series: Sequence[Series], width: int, height: int, total: int,
         flip: bool = False, baseline: bool = True) -> list[list[Cell]]:
    """Render series into a height x width grid of (char, style).

    Area series are solid fills with 1/8-cell vertical resolution (lower
    block elements) and a gradient that runs from the baseline outwards;
    ``flip`` hangs them from the top edge. Line series are drawn on top as
    connected braille dots (2 points per cell), so they stay readable over
    an area: inside the fill the dots take the fill colour as background."""
    if width <= 0 or height <= 0:
        return []
    grid: list[list[Cell]] = [[(" ", None)] * width for _ in range(height)]
    fill_bg: list[list[str | None]] = [[None] * width for _ in range(height)]
    base_style = _style(FAINT)
    lines = [s for s in series if s.line]
    for s in series:
        if s.line:
            continue
        vals = resample(s.data, width, total)
        cols = [_mix(s.stops, k / max(1, height - 1)) for k in range(height)]
        for cx, v in enumerate(vals):
            if v is None:
                continue
            v = min(1.0, max(0.0, v))
            lv = round(v * height * 8)
            if v > 0.002 and lv == 0:
                lv = 1
            if lv == 0:
                if baseline:
                    grid[0 if flip else height - 1][cx] = ("▔" if flip else "▁", base_style)
                continue
            full, part = divmod(min(lv, height * 8), 8)
            for k in range(full):
                cy = k if flip else height - 1 - k
                grid[cy][cx] = ("█", _style(cols[k]))
                fill_bg[cy][cx] = cols[k]
            if part:
                cy = full if flip else height - 1 - full
                if flip:
                    grid[cy][cx] = (_LOWER[8 - part], _style(BG, cols[full]))
                else:
                    grid[cy][cx] = (_LOWER[part], _style(cols[full]))
    if lines:
        dots_h = height * 4
        bits = [[0] * width for _ in range(height)]
        owner: list[list[str]] = [[""] * width for _ in range(height)]
        for s in lines:
            colour = s.stops[-1]
            prev: int | None = None
            for p, v in enumerate(resample(s.data, width * 2, total)):
                cx, col = divmod(p, 2)
                if v is None:
                    prev = None
                    continue
                top = max(0, round(min(1.0, max(0.0, v)) * dots_h) - 1)
                # join to the previous point so steep changes stay connected
                lo, hi = (top, top) if prev is None else (min(top, prev), max(top, prev))
                prev = top
                for b in range(lo, hi + 1):
                    r = b if flip else dots_h - 1 - b
                    cy, ry = divmod(r, 4)
                    bits[cy][cx] |= _DOTS[col][ry]
                    owner[cy][cx] = colour
        for cy in range(height):
            for cx in range(width):
                if bits[cy][cx]:
                    grid[cy][cx] = (chr(0x2800 + bits[cy][cx]), _style(owner[cy][cx], fill_bg[cy][cx]))
    return grid


def stamp(grid: list[list[Cell]], y: int, x: int, text: Text | str, style: Style | None = None) -> None:
    """Overlay text onto a cell grid (labels on top of graphs)."""
    if not grid or y < 0 or y >= len(grid):
        return
    if isinstance(text, str):
        text = Text(text, style=style or "")
    row = grid[y]
    for i, ch in enumerate(text.plain):
        xx = x + i
        if 0 <= xx < len(row):
            spans = [sp.style for sp in text.spans if sp.start <= i < sp.end]
            st = text.style if not spans else spans[-1]
            if isinstance(st, str):
                st = Style.parse(st) if st else None
            row[xx] = (ch, st)


def grid_text(grid: list[list[Cell]]) -> Text:
    out = Text(no_wrap=True, overflow="crop")
    for n, row in enumerate(grid):
        run, run_style = [], None
        for ch, st in row:
            if st is not run_style and run:
                out.append("".join(run), run_style)
                run = []
            run_style = st
            run.append(ch)
        if run:
            out.append("".join(run), run_style)
        if n < len(grid) - 1:
            out.append("\n")
    return out


def bar(frac: float, width: int, stops: tuple[str, ...] = GRAD_LOAD, by_value: bool = False,
        track: str = TRACK) -> Text:
    """Smooth horizontal bar with 1/8-cell resolution and a gradient fill.

    by_value colours the whole bar by its fill level instead of by position."""
    t = Text(no_wrap=True)
    if width <= 0:
        return t
    frac = 0.0 if frac != frac else min(1.0, max(0.0, frac))
    eighths = round(frac * width * 8)
    if frac > 0.001 and eighths == 0:
        eighths = 1
    full, part = divmod(eighths, 8)
    for i in range(width):
        colour = _mix(stops, frac if by_value else i / max(1, width - 1))
        if i < full:
            t.append("█", _style(colour, track))
        elif i == full and part:
            t.append(" ▏▎▍▌▋▊▉"[part], _style(colour, track))
        else:
            t.append(" ", _style(TEXT, track))
    return t


def two_tone_bar(a: float, b: float, width: int, ca: str, cb: str) -> Text:
    """Bar with two stacked segments (e.g. VRAM part, RAM part of a model)."""
    t = Text(no_wrap=True)
    a = min(1.0, max(0.0, a))
    b = min(1.0 - a, max(0.0, b))
    na = round(a * width)
    nb = round((a + b) * width) - na
    if a > 0 and na == 0:
        na = 1
    if b > 0 and nb == 0 and na < width:
        nb = 1
    t.append("█" * na, _style(ca, TRACK))
    t.append("█" * nb, _style(cb, TRACK))
    t.append(" " * max(0, width - na - nb), _style(TEXT, TRACK))
    return t


def pack(pieces: Sequence[Text], width: int, indent: str = "  ", sep: str = " · ") -> list[Text]:
    """Lay out short phrases on as few lines as fit ``width``, never
    splitting a phrase; the separator is drawn dim."""
    lines: list[Text] = []
    cur: Text | None = None
    for p in pieces:
        if cur is not None and cur.cell_len + len(sep) + p.cell_len <= width:
            cur.append(sep, _style(FAINT))
            cur.append_text(p)
            continue
        if cur is not None:
            lines.append(cur)
        cur = Text(indent if len(indent) + p.cell_len <= width else "", no_wrap=True)
        cur.append_text(p)
    if cur is not None:
        lines.append(cur)
    return lines


def _kv(k: str, v: str, vc: str = TEXT) -> Text:
    t = Text(no_wrap=True)
    if k:
        t.append(k + " ", _style(FAINT))
    t.append(v, _style(vc))
    return t


def pct_style(v: float) -> Style:
    return _style(_mix(GRAD_CPU, v / 100))


# ---- sampling (runs in a worker thread) ------------------------------------------------

@dataclass
class ProcRow:
    pid: int
    ppid: int
    name: str
    user: str
    cpu: float
    rss: int
    threads: int
    cmd: str
    uid: int
    exe_base: str
    argv: list[str]


@dataclass
class AgentUse:
    agent_id: str
    name: str
    sessions: int = 0
    procs: int = 0
    cpu: float = 0.0
    rss: int = 0
    pids: list[int] = field(default_factory=list)


@dataclass
class Snapshot:
    t: float = 0.0
    cpu: float = 0.0
    per_core: list[float] = field(default_factory=list)
    freq: float | None = None
    freq_max: float | None = None
    mem: object | None = None
    swap: object | None = None
    disk_r: float = 0.0
    disk_w: float = 0.0
    net_rx: float = 0.0
    net_tx: float = 0.0
    net_if: str = ""
    net_total_rx: int = 0
    net_total_tx: int = 0
    gpus: list[hw.GPUSample] = field(default_factory=list)
    temps: dict = field(default_factory=dict)
    fans: dict = field(default_factory=dict)
    battery: object | None = None
    load: tuple[float, float, float] = (0.0, 0.0, 0.0)
    procs: list[ProcRow] = field(default_factory=list)
    nprocs: int = 0
    nthreads: int = 0
    agents: list[AgentUse] = field(default_factory=list)
    ollama_procs: tuple[int, float, int] = (0, 0.0, 0)   # count, cpu, rss
    disks: list[tuple[str, float, int, int]] = field(default_factory=list)
    core_split: list[tuple[float, float, float]] = field(default_factory=list)  # user, kernel, iowait
    split: tuple[float, float, float] = (0.0, 0.0, 0.0)
    psi_mem: float | None = None
    psi_cpu: float | None = None
    inf_mem: tuple[int, int] | None = None      # aiws-inference.slice current, limit


_INTERPRETERS = {"node", "nodejs", "bun", "deno", "python", "python3", "env", "sh", "bash"}


class Sampler:
    """Collects one Snapshot per tick and keeps the graph histories."""

    def __init__(self, history: int, procs: bool = True):
        self.n = history
        self.want_procs = procs
        self.cpu = deque(maxlen=history)
        self.cores: list[deque] = []
        self.mem = deque(maxlen=history)
        self.swap = deque(maxlen=history)
        self.disk_r = deque(maxlen=history)
        self.disk_w = deque(maxlen=history)
        self.net_rx = deque(maxlen=history)
        self.net_tx = deque(maxlen=history)
        self.gpu_busy: dict[int, deque] = {}
        self.gpu_vram: dict[int, deque] = {}
        self.gpu_temp: dict[int, deque] = {}
        self.cpu_temp = deque(maxlen=history)
        self.ai_agents = deque(maxlen=history)    # coding agents' CPU, share of the machine
        self.ai_ollama = deque(maxlen=history)    # Ollama's CPU, share of the machine
        self.inf = deque(maxlen=history)          # aiws-inference.slice memory, share of its limit
        self.psi_m = deque(maxlen=history)        # PSI some avg10, percent
        self.psi_c = deque(maxlen=history)
        self._disk = psutil.disk_io_counters()
        self._net = psutil.net_io_counters(pernic=True)
        self._t = time.monotonic()
        self._uid_names: dict[int, str] = {}
        self._gpu_ok = True
        self._gpu_at = 0.0
        self._gpu_cost = 0.0
        self._gpu_last: list[hw.GPUSample] = []
        self._last_disks = 0.0
        self._disks: list[tuple[str, float, int, int]] = []
        try:
            self.agents = [(a.id, a.name, a.command) for a in agents_mod.catalog()]
        except Exception:  # catalog missing in a broken install: still monitor
            self.agents = []
        self.agent_cmds = {c: (i, n) for i, n, c in self.agents}
        self.me = os.getpid()
        self._fast_proc = os.path.exists("/proc/self/stat")
        self._clk = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self._page = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
        self._ticks: dict[int, tuple[int, int]] = {}
        self._argv: dict[tuple[int, int], list[str]] = {}
        self._proc_t = time.monotonic()
        psutil.cpu_times_percent(percpu=True)
        if self._fast_proc:
            self._scan_proc()
        else:
            for p in psutil.process_iter():
                try:
                    p.cpu_percent()
                except psutil.Error:
                    pass

    # ---- system -------------------------------------------------------
    def sample(self) -> Snapshot:
        s = Snapshot(t=time.time())
        now = time.monotonic()
        dt = max(1e-3, now - self._t)
        self._t = now

        # one call gives both the busy % and the user/kernel/iowait split;
        # like top, iowait counts as idle in the busy figure
        times = psutil.cpu_times_percent(percpu=True)
        for t in times:
            io = getattr(t, "iowait", 0.0)
            kern = t.system + getattr(t, "irq", 0.0) + getattr(t, "softirq", 0.0) + getattr(t, "steal", 0.0)
            s.core_split.append((t.user + getattr(t, "nice", 0.0), kern, io))
            s.per_core.append(max(0.0, min(100.0, 100.0 - t.idle - io)))
        n_c = max(1, len(times))
        s.split = tuple(sum(x[i] for x in s.core_split) / n_c for i in range(3))  # type: ignore[assignment]
        s.cpu = sum(s.per_core) / n_c
        s.psi_mem, s.psi_cpu = _psi("memory"), _psi("cpu")
        s.inf_mem = _slice_mem()
        self.inf.append(s.inf_mem[0] / s.inf_mem[1] if s.inf_mem and s.inf_mem[1] else None)
        self.psi_m.append(s.psi_mem)
        self.psi_c.append(s.psi_cpu)
        while len(self.cores) < len(s.per_core):
            self.cores.append(deque(maxlen=self.n))
        for d, v in zip(self.cores, s.per_core):
            d.append(v / 100)
        self.cpu.append(s.cpu / 100)
        try:
            f = psutil.cpu_freq()
            if f:
                s.freq, s.freq_max = f.current, (f.max or None)
        except (OSError, NotImplementedError):
            pass
        s.load = os.getloadavg()

        s.mem = psutil.virtual_memory()
        s.swap = psutil.swap_memory()
        self.mem.append(s.mem.percent / 100)
        self.swap.append(s.swap.percent / 100 if s.swap.total else None)

        d = psutil.disk_io_counters()
        if d and self._disk:
            s.disk_r = max(0, d.read_bytes - self._disk.read_bytes) / dt
            s.disk_w = max(0, d.write_bytes - self._disk.write_bytes) / dt
        self._disk = d
        self.disk_r.append(s.disk_r)
        self.disk_w.append(s.disk_w)

        nets = psutil.net_io_counters(pernic=True)
        best, best_v = "", -1.0
        for nic, c in nets.items():
            if nic == "lo" or nic.startswith(("veth", "docker", "br-", "virbr")):
                continue
            p = self._net.get(nic)
            if p:
                rx = max(0, c.bytes_recv - p.bytes_recv) / dt
                tx = max(0, c.bytes_sent - p.bytes_sent) / dt
                s.net_rx += rx
                s.net_tx += tx
                if rx + tx > best_v or (rx + tx == best_v and c.bytes_recv > nets.get(best, c).bytes_recv):
                    best, best_v = nic, rx + tx
            s.net_total_rx += c.bytes_recv
            s.net_total_tx += c.bytes_sent
        s.net_if = best
        self._net = nets
        self.net_rx.append(s.net_rx)
        self.net_tx.append(s.net_tx)

        # GPU: /sys reads are cheap; nvidia-smi is not, so a slow backend is
        # sampled at most every 2 s and the last reading is reused between
        if self._gpu_ok and (now - self._gpu_at >= 2.0 or self._gpu_cost < 0.02):
            t0 = time.monotonic()
            try:
                self._gpu_last = hw.sample_gpus()
            except Exception:
                self._gpu_ok = False
                self._gpu_last = []
            self._gpu_cost = time.monotonic() - t0
            self._gpu_at = now
        s.gpus = self._gpu_last
        for i, g in enumerate(s.gpus):
            for store, val in ((self.gpu_busy, None if g.busy_pct is None else g.busy_pct / 100),
                               (self.gpu_vram, g.vram_used / g.vram_total if g.vram_total else None),
                               (self.gpu_temp, None if g.temp_c is None else g.temp_c / 100)):
                store.setdefault(i, deque(maxlen=self.n)).append(val)

        try:
            s.temps = psutil.sensors_temperatures()
        except (OSError, AttributeError):
            s.temps = {}
        try:
            s.fans = psutil.sensors_fans()
        except (OSError, AttributeError):
            s.fans = {}
        try:
            s.battery = psutil.sensors_battery()
        except (OSError, AttributeError):
            s.battery = None
        pkg = cpu_temp(s.temps)
        self.cpu_temp.append(None if pkg is None else pkg / 100)

        if now - self._last_disks > 10 or not self._disks:
            self._last_disks = now
            self._disks = disk_usage()
        s.disks = self._disks

        if self.want_procs:
            self._processes(s)
        return s

    # ---- processes + agents -----------------------------------------------
    def _user(self, uid: int, uname: str | None) -> str:
        if uname:
            return uname
        if uid not in self._uid_names:
            try:
                import pwd
                self._uid_names[uid] = pwd.getpwuid(uid).pw_name
            except (KeyError, ImportError):
                self._uid_names[uid] = str(uid)
        return self._uid_names[uid]

    def _processes(self, s: Snapshot) -> None:
        rows = self._scan_proc() if self._fast_proc else None
        if rows is None:
            self._fast_proc = False
            rows = self._scan_psutil()
        s.procs = rows
        s.nprocs = len(rows)
        s.nthreads = sum(r.threads for r in rows)
        self._agents(s)

    def _scan_proc(self) -> list[ProcRow] | None:
        """Read /proc/<pid>/stat directly: one small read per process
        instead of psutil's three, ~10x cheaper. Command lines are read once
        per (pid, start time). Returns None if /proc is unusable."""
        now = time.monotonic()
        dt = max(1e-3, now - self._proc_t)
        self._proc_t = now
        prev, cur = self._ticks, {}
        cache = self._argv
        rows: list[ProcRow] = []
        hz = self._clk
        try:
            it = os.scandir("/proc")
        except OSError:
            return None
        with it:
            for ent in it:
                name = ent.name
                if not name.isdigit():
                    continue
                pid = int(name)
                try:
                    with open(f"/proc/{name}/stat", "rb") as f:
                        data = f.read()
                    uid = ent.stat(follow_symlinks=False).st_uid
                except OSError:
                    continue
                lp, rp = data.find(b"("), data.rfind(b")")
                fs = data[rp + 2:].split()
                if lp < 0 or len(fs) < 22:
                    continue
                comm = data[lp + 1:rp].decode("utf-8", "replace")
                ticks = int(fs[11]) + int(fs[12])
                start = int(fs[19])
                key = (pid, start)
                old = prev.get(pid)
                cpu = 0.0
                if old and old[0] == start:
                    cpu = max(0.0, (ticks - old[1]) / hz / dt * 100)
                cur[pid] = (start, ticks)
                argv = cache.get(key)
                if argv is None:
                    try:
                        with open(f"/proc/{name}/cmdline", "rb") as f:
                            raw = f.read()
                        argv = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a] if raw else []
                    except OSError:
                        argv = []
                    cache[key] = argv
                exe_base = os.path.basename(argv[0]) if argv else ""
                if len(comm) >= 15 and exe_base.startswith(comm):
                    comm = exe_base          # comm is cut at 15 chars
                rows.append(ProcRow(
                    pid=pid, ppid=int(fs[1]), name=comm, user=self._user(uid, None), cpu=cpu,
                    rss=int(fs[21]) * self._page, threads=int(fs[17]),
                    cmd=" ".join(argv) if argv else f"[{comm}]", uid=uid, exe_base=exe_base, argv=argv,
                ))
        self._ticks = cur
        if len(cache) > 4 * len(cur) + 256:      # forget exited processes
            self._argv = {k: v for k, v in cache.items() if k[0] in cur and cur[k[0]][0] == k[1]}
        return rows

    def _scan_psutil(self) -> list[ProcRow]:
        """Portable fallback: one pass over psutil. process_iter() keeps a Process object per
        live PID (re-created on PID reuse), so a command line is read once per
        process and cached on that object; the rest comes from stat/status/
        statm under oneshot()."""
        rows: list[ProcRow] = []
        gone = (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied, ProcessLookupError)
        for p in psutil.process_iter():
            try:
                with p.oneshot():
                    name = p.name()
                    ppid = p.ppid()
                    uid = p.uids().real
                    cpu = p.cpu_percent()
                    rss = p.memory_info().rss
                    threads = p.num_threads()
                argv = getattr(p, "_aiws_argv", None)
                if argv is None:
                    try:
                        argv = p.cmdline()
                    except psutil.AccessDenied:
                        argv = []
                    p._aiws_argv = argv  # type: ignore[attr-defined]
            except gone:
                continue
            rows.append(ProcRow(
                pid=p.pid, ppid=ppid, name=name or "?", user=self._user(uid, None), cpu=cpu, rss=rss,
                threads=threads, cmd=" ".join(argv) if argv else f"[{name}]", uid=uid,
                exe_base=os.path.basename(argv[0]) if argv else "", argv=argv,
            ))
        return rows

    def _match_agent(self, r: ProcRow) -> str | None:
        cmds = self.agent_cmds
        if r.pid == self.me:
            return None
        if r.name in cmds and r.name not in _INTERPRETERS:
            return r.name
        if r.exe_base in cmds:
            return r.exe_base
        # node/bun scripts: `node /home/u/.local/bin/codex ...` or
        # `node .../node_modules/@openai/codex/bin/codex.js`
        if r.name in _INTERPRETERS or r.exe_base in _INTERPRETERS or r.name.startswith(("node", "bun")):
            for arg in r.argv[1:3]:
                if arg.startswith("-"):
                    continue
                base = os.path.basename(arg)
                for ext in (".js", ".mjs", ".cjs", ".ts"):
                    if base.endswith(ext):
                        base = base[: -len(ext)]
                if base in cmds:
                    return base
                for c in cmds:
                    if len(c) > 3 and f"/{c}/" in arg:
                        return c
                break
        return None

    def _agents(self, s: Snapshot) -> None:
        by_pid = {r.pid: r for r in s.procs}
        match = {r.pid: self._match_agent(r) for r in s.procs}
        use: dict[str, AgentUse] = {}
        oll = [0, 0.0, 0]
        for r in s.procs:
            if r.name == "ollama" or r.exe_base == "ollama" or r.name.startswith("ollama_llama"):
                oll[0] += 1
                oll[1] += r.cpu
                oll[2] += r.rss
            # nearest agent ancestor (including itself) owns this process
            pid, hops, owner, root_pid = r.pid, 0, None, None
            while pid and hops < 64:
                m = match.get(pid)
                if m:
                    owner, root_pid = m, pid
                    break
                parent = by_pid.get(pid)
                pid = parent.ppid if parent else 0
                hops += 1
            if not owner:
                continue
            u = use.get(owner)
            if not u:
                aid, name = self.agent_cmds[owner]
                u = use[owner] = AgentUse(aid, name)
            u.procs += 1
            u.cpu += r.cpu
            u.rss += r.rss
            if root_pid == r.pid:
                parent = by_pid.get(r.ppid)
                # a session is an agent process not started by the same agent
                if not (parent and self._owner_of(parent.pid, by_pid, match) == owner):
                    u.sessions += 1
                    u.pids.append(r.pid)
        s.agents = sorted(use.values(), key=lambda a: (-a.cpu, a.name))
        s.ollama_procs = (oll[0], oll[1], oll[2])
        ncpu = max(1, len(s.per_core)) * 100
        self.ai_agents.append(min(1.0, sum(a.cpu for a in s.agents) / ncpu))
        self.ai_ollama.append(min(1.0, oll[1] / ncpu))

    @staticmethod
    def _owner_of(pid: int, by_pid: dict, match: dict) -> str | None:
        hops = 0
        while pid and hops < 64:
            if match.get(pid):
                return match[pid]
            p = by_pid.get(pid)
            pid = p.ppid if p else 0
            hops += 1
        return None


def _psi(resource: str) -> float | None:
    """'some' avg10 stall percentage from /proc/pressure, None if unsupported."""
    try:
        with open(f"/proc/pressure/{resource}") as f:
            for line in f:
                if line.startswith("some"):
                    return float(line.split("avg10=")[1].split()[0])
    except (OSError, IndexError, ValueError):
        pass
    return None


INF_SLICE = "/sys/fs/cgroup/aiws.slice/aiws-inference.slice"


def _slice_mem() -> tuple[int, int] | None:
    """Memory used by AIWS inference work and its limit (RAM if unlimited)."""
    try:
        with open(f"{INF_SLICE}/memory.current") as f:
            cur = int(f.read())
    except (OSError, ValueError):
        return None
    try:
        with open(f"{INF_SLICE}/memory.max") as f:
            raw = f.read().strip()
        lim = int(raw) if raw != "max" else psutil.virtual_memory().total
    except (OSError, ValueError):
        lim = psutil.virtual_memory().total
    return cur, lim


def cpu_temp(temps: dict) -> float | None:
    for chip in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "acpitz"):
        for t in temps.get(chip, []):
            if not t.label or t.label.startswith(("Package", "Tctl", "Tdie")):
                return t.current
    return None


def disk_usage() -> list[tuple[str, float, int, int]]:
    out, seen = [], set()
    try:
        parts = psutil.disk_partitions(all=False)
    except OSError:
        return out
    for p in parts:
        if p.fstype in ("squashfs", "tmpfs", "devtmpfs", "overlay") or p.mountpoint.startswith(
                ("/snap", "/boot/efi", "/var/lib/snapd", "/run")):
            continue
        if p.device in seen and p.mountpoint != "/home":
            continue
        try:
            u = psutil.disk_usage(p.mountpoint)
        except OSError:
            continue
        key = (p.device, u.total)
        if key in seen:
            continue
        seen.add(key)
        seen.add(p.device)
        out.append((p.mountpoint, u.percent, u.used, u.total))
    out.sort(key=lambda x: (x[0] != "/", x[0] != "/home", x[0]))
    return out[:4]


# ---- widgets ----------------------------------------------------------------------------

class Panel(Vertical):
    """A rounded, titled box. Visibility is managed by the app."""

    def __init__(self, title: str, *children: Widget, key: str, **kw):
        super().__init__(*children, **kw)
        self.border_title = title
        self.key = key
        self.add_class("panel")


class Painted(Widget):
    """Widget that repaints from app state; subclasses implement draw()."""

    DEFAULT_CSS = "Painted { height: 1fr; text-wrap: nowrap; text-overflow: clip; }"

    def render(self) -> Text:
        w, h = self.size.width, self.size.height
        if w <= 0 or h <= 0:
            return Text()
        try:
            t = self.draw(w, h)
        except Exception as e:  # a drawing bug must never kill the monitor
            t = Text(f"draw error: {e}", style=RED)
        t.no_wrap, t.overflow = True, "crop"
        return t

    def draw(self, w: int, h: int) -> Text:  # pragma: no cover - abstract
        return Text()

    @property
    def mon(self) -> "MonitorApp":
        return self.app  # type: ignore[return-value]


class TopBar(Painted):
    DEFAULT_CSS = "TopBar { dock: top; height: 1; background: #161b22; }"

    def draw(self, w: int, h: int) -> Text:
        app = self.mon
        s = app.snap
        up = time.time() - psutil.boot_time()
        load = s.load if s else os.getloadavg()
        left = Text(no_wrap=True)
        if w >= 100:
            left.append(" ◆ openSUSE ", _style(BG, GREEN, True))
        else:
            left.append(" ◆ ", _style(BG, GREEN, True))
        left.append(" AIWS ", _style(BG, TEAL, True))
        host = app.hostname if w >= 120 else app.hostname.split(".")[0]
        left.append(f" {host} ", _style(TEXT, None, True))
        parts: list[tuple[str, str]] = [("up", hdur(up)),
                                        ("load", " ".join(f"{x:.2f}" for x in load)),
                                        ("kernel", app.kernel)]
        if s:
            parts.append(("tasks", f"{s.nprocs} · {s.nthreads} thr"))
        right = Text(no_wrap=True)
        if app.paused:
            right.append(" PAUSED ", _style(BG, YELLOW, True))
            right.append(" ")
        right.append(f"v{aiws.__version__}", _style(MUTED))
        right.append("  " + datetime.now().strftime("%H:%M:%S") + " ", _style(GREEN, None, True))
        room = w - right.cell_len - 2
        # add whole fields while they fit; never cut one in half
        for k, v in parts:
            if left.cell_len + 3 + len(k) + 1 + len(v) > room:
                break
            left.append(" │ ", _style(FAINT))
            left.append(k + " ", _style(MUTED))
            left.append(v, _style(TEXT))
        if left.cell_len > room:
            left.truncate(max(0, room), overflow="ellipsis")
        left.append(" " * max(0, room + 2 - left.cell_len))
        left.append_text(right)
        return left


class CpuGraph(Painted):
    def draw(self, w: int, h: int) -> Text:
        app, sm = self.mon, self.mon.sampler
        series = [Series(sm.cpu, GRAD_CPU)]
        if app.show_temp_line and any(v is not None for v in sm.cpu_temp):
            series.append(Series(sm.cpu_temp, (ORANGE,), line=True))
        g = plot(series, w, h, sm.n)
        s = app.snap
        cur = s.cpu if s else 0.0
        lab = Text()
        lab.append(" total ", _style(MUTED, BG))
        lab.append(f"{cur:5.1f}% ", Style(color=_mix(GRAD_CPU, cur / 100), bgcolor=BG, bold=True))
        if s and not app.query_one(CoreBars).display and len(s.per_core) <= max(4, w - 30):
            lab.append("cores ", _style(MUTED, BG))
            for v in s.per_core:
                lab.append(_LOWER[max(1, min(8, round(v / 12.5)))], _style(_mix(GRAD_CPU, v / 100), TRACK))
            lab.append(" ", _style(MUTED, BG))
        stamp(g, 0, 0, lab)
        right = Text(f" {app.hist_label} ", _style(FAINT, BG))
        stamp(g, 0, w - right.cell_len, right)
        if len(series) > 1 and h >= 3:
            t = Text()
            t.append(" ── ", _style(ORANGE, BG))
            t.append("cpu °C ", _style(MUTED, BG))
            stamp(g, 1, 0, t)
        return grid_text(g)


class CoreBars(Painted):
    """Per-thread load bars, laid out in as many columns as needed."""

    COL_W = 22

    def layout_for(self, n: int, h: int) -> tuple[int, int]:
        rows = max(1, h)
        cols = max(1, math.ceil(n / rows))
        return cols, math.ceil(n / cols)

    def draw(self, w: int, h: int) -> Text:
        s = self.mon.snap
        cores = s.per_core if s else [0.0] * (os.cpu_count() or 1)
        n = len(cores)
        cols, rows = self.layout_for(n, h)
        col_w = max(10, (w + 1) // cols - 1)
        lw = len(str(n - 1))
        bar_w = max(3, col_w - lw - 6)
        lines = []
        if cols == 1 and h >= 2 * n:
            # room to spare: each thread gets its bar plus a history sparkline
            sm = self.mon.sampler
            for i, v in enumerate(cores):
                line = Text(no_wrap=True)
                line.append(f"{i:>{lw}} ", _style(MUTED))
                line.append_text(bar(v / 100, bar_w, GRAD_LOAD))
                line.append(f"{v:4.0f}%", pct_style(v))
                lines.append(line)
                spark = Text(no_wrap=True)
                spark.append(" " * (lw + 1))
                hist = sm.cores[i] if i < len(sm.cores) else ()
                for x in resample(hist, bar_w + 5, sm.n):
                    if x is None:
                        spark.append(" ")
                    else:
                        spark.append(_LOWER[max(1, min(8, round(x * 8)))], _style(_mix(GRAD_CPU, x)))
                lines.append(spark)
            return Text("\n").join(lines)
        for r in range(rows):
            line = Text(no_wrap=True)
            for c in range(cols):
                i = c * rows + r
                if i >= n:
                    break
                if c:
                    line.append(" ")
                v = cores[i]
                line.append(f"{i:>{lw}} ", _style(MUTED))
                line.append_text(bar(v / 100, bar_w, GRAD_LOAD))
                line.append(f"{v:4.0f}%", pct_style(v))
            lines.append(line)
        return Text("\n").join(lines)


class CpuInfo(Painted):
    DEFAULT_CSS = "CpuInfo { height: 1; }"

    def draw(self, w: int, h: int) -> Text:
        app = self.mon
        s = app.snap
        t = Text(no_wrap=True, overflow="ellipsis")
        if s and s.freq:
            t.append(f"{s.freq / 1000:.2f} GHz", _style(TEXT, None, True))
            if s.freq_max:
                t.append(f"/{s.freq_max / 1000:.1f}", _style(MUTED))
            t.append("  ")
        temp = cpu_temp(s.temps) if s else None
        if temp is not None:
            t.append(f"{temp:.0f}°C", _style(_mix(GRAD_TEMP, (temp - 30) / 70), None, True))
            t.append("  ")
        m = app.machine
        t.append(f"{m.cores}C/{m.threads}T  ", _style(MUTED))
        t.append(m.cpu.replace("(R)", "").replace("(TM)", "").replace(" CPU", ""), _style(MUTED))
        t.truncate(w, overflow="ellipsis")
        return t


class MemView(Painted):
    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        lines: list[Text] = []
        if s and s.mem:
            m, sw = s.mem, s.swap
            used = m.total - m.available
            for label, frac, a, b, stops in (
                ("RAM ", used / m.total, used, m.total, GRAD_MEM),
                ("Swap", sw.percent / 100 if sw.total else 0.0, sw.used, sw.total, (PINE, PINK)),
            ):
                if label == "Swap" and not b:
                    t = Text(no_wrap=True)
                    t.append("Swap", _style(MUTED))
                    t.append("  none configured", _style(FAINT))
                    lines.append(t)
                    continue
                vals = f" {hbytes(a, True)}/{hbytes(b, True)}"
                if w - 5 - len(vals) - 5 < 8:
                    vals = f" {hbytes(a, True)}" if w - 5 - 6 - 5 >= 8 else ""
                t = Text(no_wrap=True)
                t.append(label + " ", _style(TEXT, None, True))
                bw = max(4, w - 5 - len(vals) - 5)
                t.append_text(bar(frac, bw, stops))
                t.append(f"{frac * 100:4.0f}%", _style(_mix(stops, 1), None, True))
                t.append(vals, _style(MUTED))
                lines.append(t)
            if h >= 6:
                d = Text(no_wrap=True, overflow="ellipsis")
                for k, v in (("avail", m.available), ("cache", getattr(m, "cached", 0) + getattr(m, "buffers", 0)),
                             ("shared", getattr(m, "shared", 0))):
                    d.append(f"{k} ", _style(FAINT))
                    d.append(f"{hbytes(v, True)}  ", _style(MUTED))
                d.truncate(w, overflow="ellipsis")
                lines.append(d)
        gh = h - len(lines)
        if gh >= 2:
            series = [Series(sm.mem, GRAD_MEM)]
            if s and s.swap and s.swap.total:
                series.append(Series(sm.swap, (PINK,), line=True))
            g = plot(series, w, gh, sm.n)
            if len(series) > 1:
                t = Text()
                t.append(" ── ", _style(PINK, BG))
                t.append("swap ", _style(MUTED, BG))
                stamp(g, 0, w - t.cell_len, t)
            lines.append(grid_text(g))
        return Text("\n").join(lines)


class GpuView(Painted):
    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        gpus = s.gpus if s else []
        if not gpus:
            return Text("no GPU readings", style=MUTED)
        per = max(3, h // len(gpus))
        out: list[Text] = []
        for i, g in enumerate(gpus):
            if len(out) + 2 > h:
                break
            name = g.name
            for junk in ("Corporation ", "NVIDIA ", "Advanced Micro Devices, Inc. ", "[AMD/ATI] "):
                name = name.replace(junk, "")
            head = Text(no_wrap=True)
            head.append(ellip(name, w), _style(TEXT, None, True))
            out.append(head)
            info = Text(no_wrap=True)
            kind = "clock load" if g.vendor == "intel" else "util"
            if g.busy_pct is not None:
                info.append(f"{kind} ", _style(MUTED))
                info.append(f"{g.busy_pct:3.0f}%", _style(_mix(GRAD_GPU, g.busy_pct / 100), None, True))
            if g.freq_mhz:
                info.append("  ")
                info.append(f"{g.freq_mhz:.0f}", _style(TEXT))
                info.append(f"/{g.freq_max_mhz:.0f} MHz" if g.freq_max_mhz else " MHz", _style(MUTED))
            if g.temp_c is not None:
                info.append("  ")
                info.append(f"{g.temp_c:.0f}°C", _style(_mix(GRAD_TEMP, (g.temp_c - 30) / 70), None, True))
            if g.power_w is not None:
                info.append("  ")
                info.append(f"{g.power_w:.0f} W", _style(TEXT))
            info.truncate(w, overflow="ellipsis")
            out.append(info)
            used = 2
            room = (h - len(out)) if i == len(gpus) - 1 else per - 2
            if g.vram_total:
                if room >= 1:
                    v = Text(no_wrap=True)
                    vals = f" {hbytes(g.vram_used, True)}/{hbytes(g.vram_total, True)}"
                    v.append("VRAM ", _style(TEXT, None, True))
                    v.append_text(bar(g.vram_used / g.vram_total, max(4, w - 5 - len(vals)), GRAD_VRAM))
                    v.append(vals, _style(MUTED))
                    out.append(v)
                    room -= 1
                    used += 1
            elif room >= 1 and g.vendor == "intel":
                out.append(Text("shared RAM · load ≈ actual/max clock", style=_style(FAINT), no_wrap=True,
                                overflow="ellipsis"))
                out[-1].truncate(w, overflow="ellipsis")
                room -= 1
            if room >= 2 and g.busy_pct is not None:
                series = [Series(sm.gpu_busy.get(i, ()), GRAD_GPU)]
                if g.vram_total:
                    series.append(Series(sm.gpu_vram.get(i, ()), (TEAL,), line=True))
                if g.temp_c is not None:
                    series.append(Series(sm.gpu_temp.get(i, ()), (ORANGE,), line=True))
                gr = plot(series, w, room, sm.n)
                legend = Text()
                if g.vram_total:
                    legend.append(" ── ", _style(TEAL, BG))
                    legend.append("vram", _style(MUTED, BG))
                if g.temp_c is not None:
                    legend.append(" ── ", _style(ORANGE, BG))
                    legend.append("°C", _style(MUTED, BG))
                if legend.cell_len:
                    legend.append(" ", _style(MUTED, BG))
                    stamp(gr, 0, w - legend.cell_len, legend)
                out.append(grid_text(gr))
        return Text("\n").join(out)


class RateView(Painted):
    """Mirrored rate graph: one series up, one down, auto-scaled."""

    def __init__(self, kind: str, **kw):
        super().__init__(**kw)
        self.kind = kind

    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        if self.kind == "net":
            up_d, dn_d = sm.net_rx, sm.net_tx
            up_g, dn_g = GRAD_DOWN, GRAD_UP
            up_l, dn_l = "▼ down", "▲ up  "
            up_v, dn_v = (s.net_rx, s.net_tx) if s else (0, 0)
        else:
            up_d, dn_d = sm.disk_r, sm.disk_w
            up_g, dn_g = GRAD_READ, GRAD_WRITE
            up_l, dn_l = "read ", "write"
            up_v, dn_v = (s.disk_r, s.disk_w) if s else (0, 0)
        extra: list[Text] = []
        if self.kind == "disk" and s and h >= 7:
            for mp, pct, used, total in s.disks[: max(0, min(3, h - 6))]:
                t = Text(no_wrap=True)
                vals = f" {hbytes(used, True)}/{hbytes(total, True)}"
                lab = ellip(mp, 8)
                t.append(f"{lab:<8} ", _style(MUTED))
                t.append_text(bar(pct / 100, max(4, w - 9 - 5 - len(vals)), (TEAL, GREEN, YELLOW, RED),
                                  by_value=True))
                t.append(f"{pct:4.0f}%", _style(_mix((TEAL, GREEN, YELLOW, RED), pct / 100)))
                t.append(vals, _style(FAINT))
                extra.append(t)
        elif self.kind == "net" and s and h >= 7:
            t = Text(no_wrap=True)
            t.append("total ", _style(FAINT))
            t.append("▼ " + hbytes(s.net_total_rx, True), _style(GREEN))
            t.append("  ▲ " + hbytes(s.net_total_tx, True), _style(TEAL))
            if s.net_if:
                t.append(f"  {s.net_if}", _style(MUTED))
            t.truncate(w, overflow="ellipsis")
            extra.append(t)
        gh = h - len(extra)
        top_h = gh - gh // 2
        bot_h = gh // 2
        peak = max([x for x in list(up_d) + list(dn_d) if x] or [0])
        scale = max(nice_ceiling(peak), 64 * 1024)
        top = plot([Series([x / scale for x in up_d], up_g)], w, top_h, sm.n)
        bot = plot([Series([x / scale for x in dn_d], dn_g)], w, bot_h, sm.n, flip=True)
        for grid, row, label, val, col in ((top, 0, up_l, up_v, up_g[-1]),
                                           (bot, len(bot) - 1, dn_l, dn_v, dn_g[-1])):
            t = Text()
            t.append(f" {label} ", _style(MUTED, BG))
            t.append(f"{hrate(val):>11} ", Style(color=col, bgcolor=BG, bold=True))
            stamp(grid, row, 0, t)
        sc = Text(f" ⇕ {hbytes(scale, True)}/s ", _style(FAINT, BG))
        stamp(top, 0, w - sc.cell_len, sc)
        return Text("\n").join([grid_text(top)] + ([grid_text(bot)] if bot else []) + extra)


class SensorView(Painted):
    def draw(self, w: int, h: int) -> Text:
        s = self.mon.snap
        items: list[Text] = []
        if not s:
            return Text()
        b = s.battery
        if b is not None:
            t = Text(no_wrap=True)
            state = "charging" if b.power_plugged and b.percent < 99.5 else ("on AC" if b.power_plugged else "")
            if not b.power_plugged and b.secsleft not in (psutil.POWER_TIME_UNKNOWN, psutil.POWER_TIME_UNLIMITED) \
                    and b.secsleft and b.secsleft > 0:
                state = f"{hdur(b.secsleft)} left"
            icon = "⚡" if b.power_plugged else "▮"
            t.append(f"{icon} Battery ", _style(TEXT, None, True))
            tail = f" {b.percent:3.0f}%  {state}"
            t.append_text(bar(b.percent / 100, max(4, w - 10 - len(tail)), (RED, YELLOW, GREEN), by_value=True))
            t.append(tail, _style(_mix((RED, YELLOW, GREEN), b.percent / 100)))
            t.truncate(w, overflow="ellipsis")
            items.append(t)
        fans = [(chip, f) for chip, fl in s.fans.items() for f in fl]
        if fans:
            t = Text(no_wrap=True)
            t.append("✣ Fans    ", _style(TEXT, None, True))
            t.append("  ".join(f"{f.current} rpm" for _, f in fans[:4]), _style(TEAL))
            t.truncate(w, overflow="ellipsis")
            items.append(t)
        temps = self.temp_rows(s.temps)
        two = w >= 56 and len(temps) > max(0, h - len(items))
        col_w = (w - 2) // 2 if two else w
        cells: list[Text] = []
        for label, cur, high in temps:
            t = Text(no_wrap=True)
            lw = min(12, max(6, col_w // 3))
            t.append(f"{ellip(label, lw):<{lw}} ", _style(MUTED))
            hi = high or 100.0
            frac = (cur - 20) / max(1.0, hi - 20)
            t.append_text(bar(frac, max(3, col_w - lw - 7), GRAD_TEMP, by_value=True))
            t.append(f"{cur:4.0f}°C", _style(_mix(GRAD_TEMP, frac), None, True))
            cells.append(t)
        room = max(0, h - len(items))
        if two:
            for r in range(min(room, math.ceil(len(cells) / 2))):
                line = cells[r * 2].copy()
                if r * 2 + 1 < len(cells):
                    line.append("  ")
                    line.append_text(cells[r * 2 + 1])
                items.append(line)
        else:
            items.extend(cells[:room])
        if not items:
            return Text("no sensors exposed", style=MUTED)
        return Text("\n").join(items[:h])

    @staticmethod
    def temp_rows(temps: dict) -> list[tuple[str, float, float | None]]:
        names = {"coretemp": "CPU", "k10temp": "CPU", "zenpower": "CPU", "amdgpu": "GPU", "nvme": "NVMe",
                 "acpitz": "ACPI", "iwlwifi_1": "Wi-Fi", "pch_skylake": "PCH", "dell_smm": "Dell",
                 "nouveau": "GPU", "i915": "iGPU", "xe": "GPU", "spd5118": "DIMM", "jc42": "DIMM"}
        order = ["coretemp", "k10temp", "zenpower", "amdgpu", "nouveau", "i915", "xe", "nvme"]
        rows: list[tuple[int, str, float, float | None]] = []
        for chip, lst in temps.items():
            base = names.get(chip) or names.get(chip.split("_")[0]) or chip.split("_")[0][:8]
            pri = order.index(chip) if chip in order else len(order)
            cores = [t for t in lst if t.label.startswith("Core")]
            if len(cores) > 4:   # many cores: summarise as max
                lst = [t for t in lst if not t.label.startswith("Core")]
                hot = max(cores, key=lambda t: t.current)
                rows.append((pri, f"{base} cores max", hot.current, hot.high))
            for n, t in enumerate(lst):
                if t.current is None or t.current <= 0:
                    continue
                lab = t.label.replace("Composite", "").strip()
                if lab.startswith("Package id "):
                    pkgs = sum(1 for x in lst if x.label.startswith("Package"))
                    lab = "pkg" if pkgs == 1 else "pkg" + lab[11:]
                if not lab:
                    lab = f"{n}" if len(lst) > 1 else ""
                rows.append((pri, f"{base} {lab}".strip(), t.current, t.high))
        rows.sort(key=lambda r: r[0])
        return [(a, b, c) for _, a, b, c in rows]


class AiView(Painted):
    graph = True      # the HUD turns the AI-load graph off to save rows

    def draw(self, w: int, h: int) -> Text:
        lines = self._lines(w, compact=False)
        if len(lines) > h:
            lines = self._lines(w, compact=True)
        return self._with_graph(lines, w, h)

    def needed(self, w: int, compact: bool = False) -> int:
        """Rows the text part wants at width w (used by the HUD layout)."""
        return len(self._lines(max(10, w), compact))

    def _lines(self, w: int, compact: bool) -> list[Text]:
        """Text rows. Compact drops hints and spacing so that the model and
        agent lists survive in short panels."""
        app = self.mon
        st = app.ollama
        s = app.snap
        lines: list[Text] = []
        t = Text(no_wrap=True)
        if st is None:
            t.append("◌ ", _style(MUTED))
            t.append("checking Ollama…", _style(MUTED))
            lines.append(t)
        elif not st["up"]:
            t.append("○ ", _style(RED, None, True))
            t.append("Ollama not running", _style(TEXT, None, True))
            hint = "aiws models pull <model>"
            if t.cell_len + 3 + len(hint) <= w:
                t.append(" · ", _style(FAINT))
                t.append(hint, _style(TEAL))
                lines.append(t)
            else:
                lines.append(t)
                if not compact:
                    lines.extend(pack([_kv("", "aiws models pull", TEAL), _kv("", "<model>", TEAL)], w, sep=" "))
            if compact:
                pass
            elif st.get("installed"):
                lines.append(Text("  installed, service stopped: systemctl start ollama", style=_style(FAINT),
                                  no_wrap=True, overflow="ellipsis"))
            m = app.machine
            pieces = [_kv("accel", m.accel), _kv("budget", f"{m.model_budget_gib:.1f} GiB")]
            if st.get("best"):
                pieces.append(_kv("try", st["best"], GREEN))
            if not compact:
                lines.extend(pack(pieces, w))
        else:
            t.append("● ", _style(GREEN, None, True))
            t.append("Ollama ", _style(TEXT, None, True))
            t.append(st.get("version") or "", _style(GREEN))
            t.append(f"  {app.machine.accel}", _style(MUTED))
            t.append(f" · budget {app.machine.model_budget_gib:.1f} GiB", _style(FAINT))
            if s and s.ollama_procs[0]:
                t.append(f" · {s.ollama_procs[1]:.0f}% cpu {hbytes(s.ollama_procs[2], True)}", _style(MUTED))
            t.truncate(w, overflow="ellipsis")
            lines.append(t)
            running = st.get("running") or {}
            if not running:
                lines.append(Text("  no model loaded · aiws models run <model>", style=_style(FAINT),
                                  no_wrap=True, overflow="ellipsis"))
            budget = max(1.0, app.machine.model_budget_gib) * 2**30
            nw = min(22, max(10, w // 3))

            def tail_of(info: dict) -> str:
                size = info.get("size", 0) or 0
                vram = min(size, info.get("size_vram", 0) or 0)
                where = "GPU" if vram >= size * 0.99 and size else ("CPU" if not vram else
                                                                     f"{100 * vram / size:.0f}% GPU")
                left = expires_in(info.get("expires_at"))
                return f" {hbytes(size, True)} {where}" + (f" · {left}" if left else "")
            # one layout for every model so the bars line up
            one_line = all(w - 4 - nw - 1 - len(tail_of(i)) >= 8 for i in running.values())
            for name, info in running.items():
                size = info.get("size", 0) or 0
                vram = min(size, info.get("size_vram", 0) or 0)
                left = expires_in(info.get("expires_at"))
                where = "GPU" if vram >= size * 0.99 and size else ("CPU" if not vram else
                                                                     f"{100 * vram / size:.0f}% GPU")
                ln = Text(no_wrap=True)
                ln.append("  ▸ ", _style(GREEN))
                nw = min(22, max(10, w // 3))
                tail = f" {hbytes(size, True)} {where}" + (f" · {left}" if left else "")
                bw = w - 4 - nw - 1 - len(tail)
                if one_line:         # name, bar, size, placement, expiry
                    ln.append(f"{ellip(name, nw):<{nw}} ", _style(TEXT, None, True))
                    ln.append_text(two_tone_bar(vram / budget, (size - vram) / budget, bw, PURPLE, TEAL))
                    ln.append(tail, _style(MUTED))
                    lines.append(ln)
                    continue
                # narrow: name + size on one line, bar + expiry below
                info = f" {hbytes(size, True)} {where}"
                ln.append(ellip(name, max(4, w - 4 - len(info))), _style(TEXT, None, True))
                ln.append(info, _style(MUTED))
                lines.append(ln)
                if not compact:
                    b2 = Text("    ", no_wrap=True)
                    lt = f" {left}" if left and w - 4 - len(left) - 1 >= 6 else ""
                    b2.append_text(two_tone_bar(vram / budget, (size - vram) / budget,
                                                max(4, w - 4 - len(lt)), PURPLE, TEAL))
                    b2.append(lt, _style(MUTED))
                    lines.append(b2)
        # agents
        hdr = Text(no_wrap=True)
        hdr.append("Coding agents", _style(TEAL, None, True))
        n_known = len(app.sampler.agents)
        n_run = len(s.agents) if s else 0
        for tail in (f"  {n_run} running / {n_known} known", f"  {n_run} running", f" {n_run}"):
            if hdr.cell_len + len(tail) <= w:
                hdr.append(tail, _style(FAINT))
                break
        if not compact:
            lines.append(Text(""))
        lines.append(hdr)
        if s and s.agents:
            for a in s.agents:
                ln = Text(no_wrap=True)
                ln.append("  ● " if w >= 36 else "● ", _style(GREEN))
                if w >= 36:
                    nw = min(20, max(10, w // 3))
                    ln.append(f"{ellip(a.name, nw):<{nw}}", _style(TEXT, None, True))
                    ln.append(f" ×{a.sessions or 1:<2}", _style(MUTED))
                else:
                    nw = max(4, w - 2 - 7 - 7)
                    ln.append(f"{ellip(a.name, nw):<{nw}}", _style(TEXT, None, True))
                ln.append(f"{a.cpu:6.1f}%", pct_style(min(100, a.cpu)))
                ln.append(f" {hbytes(a.rss, True):>6}", _style(BLUE))
                bw = w - ln.cell_len - 1
                if bw >= 6:
                    ln.append(" ")
                    ln.append_text(bar(min(1.0, a.cpu / 100), bw, GRAD_LOAD))
                lines.append(ln)
        else:
            lines.append(Text("  none running · aiws agent", style=_style(FAINT), no_wrap=True))
        return lines

    def _with_graph(self, lines: list[Text], w: int, h: int) -> Text:
        app = self.mon
        # AI load history: agents' CPU (area) and Ollama's CPU (line), as a
        # share of the whole machine, autoscaled so light use stays visible
        gh = h - len(lines) - 2
        if gh >= 3 and self.graph:
            sm = app.sampler
            peak = max([x for x in list(sm.ai_agents) + list(sm.ai_ollama) if x] or [0.0])
            scale = 1.0
            for c in (0.05, 0.1, 0.25, 0.5, 1.0):
                if peak <= c:
                    scale = c
                    break
            lines.append(Text(""))
            hdr = Text(no_wrap=True)
            hdr.append("AI load", _style(TEAL, None, True))
            hdr.append("  cpu share of machine", _style(FAINT))
            lines.append(hdr)
            g = plot([Series([x / scale for x in sm.ai_agents], GRAD_DOWN),
                         Series([x / scale for x in sm.ai_ollama], (PURPLE,), line=True)], w, gh, sm.n)
            leg = Text()
            leg.append(" ▇ ", _style(GREEN, BG))
            leg.append("agents ", _style(MUTED, BG))
            leg.append("── ", _style(PURPLE, BG))
            leg.append("ollama ", _style(MUTED, BG))
            stamp(g, 0, 0, leg)
            sc = Text(f" ⇕ {scale * 100:g}% ", _style(FAINT, BG))
            stamp(g, 0, w - sc.cell_len, sc)
            lines.append(grid_text(g))
        return Text("\n").join(lines[:h])


# ---- HUD: a narrow, tall sidebar layout (AIWS_MONITOR_HUD=1) ---------------------

def _power_profile() -> str:
    import shutil
    import subprocess
    if not shutil.which("powerprofilesctl"):
        return ""
    try:
        out = subprocess.run(["powerprofilesctl", "get"], capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.strip().splitlines()[0] if out.strip() else ""


def _passwordless() -> bool:
    """True if this user is in the aiws-nopass group (sudo without a prompt)."""
    try:
        import pwd

        from aiws import security
        user = pwd.getpwuid(os.getuid()).pw_name
        return security._in_group(user, security.NOPASS_GROUP)
    except Exception:  # security/desktop import or NSS trouble: just no badge
        return False


class HudStrip(TopBar):
    """One-line top strip: host · uptime · power profile · PASSWORDLESS."""

    def draw(self, w: int, h: int) -> Text:
        app = self.mon
        t = Text(no_wrap=True)
        t.append(" ◆ ", _style(BG, GREEN, True))
        t.append(" ")
        pieces: list[Text] = [Text(app.hostname.split(".")[0], style=_style(TEXT, None, True)),
                              _kv("up", hdur(time.time() - psutil.boot_time()))]
        prof = app.hud_info.get("power", "")
        if prof:
            col = {"performance": ORANGE, "power-saver": TEAL}.get(prof, GREEN)
            pieces.append(Text(prof, style=_style(col)))
        tags: list[Text] = []
        if app.hud_info.get("nopass"):
            tags.append(Text(" PASSWORDLESS ", style=_style(BG, GREEN, True)))
        if app.paused:
            tags.append(Text(" PAUSED ", style=_style(BG, YELLOW, True)))
        clock = Text(datetime.now().strftime("%H:%M"), style=_style(GREEN, None, True))
        tag_w = sum(x.cell_len + 1 for x in tags)
        for i, p in enumerate(pieces):
            sep = 3 if i else 0
            if t.cell_len + sep + p.cell_len + tag_w > w:
                break
            if i:
                t.append(" · ", _style(FAINT))
            t.append_text(p)
        for tag in tags:
            if t.cell_len + 1 + tag.cell_len <= w:
                t.append(" ")
                t.append_text(tag)
        if t.cell_len + 1 + clock.cell_len <= w:
            t.append(" " * (w - t.cell_len - clock.cell_len - 1))
            t.append_text(clock)
        return t


class HudCpu(Painted):
    """CPU / cores: model, freq · load · temp, 2-column core bars, history."""

    def core_rows(self, w: int) -> int:
        n = len(self.mon.sampler.cores) or os.cpu_count() or 1
        return math.ceil(n / self.core_cols(w, n))

    @staticmethod
    def core_cols(w: int, n: int) -> int:
        if n > 32 and w >= 52:
            return 4
        if n > 16 and w >= 39:
            return 3
        return 2 if w >= 26 else 1

    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        m = app.machine
        out: list[Text] = []
        name = m.cpu.replace("(R)", "").replace("(TM)", "").replace(" CPU", "")
        name = name.split(" @ ")[0]
        head = Text(no_wrap=True)
        head.append(ellip(name, max(1, w - 9)), _style(TEXT, None, True))
        tag = f" {m.cores}C/{m.threads}T"
        if head.cell_len + len(tag) <= w:
            head.append(tag, _style(MUTED))
        # short panel: the history graph matters more than the model name
        if h - 2 - self.core_rows(w) >= 2:
            out.append(head)
        info = []
        if s and s.freq:
            info.append(_kv("", f"{s.freq / 1000:.2f} GHz", TEXT))
        load = s.load if s else os.getloadavg()
        info.append(_kv("load", " ".join(f"{x:.2f}" for x in load)))
        temp = cpu_temp(s.temps) if s else None
        if temp is not None:
            info.append(Text(f"{temp:.0f}°C", style=_style(_mix(GRAD_TEMP, (temp - 30) / 70), None, True)))
        out.extend(pack(info, w, indent="", sep="  ")[:1])
        cores = s.per_core if s else []
        n = len(cores)
        if n:
            cols = self.core_cols(w, n)
            rows = math.ceil(n / cols)
            col_w = (w - (cols - 1)) // cols
            lw = len(str(n - 1))
            bar_w = max(2, col_w - lw - 6)
            for r in range(rows):
                line = Text(no_wrap=True)
                for c in range(cols):
                    i = c * rows + r
                    if i >= n:
                        break
                    if c:
                        line.append(" ")
                    v = cores[i]
                    line.append(f"{i:>{lw}} ", _style(MUTED))
                    line.append_text(bar(v / 100, bar_w, GRAD_LOAD))
                    line.append(f"{v:4.0f}%", pct_style(v))
                out.append(line)
        gh = h - len(out)
        if gh >= 2:
            series = [Series(sm.cpu, GRAD_CPU)]
            if any(v is not None for v in sm.cpu_temp):
                series.append(Series(sm.cpu_temp, (ORANGE,), line=True))
            g = plot(series, w, gh, sm.n)
            cur = s.cpu if s else 0.0
            lab = Text()
            lab.append(" total ", _style(MUTED, BG))
            lab.append(f"{cur:5.1f}% ", Style(color=_mix(GRAD_CPU, cur / 100), bgcolor=BG, bold=True))
            stamp(g, 0, 0, lab)
            right = Text()
            if len(series) > 1:
                right.append("── ", _style(ORANGE, BG))
                right.append("°C ", _style(MUTED, BG))
            right.append(f"{app.hist_label} ", _style(FAINT, BG))
            if lab.cell_len + right.cell_len < w:
                stamp(g, 0, w - right.cell_len, right)
            out.append(grid_text(g))
        return Text("\n").join(out[:h] if gh < 2 else out)


def three_tone_bar(parts: Sequence[tuple[float, str]], width: int) -> Text:
    """Stacked bar: each part is (fraction, colour); the rest is track."""
    t = Text(no_wrap=True)
    used = 0
    acc = 0.0
    for frac, colour in parts:
        acc += max(0.0, frac)
        end = min(width, round(min(1.0, acc) * width))
        if frac > 0 and end == used and used < width:
            end = used + 1
        t.append("█" * (end - used), _style(colour, TRACK))
        used = end
    t.append(" " * max(0, width - used), _style(TEXT, TRACK))
    return t


def spark(data: Sequence[float | None], width: int, total: int, stops: tuple[str, ...]) -> Text:
    """One-row block sparkline (8 levels), data already scaled to 0..1."""
    t = Text(no_wrap=True)
    for x in resample(data, width, total):
        if x is None:
            t.append(" ")
        else:
            x = min(1.0, max(0.0, x))
            t.append(_LOWER[max(1, min(8, round(x * 8)))] if x > 0.002 else "▁",
                     _style(_mix(stops, 0.35 + 0.65 * x) if x > 0.002 else FAINT))
    return t


class HudMemIO(Painted):
    """RAM (used/cache/free) + swap bars, then disk and network rates with
    a one-row history sparkline each."""

    def needed(self) -> int:
        return 7

    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        out: list[Text] = []
        if not s or not s.mem:
            return Text("sampling…", style=MUTED)
        m, sw = s.mem, s.swap
        used = max(0, m.total - m.available)        # not reclaimable
        free = min(m.free, m.total - used)          # truly unused
        cache = max(0, m.total - used - free)       # reclaimable cache/buffers
        tail = f"{used / m.total * 100:4.0f}% {hbytes(used, True)}/{hbytes(m.total, True)}"
        if w - 4 - len(tail) - 1 < 6:
            tail = f"{used / m.total * 100:4.0f}%"
        r = Text(no_wrap=True)
        r.append("RAM ", _style(TEXT, None, True))
        r.append_text(three_tone_bar([(used / m.total, BLUE), (cache / m.total, "#1d4d5c")],
                                     max(4, w - 4 - len(tail) - 1)))
        r.append(" ")
        r.append(tail[:5], _style(BLUE, None, True))
        r.append(tail[5:], _style(MUTED))
        out.append(r)
        leg = [Text.assemble(("■ ", _style(BLUE)), (f"used {hbytes(used, True)}", _style(MUTED))),
               Text.assemble(("■ ", _style("#2b7385")), (f"cache {hbytes(cache, True)}", _style(MUTED))),
               Text.assemble(("■ ", _style(FAINT)), (f"free {hbytes(free, True)}", _style(MUTED)))]
        if h >= 7:
            out.extend(pack(leg, w, indent="    ", sep="  ")[:1])
        sr = Text(no_wrap=True)
        sr.append("SWP ", _style(TEXT, None, True))
        if sw.total:
            tail = f"{sw.percent:4.0f}% {hbytes(sw.used, True)}/{hbytes(sw.total, True)}"
            if w - 4 - len(tail) - 1 < 6:
                tail = f"{sw.percent:4.0f}%"
            sr.append_text(bar(sw.percent / 100, max(4, w - 4 - len(tail) - 1), (PINE, PINK)))
            sr.append(" ")
            sr.append(tail[:5], _style(PINK, None, True))
            sr.append(tail[5:], _style(MUTED))
        else:
            sr.append("none", _style(FAINT))
        out.append(sr)
        # io: shared scale per pair so read/write (down/up) are comparable
        for pair in ((("R", "read", sm.disk_r, s.disk_r, GRAD_READ), ("W", "write", sm.disk_w, s.disk_w, GRAD_WRITE)),
                     (("↓", "down", sm.net_rx, s.net_rx, GRAD_DOWN), ("↑", "up", sm.net_tx, s.net_tx, GRAD_UP))):
            peak = max([x for _, _, d, _, _ in pair for x in d if x] or [0])
            scale = max(nice_ceiling(peak), 64 * 1024)
            for short, label, data, cur, stops in pair:
                ln = Text(no_wrap=True)
                lab = f"{label:<5}" if w >= 40 else f"{short} "
                ln.append(lab + " ", _style(stops[-1], None, True))
                ln.append(f"{hrate(cur):>11}", _style(TEXT if cur >= 1024 else MUTED))
                sw_ = w - ln.cell_len - 1
                if sw_ >= 4:
                    ln.append(" ")
                    ln.append_text(spark([x / scale for x in data], sw_, sm.n, stops))
                out.append(ln)
        return Text("\n").join(out[:h])


class HudTop(Painted):
    """Top processes by CPU; display only."""

    def draw(self, w: int, h: int) -> Text:
        s = self.mon.snap
        out: list[Text] = []
        user_w = 8 if w >= 50 else (6 if w >= 40 else 0)
        name_w = max(6, w - 7 - 1 - (user_w + 1 if user_w else 0) - 6 - 1 - 6 - 1)
        hdr = Text(no_wrap=True)
        hdr.append(f"{'PID':>7} ", _style(TEAL, None, True))
        if user_w:
            hdr.append(f"{'USER':<{user_w}} ", _style(TEAL, None, True))
        hdr.append(f"{'NAME':<{name_w}} ", _style(TEAL, None, True))
        hdr.append(f"{'CPU%':>6} ", _style(GREEN, None, True))
        hdr.append(f"{'MEM':>6}", _style(TEAL, None, True))
        out.append(hdr)
        if not s:
            return hdr
        me = os.getuid()
        agent_pids = {pid for a in s.agents for pid in a.pids}
        rows = sorted(s.procs, key=lambda r: (r.cpu, r.rss), reverse=True)[: max(0, h - 1)]
        for r in rows:
            ln = Text(no_wrap=True)
            mine = r.uid == me
            ln.append(f"{r.pid:>7} ", _style(MUTED))
            if user_w:
                ln.append(f"{ellip(r.user, user_w):<{user_w}} ", _style(TEAL if mine else FAINT))
            nst = _style(GREEN, None, True) if r.pid in agent_pids else _style(TEXT if mine else MUTED)
            ln.append(f"{ellip(r.name, name_w):<{name_w}} ", nst)
            cpu_c = _mix(GRAD_CPU, min(1.0, r.cpu / 100)) if r.cpu >= 0.05 else FAINT
            ln.append(f"{r.cpu:6.1f} " if r.cpu < 1000 else f"{r.cpu:6.0f} ", _style(cpu_c, None, r.cpu >= 50))
            ln.append(f"{hbytes(r.rss, True):>6}", _style(BLUE if r.rss > 2**20 else FAINT))
            out.append(ln)
        return Text("\n").join(out)


# ---- single-panel windows (AIWS_MONITOR_PANEL=cpu|gpu|mem|ai|core) -----------------
#
# The AIWS desk is made of separate windows, each running one of these panes.
# The window manager draws the title ("[1] CPU / CORES ..."), so a pane starts
# straight with data: dim labels, geeko-green values, thin rules, dense rows,
# and a graph or list that takes whatever height is left.

VAL = "#8ce032"        # geeko green for values
LBL = "#6e7681"        # dim labels
SEC = "#4aa3ff"        # secondary values (blue)
HOT = "#ff5c57"        # kernel time, root, errors
WARN = "#e3b341"
FRAME = "#4f8a1d"      # graph frames
RULE = "#263024"       # thin rules
TRK = "#1a2119"        # bar track


def lr(left: Text, right: Text, w: int) -> Text:
    """left ... right on one row; the left part is cut first."""
    out = Text(no_wrap=True)
    room = w - right.cell_len - 1
    if room < 4:
        right = Text("")
        room = w
    if left.cell_len > room:
        left = left.copy()
        left.truncate(max(0, room), overflow="ellipsis")
    out.append_text(left)
    out.append(" " * max(1 if right.cell_len else 0, w - left.cell_len - right.cell_len))
    out.append_text(right)
    return out


def T(*parts: tuple[str, str] | str) -> Text:
    """Text from (text, colour) pairs; bare strings are labels."""
    t = Text(no_wrap=True)
    for p in parts:
        if isinstance(p, str):
            t.append(p, _style(LBL))
        else:
            t.append(p[0], _style(p[1], None, len(p) > 2 and bool(p[2])))  # type: ignore[misc]
    return t


def hrule(w: int) -> Text:
    return Text("─" * max(0, w), style=_style(RULE), no_wrap=True)


def seg_bar(parts: Sequence[tuple[float, str]], width: int, track: str = "░") -> Text:
    """Stacked horizontal bar with 1/8-cell edges; parts are (fraction, colour).
    Where two parts meet inside a cell, the left part is drawn as a partial
    block on the right part's colour."""
    t = Text(no_wrap=True)
    if width <= 0:
        return t
    spans: list[tuple[float, float, str]] = []
    acc = 0.0
    for frac, colour in parts:
        frac = max(0.0, frac)
        if frac <= 0 or acc >= 1.0:
            continue
        end = min(1.0, acc + frac)
        spans.append((acc * width, end * width, colour))
        acc = end

    def colour_at(x: float) -> str | None:
        for a, b, c in spans:
            if a <= x < b:
                return c
        return None

    track_style = _style("#2b3528", TRK) if track != " " else _style(TEXT, TRK)
    for i in range(width):
        c = colour_at(i + 1e-6)
        if c is None:
            t.append(track, track_style)
            continue
        end = next(b for a, b, cc in spans if a <= i + 1e-6 < b)
        if end >= i + 1 - 1e-6:
            t.append("█", _style(c))
            continue
        eighths = round((end - i) * 8)
        nxt = colour_at(end + 1e-6)
        if eighths <= 0:
            t.append("█" if nxt else track, _style(nxt) if nxt else track_style)
        else:
            t.append("▏▎▍▌▋▊▉█"[min(7, eighths - 1)], _style(c, nxt or TRK))
    return t


def framed(series: Sequence[Series], w: int, h: int, total: int) -> list[Text]:
    """A history graph inside a thin frame, w x h including the frame."""
    if h < 3 or w < 6:
        if h <= 0 or w <= 0:
            return []
        return [grid_text(plot(series, w, h, total))]
    fs = _style(FRAME)
    out = [Text("┌" + "─" * (w - 2) + "┐", style=fs, no_wrap=True)]
    g = grid_text(plot(series, w - 2, h - 2, total)).split("\n")
    for row in g:
        line = Text("│", style=fs, no_wrap=True)
        line.append_text(row)
        line.append("│", fs)
        out.append(line)
    out.append(Text("└" + "─" * (w - 2) + "┘", style=fs, no_wrap=True))
    return out


GRAD_PANE = ("#2f5a12", "#5fa823", VAL)
GRAD_PANE_GPU = ("#1f4f7a", SEC, "#9fd0ff")


class Pane(Painted):
    """Base for the single-panel windows."""

    DEFAULT_CSS = "Pane { height: 1fr; padding: 0 1; }"

    def fill(self, rows: list[Text], w: int, h: int) -> Text:
        rows = rows[:h]
        return Text("\n").join(rows)


class CpuPane(Pane):
    """[1] CPU / CORES."""

    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        m = app.machine
        rows: list[Text] = []
        name = m.cpu.replace("(R)", "").replace("(TM)", "").replace(" CPU", "").split(" @ ")[0]
        load = s.load if s else os.getloadavg()
        temp = cpu_temp(s.temps) if s else None
        left = T((name + "  ", TEXT), "Load: ", (" ".join(f"{x:.2f}" for x in load), VAL))
        right = T("Pkg: ", (f"{temp:.0f}°C" if temp is not None else "n/a",
                            _mix(GRAD_TEMP, (temp - 30) / 70) if temp is not None else LBL))
        if left.cell_len + right.cell_len + 1 > w and w < 70:
            left = T((name, TEXT))
            rows.append(lr(left, right, w))
            rows.append(T("Load: ", (" ".join(f"{x:.2f}" for x in load), VAL)))
        else:
            rows.append(lr(left, right, w))
        if h >= 14:
            rows.append(Text(""))
        legend = T(("●", VAL), "user ", ("●", HOT), "kernel ", ("●", SEC), "iowait")
        tasks = T("Tasks: ", (f"{s.nprocs}" if s else "…", TEXT), ", ", (f"{s.nthreads}" if s else "…", TEXT), " thr")
        rows.append(lr(legend, tasks, w))
        # per-core bars, 2 columns (3-4 on wide windows with many threads)
        n = len(s.per_core) if s else (os.cpu_count() or 1)
        cols = 2 if (w < 120 or n <= 8) else (3 if w < 170 else 4)
        per_col = math.ceil(n / cols)
        # keep at least 4 rows for the history graph
        graph_min = 4 if h >= 12 else 3
        max_core_rows = max(1, h - len(rows) - 2 - graph_min)
        while per_col > max_core_rows and cols < 8 and (w + 1) // (cols + 1) >= 16:
            cols += 1
            per_col = math.ceil(n / cols)
        col_w = (w - (cols - 1) * 2) // cols
        lw = max(3, len(str(n - 1)) + 1)
        bw = max(3, col_w - lw - 1 - 5)
        if per_col > max_core_rows or bw < 4:
            # too many threads for bars: a heat strip, one cell per thread
            per_row = max(8, ((w - lw - 1) // 9) * 8)
            for start in range(0, n, per_row):
                if len(rows) >= h - 3:
                    break
                line = Text(f"C{start:0{lw - 1}d} ", style=_style(VAL), no_wrap=True)
                for i in range(start, min(n, start + per_row)):
                    if i > start and (i - start) % 8 == 0:
                        line.append(" ")
                    v = s.per_core[i] if s else 0.0
                    usr, ker, io = s.core_split[i] if s and i < len(s.core_split) else (0.0, 0.0, 0.0)
                    col = HOT if ker > usr else (SEC if io > usr else _mix(GRAD_PANE, 0.35 + v / 150))
                    line.append(_LOWER[max(1, min(8, round(v / 12.5)))], _style(col, TRK))
                rows.append(line)
            per_col = 0
        for r in range(min(per_col, max_core_rows)):
            line = Text(no_wrap=True)
            for c in range(cols):
                i = c * per_col + r
                if i >= n:
                    break
                if c:
                    line.append("  ")
                usr, ker, io = s.core_split[i] if s and i < len(s.core_split) else (0.0, 0.0, 0.0)
                tot = s.per_core[i] if s else 0.0
                line.append(f"C{i:0{lw - 1}d} ", _style(VAL))
                line.append_text(seg_bar([(usr / 100, VAL), (ker / 100, HOT), (io / 100, SEC)], bw, " "))
                line.append(f"{tot:4.0f}%", _style(TEXT if tot < 80 else HOT))
            rows.append(line)
        # history graph takes the rest
        left_h = h - len(rows)
        if left_h >= 2:
            rows.append(Text(""))
            left_h -= 1
            secs = int(app.history_s)
            cur = s.cpu if s else 0.0
            rows.append(T(f"CPU TOTAL HISTORY ({secs}s) – ", (f"{cur:.1f}%", VAL)))
            left_h -= 1
            if left_h >= 1:
                series = [Series(sm.cpu, GRAD_PANE)]
                rows.extend(framed(series, w, left_h, sm.n))
        return self.fill(rows, w, h)


def _pick_gpu(samples: list[hw.GPUSample]) -> int:
    if not samples:
        return -1
    score = [(g.vendor in ("nvidia", "amd")) * 2 + (g.vram_total > 0) for g in samples]
    return max(range(len(samples)), key=lambda i: score[i])


class GpuPane(Pane):
    """[2] GPU COMPUTE."""

    def draw(self, w: int, h: int) -> Text:
        app, sm, s = self.mon, self.mon.sampler, self.mon.snap
        gpus = s.gpus if s else []
        i = _pick_gpu(gpus)
        g = gpus[i] if i >= 0 else None
        rows: list[Text] = []
        if g:
            name = g.name
            for junk in ("Corporation ", "NVIDIA ", "Advanced Micro Devices, Inc. ", "[AMD/ATI] "):
                name = name.replace(junk, "")
        else:
            pci = app.extra.get("pci") or []
            name = pci[0].split(": ", 1)[-1] if pci else "no GPU detected"
            name = re.sub(r"\s*\[[0-9a-f]{4}:[0-9a-f]{4}\]|\s*\(rev \w+\)", "", name)
        clock = Text("")
        if g and g.freq_mhz:
            clock = T("clock ", (f"{g.freq_mhz:.0f}", VAL), (f"/{g.freq_max_mhz:.0f} MHz" if g.freq_max_mhz else " MHz", LBL))
        rows.append(lr(T((name, TEXT, True)), clock, w))
        rows.append(hrule(w))
        tight = h < 12
        # power
        pw = T(("n/a", LBL)) if not g or g.power_w is None else T((f"{g.power_w:.0f} W", VAL))
        if not g:
            pw = T(("host-shared", VAL)) if app.extra.get("pci") else T(("n/a", LBL))
        rows.append(lr(T("Power Draw"), pw, w))
        if not tight:
            rows.append(hrule(w))
        # VRAM
        if g and g.vram_total:
            frac = g.vram_used / g.vram_total
            rows.append(lr(T("VRAM (weights + KV cache)"),
                           T((hbytes(g.vram_used, True), SEC), (f" / {hbytes(g.vram_total, True)}", LBL)), w))
            rows.append(seg_bar([(frac, SEC)], w))
        else:
            note = "shared system RAM" if g and g.vendor == "intel" else "n/a"
            rows.append(lr(T("VRAM (weights + KV cache)"), T((note, SEC if g else LBL)), w))
            if not tight:
                rows.append(hrule(w))
        # utilisation + temp history
        kind = "CLOCK LOAD" if g and g.vendor == "intel" else "UTILIZATION"
        busy = f"{g.busy_pct:.0f}%" if g and g.busy_pct is not None else "n/a"
        temp = f"{g.temp_c:.0f}°C" if g and g.temp_c is not None else "n/a"
        left_h = h - len(rows)
        if left_h >= 2:
            if not tight:
                rows.append(Text(""))
                left_h -= 1
            rows.append(T(f"GPU {kind} & TEMP – ", (busy, VAL if busy != "n/a" else LBL), " | ",
                          (temp, ORANGE if temp != "n/a" else LBL)))
            left_h -= 1
            if g is None and left_h >= 2:
                # virtual machines / unsupported GPUs: say why it is empty
                virt = re.search(r"virtio|qemu|vmware|virtualbox|bochs|cirrus|llvmpipe", name, re.I)
                msg = ("Virtual GPU: the VM does not expose the host's graphics card, so there are no sensors. "
                       if virt else "This GPU exposes no load, VRAM or temperature sensors. ")
                msg += "On real Intel, AMD and NVIDIA hardware this shows load, VRAM, temperature and power."
                import textwrap
                lines = textwrap.wrap(msg, max(10, w - 2))[: max(1, left_h - 2)]
                rows.append(Text(""))
                rows.extend(T((" " + ln, LBL)) for ln in lines)
                left_h -= 1 + len(lines)
            if left_h >= 1:
                series: list[Series] = []
                if g is not None:
                    series.append(Series(sm.gpu_busy.get(i, ()), GRAD_PANE_GPU))
                    if g.temp_c is not None:
                        series.append(Series(sm.gpu_temp.get(i, ()), (ORANGE,), line=True))
                rows.extend(framed(series, w, left_h, sm.n))
        if len(gpus) > 1 and len(rows) < h:
            others = " · ".join(f"{o.name.split('[')[-1].rstrip(']')} {o.busy_pct or 0:.0f}%"
                                for k, o in enumerate(gpus) if k != i)
            rows.append(T("also: " + others))
        return self.fill(rows, w, h)


class MemPane(Pane):
    """[3] MEM / I/O & TOP PROCESSES."""

    def draw(self, w: int, h: int) -> Text:
        app, s = self.mon, self.mon.snap
        rows: list[Text] = []
        if not s or not s.mem:
            return T("sampling…")
        m = s.mem
        used = max(0, m.total - m.available)
        free = min(m.free, m.total - used)
        cache = max(0, m.total - used - free)
        right = T("Used: ", (hbytes(used, True), VAL), " | Cache: ", (hbytes(cache, True), SEC),
                  " | Free: ", (hbytes(free, True), TEXT))
        if right.cell_len + 14 > w:
            right = T("Used ", (hbytes(used, True), VAL), " Cache ", (hbytes(cache, True), SEC))
        rows.append(lr(T("RAM: ", (hbytes(m.total, True).replace("G", " GiB"), TEXT, True)), right, w))
        rows.append(seg_bar([(used / m.total, VAL), (cache / m.total, SEC)], w))
        if h >= 16:
            rows.append(Text(""))
        disk = T("Disk: ", ("R ", LBL), (hrate(s.disk_r), VAL), " | ", ("W ", LBL), (hrate(s.disk_w), VAL))
        net = T("Net: ", (f"▼ {hrate(s.net_rx)}", SEC), " ", (f"▲ {hrate(s.net_tx)}", SEC))
        if disk.cell_len + net.cell_len + 2 <= w:
            rows.append(lr(disk, net, w))
        else:
            rows.append(disk)
            rows.append(net)
        # process table fills the rest
        pid_w, user_w, cpu_w, mem_w = 7, 9 if w >= 60 else 6, 6, 6
        cmd_w = max(8, w - pid_w - user_w - cpu_w - mem_w - 4)
        hdr = Text(no_wrap=True)
        for txt, width, right_al in (("PID", pid_w, False), ("USER", user_w, False), ("COMMAND", cmd_w, False),
                                     ("CPU%", cpu_w, True), ("MEM", mem_w, True)):
            hdr.append((f"{txt:>{width}}" if right_al else f"{txt:<{width}}") + " ", _style(VAL, None, True))
        hdr.right_crop(1)
        rows.append(hdr)
        room = h - len(rows)
        procs = sorted(s.procs, key=lambda r: (r.cpu, r.rss), reverse=True)[:max(0, room)]
        for r in procs:
            ln = Text(no_wrap=True)
            ln.append(f"{r.pid:<{pid_w}} ", _style(TEXT))
            ucol = HOT if r.uid == 0 else (VAL if r.uid >= 1000 or r.uid == os.getuid() else SEC)
            ln.append(f"{ellip(r.user, user_w):<{user_w}} ", _style(ucol))
            cmd = r.name if w < 70 or not r.argv else os.path.basename(r.argv[0]) + (
                " " + " ".join(r.argv[1:]) if len(r.argv) > 1 else "")
            if not r.argv:
                cmd = r.name
            ln.append(f"{ellip(cmd, cmd_w):<{cmd_w}} ", _style(TEXT if r.uid else MUTED))
            ln.append(f"{r.cpu:>{cpu_w}.1f} ", _style(VAL if r.cpu >= 0.05 else FAINT))
            ln.append(f"{hbytes(r.rss, True) if r.rss else '0M':>{mem_w}}", _style(TEXT if r.rss > 2**20 else FAINT))
            rows.append(ln)
        return self.fill(rows, w, h)


def _host_port() -> str:
    try:
        u = models.host()
    except Exception:  # settings unreadable
        u = "http://127.0.0.1:11434"
    return u.split("://", 1)[-1].rstrip("/")


def _mini(cur: int, lim: int, w: int) -> Text:
    return seg_bar([(cur / lim if lim else 0.0, VAL)], w)


class AiPane(Pane):
    """STRATA LIVE/IDLE · local inference."""

    def draw(self, w: int, h: int) -> Text:
        app, s = self.mon, self.mon.snap
        st = app.ollama or {}
        ex = app.extra
        running = st.get("running") or {}
        live = bool(running) or bool(ex.get("strata_running"))
        rows: list[Text] = []
        head = T(("STRATA", VAL, True), "  ")
        head.append("LIVE" if live else "IDLE", _style(VAL if live else WARN, None, True))
        head.append("  " + ("local inference" if live else "nothing loaded"), _style(LBL))
        rows.append(head)
        rows.append(hrule(w))
        # backends
        b = Text(no_wrap=True)
        up = st.get("up")
        b.append("● " if up else "○ ", _style(VAL if up else LBL))
        b.append("Ollama ", _style(TEXT))
        b.append(_host_port() if up else ("stopped" if st.get("installed") else "not installed"),
                 _style(LBL))
        if ex.get("strata"):
            b.append("   ")
            b.append("● " if ex.get("strata_running") else "○ ", _style(VAL if ex.get("strata_running") else LBL))
            b.append("strata engine", _style(TEXT if ex.get("strata_running") else LBL))
        rows.append(b)
        gap = h >= 14
        if gap:
            rows.append(Text(""))
        # loaded
        rows.append(T("LOADED"))
        if running:
            for name, info in running.items():
                size = info.get("size", 0) or 0
                vram = min(size, info.get("size_vram", 0) or 0)
                where = "GPU" if size and vram >= size * 0.99 else ("CPU" if not vram else f"{100 * vram / size:.0f}% GPU")
                left = expires_in(info.get("expires_at"))
                rows.append(lr(T((f"{name}", VAL), "  ", (hbytes(size).replace("i", "i"), TEXT), "  ", (f"ollama · {where}", LBL)),
                               T((left, LBL)), w))
        else:
            rows.append(T(("idle – ", LBL), ("aiws models run <model>", LBL)))
        if gap:
            rows.append(Text(""))
        # AIWS core memory + pressure
        inf = s.inf_mem if s else None
        if inf:
            cur, lim = inf
            rows.append(T("AIWS CORE  ", (hbytes(cur), TEXT), (f"/{hbytes(lim)}", LBL)))
            rows.append(_mini(cur, lim, min(w, max(10, w // 2))))
        else:
            rows.append(T("AIWS CORE  ", ("no inference slice yet", LBL)))
        psi = T("PSI  ", ("mem ", TEXT), (f"{s.psi_mem:.2f}" if s and s.psi_mem is not None else "n/a", VAL),
                "  ", ("cpu ", TEXT), (f"{s.psi_cpu:.2f}" if s and s.psi_cpu is not None else "n/a", SEC))
        rows.append(psi)
        if gap:
            rows.append(Text(""))
        # library
        lib = ex.get("library") or []
        rows.append(T("LIBRARY  ", (f"{len(lib)} on disk", LBL)))
        room = h - len(rows)
        name_w = min(32, max(12, w // 2 - 4))
        for i, item in enumerate(lib[:max(0, room)]):
            if i == room - 1 and len(lib) > room:
                rows.append(T(f"  … {len(lib) - i} more"))
                break
            on = item["name"] in running
            ln = Text(no_wrap=True)
            ln.append("● " if on else "○ ", _style(VAL if on else LBL))
            ln.append(f"{ellip(item['name'], name_w):<{name_w}} ", _style(TEXT))
            ln.append(f"{hbytes(item['size'], True) if item['size'] else '':>6}  ", _style(LBL))
            ln.append(item["backend"], _style(LBL))
            rows.append(ln)
        if not lib and len(rows) < h:
            rows.append(T("  no models yet · aiws models pull <model>"))
        # memory history takes the rest: RAM in use (area), inference slice (line)
        left_h = h - len(rows) - 1
        if left_h >= 4 and s and s.mem:
            sm = app.sampler
            rows.append(Text(""))
            used = s.mem.total - s.mem.available
            title = T(f"MEMORY HISTORY ({int(app.history_s)}s) – ", (hbytes(used, True), VAL))
            if s.inf_mem:
                title.append(" | inference ", _style(LBL))
                title.append(hbytes(s.inf_mem[0], True), _style(SEC))
            rows.append(title)
            series = [Series(sm.mem, GRAD_PANE)]
            if any(v is not None for v in sm.inf):
                series.append(Series(sm.inf, (SEC,), line=True))
            rows.extend(framed(series, w, left_h - 1, sm.n))
        return self.fill(rows, w, h)


class CorePane(Pane):
    """AIWS CORE · system provider."""

    def draw(self, w: int, h: int) -> Text:
        app, s = self.mon, self.mon.snap
        ex = app.extra
        st = ex.get("core") or {}
        rows: list[Text] = [T(("AIWS CORE", VAL, True), "  system provider"), hrule(w)]
        alive = bool(st) and time.time() - st.get("t", 0) < 90
        tail_w = 22 if w >= 60 else 16
        bar_w = max(6, w - 4 - tail_w)
        if s and s.mem:
            m = s.mem
            used = m.total - m.available
            r = T(("RAM ", TEXT))
            r.append_text(seg_bar([(used / m.total, VAL)], bar_w))
            r.append(f" {hbytes(used, True):>6}", _style(TEXT))
            r.append(f"/{hbytes(m.total, True)}", _style(LBL))
            rows.append(r)
            inf = s.inf_mem
            r = T(("INF ", TEXT))
            if inf:
                r.append_text(seg_bar([(inf[0] / inf[1] if inf[1] else 0, VAL)], bar_w))
                r.append(f" {hbytes(inf[0], True):>6}", _style(TEXT))
                r.append(f"/{hbytes(inf[1], True)}", _style(LBL))
            else:
                r.append_text(seg_bar([], bar_w))
                r.append("  no slice", _style(LBL))
            rows.append(r)
        gov = ex.get("gov") or st.get("power_profile") or "n/a"
        rows.append(T(("PSI ", TEXT), "mem ", (f"{s.psi_mem:.2f}" if s and s.psi_mem is not None else "n/a", VAL),
                      "  cpu ", (f"{s.psi_cpu:.2f}" if s and s.psi_cpu is not None else "n/a", SEC),
                      "   gov ", (gov, TEXT),
                      ("   AI MAX", WARN, True) if st.get("ai_performance") else ""))
        svc = T(("SVC ", TEXT))
        for name, state in ex.get("svc") or []:
            col = VAL if state == "active" else (HOT if state == "failed" else LBL)
            svc.append("●", _style(col))
            svc.append(name + " ", _style(TEXT if state == "active" else LBL))
        rows.append(svc)
        if not alive:
            rows.append(T(("○ ", HOT), ("Core not running", TEXT), " · sudo systemctl enable --now aiws-core"))
        else:
            b = st.get("boot") or {}
            fb = b.get("failed_boots", 0)
            armed = ex.get("rollback_armed")
            boot = T(("BOOT ", TEXT), ("pending" if b.get("pending_boot") else "ok",
                                       WARN if b.get("pending_boot") else VAL),
                     "  failed ", (str(fb), HOT if fb else TEXT),
                     "  rollback ", ("armed" if armed else ("no known-good yet" if armed is None else "off"),
                                     VAL if armed else LBL))
            rows.append(boot)
            kg = b.get("known_good")
            snp = T(("SNP ", TEXT), "last-good ", (str(kg) if kg else "none", VAL if kg else LBL))
            if b.get("snapshot"):
                snp.append("  now ", _style(LBL))
                snp.append(str(b["snapshot"]), _style(TEXT))
            if b.get("known_good_at"):
                snp.append("  ok " + time.strftime("%Y-%m-%d %H:%M", time.localtime(b["known_good_at"])),
                           _style(LBL))
            rows.append(snp)
            bad = st.get("failed_units") or []
            if bad:
                rows.append(T(("FAIL ", HOT), (", ".join(u.replace(".service", "") for u in bad), HOT)))
        for line in (ex.get("pci") or [])[:2]:
            rows.append(T((ellip(line, w), LBL)))
        # pressure history when there's room to spare beyond the event log
        evs_all = ex.get("events") or []
        spare = h - len(rows) - 2 - max(1, len(evs_all))
        if spare >= 6 and s:
            sm = app.sampler
            gh = min(spare - 2, max(5, (h - len(rows)) // 2)) if evs_all else spare - 2
            peak = max([v for v in list(sm.psi_m) + list(sm.psi_c) if v] or [0.0])
            scale = max(10.0, nice_ceiling(peak))
            rows.append(Text(""))
            rows.append(T(f"PRESSURE HISTORY ({int(app.history_s)}s) – ", ("cpu", SEC), " / ", ("mem", VAL),
                          f"  scale {scale:g}%"))
            rows.extend(framed([Series([None if v is None else v / scale for v in sm.psi_c], GRAD_PANE_GPU),
                                Series([None if v is None else v / scale for v in sm.psi_m], (VAL,), line=True)],
                               w, gh, sm.n))
        # event log, newest at the bottom, fills the rest
        room = h - len(rows) - 1
        if room >= 1:
            rows.append(Text(""))
            evs = evs_all[-room:]
            if not evs:
                rows.append(T("no Core events yet"))
            for e in evs:
                lvl = e.get("level", "info")
                col = HOT if lvl == "error" else (WARN if lvl == "warn" else LBL)
                ln = T((time.strftime("%H:%M:%S", time.localtime(e.get("t", 0))) + " ", LBL))
                msg, kind = e.get("msg", ""), e.get("kind", "")
                if kind and not msg.lower().startswith(kind.lower()):
                    ln.append(f"{kind}: ", _style(TEXT if lvl == "info" else col))
                ln.append(msg, _style(col if lvl != "info" else LBL))
                ln.truncate(w, overflow="ellipsis")
                rows.append(ln)
        return self.fill(rows, w, h)


PANES = {"cpu": CpuPane, "gpu": GpuPane, "mem": MemPane, "ai": AiPane, "core": CorePane}


def _systemd_units() -> list[tuple[str, str]]:
    """(short name, state) for the services the core pane shows."""
    import shutil
    import subprocess
    if not shutil.which("systemctl"):
        return []
    dm = "display-manager"
    try:
        out = subprocess.run(["systemctl", "show", "-p", "Id", "--value", "display-manager.service"],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        if out:
            dm = out.removesuffix(".service")
    except (OSError, subprocess.SubprocessError):
        pass
    units = ["display-manager", "ollama", "aiws-core"]
    try:
        states = subprocess.run(["systemctl", "is-active", *units], capture_output=True, text=True,
                                timeout=3).stdout.split()
    except (OSError, subprocess.SubprocessError):
        states = []
    states += ["unknown"] * (len(units) - len(states))
    names = [dm, "ollama", "aiws-core"]
    res = list(zip(names, states))
    shells = {"plasmashell": "plasma", "gnome-shell": "gnome-shell", "xfce4-panel": "xfce",
              "cosmic-panel": "cosmic", "hyprland": "hyprland", "Hyprland": "hyprland", "sway": "sway"}
    dms = {"sddm", "gdm", "gdm3", "lightdm", "greetd", "lxdm", "cosmic-greeter", "xdm", "ly"}
    found, dm_proc = "", ""
    try:
        for d in os.scandir("/proc"):
            if d.name.isdigit():
                try:
                    with open(f"/proc/{d.name}/comm") as f:
                        c = f.read().strip()
                except OSError:
                    continue
                if c in shells and not found:
                    found = shells[c]
                elif c in dms and not dm_proc:
                    dm_proc = c
                if found and dm_proc:
                    break
    except OSError:
        pass
    # openSUSE runs the DM through display-manager-legacy.service: show the real one
    if dm_proc:
        res[0] = (dm_proc, res[0][1])
    elif res[0][0].startswith("display-manager"):
        res[0] = ("dm", res[0][1])
    res.append((found or "desktop", "active" if found else "inactive"))
    return res


def _pci_gpus() -> list[str]:
    import shutil
    import subprocess
    if not shutil.which("lspci"):
        return [g.name for g in hw.machine().gpus]
    try:
        out = subprocess.run(["lspci", "-nn"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [ln for ln in out.splitlines() if re.search(r"\[03(00|02|80)\]", ln)]


def _ollama_library() -> list[dict]:
    """Installed models without needing the Ollama service: read manifests."""
    import json
    roots = [os.environ.get("OLLAMA_MODELS", ""), os.path.expanduser("~/.ollama/models"),
             "/var/lib/ollama/.ollama/models", "/var/lib/ollama/models", "/usr/share/ollama/.ollama/models"]
    out: dict[str, dict] = {}
    for root in filter(None, roots):
        man = os.path.join(root, "manifests")
        if not os.path.isdir(man):
            continue
        for dirpath, _dirs, files in os.walk(man):
            for fn in files:
                path = os.path.join(dirpath, fn)
                rel = os.path.relpath(path, man).split(os.sep)
                if len(rel) < 3:
                    continue
                repo = "/".join(rel[1:-1])
                repo = repo.removeprefix("library/")
                name = f"{repo}:{rel[-1]}"
                try:
                    with open(path) as f:
                        data = json.load(f)
                    size = sum(x.get("size", 0) for x in data.get("layers", []))
                except (OSError, ValueError):
                    size = 0
                out.setdefault(name, {"name": name, "size": size, "backend": "ollama"})
    return list(out.values())


def _pane_extra(panel: str, ollama_up: bool) -> dict:
    """Slow or subprocess-backed facts for the panes (runs in a thread)."""
    import shutil
    ex: dict = {}
    if panel in ("gpu", "core"):
        ex["pci"] = _pci_gpus()
    if panel == "core":
        try:
            from aiws import doctor
            ex["core"] = doctor.core_state()
            ex["events"] = doctor.core_events(200)
        except Exception:  # doctor/core missing in this install
            ex["core"], ex["events"] = {}, []
        ex["svc"] = _systemd_units()
        gov = ""
        try:
            with open("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor") as f:
                gov = f.read().strip()
        except OSError:
            pass
        ex["gov"] = gov or (ex["core"] or {}).get("power_profile") or _power_profile()
        try:
            from aiws import core as core_mod
            auto = bool(core_mod.cfg().get("auto_rollback", True))
        except Exception:
            auto = True
        kg = ((ex["core"] or {}).get("boot") or {}).get("known_good")
        ex["rollback_armed"] = (auto if kg else None) if auto else False
    if panel == "ai":
        ex["strata"] = bool(shutil.which("strata") or util_which("strata"))
        ex["strata_running"] = False
        if ex["strata"]:
            try:
                for d in os.scandir("/proc"):
                    if d.name.isdigit():
                        try:
                            with open(f"/proc/{d.name}/comm") as f:
                                if f.read().strip().startswith("strata"):
                                    ex["strata_running"] = True
                                    break
                        except OSError:
                            continue
            except OSError:
                pass
        lib: dict[str, dict] = {}
        if ollama_up:
            for name, info in models.installed().items():
                lib[name] = {"name": name, "size": info.get("size", 0), "backend": "ollama"}
        else:
            for item in _ollama_library():
                lib[item["name"]] = item
        try:
            for p in models.local_ggufs():
                lib[p.name] = {"name": p.stem, "size": p.stat().st_size, "backend": "gguf"}
        except OSError:
            pass
        ex["library"] = sorted(lib.values(), key=lambda x: x["name"])
    return ex


def util_which(cmd: str) -> str | None:
    try:
        from aiws import util
        return util.which(cmd)
    except Exception:
        return None


@lru_cache(maxsize=1)
def _best_model() -> str:
    try:
        m = models.best_for_machine()
    except Exception:  # catalog unreadable: just omit the hint
        return ""
    return m.id if m else ""


def expires_in(stamp_s: str | None) -> str:
    if not stamp_s:
        return ""
    try:
        s = stamp_s.strip().replace("Z", "+00:00")
        if "." in s:   # Ollama sends nanoseconds; Python wants at most micro
            head, rest = s.split(".", 1)
            n = 0
            while n < len(rest) and rest[n].isdigit():
                n += 1
            s = f"{head}.{rest[:n][:6].ljust(6, '0')}{rest[n:]}"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        sec = (dt - datetime.now(timezone.utc)).total_seconds()
    except (ValueError, TypeError):
        return ""
    if sec > 10 * 365 * 86400:
        return "pinned"
    return f"unloads {hdur(sec)}" if sec > 0 else "unloading"


# ---- screens ------------------------------------------------------------------------------

class ConfirmKill(ModalScreen[bool]):
    BINDINGS = [Binding("escape,n", "dismiss(False)", "No"), Binding("y", "dismiss(True)", "Yes")]

    def __init__(self, pid: int, name: str, cmd: str):
        super().__init__()
        self.pid, self.pname, self.cmd = pid, name, cmd

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(f"Terminate {self.pname} (PID {self.pid})?", id="q")
            yield Label(ellip(self.cmd, 200), id="cmd")
            yield Label("Sends SIGTERM so it can exit cleanly.", id="hint")
            with Horizontal(id="buttons"):
                yield Button("Terminate", variant="error", id="yes")
                yield Button("Cancel", id="no")

    def on_mount(self) -> None:
        self.query_one("#no", Button).focus()

    @on(Button.Pressed)
    def pressed(self, ev: Button.Pressed) -> None:
        self.dismiss(ev.button.id == "yes")


HELP = """\
[b #73ba25]AIWS Monitor[/]  [#7d8590]system + AI monitor for openSUSE[/]

[b #35b9ab]Processes[/]
  [b]c[/] CPU   [b]m[/] memory   [b]p[/] PID   [b]n[/] name     sort (again: reverse)
  [b]/[/] filter by name, user, PID or command   [b]esc[/] clear
  [b]k[/] terminate selected (SIGTERM; your own processes only)
  [b]t[/] only my processes      [b]↑ ↓ PgUp PgDn Home End[/] move

[b #35b9ab]View[/]
  [b]1[/] cpu  [b]2[/] memory  [b]3[/] gpu  [b]4[/] net+disk  [b]5[/] sensors  [b]6[/] ai
  [b]space[/] pause     [b]+ -[/] faster / slower     [b]q[/] quit   [b]?[/] help

[b #35b9ab]Notes[/]
  History and rate come from settings [b]monitor.history_seconds[/] and
  [b]monitor.refresh_seconds[/]. Net/disk graphs auto-scale (⇕ = full
  scale). Intel iGPU "clock load" = actual/max GPU clock: i915 has
  no busy counter without root, and the clock tracks load closely.
  [#73ba25]Green[/] process names are coding agents.

[#7d8590]any key closes[/]"""


class HelpScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape,q,question_mark", "dismiss", "Close")]

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="help"):
            yield Static(HELP, id="helptext")

    def on_key(self, event: events.Key) -> None:
        event.stop()
        self.dismiss()

    def on_click(self) -> None:
        self.dismiss()


# ---- the app -------------------------------------------------------------------------------

OPENSUSE_THEME = Theme(
    name="opensuse",
    primary=GREEN,
    secondary=TEAL,
    accent=TEAL,
    warning=YELLOW,
    error=RED,
    success=GREEN,
    foreground=TEXT,
    background=BG,
    surface=SURFACE,
    panel="#1c2128",
    dark=True,
    variables={
        "footer-key-foreground": GREEN,
        "footer-background": SURFACE,
        "footer-description-foreground": MUTED,
        "block-cursor-background": "#1f3a1a",
        "block-cursor-foreground": "#e6edf3",
        "block-cursor-text-style": "bold",
        "block-hover-background": "#161b22",
        "input-selection-background": "#73ba2540",
    },
)

SORTS = {"cpu": ("CPU%", True), "mem": ("MEM", True), "pid": ("PID", False), "name": ("Name", False)}


class MonitorApp(App):
    TITLE = "AIWS Monitor"
    CSS = f"""
    Screen {{ background: {BG}; layout: vertical; }}
    .panel {{
        border: round {BORDER};
        border-title-color: {GREEN};
        border-title-style: bold;
        border-subtitle-color: {MUTED};
        border-title-align: left;
        border-subtitle-align: right;
        background: {BG};
        padding: 0 1;
        height: 1fr;
    }}
    .panel:focus-within {{ border: round {GREEN}; }}
    .row {{ height: 1fr; }}
    #row-top {{ height: 16; }}
    #row-mid {{ height: 11; }}
    #p-cpu {{ width: 2fr; border-title-color: {GREEN}; }}
    #p-mem {{ width: 1fr; border-title-color: {BLUE}; }}
    #p-gpu {{ width: 1fr; border-title-color: {PURPLE}; }}
    #p-net {{ width: 1fr; border-title-color: {GREEN}; }}
    #p-disk {{ width: 1fr; border-title-color: {YELLOW}; }}
    #p-sens {{ width: 1fr; border-title-color: {ORANGE}; }}
    #p-proc {{ width: 2fr; padding: 0; }}
    #p-ai {{ width: 1fr; border-title-color: {TEAL}; }}
    #cpu-body {{ height: 1fr; }}
    #hud {{ height: 1fr; }}
    #hud .panel {{ height: auto; width: 1fr; }}
    #h-cpu {{ border-title-color: {GREEN}; }}
    #h-gpu {{ border-title-color: {PURPLE}; }}
    #h-mem {{ border-title-color: {BLUE}; }}
    #h-ai {{ border-title-color: {TEAL}; }}
    #h-top {{ border-title-color: {GREEN}; }}
    CpuGraph {{ width: 1fr; height: 1fr; }}
    CoreBars {{ width: 46; height: 1fr; margin-left: 1; }}
    #filter {{
        display: none; height: 1; border: none; padding: 0 1;
        background: {SURFACE}; color: {TEXT};
    }}
    #filter.shown {{ display: block; }}
    #filter:focus {{ border: none; background: #1c2a1c; }}
    DataTable {{
        height: 1fr; background: {BG}; scrollbar-size-vertical: 1; overflow-x: hidden;
        scrollbar-color: {FAINT}; scrollbar-color-hover: {MUTED}; scrollbar-color-active: {GREEN};
        scrollbar-background: {BG}; scrollbar-background-hover: {BG}; scrollbar-background-active: {BG};
    }}
    DataTable > .datatable--header {{ background: {SURFACE}; color: {TEAL}; text-style: bold; }}
    DataTable > .datatable--odd-row {{ background: #10151c; }}
    DataTable > .datatable--even-row {{ background: {BG}; }}
    DataTable:focus > .datatable--cursor {{ background: #22401b; }}
    Footer {{ background: {SURFACE}; }}
    ConfirmKill, HelpScreen {{ align: center middle; background: #0d111799; }}
    #dialog {{
        width: 64; height: auto; padding: 1 2; border: round {RED};
        border-title-color: {RED}; background: {SURFACE};
    }}
    #dialog #q {{ text-style: bold; color: {TEXT}; }}
    #dialog #cmd {{ color: {MUTED}; margin-top: 1; }}
    #dialog #hint {{ color: {FAINT}; margin-bottom: 1; }}
    #buttons {{ height: auto; align-horizontal: right; }}
    #buttons Button {{ margin-left: 2; min-width: 12; }}
    #help {{
        width: 76; max-width: 100%; height: auto; max-height: 100%; padding: 0 2;
        border: round {GREEN}; background: {SURFACE};
    }}
    """

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("question_mark", "help", "Help", key_display="?"),
        Binding("slash", "filter", "Filter", key_display="/"),
        Binding("c", "sort('cpu')", "CPU"),
        Binding("m", "sort('mem')", "Mem"),
        Binding("p", "sort('pid')", "PID"),
        Binding("n", "sort('name')", "Name"),
        Binding("k", "kill", "Kill"),
        Binding("t", "mine", "Mine", show=False),
        Binding("space", "pause", "Pause", show=False),
        Binding("plus,equals_sign", "speed(-1)", "Faster", show=False),
        Binding("minus", "speed(1)", "Slower", show=False),
        Binding("1", "toggle('cpu')", "CPU", show=False),
        Binding("2", "toggle('mem')", "Mem", show=False),
        Binding("3", "toggle('gpu')", "GPU", show=False),
        Binding("4", "toggle('io')", "Net/Disk", show=False),
        Binding("5", "toggle('sens')", "Sensors", show=False),
        Binding("6", "toggle('ai')", "AI", show=False),
        Binding("escape", "clear_filter", "Clear", show=False),
    ]

    def __init__(self, hud: bool = False, panel: str | None = None) -> None:
        super().__init__()
        self.hud = hud
        self.panel = panel if panel in PANES else None
        self.hud_info: dict = {}
        self.extra: dict = {}
        self._extra_busy = False
        self.refresh_s = self._num("monitor.refresh_seconds", 1.0, 0.2, 10.0)
        self.history_s = self._num("monitor.history_seconds", 120, 10, 3600)
        self.show_ai = bool(settings.get("monitor.show_ai", True))
        self.sampler = Sampler(self._hist_len(), procs=self.panel in (None, "cpu", "mem"))
        self.machine = hw.machine()
        self.snap: Snapshot | None = None
        self.ollama: dict | None = None
        self.hostname = socket.gethostname()
        self.kernel = platform.release()
        self.sort_key, self.sort_desc = "cpu", True
        self.filter_text = ""
        self.only_mine = False
        self.paused = False
        self.show_temp_line = True
        self._busy = False
        self._ollama_busy = False
        self._ollama_last = 0.0
        self._user_vis: dict[str, bool] = {}
        self._timer = None
        self._cols_mode = 0
        self._tick_n = 0
        self._cmd_w = 40

    # -- settings
    @staticmethod
    def _num(key: str, default: float, lo: float, hi: float) -> float:
        try:
            v = float(settings.get(key, default))
        except (TypeError, ValueError):
            v = default
        return min(hi, max(lo, v))

    def _hist_len(self) -> int:
        return max(10, int(round(self.history_s / self.refresh_s)) + 1)

    @property
    def hist_label(self) -> str:
        return f"{int(self.history_s)}s" if self.history_s < 120 else f"{self.history_s / 60:g}m"

    # -- layout
    def compose(self) -> ComposeResult:
        if self.panel:
            yield PANES[self.panel](id="pane")
            return
        if self.hud:
            yield from self._compose_hud()
            return
        yield TopBar()
        with Horizontal(id="row-top", classes="row"):
            with Panel("¹ cpu", key="cpu", id="p-cpu"):
                yield CpuInfo()
                with Horizontal(id="cpu-body"):
                    yield CpuGraph()
                    yield CoreBars()
            yield Panel("² memory", MemView(), key="mem", id="p-mem")
            yield Panel("³ gpu", GpuView(), key="gpu", id="p-gpu")
        with Horizontal(id="row-mid", classes="row"):
            yield Panel("⁴ network", RateView("net"), key="io", id="p-net")
            yield Panel("⁴ disk", RateView("disk"), key="io", id="p-disk")
            yield Panel("⁵ sensors", SensorView(), key="sens", id="p-sens")
        with Horizontal(id="row-bot", classes="row"):
            with Panel("processes", key="proc", id="p-proc"):
                yield Input(placeholder="filter: name, user, PID or command  (enter: keep · esc: clear)",
                            id="filter")
                yield DataTable(id="procs", cursor_type="row", zebra_stripes=True)
            yield Panel("⁶ ai", AiView(), key="ai", id="p-ai")
        yield Footer()

    def _compose_hud(self) -> ComposeResult:
        yield HudStrip()
        with Vertical(id="hud"):
            yield Panel("cpu · cores", HudCpu(), key="cpu", id="h-cpu")
            yield Panel("gpu", GpuView(), key="gpu", id="h-gpu")
            yield Panel("memory · io", HudMemIO(), key="mem", id="h-mem")
            ai = AiView()
            ai.graph = False
            yield Panel("ai", ai, key="ai", id="h-ai")
            yield Panel("top processes", HudTop(), key="proc", id="h-top")

    def on_mount(self) -> None:
        self.register_theme(OPENSUSE_THEME)
        self.theme = "opensuse"
        if self.panel:
            self.call_after_refresh(self._poll_extra_soon)
            self.set_interval(3.0, self._poll_extra_soon)
        elif self.hud:
            self.add_class("hud")
            self.run_worker(self._poll_hud_info(), group="hudinfo")
            self.set_interval(30.0, lambda: self.run_worker(self._poll_hud_info(), group="hudinfo"))
        else:
            self._setup_columns()
            self.query_one(DataTable).focus()
        self._apply_layout()
        self._timer = self.set_interval(self.refresh_s, self._tick)
        self.set_interval(1.0, self._clock)
        self.call_after_refresh(self._tick)

    def _poll_extra_soon(self) -> None:
        if self.panel in ("gpu", "core", "ai") and not self._extra_busy:
            self.run_worker(self._poll_extra(), group="extra")

    async def _poll_extra(self) -> None:
        self._extra_busy = True
        try:
            up = bool(self.ollama and self.ollama.get("up"))
            ex = await asyncio.to_thread(_pane_extra, self.panel or "", up)
        except Exception as e:  # a missing tool must not take the pane down
            self.log.error(f"pane extra failed: {e}")
            return
        finally:
            self._extra_busy = False
        self.extra = ex
        for wdg in self.query(Pane):
            wdg.refresh()

    def on_resize(self, event: events.Resize) -> None:
        self._apply_layout()

    def _visible(self, key: str, auto: bool) -> bool:
        return self._user_vis.get(key, auto)

    async def _poll_hud_info(self) -> None:
        prof, nopass = await asyncio.to_thread(lambda: (_power_profile(), _passwordless()))
        self.hud_info = {"power": prof, "nopass": nopass}
        self.query_one(TopBar).refresh()

    HUD_ACTIONS = {"quit", "help", "pause", "speed"}

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if (self.hud or self.panel) and action not in self.HUD_ACTIONS:
            return False
        return True

    def _apply_hud_layout(self) -> None:
        """Stack the HUD panels and share the rows: text panels get what they
        need, the CPU and GPU graphs split the rest; when rows run out, the
        process list, AI and memory panels shrink and the GPU panel goes."""
        w, h = self.size.width, self.size.height
        avail = h - 1
        iw = max(10, w - 4)
        cpu, gpu = self.query_one("#h-cpu", Panel), self.query_one("#h-gpu", Panel)
        mem, ai, top = (self.query_one(f"#h-{k}", Panel) for k in ("mem", "ai", "top"))
        ngpu = len(self.snap.gpus) if self.snap else len(self.machine.gpus)
        show_gpu = self._visible("gpu", ngpu > 0)
        show_ai = self._visible("ai", self.show_ai)
        core_rows = self.query_one(HudCpu).core_rows(iw)
        cpu_min = 2 + 2 + core_rows + 3
        gpu_min = 2 + 3 * max(1, ngpu)
        aiv = self.query_one(AiView)
        hh = {"mem": 2 + 7, "ai": (2 + aiv.needed(iw)) if show_ai else 0, "top": 2 + 1 + 8}
        mins = {"mem": 2 + 6, "ai": (2 + min(6, aiv.needed(iw, compact=True))) if show_ai else 0,
                "top": 2 + 1 + 3}

        def over() -> int:
            return sum(hh.values()) + cpu_min + (gpu_min if show_gpu else 0) - avail
        for key in ("top", "mem", "ai"):
            if over() > 0:
                hh[key] = max(mins[key], hh[key] - over())
        if over() > 0 and show_gpu:
            show_gpu = False
        if over() > 0:   # the CPU panel drops its model line before its graph
            cpu_min = max(2 + 1 + core_rows + 2, cpu_min - over())
        flex = max(0, avail - sum(hh.values()) - cpu_min - (gpu_min if show_gpu else 0))
        # graphs grow to a comfortable size; rows beyond that list more processes
        cpu_cap, gpu_cap = 9, 6 * max(1, ngpu)
        cpu_extra = min(cpu_cap, flex if not show_gpu else (flex * 11) // 20)
        gpu_extra = min(gpu_cap, flex - cpu_extra) if show_gpu else 0
        left = flex - cpu_extra - gpu_extra
        more = min(left, 12)               # up to 20 processes
        hh["top"] += more
        left -= more
        if left > 0:                       # tall window: back to the graphs
            cpu_extra += left - left // 2 if show_gpu else left
            gpu_extra += left // 2 if show_gpu else 0
        cpu.styles.height = cpu_min + cpu_extra
        gpu.styles.height = gpu_min + gpu_extra
        gpu.display = show_gpu
        ai.display = show_ai
        mem.styles.height, ai.styles.height, top.styles.height = hh["mem"], max(1, hh["ai"]), hh["top"]

    def _apply_layout(self) -> None:
        if self.panel:
            return
        if self.hud:
            self._apply_hud_layout()
            return
        w, h = self.size.width, self.size.height
        compact = w < COMPACT_W or h < COMPACT_H
        has_gpu = bool(self.machine.gpus)
        vis = {
            "cpu": self._visible("cpu", True),
            "mem": self._visible("mem", True),
            "gpu": self._visible("gpu", has_gpu and w >= 140 and not compact),
            "io": self._visible("io", not compact),
            "sens": self._visible("sens", not compact and w >= 130),
            "ai": self._visible("ai", self.show_ai and not compact),
        }
        for p in self.query(Panel):
            if p.key in vis:
                p.display = vis[p.key]
        avail = h - 2
        top = self.query_one("#row-top")
        mid = self.query_one("#row-mid")
        top.display = vis["cpu"] or vis["mem"] or vis["gpu"]
        mid.display = vis["io"] or vis["sens"]
        if compact:
            top.styles.height = max(7, min(12, avail // 3 + 1))
            mid.styles.height = max(7, min(10, avail // 4))
        else:
            top.styles.height = max(10, min(20, int(avail * 0.34)))
            mid.styles.height = max(8, min(14, int(avail * 0.24)))
        # top row widths: the CPU panel gets the most room
        weights = {"cpu": 3, "mem": 2, "gpu": 2} if compact else {"cpu": 2, "mem": 1, "gpu": 1}
        for key, wt in weights.items():
            self.query_one(f"#p-{key}").styles.width = f"{wt}fr"
        tot = sum(wt for k, wt in weights.items() if vis[k])
        cpu_w = int(w * weights["cpu"] / tot) - 4 if vis["cpu"] and tot else 0
        # core bars beside the graph, in as many columns as the thread count needs
        n = len(self.sampler.cores) or os.cpu_count() or 1
        inner_h = max(1, int(top.styles.height.value) - 3)
        cols = max(1, math.ceil(n / inner_h))
        bars = self.query_one(CoreBars)
        want = cols * (CoreBars.COL_W + 1) - 1
        bars.display = cpu_w >= 60
        bars.styles.width = min(want, max(20, cpu_w // 2))
        # process table: narrow terminals drop the thread column
        proc_w = w if not vis["ai"] else (w * 2) // 3
        mode = 0 if proc_w >= 110 else (1 if proc_w >= 72 else 2)
        if mode != self._cols_mode:
            self._cols_mode = mode
            self._setup_columns()
        fixed = sum(c[2] for c in self._column_spec())
        ncols = len(self._column_spec()) + 1
        # border (2) + scrollbar (1) + 1 cell padding either side of each column
        self._cmd_w = max(10, proc_w - 3 - fixed - 2 * ncols)
        self._refresh_table()

    # -- sampling
    async def _tick(self) -> None:
        if self.paused or self._busy:
            return
        self._busy = True
        try:
            snap = await asyncio.to_thread(self.sampler.sample)
        except Exception as e:  # keep running on transient /proc races
            self.log.error(f"sample failed: {e}")
            return
        finally:
            self._busy = False
        first = self.snap is None
        self.snap = snap
        for wdg in self.query(Painted):
            if wdg.display and wdg.parent is not None:
                wdg.refresh()
        if self.panel:
            pass
        elif self.hud:
            if first or self._tick_n % 5 == 0:   # AI text height may change
                self._apply_hud_layout()
        else:
            self._refresh_table()
        self._tick_n += 1
        if (time.monotonic() - self._ollama_last >= 2.0 and not self._ollama_busy
                and self.panel in (None, "ai")):
            self.run_worker(self._poll_ollama(), exclusive=True, group="ollama")

    def _clock(self) -> None:
        for bar_ in self.query(TopBar):
            bar_.refresh()

    async def _poll_ollama(self) -> None:
        self._ollama_busy = True
        try:
            st = await asyncio.to_thread(self._ollama_state)
        finally:
            self._ollama_busy = False
            self._ollama_last = time.monotonic()
        changed = self.ollama != st
        self.ollama = st
        for v in self.query(AiView):
            v.refresh()
        for v in self.query(AiPane):
            v.refresh()
        if self.hud and changed:
            self._apply_hud_layout()

    @staticmethod
    def _ollama_state() -> dict:
        up = models.ollama_up()
        st: dict = {"up": up, "installed": models.ollama_installed()}
        st["best"] = _best_model()
        if up:
            st["version"] = models.ollama_version()
            st["running"] = models.running()
        return st

    # -- process table
    def _setup_columns(self) -> None:
        t = self.query_one(DataTable)
        label, _ = SORTS[self.sort_key]
        arrow = " ▼" if self.sort_desc else " ▲"

        def lab(text: str, key: str, right: bool = False) -> Text:
            s = text + (arrow if key == self.sort_key else "")
            return Text(s, justify="right" if right else "left",
                        style=_style(GREEN, None, True) if key == self.sort_key else "")

        t.clear(columns=True)
        for key, title, width, right in self._column_spec():
            t.add_column(lab(title, key, right), key=key, width=width)
        t.add_column("Command", key="cmd")

    def _column_spec(self) -> list[tuple[str, str, int, bool]]:
        """Columns for the current width: full, without threads, minimal."""
        m = self._cols_mode
        spec = [("pid", "PID", 7, True), ("name", "Name", 16 if m == 0 else 15, False)]
        if m < 2:
            spec.append(("user", "User", 10 if m == 0 else 8, False))
        spec += [("cpu", "CPU%", 6 if m == 2 else 7, True), ("mem", "MEM", 8 if m == 0 else 7, True)]
        if m == 0:
            spec.append(("thr", "Thr", 5, True))
        return spec

    def _rows(self) -> list[ProcRow]:
        s = self.snap
        if not s:
            return []
        rows = s.procs
        if self.only_mine:
            me = os.getuid()
            rows = [r for r in rows if r.uid == me]
        f = self.filter_text.strip().lower()
        if f:
            rows = [r for r in rows if f in r.name.lower() or f in r.cmd.lower() or f in r.user.lower()
                    or f == str(r.pid)]
        key = {"cpu": lambda r: (r.cpu, r.rss), "mem": lambda r: (r.rss, r.cpu),
               "pid": lambda r: r.pid, "name": lambda r: (r.name.lower(), r.pid)}[self.sort_key]
        return sorted(rows, key=key, reverse=self.sort_desc)

    def _refresh_table(self) -> None:
        t = self.query_one(DataTable)
        rows = self._rows()
        selected = self._selected_pid()
        scroll_y = t.scroll_y
        cmd_w = self._cmd_w
        agent_pids = {pid for a in (self.snap.agents if self.snap else []) for pid in a.pids}
        me = os.getuid()
        cores = len(self.sampler.cores) or 1
        # DataTable rows are expensive to build (~0.1 ms each), so only the
        # rows around the viewport exist; the window grows as you scroll
        view = max(10, t.size.height)
        limit = max(60, int(scroll_y) + 2 * view + 20, t.cursor_row + view + 20)
        out = []
        spec = self._column_spec()
        keys = [c[0] for c in spec] + ["cmd"]
        widths = {c[0]: c[2] for c in spec}
        name_w, user_w = widths["name"], widths.get("user", 8)
        for r in rows[:limit]:
            mine = r.uid == me
            name_style = _style(GREEN, None, True) if r.pid in agent_pids else _style(TEXT if mine else MUTED)
            cpu_c = _mix(GRAD_CPU, min(1.0, r.cpu / 100)) if r.cpu >= 0.05 else FAINT
            mem_frac = r.rss / self.machine.ram_bytes if self.machine.ram_bytes else 0
            cells = {
                "pid": Text(str(r.pid), style=_style(MUTED), justify="right"),
                "name": Text(ellip(r.name, name_w), style=name_style),
                "user": Text(ellip(r.user, user_w), style=_style(TEAL if mine else FAINT)),
                "cpu": Text(f"{r.cpu:.1f}" if r.cpu < 1000 else f"{r.cpu:.0f}",
                            style=_style(cpu_c, None, r.cpu >= 50), justify="right"),
                "mem": Text(hbytes(r.rss, True), justify="right",
                            style=_style(_mix(GRAD_MEM, min(1.0, mem_frac * 8)) if r.rss > 2**20 else FAINT)),
                "thr": Text(str(r.threads), style=_style(MUTED if r.threads > 1 else FAINT), justify="right"),
                "cmd": Text(ellip(r.cmd, cmd_w), style=_style(MUTED if mine else FAINT)),
            }
            out.append(([cells[k] for k in keys], r.pid))
        t.clear()
        for cells_row, pid in out:
            t.add_row(*cells_row, key=str(pid))
        if selected is not None and str(selected) in t.rows:
            idx = t.get_row_index(str(selected))
            t.move_cursor(row=idx, scroll=False)
        t.scroll_to(y=scroll_y, animate=False, immediate=True)
        panel = self.query_one("#p-proc", Panel)
        shown = len(rows)
        total = self.snap.nprocs if self.snap else 0
        sub = f"{shown}/{total}" if shown != total else f"{total}"
        bits = [f"sort {SORTS[self.sort_key][0]}{' ▼' if self.sort_desc else ' ▲'}"]
        if self.filter_text:
            bits.append(f"filter “{ellip(self.filter_text, 16)}”")
        if self.only_mine:
            bits.append("mine")
        panel.border_title = f"processes · {sub}"
        panel.border_subtitle = " · ".join(bits) + f" · {cores} threads"

    def _selected_pid(self) -> int | None:
        t = self.query_one(DataTable)
        if not t.row_count:
            return None
        try:
            key = t.coordinate_to_cell_key(t.cursor_coordinate).row_key
            return int(key.value) if key and key.value else None
        except Exception:
            return None

    # -- actions
    def action_sort(self, key: str) -> None:
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key, self.sort_desc = key, SORTS[key][1]
        self._setup_columns()
        self._refresh_table()
        t = self.query_one(DataTable)
        t.move_cursor(row=0)
        t.scroll_to(y=0, animate=False)

    def action_filter(self) -> None:
        inp = self.query_one("#filter", Input)
        inp.add_class("shown")
        inp.focus()

    def action_clear_filter(self) -> None:
        inp = self.query_one("#filter", Input)
        if inp.has_class("shown") or self.filter_text:
            inp.value = ""
            self.filter_text = ""
            inp.remove_class("shown")
            self.query_one(DataTable).focus()
            self._refresh_table()

    @on(Input.Changed, "#filter")
    def _filter_changed(self, ev: Input.Changed) -> None:
        self.filter_text = ev.value
        self._refresh_table()
        self.query_one(DataTable).move_cursor(row=0)

    @on(Input.Submitted, "#filter")
    def _filter_done(self, ev: Input.Submitted) -> None:
        if not ev.value.strip():
            self.action_clear_filter()
        else:
            self.query_one(DataTable).focus()

    def action_help(self) -> None:
        self.push_screen(HelpScreen())

    def action_mine(self) -> None:
        self.only_mine = not self.only_mine
        self._refresh_table()

    def action_pause(self) -> None:
        self.paused = not self.paused
        for bar_ in self.query(TopBar):
            bar_.refresh()

    def action_speed(self, direction: int) -> None:
        steps = [0.25, 0.5, 1.0, 2.0, 3.0, 5.0]
        cur = min(range(len(steps)), key=lambda i: abs(steps[i] - self.refresh_s))
        nxt = steps[min(len(steps) - 1, max(0, cur + direction))]
        if nxt == self.refresh_s:
            return
        self.refresh_s = nxt
        old = self.sampler
        self.sampler = Sampler(self._hist_len(), procs=self.panel in (None, "cpu", "mem"))
        # keep what we have: graphs are drawn against sample count, so
        # resampling history across a speed change is not worth the code
        self.sampler.agents, self.sampler.agent_cmds = old.agents, old.agent_cmds
        if self._timer:
            self._timer.stop()
        self._timer = self.set_interval(self.refresh_s, self._tick)
        self.notify(f"refresh every {nxt:g}s", timeout=2)

    def action_toggle(self, key: str) -> None:
        panels = [p for p in self.query(Panel) if p.key == key]
        if not panels:
            return
        self._user_vis[key] = not panels[0].display
        self._apply_layout()

    def action_kill(self) -> None:
        pid = self._selected_pid()
        if pid is None:
            return
        row = next((r for r in (self.snap.procs if self.snap else []) if r.pid == pid), None)
        try:
            proc = psutil.Process(pid)
            uid = proc.uids().real
            name = proc.name()
        except psutil.NoSuchProcess:
            self.notify(f"PID {pid} has already exited", severity="warning")
            return
        except psutil.Error as e:
            self.notify(f"cannot inspect PID {pid}: {e}", severity="error")
            return
        if uid != os.getuid():
            self.notify(f"{name} (PID {pid}) belongs to another user; AIWS only stops your own processes. "
                        f"Use: sudo kill {pid}", title="Not your process", severity="error", timeout=6)
            return
        if pid == os.getpid():
            self.notify("that is this monitor; press q to quit", severity="warning")
            return

        def done(ok: bool | None) -> None:
            if not ok:
                return
            try:
                os.kill(pid, signal.SIGTERM)
                self.notify(f"sent SIGTERM to {name} ({pid})", title="Terminated")
            except ProcessLookupError:
                self.notify(f"PID {pid} has already exited", severity="warning")
            except PermissionError:
                self.notify(f"not permitted to signal PID {pid}", severity="error")

        self.push_screen(ConfirmKill(pid, name, row.cmd if row else name), done)


def main() -> int:
    hud = os.environ.get("AIWS_MONITOR_HUD", "").strip().lower() in ("1", "true", "yes", "on")
    panel = os.environ.get("AIWS_MONITOR_PANEL", "").strip().lower() or None
    if panel and panel not in PANES:
        import sys
        print(f"aiws monitor: unknown panel '{panel}' (choose: {', '.join(PANES)})", file=sys.stderr)
        return 2
    MonitorApp(hud=hud, panel=panel).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

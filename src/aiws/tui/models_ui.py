"""aiws models ui: the local-model manager (Textual).

One screen that lists every curated model, shows what is installed, loaded
or too big for this PC, downloads models with live progress, and searches
Hugging Face for GGUF repos. Everything that talks to Ollama or the network
runs in worker threads, so the UI never blocks and never crashes when
Ollama is missing. Anything that needs root or a real terminal (installing
Ollama, `ollama run`, Strata) suspends the UI and runs in the terminal.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult, SuspendNotSupported
from textual.binding import Binding
from textual.color import Gradient
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.widgets import (Button, DataTable, Footer, Input, Label, OptionList, ProgressBar, Static,
                             TabbedContent, TabPane)
from textual.widgets.option_list import Option

from .. import hw, models, settings, util

# ---- look -------------------------------------------------------------------

GREEN = "#73ba25"     # geeko green
TEAL = "#35b9ab"
YELLOW = "#e8c547"
RED = "#e5553f"
DIM = "#6f8380"
FG = "#e3ece6"

THEME = Theme(
    name="opensuse-dark",
    primary=GREEN,
    secondary=TEAL,
    accent=TEAL,
    foreground=FG,
    background="#0b1513",
    surface="#101e1b",
    panel="#172a26",
    success=GREEN,
    warning=YELLOW,
    error=RED,
    dark=True,
    variables={
        "block-cursor-background": "#2c5a1a",
        "block-cursor-foreground": "#ffffff",
        "block-cursor-text-style": "bold",
        "block-cursor-blurred-background": "#1f3b16",
        "block-hover-background": "#1b3330",
        "footer-key-foreground": GREEN,
        "input-selection-background": "#35b9ab 40%",
        "scrollbar": "#24413b",
        "scrollbar-hover": "#2f574f",
        "scrollbar-active": TEAL,
        "border": TEAL,
        "border-blurred": "#24413b",
    },
)

UNCENSORED_RE = re.compile(r"uncensor|abliterat|heretic|dolphin|nsfw", re.I)

FIT = {
    "fits": ("●", GREEN, "fits"),
    "slow": ("◐", TEAL, "slow on CPU"),
    "tight": ("●", YELLOW, "tight"),
    "too-big": ("●", RED, "too big"),
    "needs-gpu": ("○", DIM, "needs a GPU"),
}

CSS = f"""
Screen {{ background: $background; }}

#topbar {{ height: 1; background: $panel; }}
#brand {{ width: auto; }}
#topstats {{ width: 1fr; text-align: right; color: $text-muted; padding-right: 1; }}

#machine {{
    height: auto; margin: 0 1; padding: 0 1;
    border: round $secondary 70%; border-title-color: $secondary; border-title-style: bold;
    background: $surface;
}}

#tabs {{ height: 1fr; margin: 0 1; }}
#tabs > ContentSwitcher {{ height: 1fr; }}
#tabs TabPane {{ padding: 0; height: 1fr; }}
#tabs Tabs {{ background: $background; }}
#tabs Tab {{ color: $text-muted; }}
#tabs Tab.-active {{ color: {GREEN}; text-style: bold; }}

.panel {{
    border: round #24413b; background: $surface;
    border-title-color: {TEAL}; border-title-style: bold; border-subtitle-color: $text-muted;
}}
.panel:focus-within {{ border: round {GREEN} 80%; border-title-color: {GREEN}; }}
.-narrow #machine {{ border: none; padding: 0 1; margin: 0 1 0 1; background: $panel; }}
.-narrow #search, .-narrow #hf-query {{ margin: 0; }}

#catalog-body {{
    layout: grid; grid-size: 3 1; grid-columns: 26 1fr 46; grid-gutter: 0 1; height: 1fr;
}}
.-narrow #catalog-body {{ grid-size: 2 2; grid-columns: 22 1fr; grid-rows: 1fr 10; }}
.-narrow #sidebar {{ row-span: 2; }}

#sidebar {{ height: 1fr; }}
#views {{ height: 1fr; border: none; background: $surface; padding: 0; scrollbar-size-vertical: 1; }}
#views > .option-list--option {{ padding: 0 1; }}
#views > .option-list--option-highlighted {{ background: #2c5a1a; color: #ffffff; text-style: bold; }}
#legend {{ height: auto; padding: 0 1; border-top: solid #24413b; color: $text-muted; }}

#center {{ height: 1fr; }}
#search, #hf-query {{
    border: none; height: 1; padding: 0 1; margin: 0 0 1 0; background: $panel;
}}
#search:focus, #hf-query:focus {{ background: #1f3833; }}

DataTable {{ height: 1fr; background: $surface; scrollbar-size-vertical: 1; overflow-x: hidden; }}
DataTable > .datatable--header {{ background: $surface; color: {TEAL}; text-style: bold; }}
DataTable > .datatable--header-hover {{ background: $surface; }}
DataTable > .datatable--cursor {{ background: #2c5a1a; color: #ffffff; text-style: bold; }}

#detail, #hf-detail {{ height: 1fr; padding: 0 1; scrollbar-size-vertical: 1; }}
#detail-body, #hf-detail-body {{ width: 1fr; height: auto; }}

#hf-body {{ layout: grid; grid-size: 2 1; grid-columns: 1fr 46; grid-gutter: 0 1; height: 1fr; }}
.-narrow #hf-body {{ grid-size: 1 2; grid-columns: 1fr; grid-rows: 1fr 9; }}
#hf-center {{ height: 1fr; }}
#hf-status {{ height: 1; color: $text-muted; padding: 0 1; }}

#actions {{ height: 1; margin: 0 1; }}
#actions Button {{ margin-right: 1; min-width: 0; }}
#actions #b-pull {{ width: 17; }}
Button:focus {{ text-style: bold; background-tint: $foreground 15%; }}
#actions .spacer {{ width: 1fr; }}
#hint {{ width: auto; color: $text-muted; padding: 0 1; }}

#downloads {{
    display: none; height: auto; max-height: 10; margin: 0 1;
    border: round {GREEN} 70%; border-title-color: {GREEN}; border-title-style: bold; background: $surface;
    padding: 0 1; scrollbar-size-vertical: 1;
}}
#downloads.-has {{ display: block; }}
.-narrow #downloads {{ max-height: 6; }}
DownloadRow {{ height: 1; }}
DownloadRow .dl-name {{ width: 30; }}
.-narrow DownloadRow .dl-name {{ width: 22; }}
DownloadRow ProgressBar {{ width: 1fr; }}
DownloadRow ProgressBar Bar {{ width: 1fr; }}
DownloadRow Bar > .bar--bar {{ color: {GREEN}; background: #24413b; }}
DownloadRow Bar > .bar--indeterminate {{ color: {TEAL}; background: #24413b; }}
DownloadRow Bar > .bar--complete {{ color: {GREEN}; background: #24413b; }}
DownloadRow ProgressBar PercentageStatus {{ width: 5; }}
DownloadRow .dl-stats {{ width: 40; padding-left: 2; text-align: right; color: $text-muted; }}
.-narrow DownloadRow .dl-stats {{ width: 33; }}
DownloadRow Button {{ margin-left: 1; min-width: 3; }}

Footer {{ background: $panel; }}

ConfirmScreen {{ align: center middle; background: #000000 60%; }}
#dialog {{
    width: 64; max-width: 90%; height: auto; padding: 1 2;
    border: round {TEAL}; border-title-color: {TEAL}; border-title-style: bold; background: $surface;
}}
#dialog.-danger {{ border: round {RED}; border-title-color: {RED}; }}
#dialog-msg {{ width: 1fr; height: auto; margin-bottom: 1; }}
#dialog-buttons {{ height: auto; align-horizontal: right; }}
#dialog-buttons Button {{ margin-left: 2; }}
"""


# ---- helpers ----------------------------------------------------------------

def fmt_ctx(n: int) -> str:
    if not n:
        return "—"
    if n >= 2**20:
        return f"{n / 2**20:.0f}M"
    return f"{n // 1024}K" if n >= 1024 else str(n)


def fmt_bytes(n: float) -> str:
    return util.human_bytes(max(0.0, float(n)))


def fmt_eta(sec: float) -> str:
    if sec <= 0 or sec != sec or sec > 360000:
        return "--:--"
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def progress_text(done: int, tot: int, speed: float, eta: float, compact: bool = False) -> Text:
    """'1.2 / 2.5 GiB · 34.1 MiB/s · ETA 0:42' (compact drops decimals and 'ETA')."""
    unit, div = "B", 1.0
    for u, d in (("TiB", 2**40), ("GiB", 2**30), ("MiB", 2**20), ("KiB", 2**10)):
        if tot >= d:
            unit, div = u, float(d)
            break
    amount = f"{done / div:.1f}{'/' if compact else ' / '}{tot / div:.1f} {unit}"
    sp = "…" if not speed else (f"{speed / 2**20:.0f} MiB/s" if compact and speed >= 2**20 else f"{fmt_bytes(speed)}/s")
    t = Text(amount, style="bold")
    t.append(f" · {sp} · ", style=DIM)
    t.append(("" if compact else "ETA ") + fmt_eta(eta), style=TEAL)
    return t


def command_block(lines: list[tuple[str, str]]) -> Table:
    """Shell commands with a '$' gutter, so long ones wrap with an indent."""
    g = Table.grid(padding=(0, 1))
    g.add_column(style=GREEN, no_wrap=True)
    g.add_column(overflow="fold")
    for cmd, hint in lines:
        t = Text(cmd, style="bold")
        if hint:
            t.append(f"  {hint}", style=DIM)
        g.add_row("$", t)
    return g


def clip(s: str, width: int) -> str:
    if width <= 1:
        return s[:max(width, 0)]
    return s if len(s) <= width else s[: width - 1] + "…"


def short_cpu(name: str) -> str:
    s = re.sub(r"\((R|TM|tm|r)\)", "", name)
    s = re.sub(r"\s+CPU\s*@.*$", "", s)
    s = re.sub(r"\s+with Radeon.*$", "", s)
    s = re.sub(r"\s*\d+-Core Processor", "", s)
    return re.sub(r"\s+", " ", s).strip()


def short_gpu(name: str) -> str:
    m = re.search(r"\[([^\]]+)\]\s*$", name)
    if m and not m.group(1).startswith("AMD/ATI"):
        return m.group(1)
    s = re.sub(r"(Advanced Micro Devices, Inc\.|NVIDIA Corporation|Intel Corporation|\[AMD/ATI\])", "", name)
    return re.sub(r"\s+", " ", s).strip() or name


def short_section(title: str) -> str:
    return re.sub(r"\s*\(.*\)$", "", title).split(" / ")[0]


def models_location() -> tuple[str, int | None]:
    """Where Ollama keeps models and the free bytes there (or None)."""
    env = os.environ.get("OLLAMA_MODELS")
    cands = ([env] if env else []) + ["/var/lib/ollama/.ollama/models", "/var/lib/ollama",
                                      str(Path.home() / ".ollama" / "models")]
    where = next((c for c in cands if c and os.path.isdir(c)), env or "/var/lib/ollama")
    probe = Path(where)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return where, shutil.disk_usage(probe).free
    except OSError:
        return where, None


def guess_size_gb(repo: str) -> float | None:
    """Rough Q4_K_M download size from a parameter count in the repo name."""
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[bB](?![a-zA-Z])", repo.split("/")[-1])
    if not m:
        return None
    p = float(m.group(1))
    return round(p * 0.6 + 0.1, 1) if 0.1 <= p <= 1000 else None


def fit_reason(m: models.Model, mach: hw.Machine) -> Text:
    need, budget = m.need_gib, mach.model_budget_gib
    if m.backend == "strata":
        if not mach.strata_capable:
            return Text("Strata packs need a supported GPU: NVIDIA RTX 20+ (6 GiB+), Radeon RX 6800+/7700+/9060+, "
                        "Intel Arc or Strix Halo. This PC uses Ollama instead; pick a model from another section.")
        g = mach.best_gpu
        have = f"{g.vram_gib:.0f} GiB" if g else "no"
        if m.fit == "fits":
            return Text(f"Your GPU has {have} VRAM; this pack wants {m.vram_gb:.0f} GiB. It runs fully on the GPU.")
        return Text(f"This pack wants {m.vram_gb:.0f} GiB VRAM; your GPU has {have}. Pick a smaller pack.")
    if m.extra.get("custom"):
        return Text("Not in the AIWS catalog, so the size is unknown until Ollama fetches the manifest.")
    cpu = mach.accel == "cpu"
    where = "RAM minus 4 GiB for the desktop" if cpu else "VRAM plus half the spare RAM"
    head = f"Needs ≈ {need:.1f} GiB of your {budget:.1f} GiB budget ({where}). "
    if m.fit == "fits":
        tail = ("Small enough to stay quick on this CPU." if cpu
                else f"Runs on your GPU ({mach.accel.upper()}).")
    elif m.fit == "slow":
        cap = models.speed_cap_gb(mach)
        tail = (f"It loads fine, but on CPU the reply speed is bound by memory bandwidth: models over "
                f"≈{cap:g} GB feel slow on a {mach.threads}-thread CPU.")
    elif m.fit == "tight":
        tail = "It will load, but close big apps first and keep the context short."
    elif m.fit == "too-big":
        tail = "It would swap heavily or fail to load on this PC."
    else:
        tail = ""
    return Text(head + tail)


# ---- data ---------------------------------------------------------------------

@dataclass
class Snapshot:
    sections: list[dict] = field(default_factory=list)
    rows: list[models.Model] = field(default_factory=list)
    best: str | None = None
    ollama_installed: bool = False
    ollama_up: bool = False
    ollama_version: str = ""
    installed_names: list[str] = field(default_factory=list)
    running_names: list[str] = field(default_factory=list)
    disk_path: str = ""
    disk_free: int | None = None
    error: str = ""


@dataclass
class Target:
    """What the action keys act on, from either tab."""
    name: str                 # what to pull
    label: str
    local: str = ""           # name as Ollama knows it once installed
    backend: str = "ollama"
    installed: bool = False
    running: bool = False
    size_gb: float = 0
    path: str = ""


class Cancelled(Exception):
    pass


@dataclass
class Download:
    name: str
    label: str
    state: str = "queued"     # queued | running | done | failed | cancelled
    status: str = "queued"
    error: str = ""
    cancel: bool = False
    layers: dict = field(default_factory=dict)
    speed: float = 0.0
    finished: float = 0.0
    _t: float = 0.0
    _b: int = 0

    @property
    def total(self) -> int:
        return sum(t for t, _ in self.layers.values())

    @property
    def completed(self) -> int:
        return sum(c for _, c in self.layers.values())

    def feed(self, ev: dict) -> None:
        st = ev.get("status", "")
        if st:
            self.status = "downloading" if st.startswith("pulling ") and ev.get("total") else st
        dg, tot = ev.get("digest"), ev.get("total")
        if dg and tot:
            self.layers[dg] = (int(tot), int(ev.get("completed") or 0))
        now, done = time.monotonic(), self.completed
        if not self._t:
            self._t, self._b = now, done
        elif now - self._t >= 0.5:
            inst = max(0.0, (done - self._b) / (now - self._t))
            self.speed = inst if not self.speed else 0.6 * self.speed + 0.4 * inst
            self._t, self._b = now, done

    @property
    def eta(self) -> float:
        return (self.total - self.completed) / self.speed if self.speed > 0 else -1


# ---- widgets ------------------------------------------------------------------

class MachineStrip(Static):
    """This PC + Ollama, packed into as few lines as the width allows."""

    def __init__(self, **kw) -> None:
        super().__init__("", **kw)
        self.snap: Snapshot | None = None

    def segments(self) -> list[Text]:
        mach = hw.machine()
        lab = f"{DIM}"
        out: list[Text] = []

        def seg(label: str, *parts: tuple[str, str]) -> None:
            t = Text(label + " ", style=lab)
            for s, st in parts:
                t.append(s, style=st)
            out.append(t)

        seg("CPU", (short_cpu(mach.cpu), "bold"), (f" {mach.cores}c/{mach.threads}t", DIM))
        seg("RAM", (f"{mach.ram_gib:.1f} GiB", "bold"))
        g = mach.best_gpu
        if g:
            seg("GPU", (short_gpu(g.name), "bold"),
                (f" {g.vram_gib:.0f} GiB" if g.discrete and g.vram_bytes else " (integrated)", DIM))
        else:
            seg("GPU", ("none", DIM))
        seg("Accel", (mach.accel.upper(), f"bold {TEAL}"))
        seg("Budget", (f"≈ {mach.model_budget_gib:.1f} GiB", f"bold {GREEN}"))
        seg("Strata", ("✔ capable", f"bold {GREEN}") if mach.strata_capable else ("✗ needs a supported GPU", DIM))
        s = self.snap
        if s is None:
            seg("Ollama", ("checking…", DIM))
        elif s.ollama_up:
            seg("Ollama", ("● running", f"bold {GREEN}"), (f" {s.ollama_version}" if s.ollama_version else "", DIM),
                (f"  {len(s.installed_names)} installed · {len(s.running_names)} loaded", ""))
        elif s.ollama_installed:
            seg("Ollama", ("○ stopped", f"bold {YELLOW}"), ("  (starts on first download)", DIM))
        else:
            seg("Ollama", ("○ not installed", f"bold {YELLOW}"), ("  (set up on first download)", DIM))
        if s is not None:
            free = "?" if s.disk_free is None else fmt_bytes(s.disk_free)
            seg("Disk", (f"{free} free", "bold"), (f" {s.disk_path}", DIM))
        return out

    def render(self) -> Text:
        width = max(20, self.content_size.width or self.size.width or 100)
        sep = Text("  ·  ", style="#3d5a54")
        lines: list[Text] = []
        cur = Text()
        for sg in self.segments():
            if len(sg) > width:
                sg.truncate(width, overflow="ellipsis")
            if cur.plain and cur.cell_len + len(sep) + sg.cell_len > width:
                lines.append(cur)
                cur = Text()
            if cur.plain:
                cur.append_text(sep)
            cur.append_text(sg)
        if cur.plain:
            lines.append(cur)
        return Text("\n").join(lines)


class ModelTable(DataTable):
    BINDINGS = [Binding("enter", "app.pull", "Download", show=False)]


class DownloadRow(Horizontal):
    def __init__(self, dl: Download) -> None:
        super().__init__()
        self.dl = dl

    def compose(self) -> ComposeResult:
        yield Label(self._title(), classes="dl-name")
        yield ProgressBar(total=None, show_eta=False, show_percentage=True,
                          gradient=Gradient.from_colors(TEAL, GREEN))
        yield Label("", classes="dl-stats")
        yield Button("✕", compact=True, variant="error", tooltip="Cancel / dismiss")

    def _title(self) -> Text:
        return Text.assemble(("⬇ ", GREEN), (self.dl.name, "bold"))

    def sync(self) -> None:
        d = self.dl
        bar = self.query_one(ProgressBar)
        stats = self.query_one(".dl-stats", Label)
        name = self.query_one(".dl-name", Label)
        width = max(10, name.size.width or 30)
        tot, done = d.total, d.completed
        if d.state == "done":
            name.update(Text.assemble(("✔ ", GREEN), (clip(d.name, width - 2), "bold")))
            bar.update(total=max(tot, 1), progress=max(tot, 1))
            stats.update(Text(f"ready · {fmt_bytes(tot)}" if tot else "ready", style=GREEN))
            return
        if d.state in ("failed", "cancelled"):
            name.update(Text.assemble(("✗ ", RED), (clip(d.name, width - 2), "bold")))
            stats.update(Text(clip("cancelled" if d.state == "cancelled" else d.error or "failed", 38),
                              style=RED if d.state == "failed" else DIM))
            return
        name.update(Text.assemble(("⬇ ", GREEN), (clip(d.name, width - 2), "bold")))
        if d.state == "queued":
            bar.update(total=100, progress=0)
            stats.update(Text("queued", style=DIM))
            return
        if tot:
            bar.update(total=tot, progress=done)
            stats.update(progress_text(done, tot, d.speed, d.eta, compact=stats.content_size.width < 36))
        else:
            stats.update(Text(clip(d.status, 38)))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.app.cancel_download(self.dl)  # type: ignore[attr-defined]


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS = [Binding("y", "answer(True)", "Yes"), Binding("n,escape", "answer(False)", "No")]

    def __init__(self, title: str, message: Text | str, yes: str = "Yes", danger: bool = False) -> None:
        super().__init__()
        self.title_, self.message, self.yes, self.danger = title, message, yes, danger

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog", classes="-danger" if self.danger else "") as v:
            v.border_title = self.title_
            yield Static(self.message, id="dialog-msg")
            with Horizontal(id="dialog-buttons"):
                yield Button("Cancel", id="no", compact=True)
                yield Button(self.yes, id="yes", compact=True, variant="error" if self.danger else "success")

    def on_mount(self) -> None:
        self.query_one("#yes" if not self.danger else "#no", Button).focus()

    def action_answer(self, ok: bool) -> None:
        self.dismiss(ok)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "yes")


# ---- the app --------------------------------------------------------------------

class ModelsApp(App):
    TITLE = "AIWS · Local models"
    CSS = CSS
    BINDINGS = [
        Binding("d", "pull", "Download"),
        Binding("x", "delete", "Delete"),
        Binding("r", "run", "Chat"),
        Binding("s", "stop", "Stop"),
        Binding("u", "toggle_uncensored", "Uncensored"),
        Binding("slash", "focus_search", "Search"),
        Binding("f5", "refresh", "Refresh"),
        Binding("escape", "escape", show=False),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.snap = Snapshot()
        self.by_key: dict[str, models.Model] = {}
        self.view = "@all"
        self.show_uncensored = bool(settings.get("models.show_uncensored", True))
        self.downloads: list[Download] = []
        self._queue: deque[Download] = deque()
        self._lock = threading.Lock()
        self._runner = False
        self._dirty = False
        self._loaded = False
        self._narrow: bool | None = None
        self._col_sig: tuple | None = None
        self._hf_rows: dict[str, dict] = {}
        self._hf_all: list[dict] = []
        self._hf_query = ""
        self._hf_timer = None
        self._custom: models.Model | None = None

    # -- layout --

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(Text.assemble((" ◆ openSUSE AIWS ", f"bold #0b1513 on {GREEN}"),
                                       ("  Local models", f"bold {TEAL}")), id="brand")
            yield Static("", id="topstats")
        strip = MachineStrip(id="machine")
        strip.border_title = "This PC"
        yield strip
        with TabbedContent(id="tabs", initial="tab-catalog"):
            with TabPane("Catalog", id="tab-catalog"):
                with Vertical(id="catalog-body"):
                    with Vertical(id="sidebar", classes="panel") as sb:
                        sb.border_title = "Views"
                        yield OptionList(id="views")
                        yield Static(self._legend(), id="legend")
                    with Vertical(id="center", classes="panel") as c:
                        c.border_title = "All models"
                        yield Input(placeholder="Search models, tags, kinds…  ( / )", id="search")
                        yield ModelTable(id="table", cursor_type="row", zebra_stripes=False)
                    with VerticalScroll(id="detail", classes="panel") as d:
                        d.border_title = "Details"
                        yield Static("", id="detail-body")
            with TabPane("Hugging Face", id="tab-hf"):
                with Vertical(id="hf-body"):
                    with Vertical(id="hf-center", classes="panel") as c:
                        c.border_title = "Hugging Face · GGUF repos"
                        yield Input(placeholder="Search Hugging Face, e.g. qwen3 coder, then Enter", id="hf-query")
                        yield Static(Text("Type a query and press Enter. Results are sorted by downloads.",
                                          style=DIM), id="hf-status")
                        yield ModelTable(id="hf-table", cursor_type="row")
                    with VerticalScroll(id="hf-detail", classes="panel") as d:
                        d.border_title = "Details"
                        yield Static("", id="hf-detail-body")
        with Horizontal(id="actions"):
            yield Button("⬇ Download", id="b-pull", compact=True, variant="success")
            yield Button("▶ Chat", id="b-run", compact=True, variant="primary")
            yield Button("■ Stop", id="b-stop", compact=True)
            yield Button("✕ Delete", id="b-delete", compact=True, variant="error")
            yield Static(classes="spacer")
            yield Button(self._unc_label(), id="b-unc", compact=True, tooltip="Show or hide uncensored models (u)")
            yield Button("⟳ Refresh", id="b-refresh", compact=True)
        with VerticalScroll(id="downloads") as dl:
            dl.border_title = "Downloads"
        yield Footer(compact=True)

    def _legend(self) -> Text:
        t = Text()
        for i, key in enumerate(("fits", "slow", "tight", "too-big", "needs-gpu")):
            sym, col, label = FIT[key]
            if i:
                t.append("\n")
            t.append(sym, style=col)
            t.append(f" {label}", style=DIM)
        t.append("\n★", style=GREEN)
        t.append(" recommended", style=DIM)
        t.append("\n◆", style=TEAL)
        t.append(" best pick", style=DIM)
        return t

    def _unc_label(self) -> str:
        return f"{'◉' if self.show_uncensored else '○'} Uncensored {'shown' if self.show_uncensored else 'hidden'}"

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = THEME.name
        hf = self.query_one("#hf-table", ModelTable)
        hf.add_column("", key="fit", width=1)
        hf.add_column("Repository", key="repo", width=40)
        hf.add_column("≈Size", key="size", width=7)
        hf.add_column("Downloads", key="dl", width=10)
        hf.add_column("Likes", key="likes", width=6)
        hf.add_column("State", key="state", width=11)
        self._apply_width()
        self.query_one("#table", ModelTable).focus()
        self.set_interval(0.25, self._tick)
        self.action_refresh()

    def on_resize(self) -> None:
        self._apply_width()

    def _apply_width(self) -> None:
        narrow = self.size.width < 130
        if narrow != self._narrow:
            self._narrow = narrow
            self.set_class(narrow, "-narrow")
        self.call_after_refresh(self._layout_columns)

    def _layout_columns(self) -> None:
        table = self.query_one("#table", ModelTable)
        # reserve the vertical scrollbar even before rows exist, so no
        # horizontal scrollbar appears once the table fills up
        w = (table.size.width or (self.size.width - 80)) - 2
        narrow = bool(self._narrow)
        fixed = {"fit": 1, "size": 7, "kind": 6, "ctx": 5, "state": 11, "star": 1}
        if narrow:
            fixed.pop("ctx")
        pad = 2 * (len(fixed) + (1 if narrow else 2))
        rest = max(14, w - sum(fixed.values()) - pad)
        if narrow:
            widths = {"tag": rest}
        else:
            name_w = max(10, int(rest * 0.52))
            widths = {"name": name_w, "tag": max(10, rest - name_w)}
        sig = (narrow, tuple(widths.items()))
        if sig != self._col_sig:
            self._col_sig = sig
            self._colw = widths
            table.clear(columns=True)
            table.add_column("", key="fit", width=1)
            if not narrow:
                table.add_column("Name", key="name", width=widths["name"])
            table.add_column("Tag", key="tag", width=widths["tag"])
            table.add_column(Text("Size", justify="right"), key="size", width=7)
            table.add_column("Kind", key="kind", width=6)
            if not narrow:
                table.add_column(Text("Ctx", justify="right"), key="ctx", width=5)
            table.add_column("State", key="state", width=11)
            table.add_column("★", key="star", width=1)
            self._fill_table()
        hft = self.query_one("#hf-table", ModelTable)
        hw_ = hft.scrollable_content_region.width
        if hw_:
            repo_w = max(16, hw_ - (1 + 7 + 10 + 6 + 11) - 12)
            col = hft.columns.get("repo")  # type: ignore[call-overload]
            if col and col.width != repo_w:
                col.width = repo_w
                self._fill_hf(keep=True)
        self._render_detail()

    # -- data loading --

    def action_refresh(self) -> None:
        self._load()

    @work(thread=True, exclusive=True, group="refresh")
    def _load(self) -> None:
        s = Snapshot()
        try:
            s.ollama_installed = models.ollama_installed()
            s.ollama_up = models.ollama_up()
            if s.ollama_up:
                s.ollama_version = models.ollama_version()
                s.installed_names = list(models.installed())
                s.running_names = list(models.running())
            s.sections, s.rows = models.rows(include_uncensored=self.show_uncensored)
            best = models.best_for_machine()
            s.best = best.id if best else None
        except Exception as e:  # never take the UI down over a bad catalog/network
            s.error = f"{type(e).__name__}: {e}"
        s.disk_path, s.disk_free = models_location()
        self.call_from_thread(self._apply, s)

    def _apply(self, s: Snapshot) -> None:
        self.snap = s
        self._loaded = True
        strip = self.query_one(MachineStrip)
        strip.snap = s
        strip.refresh(layout=True)
        n_cat = sum(1 for m in s.rows if m.section != "installed")
        n_inst = sum(1 for m in s.rows if m.installed)
        n_run = sum(1 for m in s.rows if m.running)
        self.query_one("#topstats", Static).update(Text.assemble(
            (f"{n_cat}", "bold"), " in catalog  ", (f"{n_inst}", f"bold {GREEN}"), " installed  ",
            (f"{n_run}", f"bold {TEAL}"), " loaded"))
        if s.error:
            self.notify(s.error, title="Could not read the model list", severity="error")
        self._fill_views()
        self._fill_table()
        self._fill_hf(keep=True)

    # -- sidebar --

    def _fill_views(self) -> None:
        ol = self.query_one("#views", OptionList)
        rows = self.snap.rows
        counts: dict[str, int] = {}
        for m in rows:
            counts[m.section] = counts.get(m.section, 0) + 1

        def opt(key: str, icon: str, icol: str, title: str, n: int | None) -> Option:
            t = Text.assemble((icon + " ", icol), title)
            if n is not None:
                t.append(f" {n}", style=DIM)
            return Option(t, id=key)

        opts: list[Option | None] = [
            opt("@best", "◆", TEAL, "For this PC", None),
            opt("@installed", "✔", GREEN, "Installed", sum(1 for m in rows if m.installed)),
            opt("@all", "◉", FG, "All models", len(rows)),
            None,
        ]
        for sec in self.snap.sections:
            n = counts.get(sec["id"], 0)
            if n:
                opts.append(opt(sec["id"], "▸", DIM, short_section(sec["title"]), n))
        ol.clear_options()
        ol.add_options(opts)
        ids = [o.id for o in opts if o is not None]
        if self.view not in ids:
            self.view = "@all"
        with ol.prevent(OptionList.OptionHighlighted):
            ol.highlighted = ol.get_option_index(self.view)

    @on(OptionList.OptionHighlighted, "#views")
    def _view_changed(self, event: OptionList.OptionHighlighted) -> None:
        if event.option.id and event.option.id != self.view:
            self.view = event.option.id
            search = self.query_one("#search", Input)
            if search.value:
                with search.prevent(Input.Changed):
                    search.value = ""
            self._fill_table(reset_cursor=True)

    @on(OptionList.OptionSelected, "#views")
    def _view_selected(self, event: OptionList.OptionSelected) -> None:
        self.query_one("#table", ModelTable).focus()

    # -- catalog table --

    def _view_title(self) -> str:
        if self.query_one("#search", Input).value.strip():
            return "Search"
        if self.view == "@best":
            return "Recommended for this PC"
        if self.view == "@installed":
            return "Installed"
        if self.view == "@all":
            return "All models"
        return next((s["title"] for s in self.snap.sections if s["id"] == self.view), self.view)

    def _visible(self) -> list[models.Model | str]:
        """Models to show; plain strings are section header rows."""
        rows = self.snap.rows
        order = {s["id"]: i for i, s in enumerate(self.snap.sections)}
        q = self.query_one("#search", Input).value.strip().lower()
        self._custom = None
        if q:
            titles = {s["id"]: s["title"].lower() for s in self.snap.sections}
            toks = q.split()
            hits = [m for m in rows if all(
                t in f"{m.id} {m.name} {m.kind} {m.license} {m.note} {titles.get(m.section, '')}".lower()
                for t in toks)]
            out: list[models.Model | str] = self._grouped(sorted(hits, key=lambda m: order.get(m.section, 99)))
            if " " not in q and (":" in q or "/" in q) and not any(m.id.lower() == q for m in rows):
                raw = self.query_one("#search", Input).value.strip()
                c = models.Model(raw, f"Pull “{raw}” by name", "custom", "?", 0.0,
                                 note="Any Ollama tag or hf.co/<user>/<repo>[:quant] can be pulled by name.")
                c.extra["custom"] = True
                self._custom = c
                out += ["Not in the catalog", c]
            return out
        if self.view == "@best":
            best = next((m for m in rows if m.id == self.snap.best), None)
            pick = [best] if best else []
            rec = [m for m in rows if m.recommended and m is not best and m.fit in ("fits", "slow", "tight")]
            more = sorted((m for m in rows if m.fit == "fits" and m is not best and m not in rec
                           and m.section != "installed"
                           and not m.uncensored and m.kind in ("chat", "code", "reason", "vision")),
                          key=lambda m: -m.size_gb)[:10]
            out = []
            if pick:
                out += ["Best pick", *pick]
            if rec:
                out += ["Recommended", *rec]
            if more:
                out += ["Also fits well", *more]
            return out
        if self.view == "@installed":
            return self._grouped(sorted((m for m in rows if m.installed), key=lambda m: order.get(m.section, 99)))
        if self.view == "@all":
            return self._grouped(sorted(rows, key=lambda m: order.get(m.section, 99)))
        return [m for m in rows if m.section == self.view]

    def _grouped(self, ms: list[models.Model]) -> list[models.Model | str]:
        titles = {s["id"]: s["title"] for s in self.snap.sections}
        out: list[models.Model | str] = []
        last = None
        for m in ms:
            if m.section != last:
                out.append(titles.get(m.section, m.section))
                last = m.section
            out.append(m)
        return out

    def _header_cells(self, title: str, ncols: int) -> list[Text]:
        """A section header row; the title flows from the Name into the Tag column."""
        st = f"bold {GREEN}"
        cells = [Text("")] * ncols
        cells[0] = Text("▸", style=GREEN)
        up = title.upper()
        w = self._colw
        if "name" not in w:
            cells[1] = Text(clip(up, w["tag"]), style=st)
            return cells
        words, first = up.split(" "), ""
        while words and len(f"{first} {words[0]}".strip()) <= w["name"]:
            first = f"{first} {words.pop(0)}".strip()
        if not first:
            first, words = clip(up, w["name"]), []
        cells[1] = Text(first, style=st)
        cells[2] = Text(clip(" ".join(words), w["tag"]), style=st)
        return cells

    def _cells(self, m: models.Model) -> list[Text]:
        sym, col, _ = FIT.get(m.fit, (" ", DIM, ""))
        if m.running:
            state = Text("▶ running", style=f"bold {TEAL}")
        elif m.installed:
            state = Text("✔ installed", style=f"bold {GREEN}")
        else:
            state = Text("")
        if m.id == self.snap.best:
            star = Text("◆", style=f"bold {TEAL}")
        elif m.recommended:
            star = Text("★", style=f"bold {GREEN}")
        else:
            star = Text("")
        w = getattr(self, "_colw", {"name": 20, "tag": 24})
        name_style = "bold" if m.installed else ""
        tag_style = TEAL if not self._narrow else ("bold " + TEAL if m.installed else TEAL)
        cells = [Text(sym, style=col)]
        if "name" in w:
            cells.append(Text(clip(m.name, w["name"]), style=name_style))
        cells.append(Text(clip(m.id, w["tag"]), style=tag_style))
        cells.append(Text(f"{m.size_gb:.1f} GB" if m.size_gb else "—", justify="right"))
        cells.append(Text(m.kind, style=DIM))
        if "name" in w:
            cells.append(Text(fmt_ctx(m.ctx), style=DIM, justify="right"))
        cells += [state, star]
        return cells

    def _fill_table(self, reset_cursor: bool = False) -> None:
        table = self.query_one("#table", ModelTable)
        if not table.columns:
            return
        prev = None
        if not reset_cursor and table.row_count:
            try:
                prev = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
            except Exception:
                prev = None
        table.clear()
        self.by_key = {}
        n = 0
        first_model = None
        ncols = len(table.columns)
        for item in self._visible():
            if isinstance(item, str):
                key = f"§{len(self.by_key)}-{item}"
                table.add_row(*self._header_cells(item, ncols), key=key)
                self.by_key[key] = None  # type: ignore[assignment]
                continue
            key = item.id
            while key in self.by_key:  # duplicate ids (e.g. same GGUF filename twice)
                key += "​"
            table.add_row(*self._cells(item), key=key)
            self.by_key[key] = item
            first_model = first_model or key
            n += 1
        center = self.query_one("#center")
        center.border_title = self._view_title()
        center.border_subtitle = f"{n} model{'s' if n != 1 else ''}"
        if not self._loaded:
            center.border_subtitle = "loading…"
        target = prev if prev in self.by_key else first_model
        if target is not None:
            table.move_cursor(row=table.get_row_index(target), animate=False)
        self._render_detail()

    @on(DataTable.RowHighlighted, "#table")
    def _row_moved(self, event: DataTable.RowHighlighted) -> None:
        table = self.query_one("#table", ModelTable)
        row = event.cursor_row
        if row != table.cursor_row:
            return  # stale event from a table rebuild
        key = event.row_key.value if event.row_key else None
        if key and key.startswith("§"):
            # section headers are not selectable: hop over them
            down = row >= getattr(self, "_last_row", -1)
            nxt = row + 1 if down else row - 1
            if not 0 <= nxt < table.row_count:
                nxt = row - 1 if down else row + 1
            if 0 <= nxt < table.row_count:
                self._last_row = row
                table.move_cursor(row=nxt, animate=False)
                if nxt == 1 and row == 0:
                    table.scroll_home(animate=False)
                return
        self._last_row = row
        self._render_detail()

    def _selected_model(self) -> models.Model | None:
        table = self.query_one("#table", ModelTable)
        if not table.row_count:
            return None
        try:
            key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value
        except Exception:
            return None
        return self.by_key.get(key)

    @on(Input.Changed, "#search")
    def _search_changed(self) -> None:
        self._fill_table(reset_cursor=True)

    @on(Input.Submitted, "#search")
    def _search_submitted(self) -> None:
        self.query_one("#table", ModelTable).focus()

    # -- detail pane --

    def _render_detail(self) -> None:
        body = self.query_one("#detail-body", Static)
        m = self._selected_model()
        self._update_buttons()
        if m is None:
            body.update(Text("Pick a model on the left.\n\nArrow keys move, Enter downloads.", style=DIM)
                        if self._loaded else Text("Loading the catalog…", style=DIM))
            return
        mach = hw.machine()
        head = Text()
        head.append(m.name, style=f"bold {GREEN}")
        if m.name != m.id:
            head.append("\n" + m.id, style=TEAL)
        width = body.size.width or 40
        two_col = width >= 70
        bits: list[tuple[str, str]] = []
        if m.id == self.snap.best:
            bits.append(("◆ best pick", f"bold {TEAL}"))
        if m.recommended:
            bits.append(("★ recommended", f"bold {GREEN}"))
        if m.running:
            bits.append(("▶ running", f"bold {TEAL}"))
        elif m.installed:
            bits.append(("✔ installed", f"bold {GREEN}"))
        elif not m.extra.get("custom"):
            bits.append(("not installed", DIM))
        if m.uncensored:
            bits.append(("uncensored", YELLOW))
        # the narrow two-column layout has a slim left column: one chip per line
        chips = Text("\n" if two_col else "  ").join(Text(b, style=st) for b, st in bits)

        facts = Table.grid(padding=(0, 2))
        facts.add_column(style=DIM, no_wrap=True)
        facts.add_column()
        if m.size_gb:
            facts.add_row("Download", f"{m.size_gb:.2f} GB")
            if m.backend == "strata":
                facts.add_row("VRAM", f"{m.vram_gb:.0f} GiB")
            else:
                facts.add_row("RAM needed", f"≈ {m.need_gib:.1f} GiB")
        if m.ctx:
            facts.add_row("Context", f"{fmt_ctx(m.ctx)} tokens")
        facts.add_row("Kind", m.kind)
        if m.license:
            facts.add_row("License", m.license)
        facts.add_row("Runtime", {"strata": "Strata (GPU engine)", "gguf": "loose GGUF file"}.get(m.backend, "Ollama"))
        free = self.snap.disk_free
        if free is not None and m.size_gb and not m.installed and m.size_gb * 1e9 > free:
            facts.add_row(Text("Disk", style=RED), Text(f"only {fmt_bytes(free)} free", style=RED))

        sym, col, label = FIT.get(m.fit, ("?", DIM, "unknown size"))
        why = Text.assemble((f"{sym} {label[:1].upper() + label[1:]}\n", f"bold {col}"))
        why.append_text(fit_reason(m, mach))

        cmd = command_block([(line, "") for line in self._commands(m)])

        right: list = [why]
        if m.note:
            right += [Text(""), Text(m.note, style=f"italic {DIM}")]
        right += [Text(""), Text("Command", style=f"bold {TEAL}"), cmd]
        if m.backend == "strata" and not mach.strata_capable:
            right += [Text(""), Text("Strata is not supported on this PC's GPU. Launching it will only show "
                                     "Strata's own hardware check.", style=YELLOW)]

        if two_col:
            grid = Table.grid(padding=(0, 3), expand=True)
            grid.add_column(ratio=2)
            grid.add_column(ratio=3)
            grid.add_row(Group(head, chips, Text(""), facts), Group(*right))
            body.update(grid)
        else:
            body.update(Group(head, chips, Text(""), facts, Text(""), *right))

    def _commands(self, m: models.Model) -> list[str]:
        if m.backend == "strata":
            return ["aiws models strata launch"]
        if m.backend == "gguf":
            return [f"aiws models import {m.extra.get('path', m.id)}"]
        if m.installed:
            out = [f"aiws models run {m.id}"]
            if m.running:
                out.append(f"aiws models stop {m.id}")
            return out + [f"aiws models rm {m.id}"]
        return [f"aiws models pull {m.id}", f"aiws models run {m.id}"]

    # -- Hugging Face tab --

    @on(Input.Changed, "#hf-query")
    def _hf_changed(self, event: Input.Changed) -> None:
        if self._hf_timer is not None:
            self._hf_timer.stop()
            self._hf_timer = None
        q = event.value.strip()
        if len(q) >= 3:
            self._hf_timer = self.set_timer(0.8, lambda: self._hf_start(q))

    @on(Input.Submitted, "#hf-query")
    def _hf_submitted(self, event: Input.Submitted) -> None:
        if self._hf_timer is not None:
            self._hf_timer.stop()
            self._hf_timer = None
        q = event.value.strip()
        if q:
            self._hf_start(q, force=True)
            self.query_one("#hf-table", ModelTable).focus()

    def _hf_start(self, q: str, force: bool = False) -> None:
        if q == self._hf_query and not force:
            return
        self._hf_query = q
        self.query_one("#hf-status", Static).update(Text(f"Searching Hugging Face for “{q}”…", style=TEAL))
        self._hf_search(q)

    @work(thread=True, group="hf")
    def _hf_search(self, q: str) -> None:
        try:
            res, err = models.hf_search(q, limit=40), ""
        except Exception as e:
            res, err = [], str(getattr(e, "reason", e))
        self.call_from_thread(self._hf_apply, q, res, err)

    def _hf_apply(self, q: str, res: list[dict], err: str) -> None:
        if q != self._hf_query:
            return  # a newer search is on its way
        status = self.query_one("#hf-status", Static)
        if err:
            status.update(Text(f"Hugging Face is unreachable: {err}", style=RED))
        elif not res:
            status.update(Text(f"No GGUF repos match “{q}”.", style=YELLOW))
        else:
            status.update(Text.assemble((f"{len(res)} GGUF repos", f"bold {GREEN}"), (f" for “{q}”, most downloaded "
                                        "first. Sizes are estimates for Q4_K_M.", DIM)))
        self._hf_all = res
        self._fill_hf(keep=False)

    def _hf_installed(self, repo: str) -> tuple[str, bool]:
        pre = f"hf.co/{repo}".lower()
        for n in self.snap.installed_names:
            base = n.lower().rsplit(":", 1)[0]
            if base == pre:
                return n, n in self.snap.running_names
        return "", False

    def _fill_hf(self, keep: bool) -> None:
        t = self.query_one("#hf-table", ModelTable)
        prev = None
        if keep and t.row_count:
            try:
                prev = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
            except Exception:
                prev = None
        t.clear()
        res = self._hf_all
        hidden = 0
        if not self.show_uncensored:
            keep_ = [r for r in res if not UNCENSORED_RE.search(r["id"])]
            hidden = len(res) - len(keep_)
            res = keep_
        self._hf_rows = {r["id"]: r for r in res}
        col = t.columns.get("repo")  # type: ignore[call-overload]
        rw = col.width if col else 40
        mach = hw.machine()
        for rid, r in self._hf_rows.items():
            size = guess_size_gb(rid)
            fit = ""
            if size:
                try:
                    fit = models._fit(models.Model(rid, rid, "hf", "chat", size), mach)
                except Exception:
                    fit = ""
            sym, fcol, _ = FIT.get(fit, ("·", DIM, ""))
            local, run = self._hf_installed(rid)
            state = (Text("▶ running", style=f"bold {TEAL}") if run else
                     Text("✔ installed", style=f"bold {GREEN}") if local else Text(""))
            author, _, repo = rid.partition("/")
            name = Text.assemble((author + "/", DIM), (repo, "bold"))
            name.truncate(rw, overflow="ellipsis")
            t.add_row(Text(sym, style=fcol), name, Text(f"{size:.1f} GB" if size else "?", justify="right"),
                      Text(f"{r.get('downloads', 0):,}", justify="right"),
                      Text(f"{r.get('likes', 0):,}", justify="right", style=DIM), state, key=rid)
        if prev in self._hf_rows:
            t.move_cursor(row=t.get_row_index(prev), animate=False)
        sub = self.query_one("#hf-center")
        sub.border_subtitle = (f"{len(self._hf_rows)} results" if self._hf_rows else "") + (
            f" · {hidden} uncensored hidden" if hidden else "")
        self._render_hf_detail()

    def _selected_hf(self) -> dict | None:
        t = self.query_one("#hf-table", ModelTable)
        if not t.row_count:
            return None
        try:
            key = t.coordinate_to_cell_key(t.cursor_coordinate).row_key.value
        except Exception:
            return None
        return self._hf_rows.get(key)

    @on(DataTable.RowHighlighted, "#hf-table")
    def _hf_moved(self, _event) -> None:
        self._render_hf_detail()

    def _render_hf_detail(self) -> None:
        body = self.query_one("#hf-detail-body", Static)
        self._update_buttons()
        r = self._selected_hf()
        if not r:
            body.update(Text("Search Hugging Face for GGUF builds of any model. Ollama pulls them as "
                             "hf.co/<user>/<repo> and picks the Q4_K_M quant unless you add :<quant>.", style=DIM))
            return
        rid = r["id"]
        local, run = self._hf_installed(rid)
        size = guess_size_gb(rid)
        head = Text.assemble((rid.split("/")[-1] + "\n", f"bold {GREEN}"), (rid, TEAL))
        facts = Table.grid(padding=(0, 2))
        facts.add_column(style=DIM, no_wrap=True)
        facts.add_column()
        facts.add_row("Downloads", f"{r.get('downloads', 0):,}")
        facts.add_row("Likes", f"{r.get('likes', 0):,}")
        if size:
            m = models.Model(rid, rid, "hf", "chat", size)
            facts.add_row("≈ Size", f"{size:.1f} GB at Q4_K_M (guessed from the name)")
            facts.add_row("RAM needed", f"≈ {m.need_gib:.1f} GiB of {hw.machine().model_budget_gib:.1f} GiB")
        facts.add_row("State", Text("▶ running" if run else "✔ installed" if local else "not installed",
                                    style=TEAL if run else GREEN if local else DIM))
        cmd = command_block([(f"aiws models pull {local or r['pull']}", "")]
                            + ([(f"aiws models run {local}", "")] if local else []))
        note = Text("Only repos with GGUF files are listed. The default quant is Q4_K_M; append :Q5_K_M, :Q8_0 "
                    "or another file tag from the repo page for a different size.", style=f"italic {DIM}")
        body.update(Group(head, Text(""), facts, Text(""), Text("Command", style=f"bold {TEAL}"), cmd,
                          Text(""), note))

    # -- target + buttons --

    def _hf_active(self) -> bool:
        return self.query_one("#tabs", TabbedContent).active == "tab-hf"

    def _target(self) -> Target | None:
        if self._hf_active():
            r = self._selected_hf()
            if not r:
                return None
            local, run = self._hf_installed(r["id"])
            return Target(r["pull"], r["id"], local or r["pull"], installed=bool(local), running=run,
                          size_gb=guess_size_gb(r["id"]) or 0)
        m = self._selected_model()
        if m is None:
            return None
        return Target(m.id, m.name, m.id, m.backend, m.installed, m.running, m.size_gb, m.extra.get("path", ""))

    def _update_buttons(self) -> None:
        try:
            t = self._target()
            pull = self.query_one("#b-pull", Button)
        except Exception:
            return
        run = self.query_one("#b-run", Button)
        stop = self.query_one("#b-stop", Button)
        dele = self.query_one("#b-delete", Button)
        if t is None:
            for b in (pull, run, stop, dele):
                b.disabled = True
            return
        if t.backend == "strata":
            if t.name in models.STRATA_PACKS and not t.installed:
                pull.label, pull.disabled = "⬇ Download", False      # plain download, no Strata needed
            else:
                pull.label, pull.disabled = "▶ Launch Strata", False
            run.disabled = stop.disabled = dele.disabled = True
            return
        if t.backend == "gguf":
            pull.label, pull.disabled = "⇪ Import", False
            run.disabled = stop.disabled = dele.disabled = True
            return
        pull.label = "↻ Update" if t.installed else "⬇ Download"
        pull.disabled = False
        run.disabled = False
        stop.disabled = not t.running
        dele.disabled = not t.installed

    @on(TabbedContent.TabActivated)
    def _tab_changed(self, event: TabbedContent.TabActivated) -> None:
        self._update_buttons()
        if event.pane.id == "tab-hf":
            (self.query_one("#hf-table") if self._hf_rows else self.query_one("#hf-query")).focus()
        else:
            self.query_one("#table").focus()
        self.call_after_refresh(self._layout_columns)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        act = {"b-pull": self.action_pull, "b-run": self.action_run, "b-stop": self.action_stop,
               "b-delete": self.action_delete, "b-unc": self.action_toggle_uncensored,
               "b-refresh": self.action_refresh}.get(event.button.id or "")
        if act:
            act()

    # -- terminal hand-off --

    def _in_terminal(self, fn: Callable[[], object], *, pause: str = "error") -> object:
        """Run fn with the UI suspended. pause: 'always' | 'error' | 'never'."""
        result: object = None
        try:
            with self.suspend():
                failed = False
                try:
                    result = fn()
                    if isinstance(result, int) and result not in (0, None):
                        failed = True
                except SystemExit as e:
                    failed = e.code not in (0, None)
                except KeyboardInterrupt:
                    print()
                except Exception as e:
                    print(f"{util.RED}✗{util.RESET} {e}", flush=True)
                    failed = True
                if pause == "always" or (pause == "error" and failed):
                    try:
                        input(f"\n{util.DIM}Press Enter to return to AIWS models…{util.RESET} ")
                    except (EOFError, KeyboardInterrupt):
                        pass
        except SuspendNotSupported:
            self.notify("This terminal can't hand over control. Run the command from the details pane instead.",
                        title="Cannot open a terminal", severity="error")
        return result

    def _ollama_ready(self) -> bool:
        try:
            return models.ollama_installed() and models.ollama_up()
        except Exception:
            return False

    def _with_ollama(self, then: Callable[[], None], why: str) -> None:
        """Make sure Ollama runs (asking first: it needs root), then continue."""
        if self._ollama_ready():
            then()
            return
        inst = models.ollama_installed()
        what = "start the Ollama service" if inst else "install Ollama from the Tumbleweed repository and start it"
        msg = Text.assemble(
            (f"{why} needs Ollama, which is {'stopped' if inst else 'not installed'}.\n\n", "bold"),
            f"AIWS will {what}. That needs root, so the screen switches to the terminal and ",
            ("sudo may ask for your password", f"bold {YELLOW}"), ". You come straight back here afterwards.")

        def done(ok: bool | None) -> None:
            if not ok:
                return
            self._in_terminal(lambda: (util.say("Setting up Ollama for AIWS"), models.ensure_ollama())[1])
            if self._ollama_ready():
                self.notify("Ollama is running.", title="Ollama ready")
                self.action_refresh()
                then()
            else:
                self.notify("Ollama is still not running. Check: journalctl -u ollama", severity="error",
                            title="Ollama")

        self.push_screen(ConfirmScreen("Set up Ollama", msg, yes="Set up"), done)

    # -- actions --

    def action_pull(self) -> None:
        t = self._target()
        if t is None:
            self.notify("Select a model first.", severity="warning")
            return
        if t.backend == "strata" and t.name not in models.STRATA_PACKS:
            self._strata()
            return
        if t.backend == "gguf":
            self._in_terminal(lambda: (models.import_gguf(t.path), models.sync_agents()), pause="error")
            self.action_refresh()
            return
        if any(d.name == t.name and d.state in ("queued", "running") for d in self.downloads):
            self.notify(f"{t.name} is already in the download queue.")
            return
        free = self.snap.disk_free
        if free is not None and t.size_gb and t.size_gb * 1e9 > free:
            self.notify(f"{t.name} needs {t.size_gb:.1f} GB but only {fmt_bytes(free)} is free.",
                        severity="warning", title="Low disk space")
        self._with_ollama(lambda: self._enqueue(t.name), "Downloading models")

    def _strata(self) -> None:
        if not hw.machine().strata_capable:
            self.notify("This PC has no Strata-capable GPU. Strata will show its own hardware check; "
                        "use an Ollama model instead.", title="Strata", severity="warning")
        self._in_terminal(lambda: models.strata(["launch"]), pause="error")

    def action_run(self) -> None:
        t = self._target()
        if t is None:
            return
        if t.backend == "strata":
            self._strata()
            return
        if t.backend == "gguf":
            self.notify("Import this GGUF first (Enter), then chat with it.", severity="warning")
            return

        def chat() -> None:
            def go() -> int:
                util.say(f"Chatting with {t.local}. Type /bye to come back to AIWS.")
                return subprocess.call(["ollama", "run", t.local])
            self._in_terminal(go, pause="error")
            self.action_refresh()

        def maybe_confirm() -> None:
            if t.installed:
                chat()
                return
            size = f" ({t.size_gb:.1f} GB)" if t.size_gb else ""
            self.push_screen(ConfirmScreen("Not downloaded yet", Text(
                f"{t.name} is not installed. `ollama run` downloads it first{size} in the terminal. Continue?"),
                yes="Download & chat"), lambda ok: chat() if ok else None)

        self._with_ollama(maybe_confirm, "Chatting with a model")

    def action_stop(self) -> None:
        t = self._target()
        if t is None or not t.running:
            self.notify("That model is not loaded.", severity="information")
            return
        self._stop(t.local)

    @work(thread=True, group="ops")
    def _stop(self, name: str) -> None:
        try:
            models.stop(name)
            self.call_from_thread(self.notify, f"Unloaded {name}", title="Stopped")
        except Exception as e:
            self.call_from_thread(self.notify, str(e), title=f"Could not stop {name}", severity="error")
        self.call_from_thread(self.action_refresh)

    def action_delete(self) -> None:
        t = self._target()
        if t is None:
            return
        if t.backend == "gguf":
            self.notify(f"This is a loose file: {t.path}. Delete it in your file manager.", severity="warning")
            return
        if not t.installed:
            self.notify(f"{t.name} is not installed.", severity="information")
            return
        msg = Text.assemble("Remove ", (t.local, f"bold {TEAL}"),
                            f"{f' ({t.size_gb:.1f} GB)' if t.size_gb else ''} from Ollama?\n\n",
                            ("Agents that use it will lose access. You can download it again any time.", DIM))
        self.push_screen(ConfirmScreen("Delete model", msg, yes="Delete", danger=True),
                         lambda ok: self._delete(t.local) if ok else None)

    @work(thread=True, group="ops")
    def _delete(self, name: str) -> None:
        try:
            models.delete(name)
        except Exception as e:
            self.call_from_thread(self.notify, str(e), title=f"Could not delete {name}", severity="error")
            return
        try:
            models.sync_agents()
        except Exception:
            pass
        self.call_from_thread(self.notify, f"Removed {name}", title="Deleted")
        self.call_from_thread(self.action_refresh)

    def action_toggle_uncensored(self) -> None:
        self.show_uncensored = not self.show_uncensored
        try:
            settings.set("models.show_uncensored", self.show_uncensored)
        except OSError as e:
            self.notify(f"Could not save the setting: {e}", severity="warning")
        self.query_one("#b-unc", Button).label = self._unc_label()
        self.notify("Uncensored models are " + ("shown." if self.show_uncensored else "hidden."))
        self.action_refresh()

    def action_focus_search(self) -> None:
        self.query_one("#hf-query" if self._hf_active() else "#search", Input).focus()

    def action_escape(self) -> None:
        f = self.focused
        if isinstance(f, Input) and f.value:
            f.value = ""
        elif isinstance(f, Input):
            self.query_one("#hf-table" if self._hf_active() else "#table").focus()

    # -- downloads --

    def _enqueue(self, name: str) -> None:
        d = Download(name, name)
        self.downloads.append(d)
        panel = self.query_one("#downloads", VerticalScroll)
        panel.add_class("-has")
        panel.mount(DownloadRow(d))
        with self._lock:
            self._queue.append(d)
            start = not self._runner
            self._runner = True
        if start:
            self._run_queue()
        self.notify(f"{name} added to downloads.", title="Download")

    @work(thread=True, group="pull")
    def _run_queue(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    self._runner = False
                    return
                d = self._queue.popleft()
            if d.cancel:
                d.state, d.finished = "cancelled", time.monotonic()
                continue
            d.state, d.status = "running", "connecting…"

            def progress(ev: dict, d: Download = d) -> None:
                if d.cancel:
                    raise Cancelled()
                d.feed(ev)

            try:
                # models.pull would try to install Ollama (sudo) if it's gone;
                # never let that happen behind the UI.
                direct = models.is_direct(d.name)     # Strata packs / split HF GGUFs: no Ollama
                if not direct and not (models.ollama_installed() and models.ollama_up()):
                    raise RuntimeError("Ollama is not running (press d again to set it up)")
                models.pull(d.name, progress=progress)
                d.state, d.status = "done", "ready"
            except Cancelled:
                d.state = "cancelled"
            except SystemExit:
                d.state, d.error = "failed", "Ollama is not available"
            except Exception as e:
                d.state, d.error = "failed", str(getattr(e, "reason", e)) or type(e).__name__
            d.finished = time.monotonic()
            if d.state == "done" and not models.is_direct(d.name):
                try:
                    models.sync_agents()
                except Exception:
                    pass
                try:
                    if settings.get("desktop.hotkeys", True):
                        from .. import desktop
                        desktop.write_model_launcher(d.name)
                except Exception:
                    pass
            self._dirty = True

    def cancel_download(self, d: Download) -> None:
        if d.state in ("queued", "running"):
            d.cancel = True
            if d.state == "queued":
                d.state, d.finished = "cancelled", time.monotonic()
            self.notify(f"Cancelling {d.name}…")
        else:
            self._drop_download(d)

    def _drop_download(self, d: Download) -> None:
        for row in self.query(DownloadRow):
            if row.dl is d:
                row.remove()
        if d in self.downloads:
            self.downloads.remove(d)
        if not self.downloads:
            self.query_one("#downloads").remove_class("-has")

    def _tick(self) -> None:
        now = time.monotonic()
        active = 0
        for row in list(self.query(DownloadRow)):
            d = row.dl
            if d.state in ("queued", "running"):
                active += 1
            if d.state == "done" and d.finished and now - d.finished > 6:
                self._drop_download(d)
                continue
            row.sync()
        panel = self.query_one("#downloads")
        panel.border_title = f"Downloads · {active} active" if active else "Downloads"
        if self._dirty:
            self._dirty = False
            for d in self.downloads:
                if d.state == "done" and not getattr(d, "_told", False):
                    d._told = True  # type: ignore[attr-defined]
                    self.notify(f"{d.name} is ready. Press r to chat.", title="Download complete")
                elif d.state == "failed" and not getattr(d, "_told", False):
                    d._told = True  # type: ignore[attr-defined]
                    self.notify(d.error, title=f"{d.name} failed", severity="error")
            self.action_refresh()


def main() -> int:
    ModelsApp().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

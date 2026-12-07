"""Hardware detection: what this machine can run, and live GPU readings.

Works on any PC: reads /sys and /proc directly and only shells out to
nvidia-smi / lspci when they exist.
"""
from __future__ import annotations

import functools
import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

VENDORS = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel",
           "0x1af4": "virtio", "0x1234": "qemu", "0x15ad": "vmware", "0x80ee": "virtualbox"}


@dataclass
class GPU:
    card: str
    vendor: str
    name: str
    pci: str
    vram_bytes: int = 0
    discrete: bool = False

    @property
    def vram_gib(self) -> float:
        return self.vram_bytes / 2**30


@dataclass
class Machine:
    cpu: str
    cores: int
    threads: int
    ram_bytes: int
    gpus: list[GPU] = field(default_factory=list)

    @property
    def ram_gib(self) -> float:
        return self.ram_bytes / 2**30

    @property
    def best_gpu(self) -> GPU | None:
        disc = [g for g in self.gpus if g.discrete]
        pool = disc or self.gpus
        return max(pool, key=lambda g: g.vram_bytes, default=None)

    @property
    def accel(self) -> str:
        """cuda | rocm | arc | cpu: what local inference will actually use."""
        g = self.best_gpu
        if g and g.discrete:
            return {"nvidia": "cuda", "amd": "rocm", "intel": "arc"}.get(g.vendor, "cpu")
        return "cpu"

    @property
    def model_budget_gib(self) -> float:
        """Memory a model may occupy. A GPU's VRAM when there is one; else RAM
        minus room for the desktop. Ollama can split across both, so with a
        GPU we allow VRAM + half of spare RAM."""
        ram_free = max(self.ram_gib - 4.0, 1.0)
        g = self.best_gpu
        if self.accel != "cpu" and g:
            return g.vram_gib + ram_free * 0.5
        return ram_free

    @property
    def strata_capable(self) -> bool:
        g = self.best_gpu
        if not g or not g.discrete:
            return False
        if g.vendor == "nvidia":
            return g.vram_gib >= 6
        if g.vendor == "amd":
            return bool(re.search(r"\b(68|69|77|78|79|90)\d\d\b|R9700|Strix|8060S", g.name))
        if g.vendor == "intel":
            return "Arc" in g.name
        return False


def _read(p: Path | str, default: str = "") -> str:
    try:
        return Path(p).read_text().strip()
    except OSError:
        return default


def _lspci_name(slot: str) -> str:
    if not shutil.which("lspci"):
        return ""
    try:
        out = subprocess.run(["lspci", "-s", slot], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    # "00:02.0 VGA compatible controller: Intel Corporation ... (rev 07)"
    name = out.split(": ", 1)[-1].strip()
    return re.sub(r"\s*\(rev \w+\)$", "", name)


def _nvidia_vram() -> dict[str, int]:
    if not shutil.which("nvidia-smi"):
        return {}
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=pci.bus_id,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    res = {}
    for line in out.splitlines():
        bus, _, mib = line.partition(",")
        res[bus.strip().lower()[-12:]] = int(float(mib.strip() or 0)) * 2**20
    return res


def gpus() -> list[GPU]:
    found: list[GPU] = []
    nv = None
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
        dev = card / "device"
        vendor = VENDORS.get(_read(dev / "vendor"))
        if not vendor:
            continue
        pci = os.path.basename(os.path.realpath(dev))
        name = _lspci_name(pci) or vendor.upper()
        vram = 0
        if vendor == "amd":
            vram = int(_read(dev / "mem_info_vram_total", "0") or 0)
        elif vendor == "nvidia":
            nv = nv if nv is not None else _nvidia_vram()
            vram = next((v for k, v in nv.items() if pci.lower().endswith(k[-7:])), 0)
        elif vendor == "intel":
            vram = int(_read(dev / "mem_info_vram_total", "0") or 0)  # xe driver on Arc
        discrete = vendor == "nvidia" or (vendor == "amd" and vram > 2**31) or (
            vendor == "intel" and ("Arc" in name or vram > 2**31)
        )
        found.append(GPU(card.name, vendor, name, pci, vram, discrete))
    return found


@functools.cache
def machine() -> Machine:
    cpu = ""
    for line in _read("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            cpu = line.split(":", 1)[1].strip()
            break
    threads = os.cpu_count() or 1
    try:
        import psutil

        cores = psutil.cpu_count(logical=False) or threads
        ram = psutil.virtual_memory().total
    except ImportError:
        cores = threads
        ram = int(re.search(r"MemTotal:\s+(\d+)", _read("/proc/meminfo")).group(1)) * 1024
    return Machine(cpu or platform.processor() or "CPU", cores, threads, ram, gpus())


# ---- live GPU readings for the monitor -------------------------------------

@dataclass
class GPUSample:
    name: str
    vendor: str
    busy_pct: float | None = None   # None: driver does not expose it
    vram_used: int = 0
    vram_total: int = 0
    temp_c: float | None = None
    power_w: float | None = None
    freq_mhz: float | None = None
    freq_max_mhz: float | None = None


def _hwmon(dev: Path) -> Path | None:
    hw = list((dev / "hwmon").glob("hwmon*"))
    return hw[0] if hw else None


def sample_gpus() -> list[GPUSample]:
    out: list[GPUSample] = []
    nvidia_done = False
    for g in machine().gpus:
        dev = Path("/sys/class/drm") / g.card / "device"
        s = GPUSample(g.name, g.vendor, vram_total=g.vram_bytes)
        if g.vendor == "amd":
            b = _read(dev / "gpu_busy_percent")
            s.busy_pct = float(b) if b else None
            s.vram_used = int(_read(dev / "mem_info_vram_used", "0") or 0)
            hw = _hwmon(dev)
            if hw:
                t = _read(hw / "temp1_input")
                s.temp_c = int(t) / 1000 if t else None
                p = _read(hw / "power1_average") or _read(hw / "power1_input")
                s.power_w = int(p) / 1e6 if p else None
        elif g.vendor == "intel":
            card = Path("/sys/class/drm") / g.card
            act = _read(card / "gt_act_freq_mhz") or _read(card / "gt" / "gt0" / "rps_act_freq_mhz")
            mx = _read(card / "gt_max_freq_mhz") or _read(card / "gt" / "gt0" / "rps_max_freq_mhz")
            if act and mx and int(mx):
                s.freq_mhz, s.freq_max_mhz = float(act), float(mx)
                # i915 exposes no busy counter without perf/root; clock vs max
                # is a decent proxy for how hard the iGPU is working.
                s.busy_pct = min(100.0, 100.0 * float(act) / float(mx))
            hw = _hwmon(dev)
            if hw:
                t = _read(hw / "temp1_input")
                s.temp_c = int(t) / 1000 if t else None
        elif g.vendor == "nvidia" and not nvidia_done and shutil.which("nvidia-smi"):
            nvidia_done = True
            try:
                rows = subprocess.run(
                    ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                     "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3,
                ).stdout.splitlines()
            except (OSError, subprocess.SubprocessError):
                rows = []
            for row in rows:
                f = [x.strip() for x in row.split(",")]
                num = lambda x: float(x) if re.match(r"^[\d.]+$", x) else None  # noqa: E731
                out.append(GPUSample(
                    f[0], "nvidia", num(f[1]), int((num(f[2]) or 0) * 2**20),
                    int((num(f[3]) or 0) * 2**20), num(f[4]), num(f[5]),
                ))
            continue
        else:
            continue
        out.append(s)
    return out


def summary() -> str:
    m = machine()
    lines = [f"CPU     {m.cpu}  ({m.cores} cores / {m.threads} threads)",
             f"RAM     {m.ram_gib:.1f} GiB"]
    for g in m.gpus:
        v = f", {g.vram_gib:.0f} GiB VRAM" if g.vram_bytes else ""
        lines.append(f"GPU     {g.name}{v}{'' if g.discrete else ' (integrated)'}")
    lines.append(f"Accel   {m.accel}   model budget ≈ {m.model_budget_gib:.1f} GiB"
                 f"   Strata: {'yes' if m.strata_capable else 'needs a supported GPU'}")
    return "\n".join(lines)

"""Local models: one catalog over Ollama, loose GGUF files and Strata packs.

Ollama (from the Tumbleweed repo) is the default runtime: it serves GGUF on
CPU, CUDA and ROCm and gives every agent an OpenAI/Anthropic-compatible
endpoint. Strata is offered when the GPU can run it.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from . import hw, paths, settings, util

STRATA_INSTALL = "https://github.com/Niko1221/Strata/releases/latest/download/install.sh"


# ---- Ollama HTTP API (stdlib only, so the CLI has no extra deps) ------------

def host() -> str:
    return os.environ.get("OLLAMA_HOST_URL") or settings.get("models.ollama_host", "http://127.0.0.1:11434")


def _req(method: str, path: str, body: dict | None = None, timeout: float = 5):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(host() + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=timeout)


def _json(method: str, path: str, body: dict | None = None, timeout: float = 5) -> dict:
    with _req(method, path, body, timeout) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def ollama_installed() -> bool:
    return shutil.which("ollama") is not None


def ollama_up() -> bool:
    try:
        _json("GET", "/api/version", timeout=1.5)
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def ollama_version() -> str:
    try:
        return _json("GET", "/api/version", timeout=1.5).get("version", "")
    except (urllib.error.URLError, OSError, ValueError):
        return ""


def installed() -> dict[str, dict]:
    try:
        return {m["name"]: m for m in _json("GET", "/api/tags").get("models", [])}
    except (urllib.error.URLError, OSError, ValueError):
        return {}


def running() -> dict[str, dict]:
    try:
        return {m["name"]: m for m in _json("GET", "/api/ps").get("models", [])}
    except (urllib.error.URLError, OSError, ValueError):
        return {}


def pull_stream(name: str) -> Iterator[dict]:
    """Yields Ollama progress events: {status, completed?, total?, digest?}."""
    with _req("POST", "/api/pull", {"model": name, "stream": True}, timeout=None) as r:
        for line in r:
            if line.strip():
                ev = json.loads(line)
                if "error" in ev:
                    raise RuntimeError(ev["error"])
                yield ev


def delete(name: str) -> None:
    _json("DELETE", "/api/delete", {"model": name})


def stop(name: str) -> None:
    _json("POST", "/api/generate", {"model": name, "keep_alive": 0}, timeout=30)


def load(name: str) -> None:
    _json("POST", "/api/generate", {"model": name, "keep_alive": settings.get("models.keep_alive", "10m")},
          timeout=600)


def ensure_ollama(*, gui: bool = False) -> None:
    """Install and start Ollama the first time a model is wanted."""
    if not ollama_installed():
        util.say("Installing Ollama from the Tumbleweed repository")
        util.privileged("ollama-install", gui=gui)
    if not ollama_up():
        util.say("Starting the Ollama service")
        util.privileged("ollama-enable", gui=gui)
        import time
        for _ in range(30):
            if ollama_up():
                break
            time.sleep(0.5)
    if not ollama_up():
        util.die("Ollama did not come up. Check: journalctl -u ollama")


# ---- catalog ----------------------------------------------------------------

@dataclass
class Model:
    id: str
    name: str
    section: str
    kind: str
    size_gb: float
    ctx: int = 0
    license: str = ""
    note: str = ""
    backend: str = "ollama"
    vram_gb: float = 0
    uncensored: bool = False
    recommended: bool = False
    # runtime state, filled by rows()
    installed: bool = False
    running: bool = False
    fit: str = ""          # fits | slow (fits RAM, CPU-bound) | tight | too-big | needs-gpu
    extra: dict = field(default_factory=dict)

    @property
    def need_gib(self) -> float:
        # weights + KV cache/runtime overhead at a modest context
        return self.size_gb * 1.15 + 0.6


def catalog() -> tuple[list[dict], list[Model]]:
    with open(paths.CATALOG / "models.json", encoding="utf-8") as f:
        raw = json.load(f)
    fields = Model.__dataclass_fields__
    return raw["sections"], [Model(**{k: v for k, v in m.items() if k in fields}) for m in raw["models"]]


def _fit(m: Model, mach: hw.Machine) -> str:
    if m.backend == "strata":
        if not mach.strata_capable:
            return "needs-gpu"
        g = mach.best_gpu
        return "fits" if g and g.vram_gib + 0.5 >= m.vram_gb else "too-big"
    budget = mach.model_budget_gib
    if m.need_gib <= budget * 0.8:
        return "fits" if m.size_gb <= speed_cap_gb(mach) else "slow"
    if m.need_gib <= budget:
        return "tight"
    return "too-big"


def fit_for(m: Model, mach: hw.Machine | None = None) -> str:
    return _fit(m, mach or hw.machine())


def models_dir() -> Path:
    """Where Ollama keeps blobs (service default on openSUSE)."""
    env = os.environ.get("OLLAMA_MODELS")
    for c in ([Path(env)] if env else []) + [Path("/var/lib/ollama/.ollama/models"),
                                             Path("/var/lib/ollama"), paths.USER_HOME / ".ollama" / "models"]:
        if c.exists():
            return c
    return Path("/var/lib")


def strata_bin() -> str | None:
    return util.which("strata")


def gguf_dir() -> Path:
    return Path(os.path.expanduser(settings.get("models.gguf_dir", "~/.local/share/aiws/models")))


def local_ggufs() -> list[Path]:
    d = gguf_dir()
    return sorted(d.rglob("*.gguf")) if d.is_dir() else []


def rows(include_uncensored: bool | None = None) -> tuple[list[dict], list[Model]]:
    """Catalog merged with what is installed/running, plus installed extras."""
    if include_uncensored is None:
        include_uncensored = bool(settings.get("models.show_uncensored", True))
    sections, models = catalog()
    mach = hw.machine()
    norm = lambda n: n if ":" in n.split("/")[-1] else n + ":latest"  # noqa: E731
    inst = {norm(k): v for k, v in installed().items()}
    run = {norm(k): v for k, v in running().items()}
    known = set()
    out = []
    for m in models:
        if m.uncensored and not include_uncensored:
            continue
        known.add(norm(m.id))
        m.installed = norm(m.id) in inst
        m.running = norm(m.id) in run
        m.fit = _fit(m, mach)
        out.append(m)
    for name, info in inst.items():
        if name in known:
            continue
        size = info.get("size", 0) / 1e9
        det = info.get("details", {})
        m = Model(name, name, "installed", "chat", round(size, 2),
                  note=f"{det.get('parameter_size', '')} {det.get('quantization_level', '')}".strip())
        m.installed, m.running = True, name in run
        m.fit = _fit(m, mach)
        out.append(m)
    for p in local_ggufs():
        m = Model(f"gguf:{p.relative_to(gguf_dir())}", p.stem, "installed", "chat", round(p.stat().st_size / 1e9, 2),
                  backend="gguf", note="loose GGUF file: aiws models import")
        m.installed, m.fit = True, _fit(m, mach)
        m.extra["path"] = str(p)
        out.append(m)
    if any(m.section == "installed" for m in out):
        sections = [{"id": "installed", "title": "Installed (not in catalog)"}] + sections
    return sections, out


def find(model_id: str) -> Model | None:
    return next((m for m in catalog()[1] if m.id == model_id), None)


# ---- actions ----------------------------------------------------------------

class NeedsOllama(RuntimeError):
    """Ollama must be installed/started first (needs root once)."""


def pull(name: str, progress: Callable[[dict], None] | None = None, *, gui: bool = False,
         ensure: bool | None = None) -> None:
    """Download a model. CLI callers (no progress callback) set Ollama up on
    demand; UI callers get NeedsOllama instead of a hidden sudo prompt."""
    m = find(name)
    if m and m.backend == "strata":
        strata(["launch"])
        return
    if ensure is None:
        ensure = progress is None
    if ensure:
        ensure_ollama(gui=gui)
    elif not ollama_up():
        raise NeedsOllama("Ollama is not running")
    last = ""
    for ev in pull_stream(name):
        if progress:
            progress(ev)
        else:
            st = ev.get("status", "")
            tot, done = ev.get("total"), ev.get("completed")
            if tot and done is not None:
                pct = 100 * done / tot
                bar = "█" * int(pct / 4) + "░" * (25 - int(pct / 4))
                print(f"\r  {util.GREEN}{bar}{util.RESET} {pct:5.1f}%  {util.human_bytes(done)}/{util.human_bytes(tot)}   ",
                      end="", flush=True)
            elif st != last:
                print(("\n" if last.startswith("pulling") else "") + f"  {st}", flush=True)
            last = st
    if not progress:
        print()
        util.say(f"{name} is ready. Chat: aiws models run {name}")


def import_gguf(path: str, name: str | None = None) -> str:
    """Register a .gguf with Ollama so every agent and tool can use it."""
    ensure_ollama()
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        util.die(f"no such file: {p}")
    name = name or p.stem.lower().replace("_", "-")
    mf = paths.STATE / f"Modelfile.{name.replace('/', '_')}"
    mf.parent.mkdir(parents=True, exist_ok=True)
    mf.write_text(f"FROM {p}\n")
    util.run(["ollama", "create", name, "-f", str(mf)])
    return name


def run_chat(name: str) -> int:
    ensure_ollama()
    os.execvp("ollama", ["ollama", "run", name])


def strata(args: list[str]) -> int:
    """Strata is the upstream engine (github.com/Niko1221/Strata): install it
    with its own installer and hand over to its CLI. AIWS does not wrap or
    rename it, so `strata` stays the real thing and updates cleanly."""
    mach = hw.machine()
    if not mach.strata_capable:
        util.warn("Strata needs NVIDIA RTX 20+, Radeon RX 6800+/7700+/9060+, Intel Arc, or Strix Halo. "
                  "This machine will use Ollama instead.")
    b = strata_bin()
    if not b:
        util.say("Installing Strata with its official installer")
        util.run(f"curl -fsSL --connect-timeout 15 --max-time 120 {STRATA_INSTALL} -o /tmp/strata-install.sh "
                 "&& sh /tmp/strata-install.sh", shell=True)
        b = strata_bin() or util.die("Strata installer finished but 'strata' is not on PATH")
    return subprocess.call([b, *args])


# ---- Hugging Face GGUF search -------------------------------------------------

def hf_search(query: str, limit: int = 25) -> list[dict]:
    q = urllib.parse.urlencode({"search": query, "filter": "gguf", "sort": "downloads",
                                "direction": "-1", "limit": limit})
    req = urllib.request.Request(f"https://huggingface.co/api/models?{q}",
                                 headers={"User-Agent": "aiws-models"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return [{"id": m["id"], "downloads": m.get("downloads", 0), "likes": m.get("likes", 0),
                 "pull": f"hf.co/{m['id']}"} for m in json.load(r)]


def speed_cap_gb(mach: hw.Machine) -> float:
    """On CPU, speed (not memory) is the limit: token rate ≈ RAM bandwidth /
    model size, so a 2-core laptop wants ≤3 GB models to stay chatty."""
    if mach.accel != "cpu":
        return 1e9
    if mach.threads <= 4:
        return 3.0
    if mach.threads <= 8:
        return 5.5
    return 9.5


def best_for_machine() -> Model | None:
    _, ms = catalog()
    mach = hw.machine()
    cap = speed_cap_gb(mach)
    fits = [m for m in ms if m.backend == "ollama" and not m.uncensored and m.kind in ("chat", "code")
            and _fit(m, mach) == "fits" and m.size_gb <= cap]
    rec = [m for m in fits if m.recommended]
    return max(rec or fits, key=lambda m: m.size_gb, default=None)


def sync_agents() -> None:
    """Tell OpenCode (its provider list) and Wave AI (its modes) about installed Ollama models."""
    inst = installed()
    if inst or ollama_up():                  # (Ollama down: no news, keep what they have)
        try:
            from . import wave
            wave.sync_ai_modes(list(inst), host())
        except OSError:
            pass
    if not inst:
        return
    cfg_path = Path(os.environ.get("XDG_CONFIG_HOME", paths.USER_HOME / ".config")) / "opencode" / "opencode.json"
    try:
        cfg = json.loads(cfg_path.read_text())
    except (OSError, json.JSONDecodeError):
        cfg = {"$schema": "https://opencode.ai/config.json"}
    prov = cfg.setdefault("provider", {}).setdefault("ollama", {
        "npm": "@ai-sdk/openai-compatible", "name": "Ollama (local)",
        "options": {"baseURL": host().rstrip("/") + "/v1"}})
    prov["models"] = {n: {"name": n} for n in sorted(inst) if "embed" not in n}
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(cfg, indent=2) + "\n")

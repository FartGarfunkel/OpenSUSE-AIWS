"""Local models: one catalog over Ollama, loose GGUF files and Strata packs.

Ollama (from the Tumbleweed repo) is the default runtime: it serves GGUF on
CPU, CUDA and ROCm and gives every agent an OpenAI/Anthropic-compatible
endpoint. Strata is offered when the GPU can run it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html import unescape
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
    if not d.is_dir():
        return []
    # a split model is one entry (its first shard); helper files are not models
    return sorted(p for p in d.rglob("*.gguf")
                  if not _HF_HELPER.search(p.name)
                  and (not (s := _HF_SHARD.search(p.name)) or s.group(1) == "00001"))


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
        m.installed = strata_pack_installed(m.id) if m.id in STRATA_PACKS else norm(m.id) in inst
        m.running = norm(m.id) in run
        m.fit = _fit(m, mach)
        out.append(m)
    # Live models (every Ollama library tag, then Hugging Face GGUFs) go under the same
    # headings as the curated ones (General, Coding, Vision, ...), after them.
    budget = mach.model_budget_gib

    def place(m: Model) -> bool:
        m.uncensored = m.uncensored or bool(_UNCENSORED.search(m.id))
        if m.uncensored and not include_uncensored:
            return False
        m.section = _live_section(m, budget)
        return True
    try:
        live = library_models(skip=known)
    except Exception:                         # never lose the curated list over the live one
        live = []
    for m in live:
        known.add(norm(m.id))
        if not place(m):
            continue
        m.installed = norm(m.id) in inst
        m.running = norm(m.id) in run
        m.fit = _fit(m, mach)
        out.append(m)
    try:
        hf = hf_models(skip=known)
    except Exception:
        hf = []
    hf_dirs = set()
    for m in hf:
        if not place(m):
            known.add(norm(m.id))
            continue
        if m.extra.get("direct"):
            d = gguf_dir() / m.extra["repo"].replace("/", "__") / m.extra["quant"]
            m.installed = all((d / Path(f).name).exists() for f in m.extra["files"])
            hf_dirs.add(d)
        else:
            m.installed = norm(m.id) in inst
            m.running = norm(m.id) in run
        known.add(norm(m.id))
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
        if p.parent in hf_dirs:          # already shown as its Hugging Face row
            continue
        m = Model(f"gguf:{p.relative_to(gguf_dir())}", p.stem, "installed", "chat", round(p.stat().st_size / 1e9, 2),
                  backend="gguf", note="loose GGUF file: aiws models import")
        m.installed, m.fit = True, _fit(m, mach)
        m.extra["path"] = str(p)
        out.append(m)
    if any(m.section == "installed" for m in out):
        sections = [{"id": "installed", "title": "Installed (not in catalog)"}] + sections
    return sections, out


_UNCENSORED = re.compile(r"uncensor|abliterat|heretic|unbound|unfiltered|nsfw|dolphin|lexi\b", re.I)
_REASON = re.compile(r"(^|[-_/:.])r1\b|reason|think|qwq|deepscaler|magistral|\bo1\b", re.I)


def _live_section(m: Model, budget: float) -> str:
    """Put a live (Ollama library / Hugging Face) model under the same headings as the
    curated catalog: by type first, then chat models by size."""
    if m.uncensored:
        return "uncensored"
    if m.kind in ("embed", "code", "vision"):
        return m.kind
    if _REASON.search(m.id):
        return "reason"
    if m.size_gb > budget:
        return "big"
    return "starter" if m.size_gb <= 3 else "general"


def find(model_id: str) -> Model | None:
    return next((m for m in catalog()[1] if m.id == model_id), None)


# ---- live Ollama library (every model on ollama.com, not just the curated ones)

LIBRARY_URL = "https://ollama.com/library"
LIBRARY_TTL = 24 * 3600
_SIZE_RE = re.compile(r"(?:(\d+)x)?[ea]?(\d+(?:\.\d+)?)([mb])(?:-a\d+(?:\.\d+)?b)?")  # lowercase only: "1.6M" is a pull count
_CAPS = {"tools", "thinking", "vision", "embedding", "cloud", "audio"}
_CODE_HINTS = ("coder", "code", "devstral", "codestral", "starcoder", "deepcoder", "codellama", "codegemma")


def _library_cache() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", paths.USER_HOME / ".cache")) / "aiws" / "ollama-library.json"


def _fetch(url: str, timeout: float = 10) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "aiws-models"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _params_b(tag: str) -> float:
    """'8b' -> 8, '335m' -> 0.335, '8x7b' -> 56, '30b-a3b' -> 30, 'e4b' -> 4."""
    m = _SIZE_RE.fullmatch(tag)
    if not m:
        return 0
    n = float(m.group(2)) * (int(m.group(1)) if m.group(1) else 1)
    return n / 1000 if m.group(3) == "m" else n


def _latest_size_gb(name: str) -> float:
    """Exact download size of name:latest from its tags page (0 if none/cloud-only)."""
    try:
        html = _fetch(f"{LIBRARY_URL}/{urllib.parse.quote(name)}/tags")
    except (urllib.error.URLError, OSError, ValueError):
        return 0
    i = html.find(f'/library/{name}:latest"')
    if i < 0:
        return 0
    m = re.search(r"([\d.]+)\s*(GB|MB)\b", re.sub(r"<[^>]+>", " ", html[i:i + 3000]))
    return round(float(m.group(1)) / (1000 if m.group(2) == "MB" else 1), 2) if m else 0


def parse_library(html: str) -> list[dict]:
    """ollama.com/library -> [{name, desc, caps, sizes, pulls, updated}]."""
    out, seen = [], set()
    for b in re.split(r'<li[^>]*>\s*<a href="/library/', html)[1:]:
        name = b[:b.find('"')]
        if not name or name in seen or "/" in name or ":" in name:
            continue
        seen.add(name)
        spans = [unescape(s).replace("\xa0", " ").strip()
                 for s in re.findall(r"<span[^>]*>\s*([^<]{1,60}?)\s*</span>", b)]
        d = re.search(r"<p[^>]*>\s*([^<]+?)\s*</p>", b)
        pulls = next((spans[i - 1] for i, s in enumerate(spans) if s == "Pulls" and i), "")
        updated = next((spans[i + 1] for i, s in enumerate(spans) if s == "Updated" and i + 1 < len(spans)), "")
        out.append({"name": name, "desc": unescape(d.group(1)) if d else "",
                    "caps": [s for s in spans if s in _CAPS],
                    "sizes": [s for s in spans if _SIZE_RE.fullmatch(s)],
                    "pulls": pulls, "updated": updated})
    return out


def library(refresh: bool = False) -> list[dict]:
    """Every model in the Ollama library, cached for a day. Stale cache beats
    nothing when offline; turn off with `models.live_library = false`."""
    if not settings.get("models.live_library", True):
        return []
    cache = _library_cache()
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    import time
    if not refresh and data.get("models") and time.time() - data.get("ts", 0) < LIBRARY_TTL:
        return data["models"]
    try:
        lib = parse_library(_fetch(LIBRARY_URL))
    except (urllib.error.URLError, OSError, ValueError):
        return data.get("models", [])
    if len(lib) < 20:                       # page layout changed: keep the last good list
        return data.get("models", [])
    # Models listed without size chips: look up the real size of :latest
    # (cloud-only ones have no :latest and get dropped below).
    from concurrent.futures import ThreadPoolExecutor
    bare = [e for e in lib if not e["sizes"]]
    with ThreadPoolExecutor(8) as ex:
        for e, gb in zip(bare, ex.map(lambda e: _latest_size_gb(e["name"]), bare)):
            e["latest_gb"] = gb
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"ts": time.time(), "models": lib}), encoding="utf-8")
    except OSError:
        pass
    return lib


def library_models(skip: set[str] | None = None) -> list[Model]:
    """The live library as catalog rows, one per size tag (sizes estimated at Q4)."""
    skip = skip or set()
    out = []
    for e in library():
        name, caps = e["name"], e.get("caps", [])
        kind = ("embed" if "embedding" in caps else
                "code" if any(h in name for h in _CODE_HINTS) else
                "vision" if "vision" in caps and "tools" not in caps else "chat")
        extra = " · ".join(x for x in (", ".join(c for c in caps if c != "cloud"),
                                       f"{e['pulls']} pulls" if e.get("pulls") else "",
                                       f"updated {e['updated']}" if e.get("updated") else "") if x)
        desc = e.get("desc", "")
        if e.get("sizes"):
            tags = [(f"{name}:{t}", t, round(_params_b(t) * 0.6 + 0.3, 2), True) for t in e["sizes"]]
        elif e.get("latest_gb"):
            tags = [(f"{name}:latest", "latest", e["latest_gb"], False)]
        else:
            continue                        # cloud-only: nothing to download
        for mid, tag, gb, est in tags:
            if mid in skip:
                continue
            m = Model(mid, f"{name} {tag}", "library", kind, gb,
                      note=(f"~{gb:g} GB est. · " if est else "") + (extra or desc[:80]))
            m.extra.update(desc=desc, caps=caps, live=True)
            out.append(m)
    return out


# ---- live Hugging Face GGUF index (the open-weight models Ollama doesn't host:
# DeepSeek, GLM, MiniMax, Kimi, Inkling Small, ISTA / Maya / Unsloth quants ...)

HF_API = "https://huggingface.co/api/models"
HF_QUANTIZERS = ("unsloth", "bartowski", "ISTA-DASLab", "peasantsmith", "ggml-org", "lmstudio-community")
_HF_HELPER = re.compile(r"mmproj|imatrix|draft|dflash|dspark|(^|[-_/])mtp[-_]|refusal|vision|engram|ngram", re.I)
_HF_SHARD = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
_HF_QUANT = re.compile(r"(Maya-[A-Za-z0-9]+(?:-v\d)?|GSQ-RCO-[A-Z0-9_]+|UD-[A-Z0-9_]+|I?Q\d(?:_[A-Z0-9]+)*|TQ\d_\d|BF16|F16|F32|MXFP4|NVFP4)", re.I)
_HF_PICK = [r"I?Q1|TQ1", r"IQ2_XXS|IQ2_XS|IQ2_S|IQ2_M|Q2_K", r"IQ3_XXS|IQ3_S|IQ3_M|Q3_K", r"Q4_K_XL|Q4_K_M|IQ4_XS|IQ4_NL|Q4_0",
            r"Q5_K|Q6_K", r"Q8_0"]


def _hf_cache() -> Path:
    return _library_cache().with_name("hf-gguf.json")


def _hf_json(url: str, timeout: float = 15):
    return json.loads(_fetch(url, timeout))


def _hf_quants(siblings: list[dict]) -> dict[str, dict]:
    """Group a repo's .gguf files into quants: {label: {files, size}}; shards and
    per-quant folders become one entry, helper files (mmproj, drafters) are skipped."""
    q: dict[str, dict] = {}
    ggufs = {s.get("rfilename", ""): s.get("size") or 0 for s in siblings if s.get("rfilename", "").lower().endswith(".gguf")}
    for s in siblings:
        f = s.get("rfilename", "")
        if not f.lower().endswith(".gguf") or _HF_HELPER.search(f):
            continue
        stem = _HF_SHARD.sub("", f)
        base = f.split("/")[0] if "/" in f else (stem[:-5] if stem.lower().endswith(".gguf") else stem)
        hit = _HF_QUANT.findall(base.split("/")[-1]) or _HF_QUANT.findall(f.split("/")[-1])
        label = hit[-1] if hit else base
        e = q.setdefault(label, {"files": [], "size": 0})
        e["files"].append(f)
        e["size"] += s.get("size") or 0
    # Every shard must be there: a quant can share a shard with the others (DeepSeek's
    # Engram table is "-00006-of-00006" for every quant) or need a lookup table file.
    tables = [f for f in ggufs if re.search(r"engram|ngram", f, re.I)]
    for label in list(q):
        e = q[label]
        nums = {(int(m.group(1)), int(m.group(2))) for f in e["files"] if (m := _HF_SHARD.search(f))}
        if not nums:
            continue
        total = max(n for _, n in nums)
        missing = set(range(1, total + 1)) - {k for k, _ in nums}
        for k in sorted(missing):
            tail = f"-{k:05d}-of-{total:05d}.gguf"
            f = next((f for f in ggufs if f.lower().endswith(tail) and f not in e["files"]), None)
            if f:
                e["files"].append(f)
                e["size"] += ggufs[f]
                missing.discard(k)
        if missing and tables:
            for f in tables:
                if f not in e["files"]:
                    e["files"].append(f)
                    e["size"] += ggufs[f]
            missing = set()
        if missing:                          # incomplete upload: don't offer a broken download
            del q[label]
    return q


def _hf_pick(labels: list[str]) -> list[str]:
    """Up to 6 representative quants per repo (1-bit .. Q8) so the list stays usable."""
    if len(labels) <= 6:
        return labels
    keep: list[str] = []
    for pat in _HF_PICK:
        m = next((l for l in labels if re.search(pat, l, re.I) and l not in keep), None)
        if m:
            keep.append(m)
    return keep or labels[:6]


def hf_catalog(refresh: bool = False) -> list[dict]:
    """Most-downloaded and trending GGUF repos plus the big quantizers' newest work,
    with the real size of every quant. Cached a day; `models.live_hf = false` turns it off."""
    if not settings.get("models.live_hf", True):
        return []
    cache = _hf_cache()
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    import time
    if not refresh and data.get("repos") and time.time() - data.get("ts", 0) < LIBRARY_TTL:
        return data["repos"]
    exp = "&expand[]=gguf&expand[]=downloads&expand[]=lastModified&expand[]=likes&expand[]=pipeline_tag"
    lists = [f"{HF_API}?filter=gguf&sort=downloads&direction=-1&limit=250{exp}",
             f"{HF_API}?filter=gguf&sort=trendingScore&direction=-1&limit=150{exp}"]
    lists.append(f"{HF_API}?filter=gguf&sort=likes&direction=-1&limit=150{exp}")
    lists += [f"{HF_API}?author={a}&filter=gguf&sort={s}&direction=-1&limit={n}{exp}" for a in HF_QUANTIZERS
              for s, n in (("lastModified", 60), ("downloads", 100))]
    from concurrent.futures import ThreadPoolExecutor
    meta: dict[str, dict] = {}
    with ThreadPoolExecutor(8) as ex:
        for res in ex.map(lambda u: _safe(lambda: _hf_json(u), []), lists):
            for m in res if isinstance(res, list) else []:
                meta.setdefault(m["id"], m)
    if len(meta) < 20:                      # offline / API changed: keep the last good list
        return data.get("repos", [])

    old = {r["repo"]: r for r in data.get("repos", [])}

    def detail(rid: str) -> dict | None:
        m = meta[rid]
        prev = old.get(rid)
        if prev and prev.get("modified") == m.get("lastModified"):
            return {**prev, "downloads": m.get("downloads", 0), "likes": m.get("likes", 0)}   # unchanged: no request
        d = _safe(lambda: _hf_json(f"{HF_API}/{rid}?blobs=true"), None)
        if not d:
            return prev                      # rate-limited / offline: keep what we had
        quants = _hf_quants(d.get("siblings", []))
        if not quants:
            return None
        return {"repo": rid, "downloads": m.get("downloads", 0), "likes": m.get("likes", 0),
                "modified": m.get("lastModified"),
                "updated": (m.get("lastModified") or "")[:10], "params": (m.get("gguf") or {}).get("total", 0),
                "ctx": (m.get("gguf") or {}).get("context_length", 0), "arch": (m.get("gguf") or {}).get("architecture", ""),
                "quants": {k: v for k, v in quants.items() if v["size"]}}
    with ThreadPoolExecutor(6) as ex:             # gentle: Hugging Face rate-limits bursts (429)
        got = list(ex.map(detail, list(meta)))
    repos = [r for r in got if r and r["quants"]]
    fresh = sum(1 for r in got if r and r.get("modified"))
    # partly rate-limited: keep what we have but try again in ~10 minutes, not tomorrow
    ts = time.time() if fresh >= 0.95 * len(meta) else time.time() - LIBRARY_TTL + 600
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"ts": ts, "repos": repos}), encoding="utf-8")
    except OSError:
        pass
    return repos


def _safe(fn, default):
    try:
        return fn()
    except (urllib.error.URLError, OSError, ValueError):
        return default


def _hf_entry(model_id: str) -> tuple[dict, str, dict] | None:
    """'hf.co/<repo>:<quant>' -> (repo entry, quant label, {files, size}) from the cache."""
    if not model_id.startswith("hf.co/") or ":" not in model_id:
        return None
    rid, quant = model_id[6:].rsplit(":", 1)
    for r in hf_catalog():
        if r["repo"] == rid and quant in r["quants"]:
            return r, quant, r["quants"][quant]
    return None


def hf_models(skip: set[str] | None = None) -> list[Model]:
    skip = skip or set()
    out = []
    budget = hw.machine().model_budget_gib
    for r in sorted(hf_catalog(), key=lambda r: -r.get("downloads", 0)):
        rid, low = r["repo"], r["repo"].lower()
        kind = ("embed" if "embed" in low else "code" if any(h in low for h in _CODE_HINTS) else
                "vision" if re.search(r"vl\b|vision", low) else "chat")
        by_size = sorted(r["quants"], key=lambda k: r["quants"][k]["size"])
        params = r.get("params", 0)
        for quant in _hf_pick(by_size):
            q = r["quants"][quant]
            mid = f"hf.co/{rid}:{quant}"
            if mid in skip:
                continue
            gb = round(q["size"] / 1e9, 2)
            split = len(q["files"]) > 1 or "/" in q["files"][0]
            sane = params and params / 1e9 >= gb / 4      # HF reads params from shard 1 only: drop impossible ones
            bits = [f"{params / 1e9:.0f}B params" if sane else "",
                    f"{len(q['files'])} files" if len(q["files"]) > 1 else "",
                    "SSD-streaming engine (Maya / tandem.cpp)" if gb > budget else "",
                    f"{r['downloads']:,} downloads" if r.get("downloads") else "", f"updated {r['updated']}" if r.get("updated") else ""]
            m = Model(mid, f"{rid.split('/')[-1].removesuffix('-GGUF')} {quant}", "hf", kind, gb,
                      ctx=r.get("ctx", 0), note=" · ".join(b for b in bits if b),
                      backend="ollama")
            m.extra.update(live=True, hf=True, repo=rid, quant=quant, files=q["files"], direct=split)
            out.append(m)
    return out


def _download_files(repo: str, files: list[str], dest: Path, progress: Callable[[dict], None] | None = None,
                    rev: str = "main", keep_paths: bool = False, need_bytes: int = 0) -> None:
    """Resumable Hugging Face download of `files` into `dest` (Ollama-style progress events)."""
    dest.mkdir(parents=True, exist_ok=True)
    target_of = (lambda f: dest / f) if keep_paths else (lambda f: dest / Path(f).name)
    have = sum(target_of(f).stat().st_size for f in files if target_of(f).exists())
    free = shutil.disk_usage(dest).free
    if need_bytes and need_bytes - have > free:
        raise RuntimeError(f"needs {(need_bytes - have) / 1e9:.0f} GB, only {free / 1e9:.0f} GB free in {dest} "
                           "(pick a bigger model folder in Control Center → Models)")
    for f in files:
        target = target_of(f)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(target.suffix + ".part")
        url = f"https://huggingface.co/{repo}/resolve/{rev}/{urllib.parse.quote(f)}"
        if target.exists():
            if progress:
                progress({"status": f"have {target.name}", "digest": f, "total": target.stat().st_size,
                          "completed": target.stat().st_size})
            continue
        start = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(url, headers={"User-Agent": "aiws-models", **({"Range": f"bytes={start}-"} if start else {})})
        with urllib.request.urlopen(req, timeout=60) as resp, open(part, "ab" if start and resp.status == 206 else "wb") as out:
            done = start if resp.status == 206 else 0
            size = done + int(resp.headers.get("Content-Length") or 0)
            while chunk := resp.read(4 << 20):
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress({"status": f"downloading {target.name}", "digest": f, "total": size, "completed": done})
        part.rename(target)


def hf_download(model_id: str, progress: Callable[[dict], None] | None = None) -> Path:
    """Fetch a split / foldered GGUF straight into gguf_dir() (resumable). Ollama can't
    pull those; SSD-streaming engines (Maya, tandem.cpp, llama.cpp) read them in place."""
    ent = _hf_entry(model_id)
    if not ent:
        raise RuntimeError(f"{model_id} is not in the Hugging Face list (refresh the list)")
    r, quant, q = ent
    dest = gguf_dir() / r["repo"].replace("/", "__") / quant
    _download_files(r["repo"], q["files"], dest, progress, need_bytes=q["size"])
    return dest


# ---- Strata packs: plain downloads from Hugging Face (no need to launch Strata) -----
# repo, pinned revision (Strata's own pin where it documents one), pack file, files every pack needs
_Q4 = ("strata-engine/Qwen4-35B-A3B-Strata", "7075570aadec5c33168c9295521d032bc2b83c48",
       ["Qwen4-35B-A3B-Vision.strata", "Qwen4-35B-A3B-MTP.strata", "tokenizer/chat_template.jinja",
        "tokenizer/generation_config.json", "tokenizer/tiktoken.model", "tokenizer/tokenizer.json",
        "tokenizer/tokenizer_config.json"])
_INK = ("strata-engine/Inkling-2-Mini-Strata", "5623ceb47d7a01db827460ce1c23e7818a75661b",
        ["Inkling-2-Mini-Vision-v2.strata", "chat_template.jinja", "config.json", "special_tokens_map.json",
         "tokenizer.json", "tokenizer_config.json"])
_INK_DRAFT = ("strata-engine/Inkling-2-Mini-DFlash2", "04ecd36faef74e696f0a7b6b3c119264442a6234",
              ["Inkling-2-Mini-DFlash2-mix.safetensors"])
STRATA_PACKS: dict[str, tuple] = {
    "strata:qwen4-35b-a3b-compact": (_Q4, "Qwen4-35B-A3B-Compact.strata", None),
    "strata:qwen4-35b-a3b-balanced": (_Q4, "Qwen4-35B-A3B-Balanced.strata", None),
    "strata:qwen4-35b-a3b-ultra": (_Q4, "Qwen4-35B-A3B-Ultra.strata", None),
    "strata:inkling-2-mini-sq10": (_INK, "Inkling-2-Mini-SQ-10.strata", _INK_DRAFT),
    "strata:inkling-2-mini-sq15": (_INK, "Inkling-2-Mini-SQ-15.strata", _INK_DRAFT),
    "strata:inkling-2-mini-sq20": (_INK, "Inkling-2-Mini-SQv2-20.strata", _INK_DRAFT),   # Strata's pinned SQ-20
}


def strata_pack_dir(model_id: str) -> Path:
    return gguf_dir() / "strata" / model_id.split(":", 1)[1]


def strata_pack_installed(model_id: str) -> bool:
    if model_id not in STRATA_PACKS:
        return False
    (_repo, _rev, shared), pack, draft = STRATA_PACKS[model_id]
    d = strata_pack_dir(model_id)
    return all((d / f).exists() for f in [pack, *shared, *(draft[2] if draft else [])])


def is_direct(model_id: str) -> bool:
    """Downloaded as plain files (not through Ollama): Strata packs and split HF GGUFs."""
    if model_id in STRATA_PACKS:
        return True
    ent = _hf_entry(model_id)
    return bool(ent and (len(ent[2]["files"]) > 1 or "/" in ent[2]["files"][0]))


def _verify_sha256(repo: str, rev: str, d: Path, files: list[str], progress) -> None:
    import hashlib
    try:
        sums = _fetch(f"https://huggingface.co/{repo}/resolve/{rev}/SHA256SUMS.txt")
    except (urllib.error.URLError, OSError, ValueError):
        return                                       # no sums published: size checks only
    want = {}
    for line in sums.splitlines():
        p = line.split()
        if len(p) == 2:
            want[p[1].lstrip("*").removeprefix("./")] = p[0].lower()
    for f in files:
        if f not in want or not (d / f).exists():
            continue
        if progress:
            progress({"status": f"verifying {Path(f).name}"})
        h = hashlib.sha256()
        with open(d / f, "rb") as fh:
            while b := fh.read(8 << 20):
                h.update(b)
        if h.hexdigest() != want[f]:
            (d / f).rename(d / (f + ".bad"))
            raise RuntimeError(f"{f} failed its SHA256 check (moved aside as .bad); download again")


def strata_download(model_id: str, progress: Callable[[dict], None] | None = None) -> Path:
    (repo, rev, shared), pack, draft = STRATA_PACKS[model_id]
    d = strata_pack_dir(model_id)
    need = int(find(model_id).size_gb * 1e9) + 2_000_000_000 if find(model_id) else 0
    files = [pack, *shared]
    _download_files(repo, files, d, progress, rev=rev, keep_paths=True, need_bytes=need)
    _verify_sha256(repo, rev, d, files, progress)
    if draft:
        _download_files(draft[0], draft[2], d, progress, rev=draft[1], keep_paths=True)
    b = strata_bin()
    if b:                                            # hand it to Strata; harmless if it already knows it
        if progress:
            progress({"status": "registering with Strata"})
        subprocess.run([b, "models", "import", str(d)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300, check=False)
    return d


# ---- actions ----------------------------------------------------------------

class NeedsOllama(RuntimeError):
    """Ollama must be installed/started first (needs root once)."""


def pull(name: str, progress: Callable[[dict], None] | None = None, *, gui: bool = False,
         ensure: bool | None = None) -> None:
    """Download a model. CLI callers (no progress callback) set Ollama up on
    demand; UI callers get NeedsOllama instead of a hidden sudo prompt."""
    m = find(name)
    if m and m.backend == "strata" and name not in STRATA_PACKS:
        strata(["launch"])
        return
    if is_direct(name):
        # Strata packs and split / foldered GGUFs: plain files into the model folder, no Ollama
        shown = {}

        def cli(ev: dict) -> None:
            if ev.get("total"):
                shown[ev["digest"]] = ev["completed"]
                print(f"\r  {util.human_bytes(sum(shown.values()))}  {ev['status']}   ", end="", flush=True)
            elif ev.get("status"):
                print(f"\r  {ev['status']}   ", end="", flush=True)
        dest = (strata_download if name in STRATA_PACKS else hf_download)(name, progress or cli)
        if not progress:
            print()
            util.say(f"{name} saved to {dest}." + (" Start it with: aiws models strata" if name in STRATA_PACKS else
                     " Run it with an SSD-streaming engine (Maya, tandem.cpp, llama.cpp)."))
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

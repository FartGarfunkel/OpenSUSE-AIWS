"""Agent usage meters: tokens (and cost, where the agent records it) from each
agent's own local logs. Nothing is sent anywhere; nothing secret is read.

  Claude Code  ~/.claude/projects/**/*.jsonl      message.usage per answer
  OpenCode     ~/.local/share/opencode/opencode.db  message.data tokens + cost
               (read-only; only the `message` table, never accounts/credentials)
  Codex        ~/.codex/sessions/**/*.jsonl        token_count events

Windows: today, the last 5 hours (Claude's plan window) and 7 days. Cached for
two minutes so the Plasma widget's polling stays cheap.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from . import paths

HOME = paths.USER_HOME
CACHE = paths.STATE / "usage.json"
TTL = 120
WEEK = 7 * 86400


def _windows(now: float) -> dict[str, float]:
    midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    return {"today": midnight, "5h": now - 5 * 3600, "7d": now - WEEK}


def _empty() -> dict:
    return {w: {"tokens": 0, "cost": 0.0, "messages": 0} for w in ("today", "5h", "7d")}


def _add(acc: dict, wins: dict[str, float], t: float, tokens: int, cost: float = 0.0) -> None:
    for w, since in wins.items():
        if t >= since:
            acc[w]["tokens"] += tokens
            acc[w]["cost"] += cost
            acc[w]["messages"] += 1


def _ts(s: str) -> float:
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except (ValueError, AttributeError):
        return 0.0


def _recent_files(root: Path, pattern: str, since: float) -> list[Path]:
    if not root.is_dir():
        return []
    out = []
    for f in root.rglob(pattern):
        try:
            if f.stat().st_mtime >= since:
                out.append(f)
        except OSError:
            pass
    return out


def claude(wins: dict[str, float]) -> dict | None:
    root = HOME / ".claude" / "projects"
    if not root.is_dir():
        return None
    acc, seen = _empty(), set()
    for f in _recent_files(root, "*.jsonl", wins["7d"]):
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"usage"' not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    m = e.get("message") or {}
                    u = m.get("usage") or {}
                    mid = m.get("id") or e.get("uuid")
                    if not u or mid in seen:       # streamed answers repeat the same message id
                        continue
                    seen.add(mid)
                    tok = sum(int(u.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                            "cache_creation_input_tokens", "cache_read_input_tokens"))
                    _add(acc, wins, _ts(e.get("timestamp", "")), tok, float(e.get("costUSD") or 0))
        except OSError:
            continue
    return acc


def opencode(wins: dict[str, float]) -> dict | None:
    db = HOME / ".local" / "share" / "opencode" / "opencode.db"
    if not db.is_file():
        return None
    acc = _empty()
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
        rows = con.execute("SELECT time_created, data FROM message WHERE time_created >= ?",
                           (int(wins["7d"] * 1000),)).fetchall()
        con.close()
    except sqlite3.Error:
        return acc
    for t_ms, data in rows:
        try:
            d = json.loads(data)
        except ValueError:
            continue
        if d.get("role") != "assistant":
            continue
        tk = d.get("tokens") or {}
        cache = tk.get("cache") or {}
        tok = sum(int(tk.get(k) or 0) for k in ("input", "output", "reasoning")) + \
            int(cache.get("read") or 0) + int(cache.get("write") or 0)
        _add(acc, wins, t_ms / 1000, tok, float(d.get("cost") or 0))
    return acc


def codex(wins: dict[str, float]) -> dict | None:
    root = HOME / ".codex" / "sessions"
    if not root.is_dir():
        return None
    acc = _empty()
    for f in _recent_files(root, "*.jsonl", wins["7d"]):
        last_total, last_t = 0, 0.0
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if "token_count" not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    info = ((e.get("payload") or {}).get("info") or {}).get("total_token_usage") or {}
                    total = int(info.get("total_tokens") or 0)
                    if total > last_total:
                        _add(acc, wins, _ts(e.get("timestamp", "")), total - last_total)
                        last_total, last_t = total, _ts(e.get("timestamp", ""))
        except OSError:
            continue
    return acc


SOURCES = {"claude": claude, "opencode": opencode, "codex": codex}


def collect(force: bool = False) -> dict:
    now = time.time()
    if not force:
        try:
            c = json.loads(CACHE.read_text())
            if now - c.get("t", 0) < TTL:
                return c["agents"]
        except (OSError, ValueError, KeyError):
            pass
    wins = _windows(now)
    out = {}
    for aid, fn in SOURCES.items():
        try:
            r = fn(wins)
        except Exception:  # noqa: BLE001 - one broken log must not break status
            r = None
        if r is not None:
            out[aid] = r
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"t": now, "agents": out}))
        os.replace(tmp, CACHE)
    except OSError:
        pass
    return out


def human(n: int) -> str:
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if n >= div:
            return f"{n / div:.1f}{unit}"
    return str(n)


def main(argv: list[str]) -> int:
    data = collect(force=True)
    if "--json" in argv:
        print(json.dumps(data))
        return 0
    if not data:
        print("No agent usage recorded yet (Claude Code, OpenCode and Codex are read).")
        return 0
    print(f"{'agent':10} {'today':>14} {'last 5 h':>14} {'7 days':>14}")
    for aid, w in data.items():
        cells = []
        for k in ("today", "5h", "7d"):
            c = w[k]
            cells.append(f"{human(c['tokens'])} tok" + (f" ${c['cost']:.2f}" if c["cost"] else ""))
        print(f"{aid:10} {cells[0]:>14} {cells[1]:>14} {cells[2]:>14}")
    print("Tokens include cached context. Plan limits are not visible locally; see each agent's /usage.")
    return 0

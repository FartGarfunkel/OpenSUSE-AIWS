"""`aiws ai`: a fast terminal AI front end (Wave AI, ported to kitty + fish).

    aiws ai "why is my wifi slow"           stream an answer
    git diff | aiws ai "review this"        stdin is attached as context
    aiws ai --with-screen "what failed?"    attach this kitty window's text
    aiws ai --last-output "explain"         attach the last command's output
    aiws ai --file app.log "summarize"      attach files (text, PDF, images on local models)
    aiws ai fix                             explain + fix the last failed command
    aiws ai cmd "find big files in ~"       print one shell command
    aiws ai chat                            the chat panel (Ctrl+Shift+A in kitty)

Backends (settings ``ai.backend``):
  local  Ollama at models.host(), model ``ai.model`` (default: the best model
         for this PC if installed, else any installed chat model)
  agent  the default coding agent's non-interactive mode (claude -p,
         opencode run, codex exec, ...), see PRINT_MODE
  auto   local when Ollama has a chat model, else the agent (default)

Nothing here needs network beyond the chosen backend; Ollama is reached over
the stdlib HTTP client, so `aiws ai` works without the TUI package.
"""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from . import kitty, paths, settings, util

# Non-interactive ("print") mode of each agent CLI: argv after the binary,
# "{prompt}" is replaced by the prompt. Checked against each CLI's --help/docs;
# a catalog entry may override with a "print" list. Agents missing here have
# no documented one-shot mode and are not offered as an `aiws ai` backend.
PRINT_MODE: dict[str, list[str]] = {
    "claude": ["-p", "{prompt}"],              # claude -p/--print
    "codex": ["exec", "{prompt}"],             # codex exec (final answer on stdout)
    "opencode": ["run", "{prompt}"],           # opencode run [message..]
    "grok": ["-p", "{prompt}"],                # grok -p/--single (headless, plain)
    "gemini": ["-p", "{prompt}"],              # gemini -p/--prompt
    "qwen": ["-p", "{prompt}"],                # qwen-code (gemini-cli fork) -p
    "copilot": ["-p", "{prompt}"],             # GitHub Copilot CLI -p/--prompt
    "crush": ["run", "{prompt}"],              # crush run
    "amp": ["-x", "{prompt}"],                 # amp -x/--execute
    "cursor-agent": ["-p", "{prompt}"],        # cursor-agent -p/--print
    "auggie": ["--print", "{prompt}"],         # auggie --print
    "kilo": ["run", "{prompt}"],               # Kilo CLI (OpenCode fork) run
    "pi": ["-p", "{prompt}"],                  # pi -p (print mode)
}

MAX_FILE = 200_000          # like Wave: 200 KB per text attachment
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
STATE_DIR = Path(os.environ.get("XDG_RUNTIME_DIR") or (paths.STATE / "run")) / "aiws"


def history_dir() -> Path:
    return paths.SHARE / "ai"


# ---- context --------------------------------------------------------------------

@dataclass
class Context:
    parts: list[tuple[str, str]] = field(default_factory=list)   # (label, text)
    images: list[str] = field(default_factory=list)             # base64, local vision models

    def add(self, label: str, text: str, limit: int | None = None) -> None:
        text = (text or "").rstrip()
        if not text:
            return
        limit = limit or int(settings.get("ai.context_chars", 12000) or 12000)
        if len(text) > limit:
            text = "…(trimmed)\n" + text[-limit:]
        self.parts.append((label, text))

    def render(self) -> str:
        return "".join(f"\n\n<{label}>\n{text}\n</{label.split(' ')[0]}>" for label, text in self.parts)

    def __bool__(self) -> bool:
        return bool(self.parts or self.images)


def strip_ansi(s: str) -> str:
    return re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)", "", s)


def _tmux_text(lines: int) -> str:
    """Inside a shared terminal (tmux, aiws session): what this pane shows, with history."""
    if not os.environ.get("TMUX") or not shutil.which("tmux"):
        return ""
    r = subprocess.run(["tmux", "capture-pane", "-p", "-J", "-S", f"-{lines}"], capture_output=True, text=True)
    return r.stdout.rstrip() if r.returncode == 0 else ""


def screen_text(match: str | None = None) -> str:
    from . import wave
    if wave.inside():                       # a Wave Terminal block: Wave's own scrollback
        return strip_ansi(wave.screen_text())
    if os.environ.get("TMUX"):
        return strip_ansi(_tmux_text(1000))
    return strip_ansi(kitty.get_text(extent="all", match=match)) if kitty.available() else ""


def last_output(match: str | None = None) -> str:
    """Output of the last command with output (kitty shell integration marks; in a
    shared terminal, the end of the screen; in Wave Terminal, its shell integration)."""
    from . import wave
    if wave.inside():
        return strip_ansi(wave.last_output())
    if os.environ.get("TMUX"):
        return strip_ansi(_tmux_text(120))
    if not kitty.available():
        return ""
    return strip_ansi(kitty.get_text(extent="last_non_empty_output", match=match))


def read_file(path: str, ctx: Context) -> None:
    p = Path(path).expanduser()
    if not p.exists():
        util.die(f"no such file: {p}")
    if p.is_dir():
        names = sorted(x.name + ("/" if x.is_dir() else "") for x in p.iterdir())[:400]
        ctx.add(f"directory {p}", "\n".join(names))
        return
    if p.suffix.lower() in IMAGE_EXT:
        if p.stat().st_size <= 7_000_000:
            ctx.images.append(base64.b64encode(p.read_bytes()).decode())
            ctx.add(f"image {p}", f"(image attached: {p.name})")
        return
    if p.suffix.lower() == ".pdf":
        text = util.capture(["pdftotext", "-layout", str(p), "-"], timeout=30) if shutil.which("pdftotext") else ""
        ctx.add(f"file {p}", text or f"(PDF {p.name}: install poppler-tools for text)", MAX_FILE)
        return
    raw = p.read_bytes()[:MAX_FILE]
    if b"\0" in raw[:4096]:
        ctx.add(f"file {p}", f"(binary file, {p.stat().st_size} bytes)")
        return
    ctx.add(f"file {p}", raw.decode("utf-8", "replace"), MAX_FILE)


# ---- last command (written by the fish/bash integration) ---------------------------

def last_command(pid: int | None = None) -> dict:
    """{"cmd", "status", "cwd", "t"} of the shell's previous command, if recorded.

    fish writes $XDG_RUNTIME_DIR/aiws/last-cmd-<fish pid> after every command
    (fish_postexec); `aiws ai fix` typed at that shell finds it by parent pid."""
    pids = [pid] if pid else [os.getppid()]
    try:
        pids.append(int(Path(f"/proc/{os.getppid()}/stat").read_text().split(") ")[1].split()[1]))
    except (OSError, IndexError, ValueError):
        pass
    for p in pids:
        f = STATE_DIR / f"last-cmd-{p}"
        try:
            d = json.loads(f.read_text())
            if isinstance(d, dict):
                return d
        except (OSError, ValueError):
            continue
    return {}


# ---- backends ---------------------------------------------------------------------

def _raw_agent(aid: str) -> dict:
    try:
        with open(paths.CATALOG / "agents.json", encoding="utf-8") as f:
            return next((a for a in json.load(f)["agents"] if a["id"] == aid), {})
    except (OSError, ValueError, KeyError):
        return {}


def agent_print_argv(aid: str, prompt: str) -> list[str] | None:
    raw = _raw_agent(aid)
    tmpl = raw.get("print") or PRINT_MODE.get(aid)
    if not tmpl:
        return None
    exe = util.which(raw.get("command", aid))
    if not exe:
        return None
    return [exe] + [prompt if x == "{prompt}" else x for x in tmpl]


def agents_with_print() -> list[str]:
    from . import agents
    return [a.id for a in agents.catalog() if a.installed and (PRINT_MODE.get(a.id) or _raw_agent(a.id).get("print"))]


def local_models() -> list[str]:
    from . import models
    return [n for n in models.installed() if "embed" not in n]


def pick_local_model(installed: list[str] | None = None) -> str | None:
    want = settings.get("ai.model", "") or ""
    inst = local_models() if installed is None else installed
    if want:
        return want
    if not inst:
        return None
    from . import models
    best = models.best_for_machine()
    norm = lambda n: n if ":" in n.split("/")[-1] else n + ":latest"  # noqa: E731
    if best and norm(best.id) in {norm(n) for n in inst}:
        return best.id
    return inst[0]


@dataclass
class Backend:
    kind: str      # "local" | "agent"
    name: str      # model or agent id

    @property
    def label(self) -> str:
        return f"{'local' if self.kind == 'local' else 'agent'}: {self.name}"


def resolve(spec: str | None = None) -> Backend:
    """spec: None (settings), "local", "agent", "local:<model>", "agent:<id>", or a bare model/agent."""
    spec = spec or ""
    kind, _, name = spec.partition(":") if ":" in spec and spec.split(":", 1)[0] in ("local", "agent") else ("", "", spec)
    if not kind and name:
        if name in PRINT_MODE or _raw_agent(name):
            kind = "agent"
        else:
            kind = "local"
    kind = kind or settings.get("ai.backend", "auto") or "auto"
    if kind == "auto":
        m = pick_local_model() if _ollama_up() else None
        if m:
            return Backend("local", name or m)
        kind = "agent"
    if kind == "local":
        m = name or pick_local_model()
        if not m:
            from . import models
            best = models.best_for_machine()
            util.die(f"no local model yet. Try: aiws models pull {best.id if best else 'qwen3:4b'}"
                     "   (or use your agent: aiws settings set ai.backend agent)")
        return Backend("local", m)
    from . import agents
    aid = name or settings.get("ai.agent", "") or agents.default_id()
    if not aid:
        util.die("no default agent. Pick one (aiws agent default claude) or use a local model (aiws models pull qwen3:4b)")
    if not agent_print_argv(aid, "x"):
        util.die(f"{aid} has no non-interactive mode AIWS knows (or is not installed). "
                 f"Try one of: {', '.join(agents_with_print()) or 'claude, opencode, codex'}")
    return Backend("agent", aid)


def _ollama_up() -> bool:
    from . import models
    return models.ollama_up()


class ThinkFilter:
    """Drops <think>…</think> blocks from a token stream (qwen3, deepseek-r1)."""

    def __init__(self) -> None:
        self.buf = ""
        self.inside = False

    def feed(self, s: str) -> str:
        self.buf += s
        out = ""
        while self.buf:
            if self.inside:
                i = self.buf.find("</think>")
                if i < 0:
                    self.buf = self.buf[-8:]
                    return out
                self.buf = self.buf[i + 8:].lstrip("\n")
                self.inside = False
            else:
                i = self.buf.find("<think>")
                if i < 0:
                    keep = next((k for k in range(min(7, len(self.buf)), 0, -1) if "<think>".startswith(self.buf[-k:])), 0)
                    out += self.buf[:len(self.buf) - keep]
                    self.buf = self.buf[len(self.buf) - keep:]
                    return out
                out += self.buf[:i]
                self.buf = self.buf[i + 7:]
                self.inside = True
        return out


def stream_local(model: str, messages: list[dict], images: list[str] | None = None) -> Iterator[str]:
    from . import models
    msgs = [dict(m) for m in messages]
    if images:
        for m in reversed(msgs):
            if m["role"] == "user":
                m["images"] = images
                break
    body = {"model": model, "messages": msgs, "stream": True,
            "keep_alive": settings.get("models.keep_alive", "10m")}
    filt = ThinkFilter()
    try:
        with models._req("POST", "/api/chat", body, timeout=float(settings.get("ai.timeout", 300) or 300)) as r:
            for line in r:
                if not line.strip():
                    continue
                ev = json.loads(line)
                if "error" in ev:
                    raise RuntimeError(ev["error"])
                chunk = filt.feed((ev.get("message") or {}).get("content", ""))
                if chunk:
                    yield chunk
                if ev.get("done"):
                    break
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail).get("error", detail)
        except ValueError:
            pass
        raise RuntimeError(f"Ollama: {detail}") from None
    except (urllib.error.URLError, ConnectionError) as e:
        raise RuntimeError(f"Ollama is not reachable at {models.host()} ({e}). Start it: aiws models list") from None


def transcript(messages: list[dict]) -> str:
    """Flatten a chat for agents that take one prompt."""
    sys_ = "\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1:
        return (sys_ + "\n\n" if sys_ else "") + turns[0]["content"]
    convo = "\n\n".join(f"{'User' if m['role'] == 'user' else 'Assistant'}: {m['content']}" for m in turns[:-1])
    return ((sys_ + "\n\n") if sys_ else "") + f"Conversation so far:\n{convo[-20000:]}\n\nUser: {turns[-1]['content']}"


def _die_with_parent() -> None:
    """In the child: the kernel kills it when `aiws ai` exits, however that happens
    (closed terminal window included), so no agent is left behind. SIGKILL: some
    agents (opencode) ignore SIGTERM."""
    try:
        import ctypes
        ctypes.CDLL("libc.so.6", use_errno=True).prctl(1, 9)    # PR_SET_PDEATHSIG, SIGKILL
    except Exception:  # noqa: BLE001
        pass


def stream_agent(aid: str, messages: list[dict], cwd: str | None = None) -> Iterator[str]:
    argv = agent_print_argv(aid, transcript(messages))
    if not argv:
        raise RuntimeError(f"{aid}: no non-interactive mode")
    import codecs
    import tempfile
    # stderr goes to a file: progress chatter (codex exec) must never fill a pipe and stall us
    with tempfile.TemporaryFile() as errf:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=errf, stdin=subprocess.DEVNULL,
                                start_new_session=True,   # no controlling tty: agents must never prompt there
                                preexec_fn=_die_with_parent,
                                cwd=cwd or os.getcwd(), env={**os.environ, "NO_COLOR": "1"})
        assert proc.stdout is not None
        dec = codecs.getincrementaldecoder("utf-8")("replace")
        fd = proc.stdout.fileno()
        try:
            while True:
                b = os.read(fd, 4096)
                if not b:
                    break
                s = dec.decode(b)
                if s:
                    yield strip_ansi(s)
            rc = proc.wait()
            if rc != 0:
                errf.seek(0)
                err = errf.read().decode(errors="replace").strip()
                raise RuntimeError(f"{aid} exited {rc}: {strip_ansi(err)[-600:]}")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()          # agents that ignore SIGTERM
            proc.stdout.close()


def stream(backend: Backend, messages: list[dict], images: list[str] | None = None) -> Iterator[str]:
    if backend.kind == "local":
        return stream_local(backend.name, messages, images)
    return stream_agent(backend.name, messages)


# ---- prompts ----------------------------------------------------------------------

def shell_name() -> str:
    return os.environ.get("AIWS_SHELL") or Path(os.environ.get("SHELL", "bash")).name


def system_prompt(mode: str = "ask") -> str:
    base = (f"You are AIWS, a concise terminal assistant on openSUSE Tumbleweed (zypper, snapper, "
            f"systemd, Btrfs). The user's shell is {shell_name()}; the terminal is kitty. "
            "Answer briefly. Use Markdown; put commands in fenced code blocks.")
    if mode == "cmd":
        return (f"Translate the request into ONE {shell_name()} command line for openSUSE Tumbleweed. "
                "Reply with the command only: no explanation, no Markdown, no code fences. "
                "Prefer safe, non-destructive commands; never add sudo unless required.")
    if mode == "fix":
        return base + (" The user's last command failed. Explain the cause in 1-3 sentences, then give "
                       "the corrected command. End with one line exactly like:\nFIX: <command>\n"
                       "(or 'FIX: none' if no command fixes it).")
    return base


def first_command(text: str) -> str:
    """Extract one command from a model reply (fences, prompts, prose)."""
    t = text.strip()
    m = re.search(r"```[\w+-]*\n(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    for ln in lines:
        ln = re.sub(r"^(\$|>|#)\s+", "", ln).strip("`").strip()
        if ln:
            return ln
    return ""


def fix_line(text: str) -> str:
    m = re.findall(r"^\s*FIX:\s*(.+?)\s*$", text, re.M)
    if not m:
        return ""
    cmd = m[-1].strip().strip("`").strip()
    return "" if cmd.lower() in ("none", "n/a", "-") else cmd


# ---- the commands -------------------------------------------------------------------

def log_turn(question: str, answer: str, backend: Backend) -> None:
    try:
        d = history_dir()
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "history.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "backend": backend.label, "q": question[:4000],
                                "a": answer[:20000]}) + "\n")
    except OSError:
        pass


def run_stream(backend: Backend, messages: list[dict], images: list[str] | None = None, *,
               echo: bool = True) -> str:
    out = []
    try:
        for chunk in stream(backend, messages, images):
            out.append(chunk)
            if echo:
                sys.stdout.write(chunk)
                sys.stdout.flush()
    except RuntimeError as e:
        util.die(str(e))
    text = "".join(out)
    if echo and text and not text.endswith("\n"):
        print()
    return text


def build_context(a) -> Context:
    ctx = Context()
    if getattr(a, "with_screen", False):
        ctx.add("terminal screen and scrollback", screen_text())
    if getattr(a, "last_output", False):
        ctx.add("last command output", last_output())
    for f in getattr(a, "file", None) or []:
        read_file(f, ctx)
    if not sys.stdin.isatty() and not getattr(a, "no_stdin", False):
        data = sys.stdin.read(MAX_FILE)
        ctx.add("stdin", data, MAX_FILE)
    return ctx


def cmd_ask(a, question: str) -> int:
    ctx = build_context(a)
    if not question and not ctx:
        return cmd_chat(a)
    backend = resolve(a.model)
    if a.verbose:
        print(f"{util.DIM}[{backend.label}]{util.RESET}", file=sys.stderr)
    q = (question or "Explain this.") + ctx.render()
    msgs = [{"role": "system", "content": system_prompt("ask")}, {"role": "user", "content": q}]
    ans = run_stream(backend, msgs, ctx.images)
    log_turn(q, ans, backend)
    return 0


def cmd_fix(a) -> int:
    last = last_command()
    cmd = a.command_line or last.get("cmd", "")
    status = a.status if a.status is not None else last.get("status")
    ctx = build_context(a)
    out = last_output()
    if out:
        ctx.add("output of that command", out)
    if not cmd and not ctx:
        util.die("no failed command to look at (run this right after a command fails, or use Alt+A in fish)")
    q = (f"Command: {cmd or '(unknown)'}\nExit status: {status if status is not None else 'unknown'}\n"
         f"Working directory: {last.get('cwd') or os.getcwd()}" + ctx.render())
    backend = resolve(a.model)
    msgs = [{"role": "system", "content": system_prompt("fix")}, {"role": "user", "content": q}]
    ans = run_stream(backend, msgs, ctx.images)
    log_turn(q, ans, backend)
    fix = fix_line(ans)
    if a.emit_fix:
        Path(a.emit_fix).write_text(fix)
    return 0


def cmd_cmd(a, request: str) -> int:
    if not request:
        util.die('aiws ai cmd "what you want to do"')
    backend = resolve(a.model)
    ctx = build_context(a)
    msgs = [{"role": "system", "content": system_prompt("cmd")},
            {"role": "user", "content": f"cwd: {os.getcwd()}\nRequest: {request}{ctx.render()}"}]
    text = run_stream(backend, msgs, ctx.images, echo=False)
    line = first_command(text)
    if not line:
        util.die("the model gave no command")
    print(line)
    return 0


def cmd_chat(a) -> int:
    try:
        from .tui.chat import main as chat_main
    except ImportError as e:
        util.die(f"the AI chat needs python3-textual ({e}). Install: zypper in python313-textual")
    return chat_main(from_window=getattr(a, "from_window", None), model=getattr(a, "model", None),
                     with_screen=getattr(a, "with_screen", False)) or 0


def panel(a) -> int:
    """Open the chat in a split on the right of this kitty window (Ctrl+Shift+A)."""
    if not kitty.available():
        return cmd_chat(a)
    argv = ["aiws", "ai", "chat", "--from-window", kitty.window_id() or ""]
    if a.model:
        argv += ["--model", a.model]
    rc = kitty.launch(argv, location="vsplit", bias=38, cwd=os.getcwd(), title="AIWS AI", var={"aiws": "ai"})
    return rc if rc == 0 else cmd_chat(a)


def register(sp) -> None:
    import argparse
    s = sp.add_parser("ai", help="ask AI in the terminal: \"question\" | fix | cmd \"english\" | chat | panel")
    s.add_argument("--model", "-m", help="local:<model>, agent:<id>, or a model/agent name (default: settings ai.*)")
    s.add_argument("--with-screen", action="store_true", help="attach this kitty window's screen + scrollback")
    s.add_argument("--last-output", action="store_true", help="attach the last command's output (kitty)")
    s.add_argument("--file", "-f", action="append", metavar="PATH", help="attach a file (repeatable)")
    s.add_argument("--from-window", help=argparse.SUPPRESS)
    s.add_argument("--command-line", help=argparse.SUPPRESS)
    s.add_argument("--status", type=int, help=argparse.SUPPRESS)
    s.add_argument("--emit-fix", help=argparse.SUPPRESS)
    s.add_argument("--no-stdin", action="store_true", help=argparse.SUPPRESS)
    s.add_argument("--verbose", "-v", action="store_true", help="show which backend answers")
    s.add_argument("rest", nargs=argparse.REMAINDER)
    s.set_defaults(fn=main)


def main(a) -> int:
    rest = list(a.rest or [])
    # long flags typed after a verb (aiws ai fix --status 1) land in REMAINDER; parse
    # them again. Short ones are left alone: `aiws ai what does rm -f do` is a question.
    if any(x.startswith("--") for x in rest):
        import argparse
        p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
        p.add_argument("--model")
        p.add_argument("--with-screen", action="store_true")
        p.add_argument("--last-output", action="store_true")
        p.add_argument("--file", action="append")
        p.add_argument("--from-window")
        p.add_argument("--command-line")
        p.add_argument("--status", type=int)
        p.add_argument("--emit-fix")
        p.add_argument("--no-stdin", action="store_true")
        p.add_argument("--verbose", action="store_true")
        extra, rest = p.parse_known_args(rest)
        for k, v in vars(extra).items():
            if v not in (None, False):
                if k == "file":
                    setattr(a, k, (getattr(a, k) or []) + v)
                else:
                    setattr(a, k, v)
    rest = [x for x in rest if x != "--"]
    sub = rest[0] if rest else ""
    if sub == "fix":
        return cmd_fix(a)
    if sub == "cmd":
        return cmd_cmd(a, " ".join(rest[1:]).strip())
    if sub == "chat":
        return cmd_chat(a)
    if sub == "panel":
        return panel(a)
    if sub == "-":
        rest = rest[1:]
    return cmd_ask(a, " ".join(rest).strip())

"""aiws ai chat: the Wave AI panel, as a kitty split (Ctrl+Shift+A).

Streams answers from a local Ollama model or the default agent, keeps the
conversation (~/.local/share/aiws/ai/chat.json, Ctrl+K starts a new one and
archives the old), has a model picker, and copies code blocks (Ctrl+Y = last
block, /copy N = block N). Opened from kitty it is pre-seeded with the
originating window's last command output via kitty remote control.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Footer, Input, Markdown, Select, Static

from .. import ai, kitty, settings

CSS = """
Screen { background: #0f1512; }
#top { height: 3; padding: 0 1; background: #16201b; }
#top Static { width: auto; padding: 1 1 0 0; color: #73ba25; text-style: bold; }
#model { width: 1fr; }
#ctx { height: auto; padding: 0 1; color: #35b9ab; background: #16201b; display: none; }
#ctx.on { display: block; }
#log { padding: 0 1; }
.user { margin: 1 0 0 0; padding: 0 1; background: #1d2b24; color: #e8f0e8; }
.bot { margin: 0; padding: 0 1; }
.note { color: #7f8f86; padding: 0 1; }
.err { color: #ff6b6b; padding: 0 1; }
#ask { dock: bottom; margin: 0 1; }
"""

CODE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.S)


def chat_file() -> Path:
    return ai.history_dir() / "chat.json"


def code_blocks(messages: list[dict]) -> list[str]:
    out: list[str] = []
    for m in messages:
        if m.get("role") == "assistant":
            out += [b.rstrip("\n") for b in CODE_RE.findall(m.get("content", ""))]
    return out


def copy_text(app: App, text: str) -> str:
    """wl-copy / xclip when present (works everywhere), plus OSC 52 through kitty."""
    how = "terminal clipboard"
    for argv in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-b", "-i"]):
        if shutil.which(argv[0]) and (os.environ.get("WAYLAND_DISPLAY") or argv[0] != "wl-copy"):
            try:
                subprocess.run(argv, input=text.encode(), timeout=3, check=True)
                how = argv[0]
                break
            except (OSError, subprocess.SubprocessError):
                continue
    try:
        app.copy_to_clipboard(text)
    except Exception:  # noqa: BLE001 - OSC 52 is best effort
        pass
    return how


class ChatApp(App):
    CSS = CSS
    TITLE = "AIWS AI"
    BINDINGS = [
        Binding("ctrl+k", "new_chat", "New chat"),
        Binding("ctrl+y", "copy_last", "Copy code"),
        Binding("ctrl+o", "pick_model", "Model"),
        Binding("ctrl+d", "drop_context", "Drop context"),
        Binding("ctrl+r", "refresh_context", "Re-read output"),
        Binding("escape,ctrl+q", "quit", "Close"),
    ]

    def __init__(self, from_window: str | None = None, model: str | None = None, with_screen: bool = False):
        super().__init__()
        self.from_window = from_window or None
        self.want_model = model
        self.with_screen = with_screen
        self.messages: list[dict] = []
        self.backend_spec = ""
        self.context = ""
        self.context_label = ""
        self.busy = False

    # ---- layout ---------------------------------------------------------------
    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Static("AIWS AI")
            yield Select([], prompt="loading models…", id="model", allow_blank=True)
        yield Static("", id="ctx")
        yield VerticalScroll(id="log")
        yield Input(placeholder="Ask about your terminal, code, openSUSE…  (Enter sends, /copy N, /new)", id="ask")
        yield Footer()

    def on_mount(self) -> None:
        self.load()
        self.query_one("#ask", Input).focus()
        self.load_backends()
        self.read_context()

    # ---- persistence ----------------------------------------------------------
    def load(self) -> None:
        try:
            d = json.loads(chat_file().read_text())
            self.messages = [m for m in d.get("messages", []) if m.get("role") in ("user", "assistant")]
            self.backend_spec = d.get("backend", "")
        except (OSError, ValueError):
            self.messages = []
        log = self.query_one("#log", VerticalScroll)
        for m in self.messages[-40:]:
            log.mount(self._bubble(m))
        if self.messages:
            log.mount(Static(f"… {len(self.messages)} earlier messages · Ctrl+K starts a new chat", classes="note"))
        log.scroll_end(animate=False)

    def save(self) -> None:
        try:
            f = chat_file()
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps({"backend": self.backend_spec, "t": int(time.time()),
                                       "messages": self.messages[-200:]}, ensure_ascii=False))
            os.replace(tmp, f)
        except OSError:
            pass

    def _bubble(self, m: dict):
        if m["role"] == "user":
            shown = m.get("shown") or m["content"]
            return Static(shown, classes="user", markup=False)
        return Markdown(m["content"], classes="bot")

    # ---- backends + context ---------------------------------------------------
    @work(thread=True, exclusive=True, group="backends")
    def load_backends(self) -> None:
        opts: list[tuple[str, str]] = []
        try:
            if ai._ollama_up():
                for n in ai.local_models():
                    opts.append((f"local · {n}", f"local:{n}"))
        except Exception:  # noqa: BLE001
            pass
        try:
            for aid in ai.agents_with_print():
                opts.append((f"agent · {aid}", f"agent:{aid}"))
        except Exception:  # noqa: BLE001
            pass
        try:
            b = ai.resolve(self.want_model or self.backend_spec or None)
            default = f"{b.kind}:{b.name}"
        except SystemExit:
            default = opts[0][1] if opts else ""
        if default and default not in [v for _, v in opts]:
            opts.insert(0, (default.replace(":", " · ", 1), default))
        self.call_from_thread(self._set_backends, opts, default)

    def _set_backends(self, opts: list[tuple[str, str]], default: str) -> None:
        sel = self.query_one("#model", Select)
        sel.set_options(opts)
        if default:
            sel.value = default
            self.backend_spec = default
        else:
            sel.prompt = "no model: aiws models pull qwen3:4b, or aiws agent default claude"

    @on(Select.Changed, "#model")
    def _model_changed(self, ev: Select.Changed) -> None:
        if isinstance(ev.value, str):
            self.backend_spec = ev.value
            self.save()

    @work(thread=True, exclusive=True, group="ctx")
    def read_context(self) -> None:
        text, label = "", ""
        if kitty.available():
            match = f"id:{self.from_window}" if self.from_window else None
            if self.with_screen:
                text, label = ai.screen_text(match), "screen + scrollback"
            elif self.from_window:
                text, label = ai.last_output(match), "last command output"
        self.call_from_thread(self._set_context, text, label)

    def _set_context(self, text: str, label: str) -> None:
        text = (text or "").strip()
        lim = int(settings.get("ai.context_chars", 12000) or 12000)
        self.context = text[-lim:]
        n = len(self.context.splitlines())
        self.context_label = f"{label} of window {self.from_window or 'this'}" if text else ""
        ctx = self.query_one("#ctx", Static)
        if text:
            first = next((ln for ln in reversed(self.context.splitlines()) if ln.strip()), "")[:70]
            ctx.update(f"📎 {self.context_label} · {n} lines · “{first}”   (Ctrl+D drop · Ctrl+R re-read)")
            ctx.add_class("on")
        else:
            ctx.remove_class("on")

    def action_drop_context(self) -> None:
        self._set_context("", "")

    def action_refresh_context(self) -> None:
        self.read_context()

    def action_pick_model(self) -> None:
        self.query_one("#model", Select).focus()

    # ---- chatting -------------------------------------------------------------
    def note(self, text: str, cls: str = "note") -> None:
        log = self.query_one("#log", VerticalScroll)
        log.mount(Static(text, classes=cls, markup=False))
        log.scroll_end(animate=False)

    @on(Input.Submitted, "#ask")
    def _submit(self, ev: Input.Submitted) -> None:
        text = ev.value.strip()
        if not text:
            return
        ev.input.value = ""
        if text.startswith("/copy"):
            arg = text[5:].strip()
            self.copy_block(int(arg) if arg.isdigit() else 0)
            return
        if text in ("/new", "/clear"):
            self.action_new_chat()
            return
        if self.busy:
            self.note("still answering… (Esc closes)")
            return
        content = text
        if self.context:
            content += f"\n\n<terminal output ({self.context_label})>\n{self.context}\n</terminal>"
        m = {"role": "user", "content": content, "shown": text + (f"\n📎 {self.context_label}" if self.context else "")}
        self.messages.append(m)
        self.query_one("#log", VerticalScroll).mount(self._bubble(m))
        self._set_context("", "")   # attached once, like Wave's attachments
        bot = Markdown("…", classes="bot")
        log = self.query_one("#log", VerticalScroll)
        log.mount(bot)
        log.scroll_end(animate=False)
        self.busy = True
        self.answer(bot)

    @work(thread=True, exclusive=True, group="answer")
    def answer(self, bot: Markdown) -> None:
        try:
            backend = ai.resolve(self.backend_spec or None)
        except SystemExit:
            self.call_from_thread(self._done, bot, "", "No model or agent available. Pull one: `aiws models pull qwen3:4b`, "
                                  "or pick an agent: `aiws agent default claude`.")
            return
        msgs = [{"role": "system", "content": ai.system_prompt("ask")}] + \
               [{"role": m["role"], "content": m["content"]} for m in self.messages]
        parts: list[str] = []
        last = 0.0
        try:
            for chunk in ai.stream(backend, msgs):
                parts.append(chunk)
                now = time.monotonic()
                if now - last > 0.08:
                    last = now
                    self.call_from_thread(self._update, bot, "".join(parts))
        except Exception as e:  # noqa: BLE001 - show any backend error in the chat
            self.call_from_thread(self._done, bot, "".join(parts), f"**{backend.label}:** {e}")
            return
        self.call_from_thread(self._done, bot, "".join(parts), None)

    def _update(self, bot: Markdown, text: str) -> None:
        bot.update(text)
        self.query_one("#log", VerticalScroll).scroll_end(animate=False)

    def _done(self, bot: Markdown, text: str, error: str | None) -> None:
        self.busy = False
        if text:
            self.messages.append({"role": "assistant", "content": text})
        bot.update(text or "")
        if error:
            self.note(error.replace("**", ""), "err")
        n = len(code_blocks([{"role": "assistant", "content": text}])) if text else 0
        if n:
            total = len(code_blocks(self.messages))
            self.note(f"code: blocks {total - n + 1}–{total} · Ctrl+Y copies the last · /copy N")
        self.save()
        self.query_one("#log", VerticalScroll).scroll_end(animate=False)

    def copy_block(self, n: int = 0) -> None:
        blocks = code_blocks(self.messages)
        if not blocks:
            self.notify("no code blocks yet")
            return
        if n < 0 or n > len(blocks):
            self.notify(f"there are {len(blocks)} code blocks")
            return
        text = blocks[n - 1] if n else blocks[-1]
        how = copy_text(self, text)
        self.notify(f"copied block {n or len(blocks)} ({how})")

    def action_copy_last(self) -> None:
        self.copy_block(0)

    def action_new_chat(self) -> None:
        if self.messages:
            arch = ai.history_dir() / "chats"
            try:
                arch.mkdir(parents=True, exist_ok=True)
                (arch / f"{time.strftime('%Y%m%d-%H%M%S')}.json").write_text(
                    json.dumps({"backend": self.backend_spec, "messages": self.messages}, ensure_ascii=False))
            except OSError:
                pass
        self.messages = []
        self.query_one("#log", VerticalScroll).remove_children()
        self.save()
        self.note("new chat")


def main(from_window: str | None = None, model: str | None = None, with_screen: bool = False) -> int:
    ChatApp(from_window=from_window, model=model, with_screen=with_screen).run()
    return 0

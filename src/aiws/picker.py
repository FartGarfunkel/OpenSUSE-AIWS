"""One fuzzy picker for the AIWS Shell: fzf when installed, else a small Textual
list with a filter box, else a numbered prompt. Used by `aiws ssh` and `aiws ws pick`."""
from __future__ import annotations

import shutil
import subprocess
import sys

from . import util

FZF_COLORS = "pointer:#73ba25,prompt:#73ba25,hl:#35b9ab,hl+:#35b9ab,border:#2f3d35"


def choose(items: list[str], prompt: str = "› ", *, allow_new: bool = False, header: str = "") -> str | None:
    """Pick one item. allow_new: typing something that matches nothing returns the typed text."""
    if shutil.which("fzf") and sys.stdin.isatty():
        return _fzf(items, prompt, allow_new, header)
    try:
        return _textual(items, prompt, allow_new, header)
    except ImportError:
        return _numbered(items, prompt, allow_new)


def _fzf(items: list[str], prompt: str, allow_new: bool, header: str) -> str | None:
    argv = ["fzf", "--prompt", prompt, "--height", "100%", "--reverse", "--no-multi", "--color", FZF_COLORS]
    if header:
        argv += ["--header", header]
    if allow_new:
        argv.append("--print-query")
    r = subprocess.run(argv, input="\n".join(items), stdout=subprocess.PIPE, text=True)
    lines = r.stdout.splitlines()
    if allow_new:
        # --print-query: line 1 = query, line 2 = selection (absent when nothing matched: rc 1)
        if r.returncode == 0 and len(lines) > 1:
            return lines[1].strip() or None
        if r.returncode == 1 and lines and lines[0].strip():
            return lines[0].strip()
        return None
    return (lines[0].strip() or None) if r.returncode == 0 and lines else None


def _numbered(items: list[str], prompt: str, allow_new: bool) -> str | None:
    for i, it in enumerate(items, 1):
        print(f"  {util.GREEN}{i:2}{util.RESET}  {it}")
    try:
        ans = input(f"\n{prompt}").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if ans.isdigit() and 1 <= int(ans) <= len(items):
        return items[int(ans) - 1]
    hit = next((it for it in items if it == ans or it.split()[0] == ans), None)
    return hit or (ans if allow_new and ans else None)


def _textual(items: list[str], prompt: str, allow_new: bool, header: str) -> str | None:
    from textual.app import App, ComposeResult
    from textual.binding import Binding
    from textual.widgets import Input, OptionList, Static

    class Picker(App[str | None]):
        CSS = """
        Screen { background: #0f1512; }
        #hdr { height: auto; padding: 0 1; color: #35b9ab; }
        Input { margin: 0 1; }
        OptionList { margin: 0 1; border: none; }
        """
        BINDINGS = [Binding("escape", "cancel", "Cancel"), Binding("down", "down", show=False),
                    Binding("up", "up", show=False)]

        def compose(self) -> ComposeResult:
            if header:
                yield Static(header, id="hdr")
            yield Input(placeholder=prompt.strip(" ›>") or "filter", id="q")
            yield OptionList(*items, id="list")

        def on_mount(self) -> None:
            self.query_one(Input).focus()
            ol = self.query_one(OptionList)
            if items:
                ol.highlighted = 0

        def _visible(self) -> list[str]:
            q = self.query_one(Input).value.lower().split()
            return [it for it in items if all(w in it.lower() for w in q)]

        def on_input_changed(self, ev: Input.Changed) -> None:
            ol = self.query_one(OptionList)
            ol.clear_options()
            vis = self._visible()
            ol.add_options(vis)
            if vis:
                ol.highlighted = 0

        def on_input_submitted(self, ev: Input.Submitted) -> None:
            ol = self.query_one(OptionList)
            vis = self._visible()
            if vis and ol.highlighted is not None and ol.highlighted < len(vis):
                self.exit(vis[ol.highlighted])
            elif allow_new and ev.value.strip():
                self.exit(ev.value.strip())

        def on_option_list_option_selected(self, ev: OptionList.OptionSelected) -> None:
            self.exit(str(ev.option.prompt))

        def action_down(self) -> None:
            self.query_one(OptionList).action_cursor_down()

        def action_up(self) -> None:
            self.query_one(OptionList).action_cursor_up()

        def action_cancel(self) -> None:
            self.exit(None)

    return Picker().run()

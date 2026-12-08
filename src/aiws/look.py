"""`aiws look`: "Ask AI about this", for anything on screen.

  aiws look          select an area -> a small window: the picture, the text read
                     from it (OCR), a question box; the answer streams in from your
                     local model (a vision model sees the picture itself) or your
                     agent; "Copy text" and "Open in my agent" too   (Meta+Shift+A)
  aiws look --ocr    select an area -> its text is on the clipboard   (Meta+Shift+O)
  aiws look FILE     the same window for an existing image (Dolphin's "Ask AI")
  aiws files summarize|explain|agent FILE...   Dolphin's "Ask AI" menu for any files

KDE: Spectacle selects the area; Hyprland/Sway: slurp + grim. Text: tesseract.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import desktop, paths, settings, util

VISION_HINTS = ("vl", "llava", "vision", "gemma3", "minicpm-v", "moondream", "bakllava", "llama3.2-vision",
                "granite3.2-vision", "mistral-small3.1")


def shots_dir() -> Path:
    d = paths.STATE / "look"
    d.mkdir(parents=True, exist_ok=True)
    for f in d.glob("look-*.png"):            # keep a day of captures, no more
        try:
            if time.time() - f.stat().st_mtime > 86400:
                f.unlink()
        except OSError:
            pass
    return d


def capture_region() -> Path | None:
    """Let the user pick an area; None if they cancel."""
    out = shots_dir() / time.strftime("look-%Y%m%d-%H%M%S.png")
    de = desktop.current()
    if de in ("hyprland", "sway") or (de != "kde" and shutil.which("grim")):
        if not (shutil.which("grim") and shutil.which("slurp")):
            util.die("needs grim and slurp (zypper in grim slurp)")
        sel = subprocess.run(["slurp"], capture_output=True, text=True)
        if sel.returncode != 0 or not sel.stdout.strip():
            return None
        rc = subprocess.call(["grim", "-g", sel.stdout.strip(), str(out)])
    else:
        if not shutil.which("spectacle"):
            util.die("needs Spectacle (zypper in spectacle)")
        rc = subprocess.call(["spectacle", "-b", "-n", "-r", "-o", str(out)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if rc != 0 or not out.exists() or out.stat().st_size == 0:
        return None
    return out


def ocr(path: Path) -> str:
    if not shutil.which("tesseract"):
        return ""
    langs = str(settings.get("look.ocr_languages", "eng") or "eng")
    r = subprocess.run(["tesseract", str(path), "stdout", "-l", langs, "--psm", "6"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0 and langs != "eng":
        r = subprocess.run(["tesseract", str(path), "stdout", "--psm", "6"], capture_output=True, text=True, timeout=60)
    return re.sub(r"\n{3,}", "\n\n", r.stdout).strip()


def copy_text(text: str) -> bool:
    """Clipboard that outlives this process: Klipper on KDE, wl-copy elsewhere."""
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if q and desktop.current() == "kde":
        if subprocess.call([q, "org.kde.klipper", "/klipper", "org.kde.klipper.klipper.setClipboardContents", text],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0:
            return True
    if shutil.which("wl-copy"):
        p = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, start_new_session=True)
        p.communicate(text.encode())
        return p.returncode == 0
    return False


def vision_model() -> str | None:
    from . import ai
    for m in ai.local_models():
        if any(h in m.lower() for h in VISION_HINTS):
            return m
    return None


def prompt_for(question: str, text: str, image: Path | None, sees_image: bool) -> str:
    q = question.strip() or "Explain what this shows and anything important in it."
    parts = [f"The user selected part of their screen and asks: {q}"]
    if image and not sees_image:
        parts.append(f"The screenshot is the image file {image} (open it if you can view images).")
    if text:
        parts.append("Text read from it (OCR, may contain small errors):\n---\n" + text[:6000] + "\n---")
    parts.append("Answer briefly and concretely.")
    return "\n\n".join(parts)


# ---- the window ------------------------------------------------------------------------

def window(image: Path, text: str) -> int:
    from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                                   QTextBrowser, QVBoxLayout, QWidget)
    from . import ai
    from .gui import control_center as cc

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("AIWS Look")
    app.setDesktopFileName("aiws-look")
    cc.apply_theme(app)

    class Worker(QObject):
        chunk = Signal(str)
        done = Signal(str)

        def __init__(self, question: str, ocr_text: str):
            super().__init__()
            self.question, self.ocr_text = question, ocr_text

        def run(self) -> None:
            try:
                backend = ai.resolve(None)
                vm = vision_model() if backend.kind == "local" else None
                if vm:
                    backend = ai.Backend("local", vm)
                images = None
                if vm:
                    import base64
                    images = [base64.b64encode(image.read_bytes()).decode()]
                msgs = [{"role": "user", "content": prompt_for(self.question, self.ocr_text, image, bool(vm))}]
                self.chunk.emit(f"*{backend.label}*\n\n")
                for c in ai.stream(backend, msgs, images=images):
                    self.chunk.emit(c)
                self.done.emit("")
            except SystemExit as e:          # util.die() inside resolve(): show it, do not quit
                self.done.emit(str(e.code) if e.code not in (None, 0, 1) else "No AI is set up yet: pick a default "
                               "agent (aiws agent default …) or download a local model (aiws models ui).")
            except Exception as e:  # noqa: BLE001
                self.done.emit(f"Error: {e}")

    w = QWidget()
    w.setWindowTitle("AIWS · Ask about this")
    w.resize(760, 640)
    lay = QVBoxLayout(w)
    pic = QLabel()
    pm = QPixmap(str(image))
    if not pm.isNull():
        pic.setPixmap(pm.scaled(720, 220, Qt.AspectRatioMode.KeepAspectRatio,
                                Qt.TransformationMode.SmoothTransformation))
    pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(pic)
    txt = QPlainTextEdit(text)
    txt.setPlaceholderText("No text found in the selection")
    txt.setMaximumHeight(120)
    lay.addWidget(txt)
    row = QHBoxLayout()
    q = QLineEdit()
    q.setPlaceholderText("Ask about it… (Enter = explain it)")
    ask = QPushButton("Ask")
    copy = QPushButton("Copy text")
    agent_btn = QPushButton("Open in my agent")
    for b in (ask, copy, agent_btn):
        b.setMinimumWidth(110)
    row.addWidget(q, 1)
    row.addWidget(ask)
    lay.addLayout(row)
    ans = QTextBrowser()
    ans.setOpenExternalLinks(True)
    lay.addWidget(ans, 1)
    row2 = QHBoxLayout()
    status = QLabel("")
    row2.addWidget(status, 1)
    row2.addWidget(copy)
    row2.addWidget(agent_btn)
    lay.addLayout(row2)

    class Bridge(QObject):
        """Lives in the GUI thread: the worker's signals reach the widgets only here."""

        def __init__(self):
            super().__init__()
            self.md, self.thread, self.worker = "", None, None

        @Slot(str)
        def on_chunk(self, c: str) -> None:
            self.md += c
            ans.setMarkdown(self.md)
            ans.verticalScrollBar().setValue(ans.verticalScrollBar().maximum())

        @Slot(str)
        def on_done(self, err: str) -> None:
            if err:
                self.md += ("\n\n" if self.md else "") + err
                ans.setMarkdown(self.md)
            status.setText("")
            ask.setEnabled(True)
            if self.thread is not None:
                self.thread.quit()
                self.thread.wait()
            self.thread = self.worker = None

    bridge = Bridge()

    def start() -> None:
        if bridge.thread is not None:
            return
        bridge.md = ""
        ans.clear()
        ask.setEnabled(False)
        status.setText("thinking…")
        th = QThread()
        wk = Worker(q.text(), txt.toPlainText())
        wk.moveToThread(th)
        th.started.connect(wk.run)
        wk.chunk.connect(bridge.on_chunk)      # receiver in the GUI thread -> queued
        wk.done.connect(bridge.on_done)
        bridge.thread, bridge.worker = th, wk
        th.start()

    def do_copy() -> None:
        status.setText("text copied" if copy_text(txt.toPlainText()) else "could not reach the clipboard")

    def to_agent() -> None:
        from . import agents
        if not agents.default_id():
            status.setText("no default agent yet (aiws agent default …)")
            return
        argv = agents.command_line(None, prompt_for(q.text(), txt.toPlainText(), image, False))
        desktop.open_terminal(argv, cwd=str(image.parent), title="AIWS · Ask about this", app_id="aiws-look-agent")
        w.close()

    ask.clicked.connect(start)
    q.returnPressed.connect(start)
    copy.clicked.connect(do_copy)
    agent_btn.clicked.connect(to_agent)
    w.show()
    q.setFocus()
    return app.exec()


def main(argv: list[str]) -> int:
    ocr_only = "--ocr" in argv
    files = [a for a in argv if not a.startswith("-")]
    if files:
        image = Path(files[0]).expanduser().resolve()
        if not image.is_file():
            util.die(f"no such image: {image}")
    else:
        image = capture_region()
        if image is None:
            return 0                       # selection cancelled
    text = ocr(image)
    if ocr_only:
        if not text:
            util.notify("No text found", "Nothing readable in that area.", icon="edit-select-text")
            return 1
        ok = copy_text(text)
        util.notify("Text copied" if ok else "Could not copy", text[:180], icon="edit-copy")
        if not ok:
            print(text)
        return 0 if ok else 1
    return window(image, text)


# ---- Dolphin "Ask AI" (data/kio/servicemenus) -----------------------------------------

FILE_PROMPTS = {
    "summarize": "Summarize {what} briefly: the main points first, then anything that needs attention.",
    "explain": "Explain {what} in plain words: what it is, what it does or says, and anything unusual.",
}


def files_main(action: str, files: list[str]) -> int:
    from . import agents
    paths_ = [str(Path(f).expanduser().resolve()) for f in files if Path(f).expanduser().exists()]
    if not paths_:
        util.die("no such file")
    what = "this file" if len(paths_) == 1 else "these files"
    title = f"AIWS · {action.capitalize()} · {Path(paths_[0]).name}" + (f" +{len(paths_) - 1}" if len(paths_) > 1 else "")
    cwd = str(Path(paths_[0]).parent)
    if action == "agent":
        if not agents.default_id():
            util.notify("No default agent yet", "Pick one in the AIWS panel or: aiws agent default <name>")
            return 1
        argv = agents.command_line(None, "Here are the files I want to work on:\n" + "\n".join(paths_)
                                   + "\nRead them, tell me briefly what they are, then ask what I want to do.")
        return desktop.open_terminal(argv, cwd=cwd, title=title, app_id="aiws-files")
    if action not in FILE_PROMPTS:
        util.die("aiws files summarize|explain|agent FILE...")
    args = ["aiws", "ai"] + [x for p in paths_ for x in ("--file", p)] + [FILE_PROMPTS[action].format(what=what)]
    import shlex
    script = shlex.join(args) + "; printf '\\n\\033[2m(press Enter to close)\\033[0m'; read _"
    return desktop.open_terminal(["sh", "-c", script], cwd=cwd, title=title, app_id="aiws-files")

"""`aiws view PATH|URL` and `aiws edit FILE`: Wave's `wsh view` / `wsh edit` for kitty.

In kitty the viewer opens in a new split next to the current window (kitty
remote control); anywhere else it runs right here. What it shows:

  image      kitten icat (kitty graphics), any key closes
  markdown   rendered with rich, in a pager
  code/text  syntax highlighted with rich, in a pager
  directory  a navigable tree (Textual DirectoryTree); Enter opens a file
  PDF        text via pdftotext (poppler-tools)
  URL        the default browser (kitty can't render web pages);
             --term opens it in w3m instead, if installed
"""
from __future__ import annotations

import mimetypes
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from . import kitty, util

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".tif", ".tiff", ".ico"}
MARKDOWN_EXT = {".md", ".markdown", ".mdown", ".mkd"}


def is_url(s: str) -> bool:
    return s.split(":", 1)[0].lower() in ("http", "https", "ftp", "file") and "://" in s


def kind(path: Path) -> str:
    if path.is_dir():
        return "dir"
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in MARKDOWN_EXT:
        return "markdown"
    if ext == ".pdf":
        return "pdf"
    mt = mimetypes.guess_type(path.name)[0] or ""
    if mt.startswith("image/"):
        return "image"
    try:
        head = path.read_bytes()[:4096] if path.is_file() else b""
    except OSError:
        return "text"
    if head.startswith(b"%PDF"):
        return "pdf"
    if b"\0" in head:
        return "binary"
    return "text"


def _pager(render) -> int:
    """Print a rich renderable through less -R (q closes), plain text without rich."""
    os.environ.setdefault("LESS", "-R")
    if "R" not in os.environ.get("LESS", ""):
        os.environ["LESS"] += " -R"
    try:
        from rich.console import Console
    except ImportError:
        return -1
    con = Console()
    with con.pager(styles=True):
        con.print(render)
    return 0


def _less(text: str) -> int:
    pager = shlex.split(os.environ.get("PAGER", "less -R")) if shutil.which("less") or os.environ.get("PAGER") else []
    if not pager or not sys.stdout.isatty():
        sys.stdout.write(text)
        return 0
    return subprocess.run(pager, input=text.encode(errors="replace")).returncode


def _wait_key(msg: str = "any key closes") -> None:
    if not sys.stdin.isatty():
        return
    print(f"\n{util.DIM}{msg}{util.RESET}", end="", flush=True)
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def show_image(p: Path) -> int:
    kit = shutil.which("kitten") or shutil.which("kitty")
    if kit and kitty.inside():
        argv = [kit, "icat", "--align=center", str(p)] if kit.endswith("kitten") else [kit, "+kitten", "icat",
                                                                                        "--align=center", str(p)]
        rc = subprocess.call(argv)
        _wait_key(f"{p.name} · any key closes")
        return rc
    return open_external(str(p))


def show_markdown(p: Path) -> int:
    text = p.read_text(errors="replace")
    try:
        from rich.markdown import Markdown
    except ImportError:
        return _less(text)
    rc = _pager(Markdown(text, code_theme="monokai", hyperlinks=True))
    return _less(text) if rc < 0 else rc


def show_code(p: Path) -> int:
    text = p.read_text(errors="replace")
    try:
        from rich.syntax import Syntax
    except ImportError:
        return _less(text)
    lexer = Syntax.guess_lexer(str(p), code=text[:20000])
    rc = _pager(Syntax(text, lexer, theme="monokai", line_numbers=True, word_wrap=False))
    return _less(text) if rc < 0 else rc


def show_pdf(p: Path) -> int:
    if not shutil.which("pdftotext"):
        util.warn("PDF text needs pdftotext (zypper in poppler-tools); opening it in the PDF viewer")
        return open_external(str(p))
    text = util.capture(["pdftotext", "-layout", str(p), "-"], timeout=60)
    return _less(text or f"(no text in {p.name}: scanned PDF?)\n")


def show_binary(p: Path) -> int:
    info = util.capture(["file", "-b", str(p)]) if shutil.which("file") else ""
    head = p.read_bytes()[:1024]
    hexd = "\n".join(f"{i:08x}  {head[i:i + 16].hex(' '):<48}  "
                     f"{''.join(chr(b) if 32 <= b < 127 else '.' for b in head[i:i + 16])}"
                     for i in range(0, len(head), 16))
    return _less(f"{p}\n{info}\n{p.stat().st_size} bytes\n\n{hexd}\n")


def show_dir(p: Path) -> int:
    try:
        from .tui.files import main as tree_main
    except ImportError:
        return _less(util.capture(["ls", "-la", "--color=always", str(p)]))
    return tree_main(str(p)) or 0


def open_external(target: str) -> int:
    for opener in ("xdg-open", "gio", "kde-open"):
        exe = shutil.which(opener)
        if exe:
            argv = [exe, "open", target] if opener == "gio" else [exe, target]
            subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return 0
    util.die("no browser/opener found (xdg-open)")


def show_here(target: str, *, term: bool = False) -> int:
    """Render target in this terminal."""
    if is_url(target):
        if term and shutil.which("w3m"):
            return subprocess.call(["w3m", target])
        if term:
            util.warn("w3m is not installed (zypper in w3m); opening the browser")
        return open_external(target)
    p = Path(target).expanduser()
    if not p.exists():
        util.die(f"no such file or directory: {p}")
    fn = {"dir": show_dir, "image": show_image, "markdown": show_markdown, "pdf": show_pdf,
          "binary": show_binary}.get(kind(p), show_code)
    try:
        return fn(p)
    except KeyboardInterrupt:
        return 130


def view(target: str, *, here: bool = False, term: bool = False, location: str = "vsplit") -> int:
    if not target:
        target = "."
    if is_url(target) and not term:
        return open_external(target)
    if not is_url(target):
        p = Path(target).expanduser()
        if not p.exists():
            util.die(f"no such file or directory: {p}")
        target = str(p.resolve())
    from . import wave
    if not here and not term and wave.inside() and wave.view(target):
        return 0                            # Wave Terminal: its own preview block
    if here or not kitty.available():
        return show_here(target, term=term)
    argv = ["aiws", "view", "--here", *(["--term"] if term else []), target]
    title = Path(target).name or target if not is_url(target) else target
    if kitty.launch(argv, location=location, cwd=os.getcwd(), title=f"view · {title}", var={"aiws": "view"}) != 0:
        return show_here(target, term=term)
    return 0


def editor_argv() -> list[str]:
    ed = os.environ.get("VISUAL") or os.environ.get("EDITOR") or ("nano" if shutil.which("nano") else "vi")
    return shlex.split(ed)


def edit(path: str, *, here: bool = False, location: str = "vsplit") -> int:
    if not path:
        util.die("aiws edit FILE")
    p = Path(path).expanduser()
    full = str(p.resolve()) if p.exists() or p.parent.exists() else str(p)
    argv = editor_argv() + [full]
    from . import wave
    if not here and wave.inside() and wave.edit(full):
        return 0                            # Wave Terminal: its own editor block
    if here or not kitty.available():
        return subprocess.call(argv)
    if kitty.launch(argv, location=location, cwd=os.getcwd(), title=f"edit · {p.name}", var={"aiws": "edit"}) != 0:
        return subprocess.call(argv)
    return 0


def register(sp) -> None:
    s = sp.add_parser("view", help="view a file, image, markdown, directory, PDF or URL in a kitty split")
    s.add_argument("target", nargs="?", default=".", help="path or URL (default: .)")
    s.add_argument("--here", action="store_true", help="show it in this terminal, no split")
    s.add_argument("--term", action="store_true", help="URLs: open in w3m in the terminal")
    s.add_argument("--below", action="store_true", help="split below instead of to the right")
    s.add_argument("--tab", action="store_true", help="open in a new kitty tab")
    s.set_defaults(fn=lambda a: view(a.target, here=a.here, term=a.term,
                                     location="hsplit" if a.below else ("tab" if a.tab else "vsplit")))
    s = sp.add_parser("edit", help="open a file in $EDITOR in a kitty split")
    s.add_argument("target", help="file to edit")
    s.add_argument("--here", action="store_true", help="edit in this terminal")
    s.add_argument("--below", action="store_true", help="split below instead of to the right")
    s.set_defaults(fn=lambda a: edit(a.target, here=a.here, location="hsplit" if a.below else "vsplit"))

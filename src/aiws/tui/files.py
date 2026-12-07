"""aiws view DIR: a navigable directory tree (Textual DirectoryTree).

Enter on a file opens it with `aiws view` (a new kitty split beside this one,
or right here outside kitty); Enter on a folder expands it. Backspace goes up
one level, `.` toggles hidden files, `e` edits the file in $EDITOR, q closes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.widgets import DirectoryTree, Footer, Static

from .. import kitty


class Tree(DirectoryTree):
    show_hidden = False

    def filter_paths(self, paths: Iterable[Path]) -> Iterable[Path]:
        return [p for p in paths if self.show_hidden or not p.name.startswith(".")]


class FilesApp(App):
    CSS = """
    Screen { background: #0f1512; }
    #where { height: 1; padding: 0 1; background: #16201b; color: #73ba25; text-style: bold; }
    Tree { padding: 0 1; }
    """
    BINDINGS = [
        Binding("q,escape", "quit", "Close"),
        Binding("backspace", "up", "Up a level"),
        Binding("full_stop", "hidden", "Hidden files"),
        Binding("e", "edit", "Edit"),
    ]

    def __init__(self, root: str):
        super().__init__()
        self.root = Path(root).expanduser().resolve()

    def compose(self) -> ComposeResult:
        yield Static(str(self.root), id="where")
        yield Tree(self.root, id="tree")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(Tree).focus()

    def _reroot(self, path: Path) -> None:
        self.root = path
        tree = self.query_one(Tree)
        tree.path = path
        self.query_one("#where", Static).update(str(path))

    def action_up(self) -> None:
        if self.root.parent != self.root:
            self._reroot(self.root.parent)

    def action_hidden(self) -> None:
        tree = self.query_one(Tree)
        tree.show_hidden = not tree.show_hidden
        tree.reload()

    def _selected(self) -> Path | None:
        node = self.query_one(Tree).cursor_node
        return node.data.path if node and node.data else None

    def open_file(self, path: Path) -> None:
        from .. import view
        if kitty.available():
            kitty.launch(["aiws", "view", "--here", str(path)], location="hsplit", cwd=str(path.parent),
                         title=f"view · {path.name}", var={"aiws": "view"})
            return
        with self.suspend():
            view.show_here(str(path))

    def on_directory_tree_file_selected(self, ev: DirectoryTree.FileSelected) -> None:
        self.open_file(ev.path)

    def action_edit(self) -> None:
        p = self._selected()
        if p and p.is_file():
            from .. import view
            if kitty.available():
                view.edit(str(p), location="hsplit")
            else:
                with self.suspend():
                    view.edit(str(p), here=True)


def main(root: str = ".") -> int:
    FilesApp(root).run()
    return 0

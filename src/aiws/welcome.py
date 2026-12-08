"""`aiws welcome`: a five-page welcome tour. OFF at first login by default
(settings welcome.on_first_login); always available here and in Control Center.

  1 What AIWS is    2 Your keys    3 Your AI agent (pick, sign in)
  4 Local AI (download the best model for this PC, optional)    5 AI Hands
"""
from __future__ import annotations

import sys

from . import agents, models, paths, settings

DONE = paths.STATE / "welcome-done"

KEYS = [
    ("Meta+K", "every shortcut, searchable"),
    ("Meta+Alt+Space", "the AIWS panel: agents, models, tools"),
    ("Meta+Ctrl+Shift+A", "your default AI agent in a window"),
    ("Meta+`", "drop-down agent console"),
    ("Meta+Shift+A", "ask AI about anything on screen (select an area)"),
    ("Meta+Shift+O", "copy the text from a screen area"),
    ("Meta+Shift+D", "dictation: press, speak, press again"),
    ("Meta+Shift+T", "activity monitor (with AI)"),
    ("Meta+Ctrl+X", "AIWS Control Center"),
    ("Meta+Ctrl+Esc", "stop the AI at once (kill switch)"),
]


def should_autostart() -> bool:
    return bool(settings.get("welcome.on_first_login", False)) and not DONE.exists()


def main(argv: list[str] | None = None) -> int:
    from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QGridLayout, QLabel, QPushButton,
                                   QRadioButton, QVBoxLayout, QWizard, QWizardPage)
    from .gui import control_center as cc

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("AIWS Welcome")
    app.setDesktopFileName("aiws-welcome")
    cc.apply_theme(app)

    def page(title: str, text: str) -> tuple[QWizardPage, QVBoxLayout]:
        p = QWizardPage()
        p.setTitle(title)
        v = QVBoxLayout(p)
        lab = QLabel(text)
        lab.setWordWrap(True)
        v.addWidget(lab)
        return p, v

    wiz = QWizard()
    wiz.setWindowTitle("Welcome to OpenSUSE AIWS")
    wiz.setWizardStyle(QWizard.WizardStyle.ModernStyle)
    wiz.resize(760, 560)

    p, v = page("Welcome to OpenSUSE AIWS",
                "openSUSE Tumbleweed as an AI workstation. Desktop 1 is your AIWS Workstation: a shell with live "
                "system and AI monitors built into the desktop. Desktops 2 to 4 are a normal desktop.\n\n"
                "Coding agents, private local models, an AI that can use your desktop when you allow it, "
                "dictation, and one command that keeps everything updated: aiws update.\n\n"
                "This tour takes a minute. Everything here can be changed later in Control Center (Meta+Ctrl+X).")
    v.addStretch(1)
    wiz.addPage(p)

    p, v = page("Your keys", "The shortcuts worth knowing first. Meta is the Windows key.")
    g = QGridLayout()
    for i, (k, what) in enumerate(KEYS):
        kl = QLabel(f"<b>{k}</b>")
        g.addWidget(kl, i, 0)
        g.addWidget(QLabel(what), i, 1)
    v.addLayout(g)
    v.addStretch(1)
    wiz.addPage(p)

    p, v = page("Your AI agent", "Pick the coding agent you use most; it opens with Meta+Ctrl+Shift+A, in the "
                "AIWS panel and in the shell (type a). Sign in once in the window that opens.")
    grp = QButtonGroup(p)
    cur = agents.default_id()
    installed = [a for a in agents.catalog() if a.installed]
    for a in installed:
        rb = QRadioButton(f"{a.name}  ·  {a.vendor}")
        rb.setProperty("aid", a.id)
        rb.setChecked(a.id == cur)
        grp.addButton(rb)
        v.addWidget(rb)
    if not installed:
        v.addWidget(QLabel("No agent is installed yet: open the AIWS panel (Meta+Alt+Space) to add one."))

    def sign_in() -> None:
        b = grp.checkedButton()
        if b:
            from . import desktop
            aid = b.property("aid")
            agents.set_default(aid)
            desktop.open_terminal(agents.command_line(aid, None), title="Sign in", app_id="aiws-welcome-agent")

    sb = QPushButton("Make default and sign in")
    sb.clicked.connect(sign_in)
    v.addWidget(sb)
    v.addStretch(1)
    wiz.addPage(p)

    best = models.best_for_machine()
    p, v = page("Local AI (optional)",
                "Local models run on this PC, offline and private. They power quick answers (aiws ai), "
                "'Ask AI about this' and the Strata panel when no cloud agent is used."
                + (f"\n\nBest fit for this PC: {best.name} ({best.size_gb:.1f} GB download)." if best else
                   "\n\nThis PC has little memory to spare for local models; you can still browse them later."))
    if best:
        dl = QPushButton(f"Download {best.id}")
        dl.clicked.connect(lambda: __import__("aiws.desktop", fromlist=["open_terminal"]).open_terminal(
            ["aiws", "models", "pull", best.id], title="AIWS Models", app_id="aiws-welcome-model"))
        v.addWidget(dl)
    v.addStretch(1)
    wiz.addPage(p)

    p, v = page("AI Hands",
                "With AI Hands on, your agents can see the screen and use the mouse, keyboard and browser for you. "
                "While they do, a notification says so; Meta+Ctrl+Esc stops them at once, and every action is "
                "logged (Control Center > AI Hands).")
    hands = QCheckBox("Allow AI agents to use my desktop")
    hands.setChecked(bool(settings.get("hands.enabled", True)))
    v.addWidget(hands)
    again = QCheckBox("Show this tour at the next login too")
    again.setChecked(False)
    v.addStretch(1)
    v.addWidget(again)
    wiz.addPage(p)

    rc = wiz.exec()
    if rc:
        settings.set("hands.enabled", hands.isChecked())
        b = grp.checkedButton()
        if b and b.property("aid") != cur:
            agents.set_default(b.property("aid"))
    if not (rc and again.isChecked()):
        DONE.parent.mkdir(parents=True, exist_ok=True)
        DONE.touch()
    return 0

"""AIWS Control Center: the settings app for every AIWS feature.

PySide6 Widgets with the Fusion style and a fixed dark openSUSE theme, so it
looks the same on KDE, GNOME, Hyprland, Sway, XFCE and LXQt. Every change is
written immediately through :mod:`aiws.settings`. Anything slow (subprocess,
network, Ollama, the root helper) runs in a worker thread; long installs and
updates open in a terminal window so their output stays visible.
"""
from __future__ import annotations

import getpass
import math
import os
import re
import shlex
import shutil
import json
import subprocess
import sys
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import (QByteArray, QEasingCurve, QKeyCombination, QMetaObject, QObject, QPointF, QRectF,
                            QRunnable, QSettings, QSize, Qt, QThread, QThreadPool, QTimer, QUrl,
                            QVariantAnimation, Signal, Slot)
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontDatabase, QGuiApplication, QIcon, QImage,
                           QKeySequence, QLinearGradient, QPainter, QPainterPath, QPalette, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QApplication, QCheckBox, QComboBox,
                               QColorDialog, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFrame,
                               QGraphicsDropShadowEffect,
                               QGridLayout, QHBoxLayout, QHeaderView, QKeySequenceEdit, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea, QSizePolicy,
                               QSlider, QSpinBox, QStackedWidget, QStyleFactory, QTableWidget,
                               QTableWidgetItem, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import __version__, agents, desktop, hw, models, paths, security, update, util
from .. import settings as cfg

try:  # psutil is a hard dependency of the package, but never crash without it
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

APP_ID = "aiws-control-center"
# Inside AIWS Retro the Control Center is one more phosphor window (retro_qss below)
RETRO = os.environ.get("AIWS_DESKTOP") == "retro"

# ---- palette ------------------------------------------------------------------
BG = "#0f1419"
SIDEBAR = "#0b0f13"
SURFACE = "#161b22"
SURFACE2 = "#1c232c"
INPUT = "#0d1117"
BORDER = "#252c35"
BORDER2 = "#30363d"
TEXT = "#e6edf3"
MUTED = "#8b949e"
DIM = "#6e7681"
GREEN = "#73ba25"
GREEN_HI = "#8fd14f"
TEAL = "#35b9ab"
YELLOW = "#e3b341"
RED = "#f85149"
BLUE = "#58a6ff"
VIOLET = "#bc8cff"

QSS = f"""
* {{ outline: 0; }}
QMainWindow, QDialog {{ background: {BG}; }}
QToolTip {{ background: {SURFACE2}; color: {TEXT}; border: 1px solid {BORDER2};
           padding: 6px 8px; border-radius: 6px; }}
QFrame#sidebar {{ background: {SIDEBAR}; border: none; border-right: 1px solid {BORDER}; }}
QLabel#brand {{ font-size: 12pt; font-weight: 700; color: {TEXT}; }}
QLabel#brandSub {{ color: {MUTED}; font-size: 9pt; }}
QLabel#sideFoot {{ color: {DIM}; font-size: 8.5pt; }}
QListWidget#nav {{ background: transparent; border: none; padding: 2px 12px; }}
QListWidget#nav::item {{ color: #c9d1d9; padding: 9px 10px; margin: 2px 0; border-radius: 8px; border: none; }}
QListWidget#nav::item:hover {{ background: rgba(255,255,255,0.045); }}
QListWidget#nav::item:selected {{ background: rgba(115,186,37,0.16); color: {GREEN_HI}; font-weight: 600; }}
QScrollArea {{ background: transparent; border: none; }}
QWidget#pageBody, QWidget#qt_scrollarea_viewport {{ background: transparent; }}
QLabel#pageTitle {{ font-size: 18pt; font-weight: 700; color: {TEXT}; }}
QLabel#pageSub {{ color: {MUTED}; font-size: 10pt; }}
QFrame#card {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px; }}
QFrame#hero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #17231a, stop:1 {SURFACE});
              border: 1px solid #2c3f25; border-radius: 8px; }}
QFrame#warnBox {{ background: rgba(227,179,65,0.08); border: 1px solid rgba(227,179,65,0.35); border-radius: 8px; }}
QFrame#infoBox {{ background: rgba(53,185,171,0.07); border: 1px solid rgba(53,185,171,0.30); border-radius: 8px; }}
QLabel#cardTitle {{ font-size: 11.5pt; font-weight: 600; color: {TEXT}; }}
QLabel#cardSub, QLabel#muted {{ color: {MUTED}; }}
QLabel#small {{ color: {MUTED}; font-size: 9pt; }}
QLabel#rowTitle {{ font-weight: 600; color: {TEXT}; }}
QLabel#rowDesc {{ color: {MUTED}; font-size: 9pt; }}
QLabel#tileCaption {{ color: {MUTED}; font-size: 8.5pt; font-weight: 600; letter-spacing: 1px; }}
QLabel#tileValue {{ color: {TEXT}; font-size: 14pt; font-weight: 700; }}
QLabel#tileSub {{ color: {MUTED}; font-size: 9pt; }}
QLabel#kvKey {{ color: {MUTED}; }}
QLabel#kvVal {{ color: {TEXT}; font-weight: 600; }}
QLabel#mono {{ font-family: monospace; color: {TEXT}; }}
QLabel#bigTitle {{ font-size: 22pt; font-weight: 800; color: {TEXT}; }}
QFrame#sep {{ background: {BORDER}; border: none; min-height: 1px; max-height: 1px; }}
QFrame#vsep {{ background: {BORDER}; border: none; min-width: 1px; max-width: 1px; }}
QLabel[badge] {{ border-radius: 10px; padding: 2px 10px; font-size: 9pt; font-weight: 600; }}
QLabel[badge="ok"] {{ background: rgba(115,186,37,0.16); color: {GREEN_HI}; }}
QLabel[badge="info"] {{ background: rgba(53,185,171,0.16); color: #5fd3c6; }}
QLabel[badge="warn"] {{ background: rgba(227,179,65,0.15); color: {YELLOW}; }}
QLabel[badge="bad"] {{ background: rgba(248,81,73,0.15); color: #ff7b72; }}
QLabel[badge="muted"] {{ background: rgba(139,148,158,0.14); color: {MUTED}; }}
QPushButton {{ background: #21262d; border: 1px solid {BORDER2}; border-radius: 6px; padding: 7px 14px;
              color: {TEXT}; min-height: 18px; }}
QPushButton:hover {{ background: #2a3038; border-color: #3d444d; }}
QPushButton:pressed {{ background: #1a1f25; }}
QPushButton:focus {{ border-color: {GREEN}; }}
QPushButton:disabled {{ color: #4f5863; background: #181d23; border-color: #232931; }}
QPushButton[kind="primary"] {{ background: {GREEN}; border-color: {GREEN}; color: #0b1206; font-weight: 600; }}
QPushButton[kind="primary"]:hover {{ background: #84cc38; border-color: #84cc38; }}
QPushButton[kind="primary"]:pressed {{ background: #64a320; }}
QPushButton[kind="primary"]:disabled {{ background: #26321c; border-color: #26321c; color: #5f6e50; }}
QPushButton[kind="danger"] {{ color: #ff7b72; }}
QPushButton[kind="danger"]:hover {{ background: rgba(248,81,73,0.12); border-color: {RED}; }}
QPushButton[kind="danger"]:disabled {{ color: #4f5863; }}
QPushButton[kind="link"] {{ background: transparent; border: none; color: {TEAL}; padding: 4px 2px; }}
QPushButton[kind="link"]:hover {{ color: #5fd3c6; text-decoration: underline; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {INPUT}; border: 1px solid {BORDER2};
    border-radius: 6px; padding: 6px 10px; color: {TEXT}; selection-background-color: rgba(115,186,37,0.35);
    min-height: 18px; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {GREEN}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: #4f5863; border-color: #232931; }}
QComboBox {{ padding-right: 26px; }}
QComboBox::drop-down {{ border: none; width: 26px; subcontrol-origin: padding; subcontrol-position: center right; }}
QComboBox QAbstractItemView {{ background: {SURFACE2}; border: 1px solid {BORDER2}; color: {TEXT};
    selection-background-color: rgba(115,186,37,0.22); selection-color: {TEXT}; padding: 4px; outline: 0; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{
    width: 18px; border: none; background: transparent; }}
QTableWidget, QTreeWidget, QPlainTextEdit {{ background: {INPUT}; border: 1px solid {BORDER}; border-radius: 8px;
    gridline-color: transparent; color: {TEXT}; selection-background-color: rgba(115,186,37,0.20);
    selection-color: {TEXT}; alternate-background-color: #11161d; show-decoration-selected: 1; }}
QPlainTextEdit {{ padding: 6px; }}
QPlainTextEdit:focus {{ border-color: {GREEN}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; border-bottom: 1px solid {BORDER};
    padding: 8px 10px; font-weight: 600; font-size: 9pt; }}
QHeaderView::section:first {{ border-top-left-radius: 8px; }}
QHeaderView::section:last {{ border-top-right-radius: 8px; }}
QTableView::item, QTreeView::item {{ padding: 3px 8px; border: none; }}
QTableView::item:selected, QTreeView::item:selected {{ background: #1f2d17; color: {TEXT}; }}
QTreeView::item:hover, QTableView::item:hover {{ background: rgba(255,255,255,0.03); }}
QTableCornerButton::section {{ background: {SURFACE}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 3px 2px 3px 0; }}
QScrollBar::handle:vertical {{ background: #2f3640; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: #3d4550; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0 3px 2px 3px; }}
QScrollBar::handle:horizontal {{ background: #2f3640; border-radius: 4px; min-width: 32px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QProgressBar {{ background: {INPUT}; border: 1px solid {BORDER}; border-radius: 6px; min-height: 14px;
    max-height: 14px; text-align: center; color: {TEXT}; font-size: 8.5pt; }}
QProgressBar::chunk {{ border-radius: 5px; background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
    stop:0 {GREEN}, stop:1 {TEAL}); }}
QSlider::groove:horizontal {{ height: 6px; background: #252c35; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {GREEN}, stop:1 {TEAL});
    border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #ffffff; width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; }}
QSlider::handle:horizontal:hover {{ background: {GREEN_HI}; }}
QStatusBar {{ background: {SIDEBAR}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 0 8px; }}
QCheckBox {{ spacing: 8px; color: {TEXT}; }}
QMessageBox QLabel {{ color: {TEXT}; }}
QMenu {{ background: {SURFACE2}; border: 1px solid {BORDER2}; padding: 4px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 4px; }}
QMenu::item:selected {{ background: rgba(115,186,37,0.22); }}
"""


# ---- small helpers ------------------------------------------------------------

def aiws_cmd(*args: str) -> list[str]:
    """argv for the aiws CLI, also during development when it is not on PATH."""
    return util.aiws_argv(*args)


def hold(argv: list[str]) -> list[str]:
    """Wrap a command so its terminal stays open to show the result."""
    script = (f"{shlex.join(argv)}; rc=$?; echo; "
              "if [ $rc -eq 0 ]; then printf '\\033[38;2;115;186;37m✔ Done.\\033[0m'; "
              "else printf '\\033[31m✗ Finished with errors (exit %s).\\033[0m' $rc; fi; "
              "printf '  \\033[2mPress Enter to close this window.\\033[0m'; read -r _; exit $rc")
    return ["bash", "-c", script]


def short_cpu(name: str) -> str:
    s = re.sub(r"\((R|TM|tm|r)\)", "", name)
    s = re.sub(r"\s+(CPU\s+)?@.*$", "", s)
    s = re.sub(r"\s+\d+-Core Processor$", "", s)
    s = re.sub(r"\s+(CPU|Processor)$", "", s)
    return re.sub(r"\s{2,}", " ", s).strip()


def short_gpu(name: str) -> str:
    br = re.findall(r"\[([^\]]+)\]", name)
    if br and br[-1] not in ("AMD/ATI",):
        return br[-1]
    return re.sub(r"\s*Corporation|\s*Inc\.|,", "", name).strip()


def human_rate(n: float) -> str:
    return util.human_bytes(max(0.0, n)) + "/s"


def tilde(p: Path | str) -> str:
    s, home = str(p), str(Path.home())
    return "~" + s[len(home):] if s == home or s.startswith(home + "/") else s


def gib(n: float) -> str:
    return f"{n / 2**30:.1f} GiB"


DE_NAMES = {"kde": "KDE Plasma", "gnome": "GNOME", "hyprland": "Hyprland", "sway": "Sway (openSUSEway)",
            "xfce": "Xfce", "lxqt": "LXQt", "icewm": "IceWM", "other": "Other / not detected"}
ACCEL_NAMES = {"cuda": "NVIDIA CUDA", "rocm": "AMD ROCm", "arc": "Intel Arc", "cpu": "CPU only"}
KIND_NAMES = {"chat": "Chat", "code": "Code", "reason": "Reasoning", "vision": "Vision", "embed": "Embedding"}
FIT_INFO = {"fits": ("Fits", GREEN), "slow": ("Fits · slow on CPU", TEAL), "tight": ("Tight", YELLOW),
            "too-big": ("Too big", RED), "needs-gpu": ("Needs GPU", DIM)}


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def set_badge(label: QLabel, text: str, kind: str) -> None:
    label.setText(text)
    label.setProperty("badge", kind)
    repolish(label)


def badge(text: str = "", kind: str = "muted") -> QLabel:
    lb = QLabel()
    lb.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    set_badge(lb, text, kind)
    return lb


def label(text: str = "", name: str | None = None, wrap: bool = False, rich: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    if wrap:
        lb.setWordWrap(True)
    if rich:
        lb.setTextFormat(Qt.TextFormat.RichText)
        lb.setOpenExternalLinks(True)
    else:
        lb.setTextFormat(Qt.TextFormat.PlainText)
    return lb


def sep() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    return f


def dot_pixmap(color: str, d: int = 10) -> QPixmap:
    pm = QPixmap(d * 2, d * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(1, 1, d - 2, d - 2))
    p.end()
    return pm


# ---- icons: theme icons tinted to one colour, glyph fallback -------------------

def _tinted(pm: QPixmap, color: QColor) -> QPixmap:
    out = QPixmap(pm.size())
    out.setDevicePixelRatio(pm.devicePixelRatio())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, pm)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(QRectF(0, 0, out.width(), out.height()), color)
    p.end()
    return out


def _glyph(ch: str, size: int, color: QColor) -> QPixmap:
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    f = QFont()
    f.setPixelSize(max(6, int(size * 0.85)))
    f.setBold(True)
    p.setFont(f)
    p.setPen(color)
    p.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, ch)
    p.end()
    return pm


def _base_pixmap(names: tuple[str, ...], glyph: str, size: int) -> tuple[QPixmap, bool]:
    for n in names:
        if QIcon.hasThemeIcon(n):
            pm = QIcon.fromTheme(n).pixmap(QSize(size, size), 2.0)
            if not pm.isNull():
                return pm, True
    return QPixmap(), False


def make_icon(names: tuple[str, ...] | str, glyph: str, color: str = "#aeb6bf", size: int = 20,
              selected: str | None = None) -> QIcon:
    if isinstance(names, str):
        names = (names,)
    base, ok = _base_pixmap(names, glyph, size)

    def pm(c: str) -> QPixmap:
        return _tinted(base, QColor(c)) if ok else _glyph(glyph, size, QColor(c))

    ic = QIcon()
    ic.addPixmap(pm(color), QIcon.Mode.Normal)
    ic.addPixmap(pm(color), QIcon.Mode.Active)
    ic.addPixmap(pm(selected or color), QIcon.Mode.Selected)
    ic.addPixmap(pm("#4b535d"), QIcon.Mode.Disabled)
    return ic


def retro_logo(size: int = 64) -> QPixmap:
    """AIWS Retro: the AIWS icon of the retro set ("AI" in a square, phosphor line strokes)."""
    from .. import retro_art
    svg = retro_art.APP_ICONS["aiws"].replace(retro_art.ICON_DEFAULT, _retro_ui()["ui"]["fg"])
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:  # pragma: no cover - QtSvg is part of PySide6
        return QPixmap()
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def app_logo(size: int = 64) -> QPixmap:
    """Geeko-green rounded tile with a small chameleon-eye spark."""
    if RETRO:
        pm = retro_logo(size)
        if not pm.isNull():
            return pm
    pm = QPixmap(size * 2, size * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r = QRectF(0, 0, size, size)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(GREEN))
    g.setColorAt(1, QColor(TEAL))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, size * 0.24, size * 0.24)
    f = QFont()
    f.setPixelSize(int(size * 0.42))
    f.setWeight(QFont.Weight.Black)
    p.setFont(f)
    p.setPen(QColor("#0b1206"))
    p.drawText(r.adjusted(0, -size * 0.02, 0, 0), Qt.AlignmentFlag.AlignCenter, "AI")
    p.setBrush(QColor("#ffffff"))
    p.drawEllipse(QPointF(size * 0.80, size * 0.21), size * 0.075, size * 0.075)
    p.end()
    return pm


def _write_assets() -> dict[str, str]:
    """Small PNGs the stylesheet needs (combo/spin arrows, check mark)."""
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(tempfile.gettempdir(), f"aiws-{os.getuid()}")
    d = Path(base) / "aiws-control-center"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        d = Path(tempfile.mkdtemp(prefix="aiws-cc-"))
    out = {}

    def draw(name: str, pts: list[tuple[float, float]], color: str, width: float = 1.8) -> None:
        pm = QPixmap(48, 48)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), width * 4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        path = QPainterPath(QPointF(pts[0][0] * 4, pts[0][1] * 4))
        for x, y in pts[1:]:
            path.lineTo(x * 4, y * 4)
        p.drawPath(path)
        p.end()
        f = d / f"{name}.png"
        pm.save(str(f), "PNG")
        out[name] = f.as_posix()

    draw("down", [(3, 4.5), (6, 7.5), (9, 4.5)], MUTED)
    draw("up", [(3, 7.5), (6, 4.5), (9, 7.5)], MUTED)
    draw("down_dis", [(3, 4.5), (6, 7.5), (9, 4.5)], "#3d444d")
    draw("check", [(2.6, 6.2), (5, 8.6), (9.6, 3.6)], "#0b1206", 2.0)
    return out


def asset_qss() -> str:
    a = _write_assets()
    return f"""
QComboBox::down-arrow {{ image: url("{a['down']}"); width: 12px; height: 12px; }}
QComboBox::down-arrow:disabled {{ image: url("{a['down_dis']}"); }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{a['up']}"); width: 10px; height: 10px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{a['down']}"); width: 10px; height: 10px; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #3d444d; background: {INPUT}; }}
QCheckBox::indicator:hover {{ border-color: {GREEN}; }}
QCheckBox::indicator:checked {{ background: {GREEN}; border-color: {GREEN}; image: url("{a['check']}"); }}
"""


def ensure_icon_theme() -> None:
    # Tiling WMs without a Qt platform theme leave the search path empty.
    dirs = [Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "icons", Path.home() / ".icons"]
    dirs += [Path(d) / "icons" for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    cur = QIcon.themeSearchPaths()
    extra = [str(d) for d in dirs if d.is_dir() and str(d) not in cur]
    if extra:
        QIcon.setThemeSearchPaths(cur + extra)
    if QIcon.themeName() and QIcon.themeName() != "hicolor":
        return
    for base in [Path.home() / ".local/share/icons", Path("/usr/share/icons")]:
        for t in ("breeze-dark", "Adwaita", "breeze"):
            if (base / t).is_dir():
                QIcon.setThemeName(t)
                return


# ---- background jobs ----------------------------------------------------------

class _JobSignals(QObject):
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(object)
    finished = Signal()


class Job(QRunnable):
    """Run ``fn`` on the thread pool; results come back on the GUI thread."""

    def __init__(self, fn: Callable, args: tuple, kwargs: dict, with_emit: bool):
        super().__init__()
        self.fn, self.args, self.kwargs, self.with_emit = fn, args, kwargs, with_emit
        self.signals = _JobSignals()
        self.setAutoDelete(False)

    def run(self) -> None:  # worker thread
        try:
            if self.with_emit:
                res = self.fn(self.signals.progress.emit, *self.args, **self.kwargs)
            else:
                res = self.fn(*self.args, **self.kwargs)
        except SystemExit as e:  # util.die()
            code = e.code
            self.signals.failed.emit(code if isinstance(code, str) else f"the command failed (exit {code})")
        except BaseException as e:  # noqa: BLE001 - everything must reach the GUI
            self.signals.failed.emit(str(e) or type(e).__name__)
        else:
            self.signals.done.emit(res)
        finally:
            self.signals.finished.emit()


class Runner(QObject):
    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(6)
        self.live: set[Job] = set()

    def run(self, fn: Callable, *args, done: Callable | None = None, error: Callable | None = None,
            progress: Callable | None = None, **kwargs) -> Job:
        job = Job(fn, args, kwargs, with_emit=progress is not None)
        if done:
            job.signals.done.connect(done)
        if error:
            job.signals.failed.connect(error)
        if progress:
            job.signals.progress.connect(progress)
        job.signals.finished.connect(lambda: self.live.discard(job))
        self.live.add(job)
        self.pool.start(job)
        return job

    def busy(self) -> bool:
        return bool(self.live)


# ---- custom widgets -----------------------------------------------------------

class ToggleSwitch(QAbstractButton):
    """An animated on/off switch (checkable button)."""

    def __init__(self, checked: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._pos = 1.0 if checked else 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_pos)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return QSize(46, 26)

    def set_quiet(self, on: bool) -> None:
        """Change state without emitting signals or animating."""
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._anim.stop()
        self._pos = 1.0 if on else 0.0
        self.update()

    def _set_pos(self, v) -> None:
        self._pos = float(v)
        self.update()

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = max(16.0, min(self.height() - 2.0, (self.width() - 2.0) / 1.84))
        w = h * 1.84
        r = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        off, on = QColor("#39414b"), QColor(GREEN)
        t = self._pos
        track = QColor(int(off.red() + (on.red() - off.red()) * t), int(off.green() + (on.green() - off.green()) * t),
                       int(off.blue() + (on.blue() - off.blue()) * t))
        if not self.isEnabled():
            track.setAlpha(80)
        if self.hasFocus():
            p.setPen(QPen(QColor(GREEN_HI if self.isChecked() else "#6e7681"), 1.2))
        else:
            p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, h / 2, h / 2)
        m = h / 8
        d = h - 2 * m
        x = r.left() + m + t * (w - d - 2 * m)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 50))
        p.drawEllipse(QRectF(x, r.top() + m + 1, d, d))
        p.setBrush(QColor("#ffffff") if self.isEnabled() else QColor("#6e7681"))
        p.drawEllipse(QRectF(x, r.top() + m, d, d))
        p.end()

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)


class AreaGraph(QWidget):
    """Smooth, scrolling area graph painted with QPainter (no QtCharts)."""

    def __init__(self, title: str, color: str, color2: str | None = None, *, fixed_max: float | None = 100.0,
                 floor: float = 1.0, capacity: int = 60, scale_fmt: Callable[[float], str] | None = None):
        super().__init__()
        self.title, self.color, self.color2 = title, QColor(color), QColor(color2) if color2 else None
        self.fixed_max, self.floor, self.capacity = fixed_max, floor, capacity
        self.scale_fmt = scale_fmt or (lambda v: f"{v:.0f}%")
        self.a: deque[float] = deque(maxlen=capacity + 2)
        self.b: deque[float] = deque(maxlen=capacity + 2)
        self.value_text = "—"
        self.legend: list[tuple[QColor, str]] = []
        self.sub = ""
        self.message = "Collecting samples…"
        self.t_push = 0.0
        self.interval = 1.0
        self._vmax = fixed_max or floor
        self.setMinimumHeight(176)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def push(self, a: float, b: float | None = None, *, value: str = "", sub: str = "",
             legend: list[tuple[str, str]] | None = None) -> None:
        now = time.monotonic()
        if self.t_push:
            self.interval = min(5.0, max(0.25, now - self.t_push))
        self.t_push = now
        self.a.append(max(0.0, float(a)))
        if b is not None:
            self.b.append(max(0.0, float(b)))
        self.value_text, self.sub, self.message = value, sub, ""
        self.legend = [(QColor(c), t) for c, t in (legend or [])]
        if self.fixed_max is None:
            peak = max(list(self.a) + list(self.b) + [0.0])
            target = max(self.floor, 2 ** math.ceil(math.log2(peak * 1.15))) if peak > 0 else self.floor
            self._vmax = target if target >= self._vmax else max(target, self._vmax * 0.8)
        self.update()

    def set_message(self, msg: str, value: str = "—", sub: str = "") -> None:
        self.message, self.value_text, self.sub = msg, value, sub
        self.a.clear()
        self.b.clear()
        self.update()

    def _path(self, vals: list[float], plot: QRectF, vmax: float, offset: float) -> tuple[QPainterPath, QPainterPath]:
        step = plot.width() / max(1, self.capacity - 1)
        n = len(vals)
        pts = [QPointF(plot.right() - (n - 1 - i) * step + offset,
                       plot.bottom() - min(v / vmax, 1.0) * (plot.height() - 2)) for i, v in enumerate(vals)]
        line = QPainterPath(pts[0])
        if n > 1:
            line.lineTo((pts[0] + pts[1]) / 2)
            for i in range(1, n - 1):
                line.quadTo(pts[i], (pts[i] + pts[i + 1]) / 2)
            line.lineTo(pts[-1])
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), plot.bottom())
        area.lineTo(pts[0].x(), plot.bottom())
        area.closeSubpath()
        return line, area

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(QColor(BORDER), 1))
        p.setBrush(QColor(SURFACE))
        p.drawRoundedRect(r, 8, 8)

        base = QFont(self.font())
        tf = QFont(base)
        tf.setPointSizeF(8.5)
        tf.setBold(True)
        tf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        p.setFont(tf)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(16, 12, r.width() - 32, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self.title.upper())
        vf = QFont(base)
        vf.setPointSizeF(15)
        vf.setBold(True)
        p.setFont(vf)
        p.setPen(self.color if self.value_text not in ("—", "") else QColor(DIM))
        p.drawText(QRectF(16, 8, r.width() - 32, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   self.value_text)
        sf = QFont(base)
        sf.setPointSizeF(9)
        p.setFont(sf)
        fm = p.fontMetrics()
        x = 16.0
        y = 36.0
        for c, t in self.legend:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawEllipse(QRectF(x, y + 5, 8, 8))
            x += 13
            p.setPen(QColor("#c9d1d9"))
            p.drawText(QRectF(x, y, 400, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, t)
            x += fm.horizontalAdvance(t) + 16
        if self.sub:
            p.setPen(QColor(MUTED))
            avail = r.width() - x - 16
            p.drawText(QRectF(x, y, avail, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(self.sub, Qt.TextElideMode.ElideRight, int(avail)))

        plot = QRectF(16, 64, r.width() - 32, r.height() - 64 - 14)
        if plot.height() < 20:
            p.end()
            return
        # grid
        grid = QPen(QColor(255, 255, 255, 22), 1, Qt.PenStyle.DashLine)
        p.setPen(grid)
        for i in range(5):
            yy = plot.top() + plot.height() * i / 4
            p.drawLine(QPointF(plot.left(), yy), QPointF(plot.right(), yy))
        vmax = self.fixed_max or self._vmax
        sf2 = QFont(base)
        sf2.setPointSizeF(7.5)
        p.setFont(sf2)
        p.setPen(QColor(DIM))
        p.drawText(QRectF(plot.left() + 4, plot.top() + 2, 200, 14), Qt.AlignmentFlag.AlignLeft,
                   self.scale_fmt(vmax))

        if self.message or len(self.a) < 2:
            p.setFont(sf)
            p.setPen(QColor(DIM))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter, self.message or "Collecting samples…")
            p.end()
            return

        frac = min(1.0, max(0.0, (time.monotonic() - self.t_push) / self.interval))
        step = plot.width() / max(1, self.capacity - 1)
        offset = (1.0 - frac) * step
        p.save()
        p.setClipRect(plot.adjusted(0, -3, 0, 1))
        series = [(list(self.a), self.color, 110)]
        if self.color2 is not None and len(self.b) >= 2:
            series.append((list(self.b), self.color2, 70))
        for vals, color, alpha in series:
            line, area = self._path(vals, plot, vmax, offset)
            grad = QLinearGradient(0, plot.top(), 0, plot.bottom())
            c0, c1 = QColor(color), QColor(color)
            c0.setAlpha(alpha)
            c1.setAlpha(0)
            grad.setColorAt(0, c0)
            grad.setColorAt(1, c1)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawPath(area)
            pen = QPen(color, 2.0)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(line)
        p.restore()
        p.end()


# ---- layout building blocks ---------------------------------------------------

def card(title: str | None = None, subtitle: str | None = None, *, name: str = "card",
         spacing: int = 12) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(spacing)
    if title:
        t = label(title, "cardTitle")
        if RETRO:
            glow(t, radius=12)
        lay.addWidget(t)
    if subtitle:
        s = label(subtitle, "cardSub", wrap=True)
        lay.addWidget(s)
        lay.addSpacing(2)
    return f, lay


def button(text: str, slot: Callable | None = None, *, kind: str | None = None, icon: QIcon | None = None,
           tip: str | None = None) -> QPushButton:
    b = QPushButton(text)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if kind:
        b.setProperty("kind", kind)
        if RETRO and kind == "primary":
            glow(b, radius=18)
    if icon:
        b.setIcon(icon)
        b.setIconSize(QSize(16, 16))
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(lambda _=False: slot())
    return b


def setting_row(title: str, desc: str, control: QWidget) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 4, 0, 4)
    h.setSpacing(18)
    v = QVBoxLayout()
    v.setSpacing(3)
    v.addWidget(label(title, "rowTitle", wrap=True))
    if desc:
        v.addWidget(label(desc, "rowDesc", wrap=True))
    h.addLayout(v, 1)
    h.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
    return w


def kv_grid(rows: list[tuple[str, QWidget]]) -> QGridLayout:
    g = QGridLayout()
    g.setHorizontalSpacing(18)
    g.setVerticalSpacing(10)
    for i, (k, w) in enumerate(rows):
        g.addWidget(label(k, "kvKey"), i, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if w.property("badge") is not None:
            g.addWidget(w, i, 1, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        else:
            g.addWidget(w, i, 1)
    g.setColumnStretch(1, 1)
    return g


def hbox(*widgets, spacing: int = 8, stretch_end: bool = True) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    for w in widgets:
        if w is None:
            h.addStretch(1)
        elif isinstance(w, QWidget):
            h.addWidget(w)
        else:
            h.addLayout(w)
    if stretch_end:
        h.addStretch(1)
    return h


def save_setting(key: str, value: Any, win: "ControlCenter | None" = None) -> bool:
    try:
        cfg.set(key, value)
    except OSError as e:
        if win:
            win.error("Could not save the setting", f"{key}: {e}")
        return False
    if win:
        win.toast(f"Saved  {key} = {value!r}")
    return True


# ---- pages --------------------------------------------------------------------

class Page(QWidget):
    title = ""
    subtitle = ""

    def __init__(self, win: "ControlCenter"):
        super().__init__()
        self.win = win
        self.last_refresh = 0.0
        self._gen = 0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        body.setObjectName("pageBody")
        self.lay = QVBoxLayout(body)
        self.lay.setContentsMargins(32, 26, 32, 28)
        self.lay.setSpacing(16)
        head = QHBoxLayout()
        head.setSpacing(16)
        tv = QVBoxLayout()
        tv.setSpacing(4)
        title = label(self.title, "pageTitle")
        if RETRO:
            glow(title)
        tv.addWidget(title)
        if self.subtitle:
            tv.addWidget(label(self.subtitle, "pageSub", wrap=True))
        head.addLayout(tv, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        head.addLayout(self.actions)
        self.lay.addLayout(head)
        self.lay.addSpacing(4)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setWidget(body)
        sa.viewport().setAutoFillBackground(False)
        outer.addWidget(sa)
        self.scroll = sa

    def new_gen(self) -> int:
        self._gen += 1
        return self._gen

    def refresh(self) -> None:
        self.last_refresh = time.monotonic()

    def on_shown(self) -> None:
        if time.monotonic() - self.last_refresh > 5:
            self.refresh()


class Power:
    """power-profiles-daemon through powerprofilesctl. Call only from a worker."""
    PROFILES = [("performance", "Max"), ("balanced", "Balanced"), ("power-saver", "Eco")]
    NAMES = {"performance": "Max performance", "balanced": "Balanced", "power-saver": "Eco"}

    @staticmethod
    def available() -> bool:
        return shutil.which("powerprofilesctl") is not None

    @staticmethod
    def get() -> str:
        return util.capture(["powerprofilesctl", "get"], timeout=5).strip()

    @staticmethod
    def profiles() -> list[str]:
        out = util.capture(["powerprofilesctl", "list"], timeout=5)
        return re.findall(r"^[ *]*([a-z][\w-]*):\s*$", out, re.M)

    @staticmethod
    def set(profile: str) -> str:
        r = subprocess.run(["powerprofilesctl", "set", profile], capture_output=True, text=True, timeout=20)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip() or f"powerprofilesctl exited with {r.returncode}")
        return Power.get()

    @classmethod
    def state(cls) -> dict | None:
        if not cls.available():
            return None
        return {"current": cls.get(), "profiles": cls.profiles()}


# 1 ---- Overview ----------------------------------------------------------------

class StatTile(QFrame):
    def __init__(self, caption: str, icon: QIcon):
        super().__init__()
        self.setObjectName("card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(6)
        top = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon.pixmap(QSize(18, 18)))
        top.addWidget(ic)
        top.addWidget(label(caption.upper(), "tileCaption"))
        top.addStretch(1)
        lay.addLayout(top)
        self.value = label("…", "tileValue", wrap=True)
        self.sub = label("", "tileSub", wrap=True)
        lay.addWidget(self.value)
        lay.addWidget(self.sub)
        lay.addStretch(1)

    def set(self, value: str, sub: str, tip: str = "") -> None:
        self.value.setText(value)
        self.value.setToolTip(tip or value)
        self.sub.setText(sub)


class OverviewPage(Page):
    title = "Overview"
    subtitle = "Your AI workstation at a glance."

    def __init__(self, win):
        super().__init__(win)
        tiles = QHBoxLayout()
        tiles.setSpacing(14)
        self.t_cpu = StatTile("Processor", make_icon(("cpu-symbolic", "computer-symbolic"), "▣", TEAL))
        self.t_ram = StatTile("Memory", make_icon(("memory-symbolic", "media-flash-symbolic"), "▤", TEAL))
        self.t_gpu = StatTile("Graphics", make_icon(("video-display-symbolic", "display-symbolic"), "▭", TEAL))
        self.t_bud = StatTile("Model budget", make_icon(("applications-science-symbolic",), "◆", TEAL))
        for t in (self.t_cpu, self.t_ram, self.t_gpu, self.t_bud):
            tiles.addWidget(t, 1)
        self.lay.addLayout(tiles)

        row = QHBoxLayout()
        row.setSpacing(14)
        c1, l1 = card("AI setup", "Agents and local models on this PC.")
        self.v_agent = label("…", "kvVal")
        self.v_agents = label("…", "kvVal")
        self.v_ollama = badge("…")
        self.v_models = label("…", "kvVal")
        self.v_best = label("…", "kvVal")
        self.v_strata = badge("…")
        l1.addLayout(kv_grid([("Default agent", self.v_agent), ("Installed agents", self.v_agents),
                              ("Ollama", self.v_ollama), ("Local models", self.v_models),
                              ("Best model for this PC", self.v_best), ("Strata GPU engine", self.v_strata)]))
        l1.addStretch(1)
        c2, l2 = card()
        self.v_power = badge("")
        self.v_power.hide()
        self.v_nopass = badge("Passwordless", "warn")
        self.v_nopass.setToolTip("No sudo or admin password prompts. Change it on the Account & Security page.")
        self.v_nopass.hide()
        l2.addLayout(hbox(label("Account & desktop", "cardTitle"), None, self.v_power, self.v_nopass,
                          stretch_end=False))
        l2.addWidget(label("How this session is set up.", "cardSub", wrap=True))
        l2.addSpacing(2)
        self.v_mode = badge("…")
        self.v_user = label("…", "kvVal")
        self.v_login = label("…", "kvVal")
        self.v_de = label("…", "kvVal")
        self.v_term = label("…", "kvVal")
        self.v_accel = label("…", "kvVal")
        l2.addLayout(kv_grid([("User", self.v_user), ("Account mode", self.v_mode), ("Automatic login", self.v_login),
                              ("Desktop", self.v_de), ("Terminal", self.v_term), ("Inference", self.v_accel)]))
        l2.addStretch(1)
        row.addWidget(c1, 1)
        row.addWidget(c2, 1)
        self.lay.addLayout(row)

        c3, l3 = card("Quick actions")
        self.b_agent = button("Open default agent", self.open_agent, kind="primary",
                              icon=make_icon(("utilities-terminal-symbolic",), "❯", "#0b1206"))
        b_mon = button("Open monitor", lambda: win.terminal(aiws_cmd("monitor"), title="AIWS monitor",
                                                            app_id="aiws-monitor", keep=False),
                       icon=make_icon(("utilities-system-monitor-symbolic", "view-statistics-symbolic",
                                       "office-chart-area-symbolic"), "∿", TEXT))
        b_upd = button("Update everything", lambda: win.terminal(aiws_cmd("update"), title="AIWS update"),
                       icon=make_icon(("system-software-update-symbolic", "view-refresh-symbolic"), "↻", TEXT))
        b_models = button("Browse local models", lambda: win.goto("models"),
                          icon=make_icon(("applications-science-symbolic",), "◆", TEXT))
        l3.addLayout(hbox(self.b_agent, b_mon, b_upd, b_models))
        self.lay.addWidget(c3)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            m = hw.machine()
            st = security.status()
            cat = agents.catalog()
            inst = [a for a in cat if a.installed]
            d = agents.default_id()
            dag = next((a for a in cat if a.id == d), None)
            up = models.ollama_up()
            return dict(m=m, st=st, inst=inst, default=dag, d_installed=bool(dag and dag.installed),
                        o_inst=models.ollama_installed(), up=up, ver=models.ollama_version() if up else "",
                        n_models=len(models.installed()) if up else 0, best=models.best_for_machine(),
                        term=desktop.terminal(), de=desktop.current(), strata=models.strata_bin(),
                        power=Power.get() if Power.available() else "")

        self.win.runner.run(work, done=lambda r: gen == self._gen and self._fill(r),
                            error=lambda e: self.win.toast(f"Overview: {e}"))

    def _fill(self, r: dict) -> None:
        m: hw.Machine = r["m"]
        self.t_cpu.set(short_cpu(m.cpu), f"{m.cores} cores · {m.threads} threads", m.cpu)
        self.t_ram.set(f"{m.ram_gib:.0f} GiB", "system memory")
        g = m.best_gpu
        if g:
            vram = f" · {g.vram_gib:.0f} GiB VRAM" if g.vram_bytes else ""
            self.t_gpu.set(short_gpu(g.name), ("discrete" if g.discrete else "integrated") + vram, g.name)
        else:
            self.t_gpu.set("No GPU found", "inference runs on the CPU")
        self.t_bud.set(f"≈ {m.model_budget_gib:.0f} GiB", f"for local models · {ACCEL_NAMES.get(m.accel, m.accel)}")
        dag = r["default"]
        self.v_agent.setText(f"★ {dag.name}" + ("" if r["d_installed"] else " (not installed)") if dag else "None yet")
        self.v_agents.setText(", ".join(a.name for a in r["inst"]) or "None installed")
        self.v_agents.setWordWrap(True)
        if r["up"]:
            set_badge(self.v_ollama, f"Running · {r['ver'] or 'ok'}", "ok")
        elif r["o_inst"]:
            set_badge(self.v_ollama, "Installed · stopped", "warn")
        else:
            set_badge(self.v_ollama, "Not installed (set up on first download)", "muted")
        self.v_models.setText(f"{r['n_models']} installed" if r["up"] else "—")
        b = r["best"]
        self.v_best.setText(f"{b.name}  ({b.id}, {b.size_gb:.1f} GB)" if b else "No catalog model fits")
        if m.strata_capable:
            set_badge(self.v_strata, "Supported" + (" · installed" if r["strata"] else ""), "ok")
        else:
            set_badge(self.v_strata, "Needs a supported GPU", "muted")
        st = r["st"]
        pw = r.get("power", "")
        if pw:
            set_badge(self.v_power, f"⚡ {Power.NAMES.get(pw, pw)}",
                      {"performance": "warn", "power-saver": "info"}.get(pw, "ok"))
            self.v_power.setToolTip("Power profile (change it on the Appearance & Desk page)")
        self.v_power.setVisible(bool(pw))
        self.v_nopass.setVisible(bool(st["passwordless"]))
        self.v_user.setText(st["user"])
        set_badge(self.v_mode, "Passwordless" if st["passwordless"] else "Password protected",
                  "warn" if st["passwordless"] else "ok")
        self.v_login.setText("On" if st["autologin"] else "Off")
        self.v_de.setText(DE_NAMES.get(r["de"], r["de"]))
        self.v_term.setText(r["term"])
        self.v_accel.setText(ACCEL_NAMES.get(m.accel, m.accel))

    def open_agent(self) -> None:
        d = agents.default_id()
        if not d:
            if self.win.ask("No default agent yet",
                            "Pick a default coding agent on the Agents page first.", ok="Go to Agents"):
                self.win.goto("agents")
            return
        self.win.launch_agent(d)


# 2 ---- Agents ----------------------------------------------------------------

class InstructionsDialog(QDialog):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setWindowTitle("Shared agent instructions")
        self.resize(820, 620)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)
        lay.addWidget(label("Shared instructions (AGENTS.md)", "cardTitle"))
        lay.addWidget(label(f"{tilde(paths.AGENTS_MD)}  ·  linked into every installed agent "
                            "(Claude Code, Codex, OpenCode, Gemini, …), so rules written here apply to all of them.",
                            "small", wrap=True))
        self.edit = QPlainTextEdit()
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSizeF(10)
        self.edit.setFont(mono)
        self.edit.setTabStopDistance(4 * self.edit.fontMetrics().horizontalAdvance(" "))
        lay.addWidget(self.edit, 1)
        bb = QDialogButtonBox()
        self.save_btn = button("Save", kind="primary")
        bb.addButton(self.save_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(button("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        try:
            text = paths.AGENTS_MD.read_text(encoding="utf-8")
        except FileNotFoundError:
            tpl = paths.DATA / "agents" / "AGENTS.md"
            text = agents.HEADER + (tpl.read_text(encoding="utf-8") if tpl.exists() else "")
        except OSError as e:
            text = ""
            self.edit.setPlaceholderText(f"Could not read the file: {e}")
        self.edit.setPlainText(text)

    def text(self) -> str:
        return self.edit.toPlainText()


class AgentsPage(Page):
    title = "Coding agents"
    subtitle = ("Install, update and launch AI coding agents. Installs and updates run per user (no root) "
                "in a terminal window so you can follow along.")

    COLS = ["", "Agent", "Vendor", "Status", "Version", "Description"]

    def __init__(self, win):
        super().__init__(win)
        self.catalog: list[agents.Agent] = []
        self.paths: dict[str, str | None] = {}
        self.vers: dict[str, str] = {}
        self.default = ""

        bar = QHBoxLayout()
        bar.setSpacing(8)
        ic = lambda names, g: make_icon(names, g, TEXT)  # noqa: E731
        self.b_install = button("Install", self.install, kind="primary",
                                icon=make_icon(("list-add-symbolic", "document-save-symbolic"), "+", "#0b1206"))
        self.b_update = button("Update", self.update_one, icon=ic(("system-software-update-symbolic",), "↻"))
        self.b_remove = button("Remove", self.remove, kind="danger",
                               icon=make_icon(("user-trash-symbolic", "edit-delete-symbolic"), "✕", "#ff7b72"))
        self.b_default = button("Set default", self.set_default, icon=ic(("starred-symbolic", "emblem-favorite-symbolic"), "★"))
        self.b_launch = button("Launch", self.launch, icon=ic(("media-playback-start-symbolic",), "▶"))
        self.b_refresh = button("Refresh", self.refresh, icon=ic(("view-refresh-symbolic",), "⟳"))
        self.b_upall = button("Update all", lambda: win.terminal(aiws_cmd("agent", "update"), title="Update agents"),
                              tip="Update every installed agent")
        for b in (self.b_install, self.b_update, self.b_remove, self.b_default, self.b_launch):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.b_upall)
        bar.addWidget(self.b_refresh)
        self.lay.addLayout(bar)

        t = QTableWidget(0, len(self.COLS))
        t.setHorizontalHeaderLabels(self.COLS)
        t.verticalHeader().setVisible(False)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setShowGrid(False)
        t.setAlternatingRowColors(True)
        t.setWordWrap(False)
        t.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        t.verticalHeader().setDefaultSectionSize(36)
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for i, mode in enumerate([QHeaderView.ResizeMode.Fixed, QHeaderView.ResizeMode.ResizeToContents,
                                  QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.ResizeToContents,
                                  QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Stretch]):
            hh.setSectionResizeMode(i, mode)
        t.setColumnWidth(0, 34)
        t.setMinimumHeight(250)
        t.itemSelectionChanged.connect(self._sel_changed)
        t.itemDoubleClicked.connect(lambda _i: self.launch())
        self.table = t
        self.lay.addWidget(t, 1)

        self.detail = label("Select an agent to see details.", "small", wrap=True, rich=True)
        self.detail.setMinimumHeight(40)
        self.lay.addWidget(self.detail)

        c, l = card("Behaviour & shared rules")
        self.sw_unatt = ToggleSwitch(bool(cfg.get("agents.unattended", True)))
        self.sw_unatt.toggled.connect(lambda v: save_setting("agents.unattended", v, win))
        l.addWidget(setting_row("Unattended mode",
                                "Agents run without asking before each command or file edit "
                                "(e.g. --dangerously-skip-permissions, --yolo). Turn off to approve actions one by one.",
                                self.sw_unatt))
        l.addWidget(sep())
        self.start_dir = QLineEdit(str(cfg.get("agents.start_dir", "~/Work")))
        self.start_dir.setMinimumWidth(260)
        self.start_dir.editingFinished.connect(self._save_start_dir)
        browse = button("Browse…", self._browse)
        sd = QWidget()
        sdl = QHBoxLayout(sd)
        sdl.setContentsMargins(0, 0, 0, 0)
        sdl.addWidget(self.start_dir)
        sdl.addWidget(browse)
        l.addWidget(setting_row("Start folder", "Where agents open when launched from a hotkey or the menu.", sd))
        l.addWidget(sep())
        b_edit = button("Edit shared instructions (~/.agents/AGENTS.md)", self.edit_instructions,
                        icon=ic(("document-edit-symbolic", "accessories-text-editor-symbolic"), "✎"))
        b_link = button("Relink instructions && skills", self.relink,
                        icon=ic(("insert-link-symbolic", "emblem-symbolic-link"), "⛓"),
                        tip="Link ~/.agents/AGENTS.md and the AIWS skills into every installed agent")
        l.addLayout(hbox(b_edit, b_link))
        self.lay.addWidget(c)
        self._sel_changed()

    # -- data
    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()
        self.b_refresh.setEnabled(False)

        def work():
            cat = agents.catalog()
            return cat, {a.id: a.path for a in cat}, agents.default_id()

        def done(res):
            self.b_refresh.setEnabled(True)
            if gen != self._gen:
                return
            self.catalog, self.paths, self.default = res
            self._fill()
            inst = [a for a in self.catalog if self.paths.get(a.id)]
            if inst:
                self.win.runner.run(agents.versions, inst,
                                    done=lambda v: gen == self._gen and self._set_versions(v),
                                    error=lambda e: None)

        def err(e):
            self.b_refresh.setEnabled(True)
            self.win.error("Could not read the agent catalog", e)

        self.win.runner.run(work, done=done, error=err)

    def _fill(self) -> None:
        t = self.table
        sel = self.selected()
        sel_id = sel.id if sel else None
        t.setRowCount(len(self.catalog))
        star_font = QFont(self.font())
        star_font.setPointSizeF(12)
        bold = QFont(self.font())
        bold.setBold(True)
        for r, a in enumerate(self.catalog):
            inst = bool(self.paths.get(a.id))
            star = QTableWidgetItem("★" if a.id == self.default else "")
            star.setForeground(QColor(YELLOW))
            star.setFont(star_font)
            star.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            star.setToolTip("Default agent" if a.id == self.default else "")
            name = QTableWidgetItem(a.name)
            name.setFont(bold)
            name.setData(Qt.ItemDataRole.UserRole, a.id)
            vendor = QTableWidgetItem(a.vendor)
            vendor.setForeground(QColor(MUTED))
            status = QTableWidgetItem("Installed" if inst else "Not installed")
            status.setIcon(QIcon(dot_pixmap(GREEN if inst else "#3a424d")))
            status.setForeground(QColor(GREEN_HI if inst else DIM))
            ver = QTableWidgetItem(self.vers.get(a.id, "…" if inst else ""))
            ver.setForeground(QColor(TEXT if inst else DIM))
            desc = QTableWidgetItem(a.description)
            desc.setForeground(QColor(MUTED))
            desc.setToolTip(a.description)
            for c, it in enumerate((star, name, vendor, status, ver, desc)):
                t.setItem(r, c, it)
            if a.id == sel_id:
                t.selectRow(r)
        self._sel_changed()

    def _set_versions(self, v: dict) -> None:
        self.vers = v
        for r, a in enumerate(self.catalog):
            it = self.table.item(r, 4)
            if it and self.paths.get(a.id):
                it.setText(v.get(a.id) or "unknown")
        self._sel_changed()

    def selected(self) -> agents.Agent | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        if not rows:
            return None
        it = self.table.item(rows[0].row(), 1)
        aid = it.data(Qt.ItemDataRole.UserRole) if it else None
        return next((a for a in self.catalog if a.id == aid), None)

    def _sel_changed(self) -> None:
        a = self.selected()
        inst = bool(a and self.paths.get(a.id))
        self.b_install.setEnabled(bool(a) and not inst)
        self.b_update.setEnabled(inst)
        self.b_remove.setEnabled(inst)
        self.b_default.setEnabled(bool(a) and a.id != self.default)
        self.b_launch.setEnabled(bool(a))
        self.b_launch.setText("Launch" if inst or not a else "Install && launch")
        if not a:
            self.detail.setText(f"<span style='color:{MUTED}'>Select an agent to see details. "
                                "Double-click an installed agent to launch it.</span>")
            return
        bits = [f"<b style='color:{TEXT}'>{a.name}</b> <span style='color:{MUTED}'>by {a.vendor}</span>"]
        if a.homepage:
            bits.append(f"<a style='color:{TEAL}' href='{a.homepage}'>{a.homepage}</a>")
        if inst:
            bits.append(f"<span style='color:{MUTED}'>at</span> <code>{self.paths[a.id]}</code>")
        else:
            how = "npm (per user)" if a.install.get("type") == "npm" else "vendor installer"
            bits.append(f"<span style='color:{MUTED}'>installs via {how}</span>")
        cmdline = " ".join([a.command] + (a.unattended if self.sw_unatt.isChecked() else []))
        self.detail.setText(" &nbsp;·&nbsp; ".join(bits) +
                            f"<br><span style='color:{MUTED}'>Starts as</span> <code>{cmdline}</code>")

    # -- actions
    def install(self) -> None:
        a = self.selected()
        if a:
            self.win.terminal(aiws_cmd("agent", "install", a.id), title=f"Install {a.name}")

    def update_one(self) -> None:
        a = self.selected()
        if a:
            self.win.terminal(aiws_cmd("agent", "update", a.id), title=f"Update {a.name}")

    def remove(self) -> None:
        a = self.selected()
        if a and self.win.ask(f"Remove {a.name}?",
                              f"This removes the {a.command} program. Your sign-ins, history and settings "
                              "stay on disk, so reinstalling picks up where you left off.",
                              ok="Remove", danger=True):
            self.win.terminal(aiws_cmd("agent", "remove", a.id), title=f"Remove {a.name}")

    def set_default(self) -> None:
        a = self.selected()
        if not a:
            return
        if not self.paths.get(a.id):
            # set_default() installs first; that needs a visible terminal
            self.win.terminal(aiws_cmd("agent", "default", a.id), title=f"Install {a.name}")
            return

        def work():
            cfg.set("agents.default", a.id)
            agents.link_instructions([a.id], quiet=True)

        self.win.runner.run(work, done=lambda _r: (self.win.toast(f"Default agent: {a.name}"), self.refresh()),
                            error=lambda e: self.win.error("Could not set the default agent", e))

    def launch(self) -> None:
        a = self.selected()
        if a:
            self.win.launch_agent(a.id, installed=bool(self.paths.get(a.id)))

    def _save_start_dir(self) -> None:
        v = self.start_dir.text().strip() or "~/Work"
        home = str(Path.home())
        if v.startswith(home + "/") or v == home:
            v = "~" + v[len(home):]
        if v != cfg.get("agents.start_dir", "~/Work"):
            self.start_dir.setText(v)
            save_setting("agents.start_dir", v, self.win)

    def _browse(self) -> None:
        cur = os.path.expanduser(self.start_dir.text().strip() or "~")
        d = QFileDialog.getExistingDirectory(self, "Start folder for agents", cur if os.path.isdir(cur) else str(Path.home()))
        if d:
            self.start_dir.setText(d)
            self._save_start_dir()

    def edit_instructions(self) -> None:
        dlg = InstructionsDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            paths.AGENTS_MD.parent.mkdir(parents=True, exist_ok=True)
            paths.AGENTS_MD.write_text(dlg.text(), encoding="utf-8")
        except OSError as e:
            self.win.error("Could not save AGENTS.md", str(e))
            return
        self.win.toast(f"Saved {paths.AGENTS_MD}")
        self.relink(quiet=True)

    def relink(self, quiet: bool = False) -> None:
        def work():
            agents.link_instructions(quiet=True)
            agents.link_skills(quiet=True)
            return sum(1 for a in agents.catalog() if a.installed)

        self.win.runner.run(work, done=lambda n: self.win.toast(
            f"Instructions and skills linked into {n} installed agent{'s' if n != 1 else ''}."),
            error=lambda e: self.win.error("Linking failed", e))


# 3 ---- Local models ------------------------------------------------------------

class _Cancelled(Exception):
    pass


class ModelsPage(Page):
    title = "Local models"
    subtitle = ("Private models that run on this PC through Ollama (or Strata on a supported GPU). "
                "Colours show how well each one fits your hardware.")

    COLS = ["Model", "Tag", "Size", "Type", "Fits this PC", "Status"]

    def __init__(self, win):
        super().__init__(win)
        self.rows: list[models.Model] = []
        self.sections: list[dict] = []
        self.state: dict = {}
        self.pulling: str | None = None
        self._cancel = False
        self._digests: dict[str, tuple[int, int]] = {}

        top = QHBoxLayout()
        top.setSpacing(10)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter models: name, tag, type…")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self._apply_filter)
        self.filter.setMinimumWidth(240)
        top.addWidget(self.filter, 2)
        self.sw_inst = ToggleSwitch(False)
        self.sw_inst.toggled.connect(lambda _v: self._apply_filter())
        top.addSpacing(8)
        top.addWidget(self.sw_inst)
        top.addWidget(label("Installed only"))
        top.addSpacing(8)
        self.sw_unc = ToggleSwitch(bool(cfg.get("models.show_uncensored", True)))
        self.sw_unc.toggled.connect(self._toggle_uncensored)
        top.addWidget(self.sw_unc)
        top.addWidget(label("Show uncensored"))
        top.addStretch(1)
        self.ollama_badge = badge("Checking Ollama…")
        top.addWidget(self.ollama_badge)
        self.lay.addLayout(top)

        legend = QHBoxLayout()
        legend.setSpacing(14)
        self.machine_lbl = label("", "small")
        legend.addWidget(self.machine_lbl)
        legend.addStretch(1)
        for key in ("fits", "slow", "tight", "too-big", "needs-gpu"):
            text, color = FIT_INFO[key]
            ic = QLabel()
            ic.setPixmap(dot_pixmap(color))
            item = QHBoxLayout()
            item.setSpacing(5)
            item.addWidget(ic)
            item.addWidget(label(text, "small"))
            legend.addLayout(item)
        self.lay.addLayout(legend)

        tr = QTreeWidget()
        tr.setColumnCount(len(self.COLS))
        tr.setHeaderLabels(self.COLS)
        tr.setRootIsDecorated(False)
        tr.setItemsExpandable(False)
        tr.setUniformRowHeights(True)
        tr.setAlternatingRowColors(False)
        tr.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        tr.setIndentation(0)
        tr.setMinimumHeight(260)
        hh = tr.header()
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Every column is drag-to-resize (double-click an edge to fit); widths are remembered.
        # (ResizeToContents also re-measured all ~2,400 rows on every change: slow.)
        hh.setStretchLastSection(True)
        hh.setMinimumSectionSize(36)
        for i in range(len(self.COLS)):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        tr.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._cols_qs = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "aiws", "control-center")
        saved = self._cols_qs.value("models/columns")
        if not (isinstance(saved, QByteArray) and hh.restoreState(saved)):
            for i, w in enumerate(self.MODEL_COL_WIDTHS):
                tr.setColumnWidth(i, w)
        self._cols_save = QTimer(self)
        self._cols_save.setSingleShot(True)
        self._cols_save.setInterval(400)
        self._cols_save.timeout.connect(self._save_columns)
        hh.sectionResized.connect(lambda *_: self._cols_save.start())
        hh.setToolTip("Drag a column edge to resize it · double-click an edge to fit · right-click for more")
        hh.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._columns_menu)
        tr.itemSelectionChanged.connect(self._sel_changed)
        tr.itemDoubleClicked.connect(lambda _i, _c: self.chat())
        self.tree = tr
        self.lay.addWidget(tr, 1)

        self.detail = label("", "small", wrap=True)
        self.lay.addWidget(self.detail)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        ic = lambda names, g: make_icon(names, g, TEXT)  # noqa: E731
        self.b_pull = button("Download", self.download, kind="primary",
                             icon=make_icon(("folder-download-symbolic", "document-save-symbolic"), "↓", "#0b1206"))
        self.b_chat = button("Chat", self.chat, icon=ic(("user-available-symbolic", "mail-message-new-symbolic",
                                                          "dialog-messages"), "✉"))
        self.b_unload = button("Unload", self.unload, icon=ic(("media-eject-symbolic",), "⏏"),
                               tip="Free the memory this model is using right now")
        self.b_delete = button("Delete", self.delete, kind="danger",
                               icon=make_icon(("user-trash-symbolic", "edit-delete-symbolic"), "✕", "#ff7b72"))
        self.b_full = button("Open full model manager",
                             lambda: win.terminal(aiws_cmd("models", "ui"), title="AIWS models",
                                                  app_id="aiws-models", keep=False),
                             icon=ic(("view-list-details-symbolic", "view-list-symbolic"), "≡"))
        self.b_refresh = button("Refresh", self.refresh, icon=ic(("view-refresh-symbolic",), "⟳"))
        for b in (self.b_pull, self.b_chat, self.b_unload, self.b_delete):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.b_full)
        bar.addWidget(self.b_refresh)
        self.lay.addLayout(bar)

        # download progress row
        self.prog_box = QFrame()
        self.prog_box.setObjectName("infoBox")
        pl = QHBoxLayout(self.prog_box)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(12)
        self.prog_lbl = label("", "rowTitle")
        self.prog_lbl.setMinimumWidth(220)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog_detail = label("", "small")
        self.prog_detail.setMinimumWidth(200)
        self.b_cancel = button("Cancel", self._cancel_pull)
        pl.addWidget(self.prog_lbl)
        pl.addWidget(self.prog, 1)
        pl.addWidget(self.prog_detail)
        pl.addWidget(self.b_cancel)
        self.prog_box.hide()
        self.lay.addWidget(self.prog_box)

        # Strata + runtime: one compact strip under the list
        strip = QFrame()
        strip.setObjectName("card")
        sh = QHBoxLayout(strip)
        sh.setContentsMargins(20, 14, 20, 14)
        sh.setSpacing(20)
        sv = QVBoxLayout()
        sv.setSpacing(6)
        self.strata_badge = badge("…")
        sv.addLayout(hbox(label("Strata GPU engine", "rowTitle"), self.strata_badge))
        self.strata_gpu = label("", "rowDesc", wrap=True)
        sv.addWidget(self.strata_gpu)
        sh.addLayout(sv, 1)
        self.b_strata = button("Launch Strata", lambda: win.terminal(aiws_cmd("models", "strata"), title="Strata"),
                               icon=ic(("media-playback-start-symbolic",), "▶"),
                               tip="Strata needs NVIDIA RTX 20+, Radeon RX 6800+/7700+/9060+, Intel Arc or Strix Halo")
        sh.addWidget(self.b_strata, 0, Qt.AlignmentFlag.AlignVCenter)
        vline = QFrame()
        vline.setObjectName("vsep")
        sh.addWidget(vline)
        rg = QGridLayout()
        rg.setHorizontalSpacing(12)
        rg.setVerticalSpacing(8)
        self.keep = QComboBox()
        for v, t in (("5m", "5 minutes"), ("10m", "10 minutes"), ("30m", "30 minutes"), ("1h", "1 hour"),
                     ("4h", "4 hours"), ("-1", "Until unloaded")):
            self.keep.addItem(t, v)
        cur = str(cfg.get("models.keep_alive", "10m"))
        if self.keep.findData(cur) < 0:
            self.keep.addItem(cur, cur)
        self.keep.setCurrentIndex(self.keep.findData(cur))
        self.keep.setToolTip("How long a model stays in memory after its last use")
        self.keep.currentIndexChanged.connect(lambda _i: save_setting("models.keep_alive", self.keep.currentData(), win))
        self.host = QLineEdit(str(cfg.get("models.ollama_host", "http://127.0.0.1:11434")))
        self.host.setToolTip("Where the Ollama API listens")
        self.host.editingFinished.connect(self._save_host)
        for w in (self.keep, self.host):
            w.setMinimumWidth(210)
        rg.addWidget(label("Keep loaded", "kvKey"), 0, 0)
        rg.addWidget(self.keep, 0, 1)
        rg.addWidget(label("Ollama address", "kvKey"), 1, 0)
        rg.addWidget(self.host, 1, 1)
        # where big downloads go: Hugging Face GGUFs and Strata packs (Ollama keeps its own store)
        self.b_folder = button("", self._pick_model_folder, icon=ic(("folder-symbolic", "folder"), "📁"),
                               tip="Big Hugging Face models and Strata packs download here. Pick a fast NVMe drive.")
        rg.addWidget(label("Model folder", "kvKey"), 2, 0)
        rg.addWidget(self.b_folder, 2, 1)
        self.folder_info = label("", "small", wrap=True)
        rg.addWidget(self.folder_info, 3, 0, 1, 2)
        self._show_model_folder()
        sh.addLayout(rg)
        self.lay.addWidget(strip)
        self._sel_changed()

    def _show_model_folder(self) -> None:
        d = models.gguf_dir()
        probe = next((p for p in [d, *d.parents] if p.exists()), Path.home())
        free = shutil.disk_usage(probe).free / 1e9
        fs = subprocess.run(["findmnt", "-no", "FSTYPE", "--target", str(probe)], capture_output=True,
                            text=True).stdout.strip()
        self.b_folder.setText(str(d).replace(str(Path.home()), "~", 1))
        warn = ""
        if fs in ("fuseblk", "ntfs", "ntfs3", "exfat", "vfat"):
            warn = (f" · ⚠ {fs.replace('fuseblk', 'NTFS')} drive: fine for storing, but too slow to run big models "
                    "from. Format it as ext4 or XFS for that.")
        self.folder_info.setText(f"{free:,.0f} GB free{warn}")

    def _pick_model_folder(self) -> None:
        cur = str(models.gguf_dir())
        d = QFileDialog.getExistingDirectory(self, "Download big models to… (a fast NVMe drive is best)",
                                             cur if os.path.isdir(cur) else str(Path.home()))
        if not d:
            return
        if not os.access(d, os.W_OK):
            self.win.error("Can't use that folder", f"{d} is not writable for your user.")
            return
        if save_setting("models.gguf_dir", d, self.win):
            self._show_model_folder()
            self.win.toast(f"New big-model downloads go to {d}. Existing ones stay where they are.")
            self.refresh()

    # -- data
    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()
        self.b_refresh.setEnabled(False)

        def work():
            sections, rows = models.rows()
            up = models.ollama_up()
            return dict(sections=sections, rows=rows, installed=models.ollama_installed(), up=up,
                        ver=models.ollama_version() if up else "", m=hw.machine(), strata=models.strata_bin())

        def done(r):
            self.b_refresh.setEnabled(True)
            if gen == self._gen:
                self._fill(r)

        def err(e):
            self.b_refresh.setEnabled(True)
            self.win.error("Could not load the model list", e)

        self.win.runner.run(work, done=done, error=err)

    def _fill(self, r: dict) -> None:
        self.state = r
        self.sections, self.rows = r["sections"], r["rows"]
        m: hw.Machine = r["m"]
        self.machine_lbl.setText(f"{short_cpu(m.cpu)} · {m.ram_gib:.0f} GiB RAM · "
                                 f"{ACCEL_NAMES.get(m.accel, m.accel)} · model budget ≈ {m.model_budget_gib:.1f} GiB")
        if r["up"]:
            set_badge(self.ollama_badge, f"Ollama {r['ver']} running", "ok")
        elif r["installed"]:
            set_badge(self.ollama_badge, "Ollama stopped · starts on first download", "warn")
        else:
            set_badge(self.ollama_badge, "Ollama not installed · set up on first download", "muted")
        # strata
        g = m.best_gpu
        gname = short_gpu(g.name) if g else "no GPU"
        if m.strata_capable:
            set_badge(self.strata_badge, f"Supported on {gname}", "ok")
        else:
            set_badge(self.strata_badge, "Not supported on this GPU", "muted")
        self.strata_gpu.setText(
            ("Faster engine for big models. " if m.strata_capable else
             f"This PC ({gname}) uses Ollama; Strata wants NVIDIA RTX 20+, Radeon RX 6800+, Intel Arc or Strix Halo. ")
            + (f"Installed: {r['strata']}" if r["strata"] else "Launch installs it with the official installer."))

        sel = self.selected()
        sel_id = sel.id if sel else None
        tr = self.tree
        tr.clear()
        bold = QFont(self.font())
        bold.setBold(True)
        sec_font = QFont(self.font())
        sec_font.setBold(True)
        sec_font.setPointSizeF(9)
        reselect = None
        for sec in self.sections:
            items = [x for x in self.rows if x.section == sec["id"]]
            if not items:
                continue
            head = QTreeWidgetItem([sec["title"].upper()])
            head.setFlags(Qt.ItemFlag.ItemIsEnabled)
            head.setFont(0, sec_font)
            head.setForeground(0, QColor(TEAL))
            head.setSizeHint(0, QSize(0, 34))
            tr.addTopLevelItem(head)
            head.setFirstColumnSpanned(True)
            for mo in items:
                name = mo.name + ("  ★" if mo.recommended else "")
                kind = KIND_NAMES.get(mo.kind, mo.kind)
                fit_t, fit_c = FIT_INFO.get(mo.fit, (mo.fit, MUTED))
                status = "▶ Running" if mo.running else ("✔ Installed" if mo.installed else "")
                it = QTreeWidgetItem([name, mo.id, f"{mo.size_gb:.1f} GB", kind, fit_t, status])
                it.setData(0, Qt.ItemDataRole.UserRole, mo.id)
                it.setFont(0, bold)
                it.setForeground(1, QColor(MUTED))
                it.setForeground(2, QColor("#c9d1d9"))
                it.setForeground(3, QColor(MUTED))
                it.setIcon(4, QIcon(dot_pixmap(fit_c)))
                it.setForeground(4, QColor(fit_c if mo.fit != "needs-gpu" else MUTED))
                it.setForeground(5, QColor(GREEN_HI))
                it.setTextAlignment(2, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                tip = [mo.name, mo.id]
                if mo.ctx:
                    tip.append(f"context {mo.ctx:,} tokens")
                if mo.license:
                    tip.append(f"license {mo.license}")
                if mo.note:
                    tip.append(mo.note)
                it.setToolTip(0, "\n".join(tip))
                it.setToolTip(1, mo.id)              # full tag even when the column is narrow
                head.addChild(it)
                if mo.id == sel_id:
                    reselect = it
            head.setExpanded(True)
        self._apply_filter()
        if reselect:
            tr.setCurrentItem(reselect)
        self._sel_changed()

    def _apply_filter(self) -> None:
        q = self.filter.text().strip().lower()
        only = self.sw_inst.isChecked()
        by_id = {m.id: m for m in self.rows}
        for i in range(self.tree.topLevelItemCount()):
            head = self.tree.topLevelItem(i)
            any_vis = False
            for j in range(head.childCount()):
                it = head.child(j)
                mo = by_id.get(it.data(0, Qt.ItemDataRole.UserRole))
                hay = " ".join([mo.name, mo.id, mo.kind, mo.note, mo.license, mo.section]).lower() if mo else ""
                vis = bool(mo) and (not q or all(w in hay for w in q.split())) and (not only or mo.installed)
                it.setHidden(not vis)
                any_vis |= vis
            head.setHidden(not any_vis)

    def _toggle_uncensored(self, v: bool) -> None:
        save_setting("models.show_uncensored", v, self.win)
        self.refresh()

    def _save_host(self) -> None:
        v = self.host.text().strip() or "http://127.0.0.1:11434"
        if v != cfg.get("models.ollama_host"):
            save_setting("models.ollama_host", v, self.win)
            self.refresh()

    # -- columns: drag to resize, remembered between runs
    MODEL_COL_WIDTHS = (340, 380, 80, 90, 120)       # Model, Tag, Size, Type, Fits (Status stretches)

    def _default_column_widths(self) -> None:
        for i, w in enumerate(self.MODEL_COL_WIDTHS):
            self.tree.setColumnWidth(i, w)

    def _save_columns(self) -> None:
        self._cols_qs.setValue("models/columns", self.tree.header().saveState())
        self._cols_qs.sync()

    def _columns_menu(self, pos) -> None:
        hh = self.tree.header()
        col = hh.logicalIndexAt(pos)
        menu = QMenu(self)
        if col >= 0:
            menu.addAction(f"Fit “{self.COLS[col]}” to its contents", lambda: self.tree.resizeColumnToContents(col))
        menu.addAction("Fit all columns to their contents",
                       lambda: [self.tree.resizeColumnToContents(i) for i in range(len(self.COLS) - 1)])
        menu.addAction("Reset column widths", self._default_column_widths)
        menu.exec(hh.mapToGlobal(pos))

    def selected(self) -> models.Model | None:
        it = self.tree.currentItem()
        if not it or not it.isSelected():
            return None
        mid = it.data(0, Qt.ItemDataRole.UserRole)
        return next((m for m in self.rows if m.id == mid), None)

    def _sel_changed(self) -> None:
        m = self.selected()
        up = bool(self.state.get("up"))
        o_inst = bool(self.state.get("installed"))
        busy = self.pulling is not None
        gguf = bool(m and m.backend == "gguf")
        launch_only = bool(m and m.backend == "strata" and m.id not in models.STRATA_PACKS)
        self.b_pull.setEnabled(bool(m) and not busy and (not m.installed or launch_only or gguf))
        self.b_pull.setText("Import into Ollama" if gguf else ("Launch in Strata" if launch_only else "Download"))
        self.b_chat.setEnabled(bool(m) and m.installed and m.backend == "ollama" and o_inst)
        self.b_unload.setEnabled(bool(m) and m.running and up)
        self.b_delete.setEnabled(bool(m) and m.installed and (up or gguf) and m.id != self.pulling)
        if not m:
            self.detail.setText("Select a model. Any other Ollama tag or hf.co/<user>/<repo> GGUF can be pulled "
                                "from the full model manager or with: aiws models pull <name>")
            return
        bits = [m.name, m.id, f"{m.size_gb:.1f} GB download", f"needs ≈ {m.need_gib:.1f} GiB"]
        if m.ctx:
            bits.append(f"{m.ctx // 1024}k context")
        if m.license:
            bits.append(m.license)
        if m.note:
            bits.append(m.note)
        self.detail.setText("  ·  ".join(bits))

    # -- actions
    def download(self) -> None:
        m = self.selected()
        if not m or self.pulling:
            return
        if m.backend == "gguf":
            self.win.terminal(aiws_cmd("models", "import", m.extra.get("path", "")), title=f"Import {m.name}")
            return
        if m.backend == "strata" and m.id not in models.STRATA_PACKS:
            self.win.terminal(aiws_cmd("models", "pull", m.id), title="Strata")
            return
        direct = models.is_direct(m.id)
        if m.fit == "too-big" and not self.win.ask(
                "This model is bigger than this PC's memory",
                f"{m.name} needs about {m.need_gib:.0f} GiB but this PC has a model budget of "
                f"{self.state['m'].model_budget_gib:.0f} GiB. "
                + (f"It downloads to {models.gguf_dir()} ({m.size_gb:.0f} GB) and needs an SSD-streaming "
                   "engine to run: slow, and best from a fast NVMe drive." if direct
                   else "It will be very slow or fail to load."),
                ok="Download anyway"):
            return
        mid = m.id

        def check():
            return direct or (models.ollama_installed() and models.ollama_up())

        def checked(ready: bool):
            if not ready:
                # First-time setup installs/starts Ollama as root: needs a visible terminal.
                self.win.toast("Ollama is not running yet: setting it up in a terminal.")
                self.win.terminal(aiws_cmd("models", "pull", mid), title=f"Download {mid}")
                return
            self._start_pull(mid)

        self.win.runner.run(check, done=checked, error=lambda e: self.win.error("Ollama check failed", e))

    def _start_pull(self, mid: str) -> None:
        self.pulling = mid
        self._cancel = False
        self._digests = {}
        self.prog_lbl.setText(f"Downloading {mid}")
        self.prog_detail.setText("starting…")
        self.prog.setValue(0)
        self.prog.setRange(0, 0)
        self.prog_box.show()
        self.b_cancel.setEnabled(True)
        self._sel_changed()

        def work(emit):
            def cb(ev):
                if self._cancel:
                    raise _Cancelled()
                emit(ev)
            models.pull(mid, progress=cb, gui=True)
            if not models.is_direct(mid):            # Strata packs / split GGUFs aren't Ollama models
                if cfg.get("desktop.hotkeys", True):
                    desktop.write_model_launcher(mid)
                models.sync_agents()
            return mid

        def done(_r):
            self._end_pull()
            self.win.toast(f"{mid} is ready. Chat with it here or from any agent.")
            util.notify("Model ready", f"{mid} finished downloading.")
            self.refresh()

        def err(e):
            cancelled = self._cancel
            self._end_pull()
            if cancelled:
                self.win.toast(f"Download of {mid} cancelled. Already-fetched layers are kept.")
            else:
                self.win.error(f"Download of {mid} failed", e)
            self.refresh()

        self.win.runner.run(work, done=done, error=err, progress=self._progress)

    def _progress(self, ev: dict) -> None:
        st = ev.get("status", "")
        dig, tot, done = ev.get("digest"), ev.get("total"), ev.get("completed")
        if dig and tot:
            self._digests[dig] = (done or 0, tot)
        if self._digests and st.startswith("pulling"):
            d = sum(x[0] for x in self._digests.values())
            t = sum(x[1] for x in self._digests.values())
            self.prog.setRange(0, 1000)
            self.prog.setValue(int(1000 * d / t) if t else 0)
            self.prog_detail.setText(f"{util.human_bytes(d)} / {util.human_bytes(t)}  ({100 * d / t:.0f}%)")
        else:
            self.prog.setRange(0, 0)
            self.prog_detail.setText(st[:48])

    def _cancel_pull(self) -> None:
        self._cancel = True
        self.b_cancel.setEnabled(False)
        self.prog_detail.setText("cancelling…")

    def _end_pull(self) -> None:
        self.pulling = None
        self.prog_box.hide()
        self.prog.setRange(0, 1000)
        self._sel_changed()

    def chat(self) -> None:
        m = self.selected()
        if m and m.installed and m.backend == "ollama":
            self.win.terminal(["ollama", "run", m.id], title=m.id, app_id="aiws-chat", keep=False)

    def unload(self) -> None:
        m = self.selected()
        if m:
            self.win.runner.run(models.stop, m.id, done=lambda _r: (self.win.toast(f"Unloaded {m.id}"), self.refresh()),
                                error=lambda e: self.win.error("Could not unload", e))

    def delete(self) -> None:
        m = self.selected()
        if not m:
            return
        if m.backend == "gguf":
            p = m.extra.get("path", "")
            if not self.win.ask(f"Delete {Path(p).name}?", f"This deletes the file\n{p}\nfrom disk.",
                                ok="Delete file", danger=True):
                return
            work = lambda: Path(p).unlink()  # noqa: E731
        else:
            if not self.win.ask(f"Delete {m.id}?",
                                f"This removes {m.name} ({m.size_gb:.1f} GB) from Ollama. "
                                "You can download it again any time.", ok="Delete", danger=True):
                return

            def work():
                models.delete(m.id)
                models.sync_agents()
        self.win.runner.run(work, done=lambda _r: (self.win.toast(f"Deleted {m.id}"), self.refresh()),
                            error=lambda e: self.win.error("Delete failed", e))


# 4 ---- Monitor ---------------------------------------------------------------

class Sampler(QObject):
    """Collects system readings once a second on its own thread."""
    sample = Signal(dict)

    def __init__(self):
        super().__init__()
        self.timer: QTimer | None = None
        self._last: tuple | None = None
        self._tick = 0

    @Slot()
    def start(self) -> None:
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        if psutil:
            psutil.cpu_percent(None)
        self.timer.start()
        self.tick()

    @Slot()
    def stop(self) -> None:
        if self.timer:
            self.timer.stop()

    @Slot()
    def tick(self) -> None:
        if psutil is None:
            self.sample.emit({"error": "python3-psutil is not installed"})
            return
        try:
            self.sample.emit(self._collect())
        except Exception as e:  # noqa: BLE001
            self.sample.emit({"error": str(e)})

    def _collect(self) -> dict:
        self._tick += 1
        now = time.monotonic()
        s: dict = {"cpu": psutil.cpu_percent(None), "threads": psutil.cpu_count() or 1}
        try:
            s["load"] = os.getloadavg()
        except OSError:
            s["load"] = None
        try:
            s["freq"] = psutil.cpu_freq().current
        except Exception:  # noqa: BLE001
            s["freq"] = None
        vm, sw = psutil.virtual_memory(), psutil.swap_memory()
        s.update(ram_pct=vm.percent, ram_used=vm.total - vm.available, ram_total=vm.total,
                 swap_used=sw.used, swap_total=sw.total)
        net = psutil.net_io_counters()
        disk = psutil.disk_io_counters()
        cur = (now, net.bytes_recv if net else 0, net.bytes_sent if net else 0,
               disk.read_bytes if disk else 0, disk.write_bytes if disk else 0)
        if self._last:
            dt = max(1e-3, now - self._last[0])
            s.update(net_rx=(cur[1] - self._last[1]) / dt, net_tx=(cur[2] - self._last[2]) / dt,
                     disk_r=(cur[3] - self._last[3]) / dt, disk_w=(cur[4] - self._last[4]) / dt)
        else:
            s.update(net_rx=0.0, net_tx=0.0, disk_r=0.0, disk_w=0.0)
        s.update(net_rx_total=cur[1], net_tx_total=cur[2], disk_ok=disk is not None)
        self._last = cur
        try:
            s["gpus"] = hw.sample_gpus()
        except Exception:  # noqa: BLE001
            s["gpus"] = []
        if self._tick % 2 == 1:
            s["procs"] = self._procs(s["threads"])
            s["temp"] = self._cpu_temp()
        return s

    @staticmethod
    def _cpu_temp() -> float | None:
        try:
            temps = psutil.sensors_temperatures()
        except Exception:  # noqa: BLE001
            return None
        for key in ("coretemp", "k10temp", "zenpower", "cpu_thermal", "acpitz"):
            if temps.get(key):
                return temps[key][0].current
        return None

    @staticmethod
    def _procs(threads: int) -> list[tuple[str, float, int]]:
        out = []
        for p in psutil.process_iter(["name", "cpu_percent", "memory_info"]):
            info = p.info
            mem = info.get("memory_info")
            out.append((info.get("name") or "?", (info.get("cpu_percent") or 0.0) / threads, mem.rss if mem else 0))
        out.sort(key=lambda x: (x[1], x[2]), reverse=True)
        return out[:5]


class MonitorPage(Page):
    title = "Monitor"
    subtitle = "Live load on this PC, sampled every second. Graphs cover the last minute."

    def __init__(self, win):
        super().__init__(win)
        self.actions.addWidget(button("Open full monitor", lambda: win.terminal(aiws_cmd("monitor"), title="AIWS monitor",
                                                                       app_id="aiws-monitor", keep=False),
                             kind="primary",
                             icon=make_icon(("utilities-system-monitor-symbolic", "view-statistics-symbolic"),
                                            "∿", "#0b1206")), 0, Qt.AlignmentFlag.AlignBottom)

        rate = lambda v: "scale " + human_rate(v)  # noqa: E731
        self.g_cpu = AreaGraph("Processor", GREEN)
        self.g_ram = AreaGraph("Memory", TEAL)
        self.g_gpu = AreaGraph("Graphics", VIOLET)
        self.g_net = AreaGraph("Network", BLUE, TEAL, fixed_max=None, floor=64 * 1024, scale_fmt=rate)
        self.g_disk = AreaGraph("Disk", YELLOW, "#f0883e", fixed_max=None, floor=256 * 1024, scale_fmt=rate)
        grid = QGridLayout()
        grid.setSpacing(14)
        grid.addWidget(self.g_cpu, 0, 0)
        grid.addWidget(self.g_ram, 0, 1)
        grid.addWidget(self.g_gpu, 1, 0)
        grid.addWidget(self.g_net, 1, 1)
        grid.addWidget(self.g_disk, 2, 0)

        pc = QFrame()
        pc.setObjectName("card")
        pl = QVBoxLayout(pc)
        pl.setContentsMargins(16, 12, 16, 12)
        pl.setSpacing(6)
        cap = label("TOP PROCESSES", "tileCaption")
        pl.addWidget(cap)
        t = QTableWidget(0, 3)
        t.setHorizontalHeaderLabels(["Process", "CPU", "Memory"])
        t.verticalHeader().setVisible(False)
        t.setShowGrid(False)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        t.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        t.verticalHeader().setDefaultSectionSize(22)
        t.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        t.setStyleSheet(f"QTableWidget {{ background: transparent; border: none; }} "
                        f"QHeaderView::section {{ background: transparent; padding: 2px 6px; }}")
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.procs = t
        pl.addWidget(t, 1)
        pc.setMinimumHeight(176)
        grid.addWidget(pc, 2, 1)
        for r in range(3):
            grid.setRowStretch(r, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.lay.addLayout(grid, 1)

        c, l = card("Full monitor settings", "Used by the terminal monitor (aiws monitor).")
        self.sp_refresh = QDoubleSpinBox()
        self.sp_refresh.setRange(0.2, 10.0)
        self.sp_refresh.setSingleStep(0.5)
        self.sp_refresh.setDecimals(1)
        self.sp_refresh.setSuffix(" s")
        self.sp_refresh.setValue(float(cfg.get("monitor.refresh_seconds", 1.0) or 1.0))
        self.sp_refresh.editingFinished.connect(
            lambda: save_setting("monitor.refresh_seconds", round(self.sp_refresh.value(), 1), win))
        self.sp_hist = QSpinBox()
        self.sp_hist.setRange(10, 3600)
        self.sp_hist.setSingleStep(30)
        self.sp_hist.setSuffix(" s")
        self.sp_hist.setValue(int(cfg.get("monitor.history_seconds", 120) or 120))
        self.sp_hist.editingFinished.connect(lambda: save_setting("monitor.history_seconds", self.sp_hist.value(), win))
        self.sw_ai = ToggleSwitch(bool(cfg.get("monitor.show_ai", True)))
        self.sw_ai.toggled.connect(lambda v: save_setting("monitor.show_ai", v, win))
        for sp in (self.sp_refresh, self.sp_hist):
            sp.setMinimumWidth(110)
        l.addWidget(setting_row("Refresh interval", "How often the terminal monitor samples.", self.sp_refresh))
        l.addWidget(sep())
        l.addWidget(setting_row("History", "How much time each graph spans.", self.sp_hist))
        l.addWidget(sep())
        l.addWidget(setting_row("AI panel", "Show loaded models and running agents.", self.sw_ai))
        self.lay.addWidget(c)

        self.anim = QTimer(self)
        self.anim.setInterval(33)
        self.anim.timeout.connect(self._frame)

    def _frame(self) -> None:
        if self.isVisible() and self.window().isVisible():
            for g in (self.g_cpu, self.g_ram, self.g_gpu, self.g_net, self.g_disk):
                g.update()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self.anim.start()

    def hideEvent(self, e) -> None:
        super().hideEvent(e)
        self.anim.stop()

    def on_sample(self, s: dict) -> None:
        if "error" in s:
            for g in (self.g_cpu, self.g_ram, self.g_gpu, self.g_net, self.g_disk):
                g.set_message(s["error"])
            return
        load = s.get("load")
        bits = [f"{s['threads']} threads"]
        if load:
            bits.append(f"load {load[0]:.2f}")
        if s.get("freq"):
            bits.append(f"{s['freq'] / 1000:.1f} GHz")
        if s.get("temp") is not None:
            self._temp = s["temp"]
        if getattr(self, "_temp", None) is not None:
            bits.append(f"{self._temp:.0f} °C")
        self.g_cpu.push(s["cpu"], value=f"{s['cpu']:.0f}%", sub=" · ".join(bits))
        swap = f" · swap {gib(s['swap_used'])}" if s.get("swap_total") else ""
        self.g_ram.push(s["ram_pct"], value=f"{s['ram_pct']:.0f}%",
                        sub=f"{gib(s['ram_used'])} of {gib(s['ram_total'])}{swap}")
        gpus = s.get("gpus") or []
        if not gpus:
            self.g_gpu.set_message("No GPU readings available")
        else:
            g = gpus[0]
            extra = []
            if g.vram_total:
                extra.append(f"VRAM {util.human_bytes(g.vram_used)} / {util.human_bytes(g.vram_total)}")
            if g.temp_c is not None:
                extra.append(f"{g.temp_c:.0f} °C")
            if g.power_w is not None:
                extra.append(f"{g.power_w:.0f} W")
            if g.freq_mhz:
                extra.append(f"{g.freq_mhz:.0f} MHz")
            name = short_gpu(g.name)
            sub = " · ".join([name] + extra)
            if g.busy_pct is not None:
                self.g_gpu.push(g.busy_pct, value=f"{g.busy_pct:.0f}%", sub=sub)
            elif g.vram_total:
                pct = 100 * g.vram_used / g.vram_total
                self.g_gpu.push(pct, value=f"{pct:.0f}% VRAM", sub=sub)
            else:
                self.g_gpu.set_message("This driver does not report GPU load", sub=name)
        self.g_net.push(s["net_rx"], s["net_tx"], value=f"↓ {human_rate(s['net_rx'])}",
                        legend=[(BLUE, "Down"), (TEAL, f"Up {human_rate(s['net_tx'])}")],
                        sub=f"total ↓ {util.human_bytes(s['net_rx_total'])}  ↑ {util.human_bytes(s['net_tx_total'])}")
        if s.get("disk_ok"):
            self.g_disk.push(s["disk_r"], s["disk_w"], value=human_rate(s["disk_r"] + s["disk_w"]),
                             legend=[(YELLOW, f"Read {human_rate(s['disk_r'])}"),
                                     ("#f0883e", f"Write {human_rate(s['disk_w'])}")])
        else:
            self.g_disk.set_message("Disk counters are not available")
        if s.get("procs") is not None:
            self._fill_procs(s["procs"])

    def _fill_procs(self, procs: list) -> None:
        t = self.procs
        t.setRowCount(len(procs))
        for r, (name, cpu, rss) in enumerate(procs):
            a = QTableWidgetItem(name)
            b = QTableWidgetItem(f"{cpu:.1f}%")
            c = QTableWidgetItem(util.human_bytes(rss))
            b.setForeground(QColor(GREEN_HI if cpu >= 5 else "#c9d1d9"))
            c.setForeground(QColor(MUTED))
            for it in (b, c):
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            t.setItem(r, 0, a)
            t.setItem(r, 1, b)
            t.setItem(r, 2, c)


# 5 ---- Updates ---------------------------------------------------------------

class UpdatesPage(Page):
    title = "Updates"
    subtitle = ("One update for everything: Tumbleweed, Flatpak apps, coding agents, Strata and local models. "
                "System updates use zypper dup with a snapper snapshot first.")

    TOGGLES = [
        ("updates.agents_on_zypper", "Update AI tools whenever zypper/YaST/Discover updates the system",
         "After any package transaction, AIWS refreshes your coding agents in the background.", True),
        ("updates.agents_daily", "Check for new agent releases daily",
         "Agents ship faster than Tumbleweed snapshots; a daily user timer catches those releases.", True),
        ("updates.flatpak", "Include Flatpak apps", "Update user and system Flatpaks with the rest.", True),
        ("updates.ollama_models", "Refresh local models",
         "Re-pull installed Ollama models so they pick up fixes (only changed layers download).", False),
        ("updates.notify", "Notify me when updates finish", "Show a desktop notification with the result.", True),
    ]

    def __init__(self, win):
        super().__init__(win)
        c, l = card("Do it now")
        self.check_lbl = label("Check how many Tumbleweed updates are waiting.", "muted", wrap=True)
        b_all = button("Update everything now", lambda: win.terminal(aiws_cmd("update"), title="AIWS update"),
                       kind="primary",
                       icon=make_icon(("system-software-update-symbolic",), "↻", "#0b1206"))
        b_ai = button("Update AI tools only", lambda: win.terminal(aiws_cmd("update", "--agents-only"),
                                                                   title="AIWS update"))
        self.b_check = button("Check for updates", self.check,
                              icon=make_icon(("view-refresh-symbolic",), "⟳", TEXT))
        l.addLayout(hbox(b_all, b_ai, self.b_check))
        l.addWidget(self.check_lbl)
        self.lay.addWidget(c)

        c, l = card("Automatic updates")
        for i, (key, title, desc, dflt) in enumerate(self.TOGGLES):
            sw = ToggleSwitch(bool(cfg.get(key, dflt)))
            sw.toggled.connect(lambda v, k=key: save_setting(k, v, win))
            sw.setObjectName(key)
            if i:
                l.addWidget(sep())
            l.addWidget(setting_row(title, desc, sw))
        l.addWidget(sep())
        self.sys_combo = QComboBox()
        for v, t in (("off", "Off"), ("notify", "Notify me"), ("auto", "Install automatically")):
            self.sys_combo.addItem(t, v)
        cur = cfg.get("updates.system", "notify")
        self.sys_combo.setCurrentIndex(max(0, self.sys_combo.findData(cur)))
        self.sys_combo.setMinimumWidth(190)
        self.sys_combo.currentIndexChanged.connect(
            lambda _i: save_setting("updates.system", self.sys_combo.currentData(), win))
        l.addWidget(setting_row("Tumbleweed system updates",
                                "Off: do nothing. Notify: tell me when new packages are waiting. "
                                "Install automatically: run the full update unattended.", self.sys_combo))
        self.lay.addWidget(c)

        c, l = card("Update log")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSizeF(9)
        self.log.setFont(mono)
        self.log.setMinimumHeight(170)
        self.log.setPlaceholderText("No AIWS update has run yet.")
        l.addWidget(self.log)
        l.addLayout(hbox(label(tilde(paths.UPDATE_LOG), "small"), None,
                         button("Reload", self.load_log), stretch_end=False))
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        self.load_log()

    def load_log(self) -> None:
        def work():
            try:
                with open(paths.UPDATE_LOG, encoding="utf-8", errors="replace") as f:
                    return list(deque(f, maxlen=200))
            except OSError:
                return []

        def done(lines):
            self.log.setPlainText("".join(lines).rstrip())
            self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

        self.win.runner.run(work, done=done)

    def check(self) -> None:
        self.b_check.setEnabled(False)
        self.check_lbl.setText("Checking (reads zypper's local cache)…")

        def done(n: int):
            self.b_check.setEnabled(True)
            if not shutil.which("zypper"):
                self.check_lbl.setText("zypper was not found on this system.")
            elif n:
                self.check_lbl.setText(f"{n} package update{'s' if n != 1 else ''} waiting since the last "
                                       "repository refresh. Click “Update everything now” to install.")
            else:
                self.check_lbl.setText("No pending updates found since the last repository refresh.")

        def err(e):
            self.b_check.setEnabled(True)
            self.check_lbl.setText(f"Check failed: {e}")

        self.win.runner.run(update.pending_system_updates, done=done, error=err)


# 6 ---- Account & security ------------------------------------------------------

class PasswordlessDialog(QDialog):
    def __init__(self, parent: QWidget, turning_on: bool):
        super().__init__(parent)
        self.setWindowTitle("Passwordless mode")
        self.setMinimumWidth(560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 18)
        lay.setSpacing(12)
        lay.addWidget(label("Turn passwordless mode on?" if turning_on else "Turn passwordless mode off?",
                            "cardTitle"))
        if turning_on:
            box = QFrame()
            box.setObjectName("warnBox")
            bl = QVBoxLayout(box)
            bl.setContentsMargins(14, 12, 14, 12)
            bl.addWidget(label("⚠  Anyone at the keyboard gets full admin rights.", "rowTitle"))
            bl.addWidget(label("sudo and admin dialogs stop asking for a password, the PC can log in "
                               "automatically and the lock screen will not ask for one. Remote SSH logins still "
                               "require your keys or password.", "rowDesc", wrap=True))
            lay.addWidget(box)
            self.c_login = QCheckBox("Also turn on automatic login")
            self.c_lock = QCheckBox("Also remove the lock-screen password")
        else:
            lay.addWidget(label("sudo and admin dialogs will ask for your own password again (not root's). "
                                "You need a password on your account for this; AIWS checks first.",
                                "muted", wrap=True))
            self.c_login = QCheckBox("Also turn off automatic login")
            self.c_lock = QCheckBox("Also require a password on the lock screen")
        self.c_login.setChecked(True)
        self.c_lock.setChecked(True)
        lay.addWidget(self.c_login)
        lay.addWidget(self.c_lock)
        lay.addWidget(label("Your system may show an authentication dialog to apply this.", "small", wrap=True))
        bb = QDialogButtonBox()
        ok = button("Turn on" if turning_on else "Turn off", kind="danger" if turning_on else "primary")
        bb.addButton(ok, QDialogButtonBox.ButtonRole.AcceptRole)
        bb.addButton(button("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class _NoPassword(Exception):
    pass


def _has_password(user: str) -> bool | None:
    out = util.capture(["passwd", "-S", user], timeout=5).split()
    if len(out) < 2:
        return None  # cannot tell; let the helper decide
    return out[1] in ("P", "PS")


class SecurityPage(Page):
    title = "Account & security"
    subtitle = "Choose between a passwordless workstation and classic password prompts. Switchable any time."

    def __init__(self, win):
        super().__init__(win)
        self.st: dict = {}
        hero, hl = card(name="hero", spacing=10)
        top = QHBoxLayout()
        top.setSpacing(16)
        tv = QVBoxLayout()
        tv.setSpacing(4)
        tv.addWidget(label("Passwordless mode", "bigTitle"))
        self.mode_badge = badge("Checking…")
        tv.addLayout(hbox(self.mode_badge))
        top.addLayout(tv, 1)
        self.sw_main = ToggleSwitch(False)
        self.sw_main.setFixedSize(QSize(60, 34))
        self.sw_main.clicked.connect(self._main_clicked)
        self.sw_main.setEnabled(False)
        top.addWidget(self.sw_main, 0, Qt.AlignmentFlag.AlignVCenter)
        hl.addLayout(top)
        hl.addWidget(label("No sudo or admin passwords, automatic login and no lock-screen password: the PC behaves "
                           "like a single-user appliance. When off, sudo and admin dialogs ask for your own "
                           "password (not root's), and the login and lock screens ask too.", "muted", wrap=True))
        warn = QFrame()
        warn.setObjectName("warnBox")
        wl = QHBoxLayout(warn)
        wl.setContentsMargins(14, 10, 14, 10)
        wl.addWidget(label("⚠  With passwordless mode on, anyone at the keyboard has full admin rights. "
                           "SSH logins still require keys or passwords.", "rowDesc", wrap=True), 1)
        hl.addWidget(warn)
        self.busy = label("", "small")
        self.busy.hide()
        hl.addWidget(self.busy)
        self.lay.addWidget(hero)

        c, l = card("Sign-in options")
        self.sw_login = ToggleSwitch(False)
        self.sw_login.clicked.connect(self._login_clicked)
        self.sw_login.setEnabled(False)
        l.addWidget(setting_row("Automatic login", "Start the desktop without the login screen.", self.sw_login))
        l.addWidget(sep())
        self.sw_lock = ToggleSwitch(False)
        self.sw_lock.clicked.connect(self._lock_clicked)
        self.sw_lock.setEnabled(False)
        self.lock_row_desc = "Ask for your password when the screen locks or the PC wakes up."
        self.lock_row = setting_row("Lock screen password", self.lock_row_desc, self.sw_lock)
        l.addWidget(self.lock_row)
        self.lay.addWidget(c)

        c, l = card("Current status")
        self.kv = {k: label("…", "kvVal") for k in
                   ("user", "passwordless", "sudo_without_password", "autologin", "lockscreen", "desktop")}
        l.addLayout(kv_grid([("User", self.kv["user"]), ("Passwordless group", self.kv["passwordless"]),
                             ("sudo without password", self.kv["sudo_without_password"]),
                             ("Automatic login", self.kv["autologin"]), ("Lock screen password", self.kv["lockscreen"]),
                             ("Desktop", self.kv["desktop"])]))
        l.addLayout(hbox(button("Refresh", self.refresh, icon=make_icon(("view-refresh-symbolic",), "⟳", TEXT)),
                         button("Change my password…", lambda: win.terminal(["passwd"], title="Change password"))))
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()
        self.win.runner.run(security.status, done=lambda st: gen == self._gen and self._fill(st),
                            error=lambda e: self.win.toast(f"Security status: {e}"))

    def _fill(self, st: dict) -> None:
        self.st = st
        on = bool(st.get("passwordless"))
        self.sw_main.set_quiet(on)
        self.sw_main.setEnabled(True)
        set_badge(self.mode_badge, "ON · no password prompts" if on else "OFF · password protected",
                  "warn" if on else "ok")
        self.sw_login.set_quiet(bool(st.get("autologin")))
        self.sw_login.setEnabled(True)
        lock = st.get("lockscreen")
        de = st.get("desktop", "other")
        self.sw_lock.set_quiet(bool(lock))
        settable = de in ("kde", "gnome", "xfce")
        self.sw_lock.setEnabled(settable)
        self.sw_lock.setToolTip("" if settable else f"AIWS cannot change the lock screen on {DE_NAMES.get(de, de)}; "
                                                    "use your desktop's own settings.")
        yn = lambda v: "Yes" if v else "No"  # noqa: E731
        self.kv["user"].setText(st.get("user", ""))
        self.kv["passwordless"].setText(yn(on))
        self.kv["sudo_without_password"].setText(yn(st.get("sudo_without_password")))
        self.kv["autologin"].setText("On" if st.get("autologin") else "Off")
        self.kv["lockscreen"].setText("Unknown on this desktop" if lock is None else ("On" if lock else "Off"))
        self.kv["desktop"].setText(DE_NAMES.get(de, de))

    def _set_busy(self, text: str) -> None:
        self.busy.setText(text)
        self.busy.setVisible(bool(text))
        for sw in (self.sw_main, self.sw_login, self.sw_lock):
            sw.setEnabled(not text)

    def _main_clicked(self, want_on: bool) -> None:
        self.sw_main.set_quiet(not want_on)  # stays put until the change really happened
        dlg = PasswordlessDialog(self, want_on)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        autologin, lockscreen = dlg.c_login.isChecked(), dlg.c_lock.isChecked()
        user = self.st.get("user") or getpass.getuser()

        def work():
            if not want_on and _has_password(user) is False:
                raise _NoPassword()
            security.set_passwordless(want_on, autologin=autologin, lockscreen=lockscreen, gui=True)

        def done(_r):
            self._set_busy("")
            self.win.toast("Passwordless mode is " + ("ON" if want_on else "OFF"))
            self.refresh()

        def err(e):
            self._set_busy("")
            if not want_on and (e == _NoPassword.__name__ or "no usable password" in e):
                self._no_password_help(user)
            else:
                hint = ("\n\nIf your account has no password yet, set one first by running `passwd` in a terminal."
                        if not want_on else "")
                self.win.error("Could not change passwordless mode",
                               f"{e}\n\nIf an authentication dialog was cancelled, nothing was changed.{hint}")
            self.refresh()

        self._set_busy("Applying… (confirm the authentication dialog if one appears)")
        self.win.runner.run(work, done=done, error=err)

    def _no_password_help(self, user: str) -> None:
        """No password yet (e.g. installed without one): set it here, then switch."""
        dlg = QDialog(self)
        dlg.setWindowTitle("Set a password")
        v = QVBoxLayout(dlg)
        v.addWidget(label(f"Your account ({user}) has no password yet. Choose one; it will be asked for "
                          "admin tasks, the lock screen and the login screen.", wrap=True))
        p1, p2 = QLineEdit(), QLineEdit()
        for p, ph in ((p1, "New password"), (p2, "Again")):
            p.setEchoMode(QLineEdit.EchoMode.Password)
            p.setPlaceholderText(ph)
            v.addWidget(p)
        msg = label("", "rowDesc", wrap=True)
        v.addWidget(msg)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        v.addWidget(bb)

        def accept() -> None:
            if not p1.text() or p1.text() != p2.text():
                msg.setText("The passwords are empty or do not match.")
                return
            try:
                security.set_password(p1.text())
            except Exception as e:  # noqa: BLE001
                msg.setText(f"Could not set it: {e}")
                return
            dlg.accept()

        bb.accepted.connect(accept)
        bb.rejected.connect(dlg.reject)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.win.toast("Password set")
            self._main_clicked(False)        # now switch passwords on

    def _login_clicked(self, want: bool) -> None:
        self.sw_login.set_quiet(not want)

        def work():
            security.set_autologin(want, gui=True)

        self._set_busy("Applying… (confirm the authentication dialog if one appears)")
        self.win.runner.run(work, done=lambda _r: (self._set_busy(""), self.win.toast(
            f"Automatic login {'on' if want else 'off'}; takes effect at the next boot."), self.refresh()),
            error=lambda e: (self._set_busy(""), self.win.error("Could not change automatic login", e), self.refresh()))

    def _lock_clicked(self, want: bool) -> None:
        self.sw_lock.set_quiet(not want)
        self._set_busy("Applying…")
        self.win.runner.run(security.set_lockscreen, want,
                            done=lambda _r: (self._set_busy(""), self.win.toast(
                                f"Lock screen password {'on' if want else 'off'}"), self.refresh()),
                            error=lambda e: (self._set_busy(""), self.win.error("Could not change the lock screen", e),
                                             self.refresh()))


# 7 ---- Desktop ---------------------------------------------------------------

def qt_to_combo(seq: QKeySequence) -> str:
    """Qt key sequence -> AIWS form, e.g. 'Meta+Ctrl+Shift+A'."""
    if seq.isEmpty():
        return ""
    kc = seq[0]
    mods = kc.keyboardModifiers()
    key = kc.key()
    parts = []
    for flag, name in ((Qt.KeyboardModifier.MetaModifier, "Meta"), (Qt.KeyboardModifier.ControlModifier, "Ctrl"),
                       (Qt.KeyboardModifier.AltModifier, "Alt"), (Qt.KeyboardModifier.ShiftModifier, "Shift")):
        if mods & flag:
            parts.append(name)
    keyname = QKeySequence(QKeyCombination(key)).toString(QKeySequence.SequenceFormat.PortableText)
    if not keyname:
        return ""
    return "+".join(parts + [keyname])


def combo_to_qt(combo: str) -> QKeySequence:
    return QKeySequence.fromString(combo or "", QKeySequence.SequenceFormat.PortableText)


class DesktopPage(Page):
    title = "Desktop"
    subtitle = ("AIWS plugs into whichever desktop you picked, through its own mechanisms: launchers, "
                "global hotkeys and your terminal.")

    def __init__(self, win):
        super().__init__(win)
        c, l = card("This desktop")
        self.de = desktop.current()
        self.term_combo = QComboBox()
        self.term_combo.setMinimumWidth(240)
        self.term_combo.currentIndexChanged.connect(self._save_term)
        l.addLayout(kv_grid([("Detected desktop", label(DE_NAMES.get(self.de, self.de), "kvVal")),
                             ("Session type", label(os.environ.get("XDG_SESSION_TYPE", "unknown").capitalize(),
                                                    "kvVal"))]))
        l.addWidget(sep())
        l.addWidget(setting_row("Terminal", "Used for agents, chats, installs and updates.", self.term_combo))
        self.lay.addWidget(c)

        # -- the AIWS Hyprland desktop's bar: Waybar, or Omarchy's own shell
        if shutil.which("start-aiws-hyprland"):
            hc, hl = card("AIWS Hyprland desktop", "The Omarchy-style desktop next to Plasma (Switch Desktop).")
            self.hypr_shell = QComboBox()
            self.hypr_shell.addItem("Waybar (AIWS)", "waybar")
            omarchy_ok = bool(shutil.which("qs")) and Path("/usr/lib/aiws/omarchy/shell/shell.qml").is_file()
            self.hypr_shell.addItem("Omarchy's shell (preview)" if omarchy_ok else
                                    "Omarchy's shell (install aiws-omarchy, noctalia-qs)", "omarchy")
            if not omarchy_ok:
                self.hypr_shell.model().item(1).setEnabled(False)
            self.hypr_shell.setCurrentIndex(max(0, self.hypr_shell.findData(str(cfg.get("hyprland.shell", "waybar")))))
            self.hypr_shell.setMinimumWidth(240)
            self.hypr_shell.activated.connect(self._hypr_shell_changed)
            hl.addWidget(setting_row(
                "Bar, dock and notifications",
                "Waybar: AIWS's bar with its agent status. Omarchy's shell: Omarchy 4.x's own bar, menu "
                "(Super + Space), dock and notifications, with the same keys and the AIWS wallpaper. "
                "If it ever fails to start, Waybar takes over.", self.hypr_shell))
            self.lay.addWidget(hc)

        c, l = card("Global hotkeys", "Shortcuts that work anywhere on the desktop. Click a field and press "
                                      "the new key combination; Meta is the Super/Windows key.")
        self.sw_hot = ToggleSwitch(bool(cfg.get("desktop.hotkeys", True)))
        self.sw_hot.toggled.connect(self._hot_toggled)
        l.addWidget(setting_row("Enable AIWS hotkeys", "Register the shortcuts below with your desktop.", self.sw_hot))
        l.addWidget(sep())
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)
        self.editors: dict[str, QKeySequenceEdit] = {}
        defaults = cfg.defaults().get("desktop", {})
        for r, (key, (_aid, lab, cmd)) in enumerate(desktop.HOTKEYS.items()):
            v = QVBoxLayout()
            v.setSpacing(2)
            v.addWidget(label(lab.replace("AIWS: ", ""), "rowTitle"))
            v.addWidget(label(cmd, "rowDesc"))
            grid.addLayout(v, r, 0)
            ed = QKeySequenceEdit(combo_to_qt(str(cfg.get(f"desktop.{key}", "") or "")))
            if hasattr(ed, "setMaximumSequenceLength"):
                ed.setMaximumSequenceLength(1)
            if hasattr(ed, "setClearButtonEnabled"):
                ed.setClearButtonEnabled(True)
            ed.setMinimumWidth(220)
            ed.keySequenceChanged.connect(lambda seq, k=key: self._save_key(k, seq))
            self.editors[key] = ed
            grid.addWidget(ed, r, 1)
            rb = button("Reset", lambda k=key, d=defaults.get(key, ""): self._reset_key(k, d),
                        tip=f"Back to {defaults.get(key, 'none')}")
            grid.addWidget(rb, r, 2)
        grid.setColumnStretch(0, 1)
        l.addLayout(grid)
        l.addWidget(sep())
        self.b_apply = button("Apply hotkeys", self.apply, kind="primary",
                              icon=make_icon(("dialog-ok-apply-symbolic", "object-select-symbolic"), "✓", "#0b1206"))
        self.apply_note = label("Changes are saved right away; Apply registers them with "
                                f"{DE_NAMES.get(self.de, self.de)}.", "small", wrap=True)
        l.addLayout(hbox(self.b_apply))
        l.addWidget(self.apply_note)
        self.lay.addWidget(c)
        self.lay.addStretch(1)
        self._hot_toggled(self.sw_hot.isChecked(), save=False)

    def refresh(self) -> None:
        super().refresh()
        want = cfg.get("desktop.terminal", "auto") or "auto"

        def work():
            return desktop.terminal(), [t for t in desktop.TERMINALS if shutil.which(t)]

        def done(r):
            resolved, inst = r
            cb = self.term_combo
            cb.blockSignals(True)
            cb.clear()
            cb.addItem(f"Automatic ({resolved})", "auto")
            for t in inst:
                cb.addItem(t, t)
            if want != "auto" and cb.findData(want) < 0:
                cb.addItem(f"{want} (not installed)", want)
            cb.setCurrentIndex(max(0, cb.findData(want)))
            cb.blockSignals(False)

        self.win.runner.run(work, done=done)

    def _hypr_shell_changed(self, _i: int) -> None:
        choice = self.hypr_shell.currentData()
        self.win.runner.run(lambda: _hypr_shell_switch(choice),
                            done=lambda r: self.win.toast("Hyprland: " + self.hypr_shell.currentText()
                                                          + (" (from its next start)" if r == "next" else "")),
                            error=lambda e: self.win.error("Could not switch the Hyprland bar", e))

    def _save_term(self, _i: int) -> None:
        v = self.term_combo.currentData()
        if v:
            save_setting("desktop.terminal", v, self.win)

    def _hot_toggled(self, on: bool, save: bool = True) -> None:
        if save:
            save_setting("desktop.hotkeys", on, self.win)
        for ed in self.editors.values():
            ed.setEnabled(on)
        self.b_apply.setEnabled(on)
        if not on and save:
            self.apply_note.setText("Hotkeys are off. Shortcuts registered earlier stay until you remove them in "
                                    "your desktop's keyboard settings.")

    def _save_key(self, key: str, seq: QKeySequence) -> None:
        combo = qt_to_combo(seq)
        if combo != (cfg.get(f"desktop.{key}", "") or ""):
            save_setting(f"desktop.{key}", combo, self.win)

    def _reset_key(self, key: str, default: str) -> None:
        self.editors[key].setKeySequence(combo_to_qt(default))
        save_setting(f"desktop.{key}", default, self.win)

    def apply(self) -> None:
        self.b_apply.setEnabled(False)
        self.apply_note.setText("Registering hotkeys…")

        def done(notes):
            self.b_apply.setEnabled(self.sw_hot.isChecked())
            msg = f"Hotkeys registered with {DE_NAMES.get(self.de, self.de)}."
            if notes:
                msg += "\n\n" + "\n".join(f"• {n}" for n in notes)
            self.apply_note.setText(msg.replace("\n\n", "  "))
            self.win.info("Hotkeys", msg)

        def err(e):
            self.b_apply.setEnabled(self.sw_hot.isChecked())
            self.apply_note.setText(f"Failed: {e}")
            self.win.error("Could not register hotkeys", e)

        self.win.runner.run(desktop.install_hotkeys, done=done, error=err)


# 7b ---- Appearance & desk -------------------------------------------------------

def render_wallpaper_preview(w: int, h: int, theme_id: str | None = None) -> tuple[QImage | None, dict]:
    """Worker: the wallpaper a theme applies as a QImage (None when QtSvg is missing)."""
    from .. import theme, wallpaper
    pal = theme.palette(theme_id)
    # show the image the theme really applies (the branded wallpaper or the
    # user's own picture); only the "generated" choice is the rendered swirl,
    # and every theme but AIWS Geeko gets the swirl in its colours
    want = str(cfg.get("theme.wallpaper", "aiws") or "aiws")
    if want == "aiws" and pal.get("id", "aiws-geeko") != "aiws-geeko":
        want = "generated"
    pic = None
    if want != "generated":
        custom = Path(os.path.expanduser(want)) if want != "aiws" else None
        pic = custom if custom and custom.is_file() else paths.DATA / "branding" / "wallpaper.png"
    if pic is not None and pic.is_file():
        src = QImage(str(pic))
        if not src.isNull():
            return src.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                              Qt.TransformationMode.SmoothTransformation).copy(0, 0, w, h), pal
    data = wallpaper.svg(480, 270, pal).encode("utf-8")
    try:
        from PySide6.QtSvg import QSvgRenderer
    except ImportError:
        return None, pal
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(pal["ui"]["bg0"]))
    r = QSvgRenderer(QByteArray(data))
    if not r.isValid():
        return None, pal
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, w, h))
    p.end()
    return img, pal


def swatch_pixmap(pal: dict, w: int, h: int) -> QImage:
    """Fallback preview without QtSvg: the palette as a plain swatch."""
    u = pal.get("ui", {})
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, w, h)
    g.setColorAt(0, QColor(u.get("bg0", BG)))
    g.setColorAt(1, QColor(u.get("bg3", SURFACE)))
    p.fillRect(QRectF(0, 0, w, h), g)
    for i, k in enumerate(("accent_dark", "accent", "accent_bright", "accent2")):
        p.setBrush(QColor(u.get(k, GREEN)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(w * 0.08 + i * w * 0.12, h * 0.70, w * 0.10, h * 0.14), 4, 4)
    p.end()
    return img


class RoundedImage(QLabel):
    """Shows a QImage with rounded corners and a hairline border."""

    def __init__(self, w: int, h: int, placeholder: str = ""):
        super().__init__()
        self.setFixedSize(w, h)
        self.img: QImage | None = None
        self.placeholder = placeholder

    def set_image(self, img: QImage | None) -> None:
        self.img = img
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.setClipPath(path)
        if self.img is not None:
            p.drawImage(r, self.img)
        else:
            p.fillRect(r, QColor(INPUT))
            p.setPen(QColor(DIM))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.placeholder)
        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()


def swatch(color: str, tip: str, size: int = 22) -> QLabel:
    lb = QLabel()
    lb.setFixedSize(size, size)
    lb.setToolTip(f"{tip}  {color}")
    lb.setStyleSheet(f"background: {color}; border-radius: 5px; border: 1px solid rgba(255,255,255,0.10);")
    return lb


class DeskSchematic(QWidget):
    """A little monitor showing the shell / HUD split at the chosen ratio."""

    def __init__(self):
        super().__init__()
        self.ratio, self.gap, self.hud, self.on, self.shell_label = 0.68, 12, True, True, "Shell"
        self.bg: QImage | None = None
        self.setMinimumSize(300, 196)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(340, 196)

    def set_state(self, **kw) -> None:
        for k, v in kw.items():
            setattr(self, k, v)
        self.update()

    def _pill(self, p: QPainter, rect: QRectF, text: str) -> None:
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(text) + 14
        th = p.fontMetrics().height() + 6
        r = QRectF(rect.center().x() - tw / 2, rect.center().y() - th / 2, tw, th)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(8, 12, 10, 215))
        p.drawRoundedRect(r, th / 2, th / 2)
        p.setPen(QColor("#c9d1d9"))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        stand_h = 16
        avail_w, avail_h = self.width() - 4, self.height() - stand_h - 4
        sw = min(avail_w, avail_h * 16 / 9)
        sh = sw * 9 / 16
        x0 = (self.width() - sw) / 2
        bezel = QRectF(x0, 2, sw, sh)
        # stand
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#232a33"))
        cx = bezel.center().x()
        p.drawRoundedRect(QRectF(cx - 6, bezel.bottom(), 12, stand_h - 5), 2, 2)
        p.drawRoundedRect(QRectF(cx - 34, bezel.bottom() + stand_h - 6, 68, 5), 2.5, 2.5)
        # bezel + screen
        p.setBrush(QColor("#05080a"))
        p.setPen(QPen(QColor("#30363d"), 1))
        p.drawRoundedRect(bezel, 7, 7)
        scr = bezel.adjusted(5, 5, -5, -5)
        clip = QPainterPath()
        clip.addRoundedRect(scr, 3, 3)
        p.save()
        p.setClipPath(clip)
        if self.bg is not None:
            p.drawImage(scr, self.bg)
        else:
            p.fillRect(scr, QColor("#0a0f0c"))
        panel_h = max(5.0, scr.height() * 0.055)
        area = QRectF(scr.left(), scr.top(), scr.width(), scr.height() - panel_h)
        p.fillRect(QRectF(scr.left(), area.bottom(), scr.width(), panel_h), QColor(8, 12, 10, 230))
        for i in range(3):
            p.fillRect(QRectF(scr.left() + 6 + i * 9, area.bottom() + panel_h * 0.25, 6, panel_h * 0.5),
                       QColor(GREEN if i == 0 else "#3e4c43"))
        if not self.on:
            self._pill(p, area, "Desk off: just your wallpaper")
            p.restore()
            p.end()
            return
        k = area.width() / 1920.0
        gap = self.gap * k
        split = area.width() * self.ratio
        shell = QRectF(area.left() + gap, area.top() + gap, split - gap * 1.5, area.height() - 2 * gap)
        hud = QRectF(area.left() + split + gap / 2, area.top() + gap, area.width() - split - gap * 1.5,
                     area.height() - 2 * gap)
        small = QFont(self.font())
        small.setPointSizeF(8)
        small.setBold(True)
        p.setFont(small)
        # shell
        p.setPen(QPen(QColor(GREEN), 1))
        p.setBrush(QColor(10, 15, 12, 235))
        p.drawRoundedRect(shell, 3, 3)
        lh = max(5.0, shell.height() / 11)
        for i, frac in enumerate((0.55, 0.8, 0.4, 0.65, 0.3)):
            y = shell.top() + 8 + lh * 1.4 + i * lh
            if y + 3 > shell.bottom() - lh:
                break
            p.fillRect(QRectF(shell.left() + 8, y, (shell.width() - 16) * frac, 2.5),
                       QColor(255, 255, 255, 40 if i % 2 else 70))
        p.setPen(QColor(GREEN_HI))
        p.drawText(QRectF(shell.left() + 8, shell.top() + 4, shell.width() - 16, lh * 1.4),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"❯ {self.shell_label}")
        p.setPen(QColor(MUTED))
        p.drawText(shell.adjusted(8, 0, -8, -6), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                   f"{self.ratio * 100:.0f}%")
        # HUD
        if self.hud:
            p.setPen(QPen(QColor(TEAL), 1))
            p.setBrush(QColor(10, 15, 12, 235))
            p.drawRoundedRect(hud, 3, 3)
            p.setPen(QColor("#5fd3c6"))
            p.drawText(QRectF(hud.left() + 6, hud.top() + 4, hud.width() - 12, lh * 1.4),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "HUD")
            colors = (GREEN, TEAL, VIOLET, BLUE)
            bh = max(3.0, (hud.height() - lh * 2 - 16) / 9)
            for i, (c, frac) in enumerate(zip(colors, (0.62, 0.45, 0.3, 0.75))):
                y = hud.top() + lh * 1.6 + 6 + i * bh * 2.1
                if y + bh > hud.bottom() - 4:
                    break
                p.fillRect(QRectF(hud.left() + 6, y, hud.width() - 12, bh), QColor(255, 255, 255, 18))
                p.fillRect(QRectF(hud.left() + 6, y, (hud.width() - 12) * frac, bh), QColor(c))
        else:
            pen = QPen(QColor(255, 255, 255, 60), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(hud, 3, 3)
            self._pill(p, hud, "no HUD")
        p.restore()
        p.end()


def _hypr_shell_switch(choice: str) -> str:
    cfg.set("hyprland.shell", choice)
    if desktop.current() == "hyprland" and shutil.which("aiws-hypr"):
        subprocess.call(["aiws-hypr", "shell", choice], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "now"
    return "next"


class AppearancePage(Page):
    title = "Appearance & desk"
    subtitle = ("Your colour theme (AIWS Geeko, or one of Omarchy's) for the desktop, terminals, btop and "
                "Omarchy's apps, the pinned desktop shell with its "
                "live HUD, and the power profile.")

    TARGETS = [("wallpaper", "Wallpaper"), ("desktop", "Desktop colours"), ("terminals", "Terminals"),
               ("btop", "btop")]

    def __init__(self, win):
        super().__init__(win)
        self.pal: dict = {}
        self._preview_started = False

        # -- theme
        c, l = card()
        top = QHBoxLayout()
        top.setSpacing(22)
        self.preview = RoundedImage(384, 216, "Rendering preview…")
        top.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignTop)
        right = QVBoxLayout()
        right.setSpacing(8)
        self.theme_name = label("AIWS Geeko", "cardTitle")
        self.theme_applied = badge("", "ok")
        self.theme_applied.hide()
        right.addLayout(hbox(self.theme_name, self.theme_applied))
        # AIWS Geeko and Omarchy's themes (`aiws theme list`)
        from .. import theme as _theme
        self.theme_combo = QComboBox()
        for t in _theme.themes():
            self.theme_combo.addItem(t["name"] + ("  (light)" if t["mode"] == "light" else ""), t["id"])
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(str(cfg.get("theme.name", "aiws-geeko")))))
        self.theme_combo.setMinimumWidth(240)
        self.theme_combo.activated.connect(self._theme_picked)
        right.addLayout(hbox(label("Theme", "kvKey"), self.theme_combo))
        self.theme_desc = label("", "cardSub", wrap=True)
        right.addWidget(self.theme_desc)
        right.addSpacing(4)
        self.sw_rows = QGridLayout()
        self.sw_rows.setHorizontalSpacing(12)
        self.sw_rows.setVerticalSpacing(8)
        right.addLayout(self.sw_rows)
        right.addStretch(1)
        top.addLayout(right, 1)
        l.addLayout(top)
        l.addWidget(sep())
        tl = QHBoxLayout()
        tl.setSpacing(18)
        tl.addWidget(label("Apply to", "kvKey"))
        self.targets: dict[str, QCheckBox] = {}
        for key, text in self.TARGETS:
            cb = QCheckBox(text)
            cb.setChecked(True)
            cb.toggled.connect(lambda _v: self._targets_changed())
            self.targets[key] = cb
            tl.addWidget(cb)
        tl.addStretch(1)
        self.b_theme = button("Apply AIWS Geeko theme", self.apply_theme, kind="primary",
                              icon=make_icon(("palette-symbolic", "draw-brush-symbolic"),
                                             "◐", "#0b1206"))
        tl.addWidget(self.b_theme)
        l.addLayout(tl)
        self.theme_result = label("", "small", wrap=True)
        self.theme_result.hide()
        l.addWidget(self.theme_result)
        self.sw_setup = ToggleSwitch(bool(cfg.get("theme.apply_on_setup", True)))
        self.sw_setup.toggled.connect(lambda v: save_setting("theme.apply_on_setup", v, win))
        l.addWidget(sep())
        l.addWidget(setting_row("Apply on first setup", "New users get the theme when `aiws setup` runs.",
                                self.sw_setup))
        l.addWidget(sep())
        self.sw_glass = ToggleSwitch(bool(cfg.get("theme.glass", True)))
        self.sw_glass.toggled.connect(self._glass_toggled)
        l.addWidget(setting_row("Glass",
                                "Your Breeze Dark look in frosted glass: see-through windows (90% the one you use, "
                                "80% the others) with the desktop blurred behind them, glass title bars, menus and "
                                "taskbar. Fullscreen games and video, media apps and the desk stay solid. Off puts "
                                "everything back. `aiws theme glass on|off`", self.sw_glass))
        self.lay.addWidget(c)

        # -- desk
        c, l = card("Desk", "A terminal pinned to the desktop with a live HUD beside it. On KDE both sit below "
                            "your windows on every virtual desktop; on Hyprland and Sway they tile on workspace 1.")
        row = QHBoxLayout()
        row.setSpacing(24)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.sw_desk = ToggleSwitch(bool(cfg.get("desktop.desk", True)))
        self.sw_desk.clicked.connect(self._desk_clicked)
        col.addWidget(setting_row("Pinned desktop shell + HUD", "Starts with your session.", self.sw_desk))
        col.addWidget(sep())
        self.shell_combo = QComboBox()
        self.shell_combo.addItem("Login shell", "shell")
        self.shell_combo.addItem("Default coding agent", "agent")
        self.shell_combo.setCurrentIndex(max(0, self.shell_combo.findData(cfg.get("desktop.desk_shell", "shell"))))
        self.shell_combo.setMinimumWidth(200)
        self.shell_combo.currentIndexChanged.connect(self._shell_changed)
        self.shell_desc = label("", "rowDesc", wrap=True)
        sr = QHBoxLayout()
        sr.setSpacing(18)
        sv = QVBoxLayout()
        sv.setSpacing(3)
        sv.addWidget(label("What the desktop shell opens", "rowTitle"))
        sv.addWidget(self.shell_desc)
        sr.addLayout(sv, 1)
        sr.addWidget(self.shell_combo, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(sr)
        col.addWidget(sep())
        self.sw_hud = ToggleSwitch(bool(cfg.get("desktop.desk_hud", True)))
        self.sw_hud.toggled.connect(self._hud_toggled)
        col.addWidget(setting_row("Live HUD", "CPU, memory, GPU and AI activity beside the shell.", self.sw_hud))
        col.addWidget(sep())
        self.ratio = QSlider(Qt.Orientation.Horizontal)
        self.ratio.setRange(50, 85)
        self.ratio.setPageStep(5)
        self.ratio.setValue(int(round(float(cfg.get("desktop.desk_ratio", 0.68) or 0.68) * 100)))
        self.ratio.setMinimumWidth(180)
        self.ratio_lbl = label("", "kvVal")
        self.ratio_lbl.setMinimumWidth(40)
        rw = QWidget()
        rl = QHBoxLayout(rw)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        rl.addWidget(self.ratio, 1)
        rl.addWidget(self.ratio_lbl)
        rw.setMinimumWidth(240)
        col.addWidget(setting_row("Shell width", "Share of the screen for the shell; the HUD gets the rest.", rw))
        self._ratio_timer = QTimer(self)
        self._ratio_timer.setSingleShot(True)
        self._ratio_timer.setInterval(350)
        self._ratio_timer.timeout.connect(
            lambda: save_setting("desktop.desk_ratio", round(self.ratio.value() / 100, 2), win))
        self.ratio.valueChanged.connect(self._ratio_changed)
        col.addWidget(sep())
        self.gap = QSpinBox()
        self.gap.setRange(0, 64)
        self.gap.setSuffix(" px")
        self.gap.setValue(int(cfg.get("desktop.desk_gap", 12) or 0))
        self.gap.setMinimumWidth(110)
        self.gap.valueChanged.connect(lambda v: self.schematic.set_state(gap=v))
        self.gap.editingFinished.connect(lambda: save_setting("desktop.desk_gap", self.gap.value(), win))
        col.addWidget(setting_row("Gap", "Space around and between the two panes.", self.gap))
        col.addWidget(sep())
        self.frame_combo = QComboBox()
        for key, text in (("bezel", "Thin green bezel"), ("none", "No frame"), ("titlebar", "Normal window borders")):
            self.frame_combo.addItem(text, key)
        cur = str(cfg.get("desktop.desk_frame", "bezel") or "bezel")
        self.frame_combo.setCurrentIndex(max(0, self.frame_combo.findData(cur)))
        self.frame_combo.setMinimumWidth(200)
        self.frame_combo.currentIndexChanged.connect(
            lambda _i: save_setting("desktop.desk_frame", self.frame_combo.currentData(), win))
        col.addWidget(setting_row("Window frame",
                                  "How the desk's panes are edged. Applies when the desk restarts.", self.frame_combo))
        col.addWidget(sep())
        self.sw_desk_glass = ToggleSwitch(bool(cfg.get("desktop.desk_glass", True)))
        self.sw_desk_glass.toggled.connect(self._desk_glass_toggled)
        col.addWidget(setting_row("See-through (Glass)",
                                  "The desk's shell and monitors show the wallpaper blurred behind them, like every "
                                  "terminal. Off = solid. Only while Glass is on, and with graphics acceleration "
                                  "(in a VM without 3D the desk stays solid to spare the CPU).", self.sw_desk_glass))
        col.addWidget(sep())
        self.sw_tiling = ToggleSwitch(str(cfg.get("keys.tiling", "off")) not in ("off", "False", "false", "kwin"))
        self.sw_tiling.toggled.connect(self._tiling_toggled)
        col.addWidget(setting_row("Auto-tiling windows",
                                  "Hyprland-style: windows snap into a grid as they open and move. Off = the normal "
                                  "openSUSE way of moving windows (default).", self.sw_tiling))
        row.addLayout(col, 3)
        sc = QVBoxLayout()
        sc.setSpacing(10)
        self.schematic = DeskSchematic()
        sc.addWidget(self.schematic)
        self.b_place = button("Put panels back", self.place_desk,
                              icon=make_icon(("view-grid-symbolic", "view-restore-symbolic"), "▦", TEXT),
                              tip="Move the desk's panels back into place - nothing is closed: the shell, "
                                  "running agents and monitors keep going")
        self.b_restart = button("Reset desk", self.restart_desk,
                                icon=make_icon(("view-refresh-symbolic",), "⟳", TEXT),
                                tip="Close the desk, rebuild its layout and placement, and start it fresh")
        self.desk_note = label("Panels out of place: Put panels back (nothing closes). Layout changes apply "
                               "when the desk is reset.", "small", wrap=True)
        sc.addLayout(hbox(self.b_place, self.b_restart))
        sc.addWidget(self.desk_note)
        sc.addStretch(1)
        row.addLayout(sc, 2)
        l.addLayout(row)
        self.lay.addWidget(c)

        # -- Omarchy style in KDE Plasma (each piece on its own switch)
        oc, ol = card("Omarchy style in KDE Plasma",
                      "The keyboard-driven tiling feel of Omarchy without leaving Plasma: nothing restarts, "
                      "your windows stay where they are. The full Omarchy desktop is the Switch Desktop button "
                      "next to AIWS.")
        tiling_on = str(cfg.get("keys.tiling", "off")) not in ("off", "False", "false", "kwin")
        self.sw_omarchy = ToggleSwitch(tiling_on and bool(cfg.get("plasma.top_bar", False)))
        self.sw_omarchy.toggled.connect(self._omarchy_toggled)
        ol.addWidget(setting_row("Omarchy style", "All of the below at once: auto-tiling, no title bars on tiled "
                                 "windows, the top bar, the taskbar out of the way.", self.sw_omarchy))
        ol.addWidget(sep())
        self.desktops_combo = QComboBox()
        for key, text in (("boxes", "Small boxes"), ("dots", "Dots"), ("numbers", "Numbers (like Omarchy)"),
                          ("pager", "openSUSE pager")):
            self.desktops_combo.addItem(text, key)
        i = self.desktops_combo.findData(str(cfg.get("plasma.desktops", "boxes")))
        self.desktops_combo.setCurrentIndex(max(0, i))
        self.desktops_combo.setMinimumWidth(190)
        self.desktops_combo.activated.connect(self._desktops_changed)
        ol.addWidget(setting_row("Desktops in the panel", "One compact row: small boxes or dots without numbers, "
                                 "or numbers like Omarchy's bar. Size and more: right-click it > Configure. "
                                 "openSUSE pager: the big grid with window outlines.", self.desktops_combo))
        self.sw_topbar = ToggleSwitch(bool(cfg.get("plasma.top_bar", False)))
        self.sw_topbar.toggled.connect(lambda v: self._plasma_bar(top=v))
        ol.addWidget(setting_row("Top bar", "Like Omarchy's Waybar: workspaces, the clock, AIWS and the tray.",
                                 self.sw_topbar))
        self.sw_autohide = ToggleSwitch(bool(cfg.get("plasma.taskbar_autohide", False)))
        self.sw_autohide.toggled.connect(lambda v: self._plasma_bar(hide=v))
        ol.addWidget(setting_row("Hide the taskbar", "It slides in when you point at the bottom edge.",
                                 self.sw_autohide))
        self.sw_tilebars = ToggleSwitch(bool(cfg.get("plasma.tile_no_titlebars", False)))
        self.sw_tilebars.toggled.connect(lambda v: self._tile_option("plasma.tile_no_titlebars", v))
        ol.addWidget(setting_row("No title bars on tiled windows", "With auto-tiling. Floating windows keep "
                                 "theirs.", self.sw_tilebars))
        self.sp_gaps = QSpinBox()
        self.sp_gaps.setRange(0, 48)
        self.sp_gaps.setSuffix(" px")
        self.sp_gaps.setValue(int(cfg.get("plasma.tile_gaps", 8) or 0))
        self.sp_gaps.setMinimumWidth(110)
        self.sp_gaps.editingFinished.connect(lambda: self._tile_option("plasma.tile_gaps", self.sp_gaps.value()))
        ol.addWidget(setting_row("Gaps between tiled windows", "With auto-tiling.", self.sp_gaps))
        self.lay.addWidget(oc)

        # -- AI Performance mode
        pc, pl = card("AI Performance mode",
                      "Everything at full speed for local AI. Switch it off for normal settings. "
                      "Also in the taskbar (the speedometer) and as `aiws perf on|off`.")
        self.sw_perf = ToggleSwitch(False)
        self.sw_perf.toggled.connect(self._perf_toggled)
        pl.addWidget(setting_row("Full speed for local AI",
                                 "Performance power profile and turbo, AI gets priority over the desktop, models "
                                 "stay loaded, background disk maintenance paused. Memory limits stay on, so the "
                                 "desktop cannot freeze. Stays on after a reboot until you switch it off.",
                                 self.sw_perf))
        self.perf_notes = label("", "small", wrap=True)
        pl.addWidget(self.perf_notes)
        self.lay.addWidget(pc)

        # -- power
        self.power_card, l = card("Power", "power-profiles-daemon decides how hard the CPU and GPU may run.")
        self.power_now = badge("…")
        l.addLayout(hbox(label("Current profile", "kvKey"), self.power_now))
        self.power_btns: dict[str, QPushButton] = {}
        bl = QHBoxLayout()
        bl.setSpacing(8)
        icons = {"performance": (("power-profile-performance-symbolic",), "⚡"),
                 "balanced": (("power-profile-balanced-symbolic",), "⚖"),
                 "power-saver": (("power-profile-power-saver-symbolic",), "☘")}
        self._power_icons = icons
        self._power_cur = ""
        for prof, text in Power.PROFILES:
            names, g = icons[prof]
            b = button(text, lambda pr=prof: self.set_power(pr), icon=make_icon(names, g, TEXT),
                       tip=Power.NAMES[prof] + f" ({prof})")
            b.setMinimumWidth(120)
            self.power_btns[prof] = b
            bl.addWidget(b)
        bl.addStretch(1)
        l.addLayout(bl)
        self.power_card.hide()
        self.lay.addWidget(self.power_card)
        self.lay.addStretch(1)
        self._sync_desk_widgets()

    # -- data
    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()
        if not self._preview_started:
            self._preview_started = True
            dpr = 2
            self.win.runner.run(render_wallpaper_preview, 384 * dpr, 216 * dpr, self.theme_combo.currentData(),
                                done=self._preview_done,
                                error=lambda e: (self.preview.set_image(None),
                                                 setattr(self.preview, "placeholder", f"No preview: {e}"),
                                                 self.preview.update()))
        applied = cfg.get("theme.applied", "")
        self.theme_applied.setVisible(bool(applied))
        set_badge(self.theme_applied, "Applied", "ok")
        # settings may have changed from a terminal (`aiws desk on`)
        self.sw_desk.set_quiet(bool(cfg.get("desktop.desk", True)))
        self._sync_desk_widgets()
        self.win.runner.run(Power.state, done=lambda st: gen == self._gen and self._power_done(st),
                            error=lambda e: self.power_card.hide())
        self._perf_sync()

    def _preview_done(self, res) -> None:
        img, pal = res
        self.pal = pal
        if img is None:
            img = swatch_pixmap(pal, 384 * 2, 216 * 2)
        self.preview.set_image(img)
        self.schematic.set_state(bg=img)
        self.theme_name.setText(pal.get("name", "AIWS Geeko"))
        self.theme_desc.setText(pal.get("description", ""))
        while self.sw_rows.count():                      # (a theme picked: the rows again)
            it = self.sw_rows.takeAt(0)
            w = it.widget() or None
            if w:
                w.deleteLater()
            elif it.layout():
                lay = it.layout()
                while lay.count():
                    c = lay.takeAt(0)
                    if c.widget():
                        c.widget().deleteLater()
        self.b_theme.setText(f"Apply {pal.get('name', 'AIWS Geeko')} theme")
        u, a = pal.get("ui", {}), pal.get("ansi", {})
        rows = [
            ("Accents", [(u.get(k), k.replace("_", " ")) for k in ("accent", "accent_bright", "accent_dark",
                                                                    "accent2", "link")]),
            ("Surfaces", [(u.get(k), k) for k in ("bg0", "bg1", "bg2", "bg3", "line", "fg_dim", "fg")]),
            ("Terminal", [(a.get(k), k) for k in ("black", "red", "green", "yellow", "blue", "magenta", "cyan",
                                                  "white")]),
            ("", [(a.get("bright_" + k), "bright " + k) for k in ("black", "red", "green", "yellow", "blue",
                                                                  "magenta", "cyan", "white")]),
        ]
        for r, (name, cols) in enumerate(rows):
            self.sw_rows.addWidget(label(name, "kvKey"), r, 0)
            h = QHBoxLayout()
            h.setSpacing(6)
            for colr, tip in cols:
                if colr:
                    h.addWidget(swatch(colr, tip))
            h.addStretch(1)
            self.sw_rows.addLayout(h, r, 1)
        self.sw_rows.setColumnStretch(1, 1)

    def _power_done(self, st: dict | None) -> None:
        self.power_card.setVisible(st is not None)
        if not st:
            return
        cur = st.get("current", "")
        self._power_cur = cur
        avail = st.get("profiles") or [p for p, _ in Power.PROFILES]
        set_badge(self.power_now, Power.NAMES.get(cur, cur or "unknown"),
                  {"performance": "warn", "power-saver": "info"}.get(cur, "ok"))
        for prof, b in self.power_btns.items():
            b.setEnabled(prof in avail)
            b.setProperty("kind", "primary" if prof == cur else "")
            b.setIcon(make_icon(*self._power_icons[prof], "#0b1206" if prof == cur else TEXT))
            repolish(b)
            if prof not in avail:
                b.setToolTip(f"{Power.NAMES[prof]} is not offered by this hardware")

    # -- theme
    def _theme_picked(self, _i: int) -> None:
        self.preview.set_image(None)
        self.win.runner.run(render_wallpaper_preview, 384 * 2, 216 * 2, self.theme_combo.currentData(),
                            done=self._preview_done, error=lambda e: None)
        self.theme_applied.setVisible(self.theme_combo.currentData() == cfg.get("theme.applied", ""))

    def _targets_changed(self) -> None:
        self.b_theme.setEnabled(any(cb.isChecked() for cb in self.targets.values()))

    def apply_theme(self) -> None:
        targets = [k for k, cb in self.targets.items() if cb.isChecked()]
        if not targets:
            return
        self.b_theme.setEnabled(False)
        self.theme_result.setText("Applying…")
        self.theme_result.show()

        theme_id = self.theme_combo.currentData() or "aiws-geeko"
        name = self.theme_combo.currentText().replace("  (light)", "")

        def work():
            from .. import theme
            cfg.set("theme.name", theme_id)
            want = list(targets)
            if shutil.which("start-aiws-hyprland"):
                want.append("hyprland")          # the AIWS Hyprland desktop matches too
            return theme.apply(want)

        def done(items):
            self._targets_changed()
            self.theme_result.setText("Applied:  " + "   ".join(f"✓ {i}" for i in items) if items else
                                      "Nothing to change for the selected targets on this desktop.")
            self.theme_applied.show()
            self.win.toast(f"{name} theme applied")

        def err(e):
            self._targets_changed()
            self.theme_result.setText(f"Failed: {e}")
            self.win.error("Could not apply the theme", e)

        self.win.runner.run(work, done=done, error=err)

    # -- desk
    def _sync_desk_widgets(self) -> None:
        on = self.sw_desk.isChecked()
        for w in (self.shell_combo, self.sw_hud, self.ratio, self.gap, self.b_restart):
            w.setEnabled(on)
        v = self.ratio.value()
        self.ratio_lbl.setText(f"{v}%")
        mode = self.shell_combo.currentData()
        no_agent = mode == "agent" and not cfg.get("agents.default")
        self.shell_desc.setText("Starts your default agent, then drops to the shell when it exits."
                                + ("  No default agent yet, so it opens the shell." if no_agent else "")
                                if mode == "agent" else "Your normal login shell with the AIWS greeting.")
        self.schematic.set_state(ratio=v / 100, gap=self.gap.value(), hud=self.sw_hud.isChecked(), on=on,
                                 shell_label="Agent" if mode == "agent" else "Shell")

    def _ratio_changed(self, _v: int) -> None:
        self._sync_desk_widgets()
        self._ratio_timer.start()

    def _shell_changed(self, _i: int) -> None:
        save_setting("desktop.desk_shell", self.shell_combo.currentData(), self.win)
        self._sync_desk_widgets()

    def _hud_toggled(self, v: bool) -> None:
        save_setting("desktop.desk_hud", v, self.win)
        self._sync_desk_widgets()

    def place_desk(self) -> None:
        def work() -> int:
            from .. import desk
            return desk.place()

        self.win.runner.run(work, done=lambda _r: self.desk_note.setText("Desk panels back in place."))

    def _desk_work(self, action: str) -> Callable[[], str]:
        def work() -> str:
            from .. import desk
            if action != "off" and desk._term() is None:
                return "terminal"  # kitty must be installed first: do it visibly
            if action == "restart":
                desk.reset()
            else:
                desk.enable(action == "on")
            return "ok"
        return work

    def _desk_clicked(self, on: bool) -> None:
        self._sync_desk_widgets()
        self.desk_note.setText("Starting the desk…" if on else "Stopping the desk…")

        def done(r):
            if r == "terminal":
                self.desk_note.setText("The desk needs kitty; installing it in a terminal.")
                self.win.terminal(aiws_cmd("desk", "on"), title="AIWS Desk")
                return
            self.desk_note.setText("Desk is on and starts with your session." if on else
                                   "Desk is off. Your desktop is back to normal.")
            self.win.toast(f"Desk {'on' if on else 'off'}")

        def err(e):
            self.sw_desk.set_quiet(not on)
            self._sync_desk_widgets()
            self.desk_note.setText(f"Failed: {e}")
            self.win.error("Could not change the desk", e)

        self.win.runner.run(self._desk_work("on" if on else "off"), done=done, error=err)

    def _desk_glass_toggled(self, on: bool) -> None:
        save_setting("desktop.desk_glass", bool(on), self.win)
        if self.sw_desk.isChecked():
            self.restart_desk()

    def restart_desk(self) -> None:
        self.b_restart.setEnabled(False)
        self.desk_note.setText("Restarting…")

        def done(r):
            self.b_restart.setEnabled(self.sw_desk.isChecked())
            if r == "terminal":
                self.win.terminal(aiws_cmd("desk", "restart"), title="AIWS Desk")
                return
            self.desk_note.setText("Desk reset with the current layout.")

        def err(e):
            self.b_restart.setEnabled(self.sw_desk.isChecked())
            self.desk_note.setText(f"Failed: {e}")

        self.win.runner.run(self._desk_work("restart"), done=done, error=err)

    # -- tiling
    def _omarchy_toggled(self, on: bool) -> None:
        self.sw_omarchy.setEnabled(False)

        def work():
            from .. import plasma
            return plasma.omarchy_style(on)

        def done(_r) -> None:
            self.sw_omarchy.setEnabled(True)
            for sw, v in ((self.sw_tiling, on), (self.sw_topbar, on), (self.sw_autohide, on), (self.sw_tilebars, on)):
                sw.blockSignals(True)
                sw.setChecked(v)
                sw.blockSignals(False)
            self.win.toast("Omarchy style " + ("on" if on else "off: the openSUSE layout"))

        self.win.runner.run(work, done=done, error=lambda e: (self.sw_omarchy.setEnabled(True),
                                                               self.win.error("Could not switch the style", e)))

    def _desktops_changed(self, _i: int) -> None:
        style = self.desktops_combo.currentData()

        def work():
            from .. import plasma
            notes = plasma.desktops_style(style)
            errors = [n for n in notes if n.startswith("error")]
            if errors:
                raise RuntimeError("; ".join(errors))
            return notes
        self.win.runner.run(work, done=lambda _r: self.win.toast("Desktops: " + self.desktops_combo.currentText()),
                            error=lambda e: self.win.error("Could not change the desktops widget", e))

    def _plasma_bar(self, top: bool | None = None, hide: bool | None = None) -> None:
        def work():
            from .. import plasma
            return plasma.omarchy_bar(top, hide)
        self.win.runner.run(work, done=lambda _r: self.win.toast("Panels updated"),
                            error=lambda e: self.win.error("Could not change the panels", e))

    def _tile_option(self, key: str, value) -> None:
        save_setting(key, value, self.win)

        def work():
            from .. import keys
            return keys.apply(with_hotkeys=False, quiet=True)
        self.win.runner.run(work, done=lambda _r: self.win.toast("Tiling updated"),
                            error=lambda e: self.win.error("Could not update tiling", e))

    def _tiling_toggled(self, on: bool) -> None:
        self.sw_tiling.setEnabled(False)
        save_setting("keys.tiling", "auto" if on else "off", self.win)

        def work():
            from .. import keys
            return keys.apply(with_hotkeys=False, quiet=True)

        def done(_r) -> None:
            self.sw_tiling.setEnabled(True)
            self.win.toast("Auto-tiling " + ("on" if on else "off: normal window moving"))

        self.win.runner.run(work, done=done,
                            error=lambda e: (self.sw_tiling.setEnabled(True), self.win.error("Could not switch tiling", e)))

    # -- glass
    def _glass_toggled(self, on: bool) -> None:
        self.sw_glass.setEnabled(False)

        def done(items) -> None:
            self.sw_glass.setEnabled(True)
            self.win.toast("Glass " + ("on" if on else "off"))

        def err(e) -> None:
            self.sw_glass.setEnabled(True)
            self.sw_glass.set_quiet(not on)
            self.win.error("Could not switch glass", e)

        from .. import glass
        self.win.runner.run(glass.set_glass, on, done=done, error=err)

    # -- AI Performance mode
    def _perf_sync(self) -> None:
        from .. import perfmode
        st = perfmode.status()
        self.sw_perf.set_quiet(st["on"])
        self.perf_notes.setText(("Active: " + " · ".join(st["notes"])) if st["on"] and st["notes"] else "")

    def _perf_toggled(self, on: bool) -> None:
        self.sw_perf.setEnabled(False)

        def work() -> int:
            return subprocess.run(aiws_cmd("perf", "on" if on else "off", "--json"),
                                  capture_output=True, text=True, timeout=180).returncode

        def done(rc: int) -> None:
            self.sw_perf.setEnabled(True)
            if rc != 0:
                self.win.error("Could not switch AI Performance mode", f"aiws perf exited with {rc}")
            else:
                self.win.toast("AI Performance mode " + ("on" if on else "off"))
            self._perf_sync()
            self.refresh()

        self.win.runner.run(work, done=done,
                            error=lambda e: (self.sw_perf.setEnabled(True),
                                             self.win.error("Could not switch AI Performance mode", e),
                                             self._perf_sync()))

    # -- power
    def set_power(self, prof: str) -> None:
        if prof == self._power_cur:
            return
        for b in self.power_btns.values():
            b.setEnabled(False)
        self.win.runner.run(Power.set, prof, done=lambda _c: (self.win.toast(f"Power profile: {Power.NAMES[prof]}"),
                                                               self.refresh()),
                            error=lambda e: (self.win.error("Could not change the power profile", e),
                                             self.refresh()))


# 8 ---- About -----------------------------------------------------------------

class HandsPage(Page):
    title = "AI Hands"
    subtitle = ("Lets your AI agents see the screen and use the mouse, keyboard and browser, with root when "
                "needed. Every action is logged; Meta+Ctrl+Esc stops it at once.")

    CAP_TEXT = {"input": ("Mouse and keyboard", "Click, type and press keys in any app."),
                "screen": ("See the screen", "Screenshots and reading text on screen."),
                "root": ("Administrator commands", "Run system commands as root (passwordless mode)."),
                "browser": ("Browser", "Drive a browser for web tasks.")}

    def __init__(self, win):
        super().__init__(win)
        from ..hands import guard
        self.guard = guard
        c, l = card("Status")
        self.state = badge("…")
        l.addLayout(hbox(label("AI desktop control", "kvKey"), self.state))
        self.sw_on = ToggleSwitch(bool(cfg.get("hands.enabled", True)))
        self.sw_on.toggled.connect(lambda v: (save_setting("hands.enabled", v, win), self.refresh()))
        l.addWidget(setting_row("Allow AI agents to use the desktop",
                                "Off: agents can still chat and code, but not touch your screen.", self.sw_on))
        l.addWidget(sep())
        self.b_stop = button("Stop the AI now", self._stop, kind="danger",
                             tip="Same as Meta+Ctrl+Esc: cancels everything in flight and blocks control")
        self.b_resume = button("Allow again", self._resume, kind="primary")
        l.addLayout(hbox(self.b_stop, self.b_resume))
        self.lay.addWidget(c)

        c, l = card("What the AI may do")
        self.caps: dict[str, ToggleSwitch] = {}
        for cap in guard.CAPS:
            title, desc = self.CAP_TEXT.get(cap, (cap, ""))
            sw = ToggleSwitch(bool(cfg.get(f"hands.{cap}", True)))
            sw.toggled.connect(lambda v, cap=cap: save_setting(f"hands.{cap}", v, win))
            self.caps[cap] = sw
            l.addWidget(setting_row(title, desc, sw))
        self.lay.addWidget(c)

        c, l = card("Recent AI actions", "The audit log: every tool an agent used on this desktop.")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(220)
        l.addWidget(self.log)
        l.addLayout(hbox(button("Connect to my agents", lambda: win.terminal(aiws_cmd("hands", "setup"),
                                                                             title="AIWS Hands"),
                                tip="aiws hands setup: input daemon + register the MCP server with every agent"),
                         button("Open full log", lambda: QDesktopServices.openUrl(
                             QUrl.fromLocalFile(str(guard.AUDIT_LOG))))))
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        g = self.guard
        try:
            st = g.summary()
        except Exception:  # noqa: BLE001
            st = {}
        if st.get("stopped"):
            set_badge(self.state, "Stopped (kill switch)", "warn")
        elif not cfg.get("hands.enabled", True):
            set_badge(self.state, "Off", "muted")
        elif st.get("in_control"):
            set_badge(self.state, "AI is using the desktop: " + ", ".join(st.get("in_control_by") or []), "warn")
        else:
            set_badge(self.state, "Ready", "ok")
        self.b_stop.setEnabled(not st.get("stopped"))
        self.b_resume.setEnabled(bool(st.get("stopped")))
        rows = []
        for e in reversed(g.tail(60)):
            t = time.strftime("%m-%d %H:%M:%S", time.localtime(e.get("t", 0)))
            rows.append(f"{t}  {'ok ' if e.get('ok') else 'ERR'}  {e.get('client') or 'agent'}: {e.get('tool')} "
                        f"{json.dumps(e.get('args', {}), ensure_ascii=False)[:120]}")
        self.log.setPlainText("\n".join(rows) or "No AI desktop actions yet.")

    def _stop(self) -> None:
        self.win.runner.run(lambda: subprocess.call(aiws_cmd("hands", "stop")), done=lambda _r: self.refresh())

    def _resume(self) -> None:
        self.win.runner.run(lambda: subprocess.call(aiws_cmd("hands", "resume")), done=lambda _r: self.refresh())


class AppsPage(Page):
    title = "Apps"
    subtitle = ("The AIWS app catalog: browsers, editors, creative and AI tools. Proprietary apps come from "
                "their vendors' signed repositories; everything is kept updated by `aiws update`.")

    def __init__(self, win):
        super().__init__(win)
        self.actions.addWidget(button("Update apps", lambda: win.terminal(aiws_cmd("apps", "update"),
                                                                          title="AIWS Apps")))
        self.box = QVBoxLayout()
        self.box.setSpacing(16)
        self.lay.addLayout(self.box)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            from .. import apps
            return apps.status()

        self.win.runner.run(work, done=lambda st: gen == self._gen and self._fill(st))

    def _fill(self, st: dict) -> None:
        while self.box.count():
            it = self.box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        groups: dict[str, list[dict]] = {}
        for a in st.get("apps", []):
            groups.setdefault(a.get("category") or "other", []).append(a)
        for cat in sorted(groups):
            names = {"ai": "AI", "dev": "Development", "3d": "3D", "gamedev": "Game development"}
            c, l = card(names.get(cat, cat.replace("-", " ").capitalize()))
            for a in sorted(groups[cat], key=lambda x: x["name"].lower()):
                desc = ("installed" + (f" · {a['version']}" if a.get("version") else "")) if a["installed"] \
                    else ("not installed" + (" · proprietary, from the vendor" if a.get("proprietary") else ""))
                if a.get("note"):
                    desc += f" · {a['note']}"
                if a["installed"]:
                    b = button("Remove", lambda aid=a["id"]: self.win.terminal(aiws_cmd("apps", "remove", aid),
                                                                              title="AIWS Apps"))
                else:
                    b = button("Install", lambda aid=a["id"]: self.win.terminal(aiws_cmd("apps", "install", aid),
                                                                               title="AIWS Apps"), kind="primary")
                l.addWidget(setting_row(a["name"], desc, b))
            self.box.addWidget(c)


class PluginsPage(Page):
    title = "Plugins"
    subtitle = ("Omarchy plugins on every desktop: bar widgets such as OmaStats or AI Usage, panels and services "
                "from Omarchy's marketplace. On AIWS Retro and Plasma each plugin widget is an item on your bar "
                "that moves like the others (right-click the bar › Enter Edit Mode). Plugins run as you, "
                "unsandboxed: read one before you add it.")
    KINDS = [("All kinds", ""), ("Bar widgets", "Bar widget"), ("Services", "Service"), ("Panels", "Panel"),
             ("Overlays", "Overlay")]
    SORTS = [("Most stars", "stars"), ("Newest", "new"), ("Name", "name")]
    SHOWN = 40

    def __init__(self, win):
        super().__init__(win)
        self.actions.addWidget(button("Update plugins", self._update_all))
        self.actions.addWidget(button("Marketplace website", lambda: QDesktopServices.openUrl(
            QUrl("https://plugins.omarchy.org/"))))
        self.catalog: list[dict] = []
        self.inst: dict = {}

        c, l = card("Installed", "Turned on: in Omarchy's shell on Hyprland, and on the AIWS Retro or Plasma bar.")
        self.inst_box = QVBoxLayout()
        self.inst_box.setSpacing(2)
        l.addLayout(self.inst_box)
        self.lay.addWidget(c)

        c, l = card("Add from a git URL", "Any Omarchy plugin repository (manifest.json at its top).")
        row = QHBoxLayout()
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://github.com/someone/omarchy-plugin.git")
        self.url.returnPressed.connect(lambda: self._add(self.url.text().strip()))
        row.addWidget(self.url, 1)
        row.addWidget(button("Add", lambda: self._add(self.url.text().strip()), kind="primary"))
        l.addLayout(row)
        self.lay.addWidget(c)

        c, l = card("Marketplace", "plugins.omarchy.org: thousands of community plugins. ✓ checked by the "
                    "marketplace, ★ GitHub stars.")
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search: usage, music, stats, weather...")
        self.search.textChanged.connect(lambda _t: self._search_later.start(250))
        row.addWidget(self.search, 1)
        self.kind = QComboBox()
        for t, v in self.KINDS:
            self.kind.addItem(t, v)
        self.kind.currentIndexChanged.connect(lambda _i: self._show_market())
        row.addWidget(self.kind)
        self.sort = QComboBox()
        for t, v in self.SORTS:
            self.sort.addItem(t, v)
        self.sort.currentIndexChanged.connect(lambda _i: self._show_market())
        row.addWidget(self.sort)
        self.verified = QCheckBox("✓ only")
        self.verified.toggled.connect(lambda _v: self._show_market())
        row.addWidget(self.verified)
        l.addLayout(row)
        self.market_note = label("Loading the marketplace...", "rowDesc", wrap=True)
        l.addWidget(self.market_note)
        self.market_box = QVBoxLayout()
        self.market_box.setSpacing(2)
        l.addLayout(self.market_box)
        self.lay.addWidget(c)
        self.lay.addStretch(1)
        self._search_later = QTimer(self)
        self._search_later.setSingleShot(True)
        self._search_later.timeout.connect(self._show_market)

    @staticmethod
    def _clear(box: QVBoxLayout) -> None:
        while box.count():
            it = box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            from .. import plugins
            return plugins.status()

        self.win.runner.run(work, done=lambda st: gen == self._gen and self._fill(st),
                            error=lambda e: self.win.toast(f"Plugins: {e}"))
        if not self.catalog:
            def market():
                from .. import plugins
                return plugins.catalog()
            self.win.runner.run(market, done=self._got_catalog,
                                error=lambda e: self.market_note.setText(f"The marketplace could not be read: {e}"))

    def _fill(self, st: dict) -> None:
        self.inst = st.get("installed") or {}
        self._clear(self.inst_box)
        if not self.inst:
            self.inst_box.addWidget(label("None yet: add one from the marketplace below.", "rowDesc"))
        for pid, s in sorted(self.inst.items(), key=lambda kv: str(kv[1]["name"]).lower()):
            widget = "bar-widget" in (s.get("kinds") or [])
            desc = f"{pid} · {s.get('version') or '?'}"
            if s["on"] and widget and s.get("on_bar") is False:
                desc += " · no item on the bar"
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            if s["on"] and widget and s.get("on_bar") is False:
                h.addWidget(button("Put on the bar", lambda p=pid: self._do(f"{p}: on the bar", "put_on_bar", p)))
            if s["on"] and not widget and any(k in (s.get("kinds") or []) for k in ("panel", "overlay")):
                h.addWidget(button("Open", lambda p=pid: self._do(f"{p}: opened", "ipc", "shell", "toggle", p, "{}")))
            h.addWidget(button("Remove", lambda p=pid, n=s["name"]: self._remove(p, n)))
            sw = ToggleSwitch(bool(s["on"]))
            sw.toggled.connect(lambda v, p=pid: self._do(f"{p}: {'on' if v else 'off'}",
                                                         "turn_on" if v else "turn_off", p))
            h.addWidget(sw)
            self.inst_box.addWidget(setting_row(str(s["name"]), desc, box))
        if st.get("session_kde"):
            on = any(s["on"] for s in self.inst.values())
            self.inst_box.addWidget(label(
                "Omarchy's shell draws them: " + ("running" if st.get("host") else "not running")
                + ("" if on else " (no plugin is on)"), "rowDesc"))
        if self.catalog:
            self._show_market()

    def _do(self, what: str, fn: str, *args) -> None:
        def work():
            from .. import plugins
            return getattr(plugins, fn)(*args)
        self.win.toast(f"{what}...")
        self.win.runner.run(work, done=lambda _r: (self.win.toast(what), self.refresh()),
                            error=lambda e: (self.win.error("Plugins", str(e)), self.refresh()))

    def _add(self, url: str) -> None:
        if not url:
            return
        if not self.win.ask("Add an Omarchy plugin",
                            f"{url}\n\nA plugin runs inside Omarchy's shell as you, unsandboxed: it can read "
                            "your files and run programs. Add it only if you trust it (read its code first).",
                            ok="Add it"):
            return
        self.url.clear()
        self._do(f"added {url.rstrip('/').rsplit('/', 1)[-1]}", "add", url)

    def _remove(self, pid: str, name: str) -> None:
        if self.win.ask("Remove a plugin", f"Turn {name} off and delete it ({pid})?", ok="Remove", danger=True):
            self._do(f"{name} removed", "remove", pid)

    def _update_all(self) -> None:
        def work():
            from .. import plugins
            return plugins.update()
        self.win.toast("Updating plugins...")
        self.win.runner.run(work, done=lambda r: (self.win.toast(
            "Plugins: " + (", ".join(f"{k} {v}" for k, v in r.items()) or "none installed")), self.refresh()),
            error=lambda e: self.win.error("Plugins", str(e)))

    def _got_catalog(self, items: list) -> None:
        self.catalog = items or []
        self._show_market()

    def _show_market(self) -> None:
        from .. import plugins
        self._clear(self.market_box)
        words = [w for w in self.search.text().lower().split() if w]
        kind = self.kind.currentData() or ""
        items = []
        for p in self.catalog:
            if p.get("status") == "Built in":
                continue
            if kind and kind not in str(p.get("kind") or ""):
                continue
            if self.verified.isChecked() and p.get("verificationStatus") != "verified":
                continue
            hay = " ".join(str(p.get(k) or "") for k in ("name", "id", "description", "tags", "author", "category")).lower()
            if all(w in hay for w in words):
                items.append(p)
        how = self.sort.currentData()
        if how == "new":
            items.sort(key=lambda p: str(p.get("addedAt") or ""), reverse=True)
        elif how == "name":
            items.sort(key=lambda p: str(p.get("name") or "").lower())
        else:
            items.sort(key=lambda p: -int(p.get("stars") or 0))
        self.market_note.setText(f"{len(items)} plugins" + (f", the first {self.SHOWN} shown" if len(items) > self.SHOWN else "")
                                 + (" · nothing matches" if not items else ""))
        for p in items[:self.SHOWN]:
            pid = str(p.get("id"))
            mark = "✓ " if p.get("verificationStatus") == "verified" else ""
            meta = [f"★{int(p.get('stars') or 0)}", str(p.get("kind") or ""), str(p.get("category") or ""),
                    f"by {p.get('author')}" if p.get("author") else ""]
            desc = " · ".join(m for m in meta if m) + "\n" + str(p.get("description") or "")
            note = plugins.plasma_note(p)
            extra = plugins.install_extra(p)
            if note:
                desc += f"\n{note}"
            if extra:
                desc += "\nIts install also runs: " + " && ".join(extra) + " (set that up by hand)"
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            repo = str(p.get("repo") or "")
            if repo.startswith("https://"):
                h.addWidget(button("Code", lambda u=repo: QDesktopServices.openUrl(QUrl(u)), tip=repo))
            url = plugins.install_url(p)
            if pid in self.inst:
                b = button("Installed")
                b.setEnabled(False)
            elif url and str(p.get("installAvailable")) == "True":
                b = button("Add", lambda u=url: self._add(u), kind="primary")
            else:
                b = button("Manual setup")
                b.setEnabled(False)
                b.setToolTip(str(p.get("installNote") or "This one has its own installer: see its code page."))
            h.addWidget(b)
            self.market_box.addWidget(setting_row(mark + str(p.get("name") or pid), desc, box))


class GamingPage(Page):
    title = "Gaming"
    subtitle = ("Ready to play, SteamOS style: Steam with Proton for Windows games, Steam Game Mode, GameMode, "
                "MangoHud and controllers. AMD and Intel drivers are built in; NVIDIA's driver installs itself "
                "on the first boot with the internet.")

    def __init__(self, win):
        super().__init__(win)
        self.actions.addWidget(button("Steam", lambda: subprocess.Popen(["steam"], start_new_session=True,
                                                                        stdout=subprocess.DEVNULL,
                                                                        stderr=subprocess.DEVNULL)))
        c, l = card("Game Mode", "Steam's console interface full screen (gamescope), as on a Steam Deck. "
                                 "Back to the desktop: Steam > Power > Switch to Desktop.")
        l.addWidget(setting_row("Start Game Mode", "Logs out of this desktop and into Game Mode",
                                button("Game Mode", lambda: subprocess.Popen(aiws_cmd("game", "mode"),
                                                                             start_new_session=True), kind="primary")))
        self.lay.addWidget(c)
        c, l = card("This PC")
        self.kv = QGridLayout()
        self.kv.setHorizontalSpacing(18)
        self.kv.setVerticalSpacing(6)
        l.addLayout(self.kv)
        self.drv = button("Install NVIDIA's driver", lambda: win.terminal(aiws_cmd("game", "driver"),
                                                                          title="NVIDIA driver"), kind="primary")
        self.drv.setVisible(False)
        l.addLayout(hbox(self.drv))
        self.lay.addWidget(c)
        c, l = card("Tips")
        for t in ("Windows games: Steam > Settings > Compatibility > Steam Play (on by default; pick a Proton "
                  "version per game in its Properties).",
                  "FPS overlay: launch option  mangohud %command%  ·  CPU/GPU boost: gamemoderun %command%",
                  "GOG, Epic and Amazon games: Heroic. Other launchers and installers: Lutris.",
                  "Controllers work in Steam and Game Mode: Xbox, PlayStation (DualShock/DualSense), Switch Pro, "
                  "Steam Controller and Steam Deck."):
            l.addWidget(label("• " + t, "muted", wrap=True))
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            from .. import gaming
            return gaming.status()

        self.win.runner.run(work, done=lambda st: gen == self._gen and self._fill(st))

    def _fill(self, st: dict) -> None:
        while self.kv.count():
            it = self.kv.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        rows = []
        for g in st.get("gpus", []):
            rows.append((f"GPU ({g['vendor'].upper()})", g["driver"] or "no driver loaded",
                         "ok" if g["driver"] else "warn"))
        vk = list(dict.fromkeys(st.get("vulkan") or []))
        rows.append(("Vulkan", ", ".join(vk) or "no hardware Vulkan device", "ok" if vk else "warn"))
        if st.get("nvidia"):
            rows.append(("NVIDIA driver", "installed" if st.get("nvidia_driver") else
                         (st.get("driver_note") or "open driver for now; NVIDIA's installs when online"),
                         "ok" if st.get("nvidia_driver") else "info"))
        rows += [
            ("Steam", "installed" if st.get("steam") else "not installed", "ok" if st.get("steam") else "warn"),
            ("Game Mode", "ready" if st.get("game_mode") and st.get("os_session_select") else "not installed",
             "ok" if st.get("game_mode") else "warn"),
            ("GameMode boost", "ready" if st.get("gamemode_group") else
             ("after the next restart" if st.get("gamemode") else "not installed"),
             "ok" if st.get("gamemode_group") else "info"),
            ("MangoHud", "installed" if st.get("mangohud") else "not installed", "ok" if st.get("mangohud") else "muted"),
            ("NTSYNC", "on" if st.get("ntsync") else "off", "ok" if st.get("ntsync") else "muted"),
        ]
        for i, (k, v, kind) in enumerate(rows):
            self.kv.addWidget(label(k, "kvKey"), i, 0)
            bd = badge()
            set_badge(bd, v, kind)
            self.kv.addWidget(bd, i, 1, Qt.AlignmentFlag.AlignLeft)
        self.drv.setVisible(bool(st.get("nvidia")) and not st.get("nvidia_driver"))


class HealthPage(Page):
    title = "Health"
    subtitle = ("AIWS Core keeps the system responsive and bootable: memory guard, self-healing services, "
                "automatic rollback after a bad update, crash reports you can hand to your AI.")

    def __init__(self, win):
        super().__init__(win)
        self.actions.addWidget(button("Full report", lambda: win.terminal(
            ["sh", "-c", "aiws doctor | less -R"], title="AIWS Doctor", keep=False)))
        self.actions.addWidget(button("Diagnose with AI", lambda: win.terminal(
            aiws_cmd("doctor", "--agent"), title="AIWS Doctor", keep=False), kind="primary"))
        c, l = card("AIWS Core")
        self.kv = QGridLayout()
        self.kv.setHorizontalSpacing(18)
        self.kv.setVerticalSpacing(6)
        l.addLayout(self.kv)
        self.lay.addWidget(c)
        c, l = card("Home backups", "Off by default (they take space). Daily, incremental, to a folder you "
                                    "choose, best on another disk. Caches, AI models and VM images are left out.")
        self.bk_state = badge("…")
        l.addLayout(hbox(label("Backups", "kvKey"), self.bk_state))
        self.bk_on = button("Turn on…", self._backup_on, kind="primary")
        self.bk_now = button("Back up now", lambda: win.terminal(aiws_cmd("backup", "now"), title="AIWS Backup"))
        self.bk_restore = button("Restore latest…", lambda: win.terminal(
            aiws_cmd("backup", "restore"), title="AIWS Backup"),
            tip="Copies the latest backup into ~/Restored-<date>; your current files are not touched")
        self.bk_off = button("Turn off", lambda: self.win.runner.run(
            lambda: subprocess.call(aiws_cmd("backup", "off")), done=lambda _r: self.refresh()))
        l.addLayout(hbox(self.bk_on, self.bk_now, self.bk_restore, self.bk_off))
        self.lay.addWidget(c)
        c, l = card("Recent events", "Warnings, crashes, rollbacks and what Core did about them.")
        self.events = QPlainTextEdit()
        self.events.setReadOnly(True)
        self.events.setMinimumHeight(240)
        l.addWidget(self.events)
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            from .. import doctor, glass
            st = doctor.core_state()
            ev = doctor.core_events(40)
            return st, ev, glass.better_blur_installed()

        self.win.runner.run(work, done=lambda r: gen == self._gen and self._fill(*r))
        from .. import backup
        b = backup.status()
        if not b["enabled"]:
            set_badge(self.bk_state, "Off", "muted")
        else:
            last = b["last"]
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(last["t"])) if last.get("t") else "not yet"
            set_badge(self.bk_state, f"On → {b['target']} · last {when}"
                      + ("" if b["available"] else " · drive not plugged in"), "ok" if last.get("ok", True) else "warn")
        for w_, on in ((self.bk_on, not b["enabled"]), (self.bk_now, b["enabled"]),
                       (self.bk_restore, b["available"]), (self.bk_off, b["enabled"])):
            w_.setVisible(on)

    def _backup_on(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Back up your home folder to… (best on another disk)",
                                             "/run/media")
        if d:
            self.win.terminal(aiws_cmd("backup", "on", d), title="AIWS Backup")

    def _fill(self, st: dict, ev: list[dict], frost: bool) -> None:
        while self.kv.count():
            it = self.kv.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        age = int(time.time()) - int(st.get("t", 0) or 0)
        b = st.get("boot", {}) or {}
        rows = [
            ("Core", "running" if st and age < 60 else "not running", "ok" if st and age < 60 else "warn"),
            ("Memory pressure", f"{float(st.get('psi_some', 0) or 0):.1f}% (stall {float(st.get('psi_full', 0) or 0):.1f}%)",
             "ok" if float(st.get("psi_some", 0) or 0) < 20 else "warn"),
            ("Disk free", f"{st.get('disk_free_pct', '?')}%", "ok"),
            ("Failed services", ", ".join(st.get("failed_units") or []) or "none",
             "ok" if not st.get("failed_units") else "warn"),
            ("Rollback", f"armed · known-good snapshot {b.get('known_good', '?')}", "ok"),
            ("AI Performance mode", "on" if st.get("ai_performance") else "off", "info"),
            ("Glass frost", "active" if frost else "KWin blur (frost effect being rebuilt or not installed)",
             "ok" if frost else "muted"),
        ]
        for i, (k, v, kind) in enumerate(rows):
            self.kv.addWidget(label(k, "kvKey"), i, 0)
            bd = badge()
            set_badge(bd, v, kind)
            self.kv.addWidget(bd, i, 1, Qt.AlignmentFlag.AlignLeft)
        lines = [f"{time.strftime('%m-%d %H:%M', time.localtime(e.get('t', 0)))}  {e.get('level', ''):5} "
                 f"{e.get('kind', '')}: {e.get('msg', '')}" for e in reversed(ev)]
        self.events.setPlainText("\n".join(lines) or "Nothing has happened yet.")


class AboutPage(Page):
    title = "About"
    subtitle = ""

    def __init__(self, win):
        super().__init__(win)
        hero, hl = card(name="hero")
        top = QHBoxLayout()
        top.setSpacing(18)
        logo = QLabel()
        logo.setPixmap(app_logo(72))
        top.addWidget(logo, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(4)
        v.addWidget(label("OpenSUSE AIWS", "bigTitle"))
        v.addWidget(label(f"Version {__version__}  ·  Control Center", "muted"))
        v.addSpacing(6)
        v.addWidget(label("An AI-workstation layer for openSUSE Tumbleweed: coding agents, private local models, "
                          "one-step updates and a live monitor, on whichever desktop you chose.", "muted", wrap=True))
        top.addLayout(v, 1)
        hl.addLayout(top)
        self.lay.addWidget(hero)

        row = QHBoxLayout()
        row.setSpacing(14)
        c, l = card("Links")
        for text, url in (("openSUSE Tumbleweed", "https://get.opensuse.org/tumbleweed/"),
                          ("Ollama: local model runtime", "https://ollama.com"),
                          ("Strata: GPU inference engine", "https://github.com/Niko1221/Strata"),
                          ("Omarchy: the inspiration", "https://omarchy.org")):
            l.addWidget(label(f"<a style='color:{TEAL}; text-decoration:none' href='{url}'>{text}</a>"
                              f"<span style='color:{DIM}'>  ·  {url}</span>", rich=True))
        l.addStretch(1)
        row.addWidget(c, 1)
        c, l = card("Your files")
        for text, p in (("Settings", paths.USER_SETTINGS), ("Shared agent rules", paths.AGENTS_MD),
                        ("Update log", paths.UPDATE_LOG)):
            h = QHBoxLayout()
            v = QVBoxLayout()
            v.setSpacing(1)
            v.addWidget(label(text, "rowTitle"))
            pl = label(tilde(p).replace("/", "/\u200b"), "rowDesc", wrap=True)
            pl.setToolTip(str(p))
            pl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v.addWidget(pl)
            h.addLayout(v, 1)
            h.addWidget(button("Open folder", lambda p=p: self._open_dir(p)))
            l.addLayout(h)
        l.addStretch(1)
        row.addWidget(c, 1)
        self.lay.addLayout(row)

        c, l = card("Welcome tour", "Keys, signing in to your agent, local AI and AI Hands in five short pages.")
        self.sw_welcome = ToggleSwitch(bool(cfg.get("welcome.on_first_login", False)))
        self.sw_welcome.toggled.connect(lambda v: save_setting("welcome.on_first_login", v, win))
        l.addWidget(setting_row("Show at first login", "For new users of this PC (off by default).", self.sw_welcome))
        l.addLayout(hbox(button("Open the tour", lambda: subprocess.Popen(
            aiws_cmd("welcome"), start_new_session=True), kind="primary")))
        self.lay.addWidget(c)

        cred = label("AI features inspired by Omarchy (MIT); built on openSUSE Tumbleweed", "muted", wrap=True)
        cred.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lay.addSpacing(6)
        self.lay.addWidget(cred)
        self.lay.addStretch(1)

    def _open_dir(self, p: Path) -> None:
        d = p.parent
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))


# ---- main window --------------------------------------------------------------

class RetroPage(Page):
    title = "AIWS Retro"
    subtitle = ("The 80s/90s phosphor workstation: a desktop of its own, built on KDE Plasma (every app, setting "
                "and update works the same), with its own bar, launcher, window frames, login, lock and boot "
                "screens. Your openSUSE Plasma desktop keeps its own look.")
    PRESETS = (("Green", "#33ff66", "P1, the classic terminal"), ("Amber", "#ffb000", "P3, easy on the eyes"),
               ("White", "#d8ecff", "P4, paper white"))

    def __init__(self, win):
        super().__init__(win)
        self.st: dict = {}
        self._live_pending: dict = {}      # settings applied as their sliders move (_live)
        self._live_busy = False
        c, l = card("Your desktop", "openSUSE Plasma and AIWS Retro are both built on KDE Plasma, so one runs at "
                                    "a time: switching logs out and straight back in (save your work first). "
                                    "Hyprland runs next to either one.")
        self.state = label("", "rowTitle", wrap=True)
        l.addWidget(self.state)
        self.to_retro = button("Switch to AIWS Retro", lambda: self._switch(True), kind="primary")
        self.to_plasma = button("Switch to openSUSE Plasma", lambda: self._switch(False))
        l.addLayout(hbox(self.to_retro, self.to_plasma))
        self.lay.addWidget(c)

        c, l = card("Phosphor colour", "The colour of the whole retro desktop, its login, lock and boot screens "
                                       "and the Hyprland desktop next to it.")
        row = []
        for name, hexv, tip in self.PRESETS:
            b = button(name, lambda h=hexv: self._color(h), tip=tip)
            b.setStyleSheet(f"QPushButton {{ border-left: 6px solid {hexv}; }}")
            row.append(b)
        row.append(button("Any colour…", self._pick, tip="Pick any RGB colour"))
        self.swatch = QLabel()
        self.swatch.setFixedSize(54, 26)
        if RETRO:
            glow(self.swatch, radius=18)
        row.append(self.swatch)
        self.hexlbl = label("", "mono")
        row.append(self.hexlbl)
        l.addLayout(hbox(*row))
        # the font, and the accents: each follows the phosphor until you pick your own
        self.font_box = QComboBox()
        self.font_box.setMinimumWidth(240)
        self.font_box.currentIndexChanged.connect(self._font_chosen)
        l.addWidget(setting_row("Font", "Menus, windows, terminals and editors (monospaced fonts installed here)",
                                self.font_box))
        self.accent_btns: dict[str, tuple[QPushButton, QPushButton]] = {}
        from .. import retro_art
        titles = {"highlight": "Highlight", "selection": "Selection", "warning": "Warning", "error": "Error",
                  "link": "Links"}
        for name, desc in retro_art.ACCENTS.items():
            sw = QPushButton()
            sw.setFixedSize(54, 26)
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.clicked.connect(lambda _c=False, n=name: self._accent_pick(n))
            auto = button("Auto", lambda n=name: self._apply("set_accent", n, "auto"),
                          tip="Follow the phosphor colour again")
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(sw)
            h.addWidget(auto)
            l.addWidget(setting_row(titles[name], desc + " · click the swatch to pick", w))
            self.accent_btns[name] = (sw, auto)
        self.lay.addWidget(c)

        c, l = card("Colours on screen", "How everything on screen is coloured - pictures, websites, videos, games "
                                         "and every app's icons, changed on the fly as they are shown.")
        self.modes = {}
        for key, name, desc in (("blend", "Phosphor and 80s colour",
                                 "The phosphor and soft paper colour blended: greys take the phosphor, colours stay (default)."),
                                ("phosphor", "Phosphor only",
                                 "Everything in your one phosphor colour, like a real terminal."),
                                ("muted", "Paper colour",
                                 "Colour like an e-paper or NXTPAPER screen: matte, soft colours, warm paper whites, soft ink blacks."),
                                ("full", "Full colour", "Pictures and videos as they are (photo and video work).")):
            rb = QRadioButton(name)
            rb.toggled.connect(lambda on, k=key: on and self._colors(k))
            self.modes[key] = rb
            l.addWidget(setting_row(name, desc, rb))
            if key == "blend":      # how much colour the blend keeps
                self.strength = QSlider(Qt.Orientation.Horizontal)
                self.strength.setRange(0, 100)
                self.strength.setSingleStep(5)
                self.strength.setPageStep(10)
                self.strength.setMinimumWidth(240)
                self.strength_val = label("", "kvVal")
                self.strength.valueChanged.connect(lambda v: self.strength_val.setText(f"{v}%"))
                self.strength.valueChanged.connect(lambda _v: self._strength())
                sw = QWidget()
                sh = QHBoxLayout(sw)
                sh.setContentsMargins(0, 0, 0, 0)
                sh.addWidget(self.strength, 1)
                sh.addWidget(self.strength_val)
                self.strength_row = setting_row("Colour strength", "Left: all phosphor · right: soft paper colour",
                                                sw)
                l.addWidget(self.strength_row)
        self.lay.addWidget(c)

        c, l = card("See-through windows", "Like the openSUSE desktop's Glass: windows a little transparent (90 % the "
                                           "one you use, 80 % the others) with the desktop blurred behind them; "
                                           "fullscreen games and video stay solid. Off: solid and sharp.")
        self.glass = QCheckBox("See-through windows")
        self.glass.toggled.connect(self._glass)
        l.addWidget(setting_row("Glass", "Applies at once", self.glass))
        self.lay.addWidget(c)

        c, l = card("Taskbar", "The bar along the screen: where it is, how big, when it shows, its colours "
                               "and what is on it. Everything applies at once.")
        self.bar: dict[str, QComboBox] = {}
        for name, title, desc, items in (
                ("position", "Position", "Along the bottom or the top of the screen",
                 (("Bottom", "bottom"), ("Top", "top"))),
                ("size", "Size", "How tall the bar is", (("Small", "small"), ("Normal", "normal"), ("Large", "large"))),
                ("hide", "Hide", "Auto-hide: shows when the pointer touches the screen edge · Dodge windows: hides "
                                 "while a window covers it",
                 (("Never", "never"), ("Auto-hide", "auto"), ("Dodge windows", "dodge"))),
                ("colours", "Colours", "Phosphor only: every tray icon in the one colour · Like the screen: tray "
                                       "icons keep some of their colour, like everything else",
                 (("Phosphor only", "phosphor"), ("Like the screen", "paper")))):
            box = QComboBox()
            for text, data in items:
                box.addItem(text, data)
            box.currentIndexChanged.connect(lambda _i, n=name, b=box: self._apply("set_bar", n, b.currentData()))
            l.addWidget(setting_row(title, desc, box))
            self.bar[name] = box
        self.stripe = QCheckBox("Colour stripe")
        self.stripe.toggled.connect(lambda on: self._apply("set_bar_stripe", on))
        l.addWidget(setting_row("Colour stripe", "The era's rainbow stripe along the top edge of the bar "
                                                 "(a bar at the bottom)", self.stripe))
        self.pager = QComboBox()
        self.pager.addItem("2 x 2 grid", "grid")
        self.pager.addItem("One row", "row")
        self.pager.currentIndexChanged.connect(lambda _i: self._apply("set_pager", self.pager.currentData()))
        l.addWidget(setting_row("Desktops", "The numbered desktop boxes", self.pager))
        self.l_icons = QCheckBox("Show icons")
        self.l_icons.toggled.connect(lambda on: self._apply("set_launcher_icons", on))
        l.addWidget(setting_row("☰ APPS launcher: app icons", "Each app's phosphor line icon before its name",
                                self.l_icons))
        self.lay.addWidget(c)

        c, l = card("Customise", "Make the retro desktop yours. Everything applies at once.")
        self.every = QCheckBox("Every app")
        self.every.toggled.connect(lambda on: self._apply("set_phosphor_all", on))
        l.addWidget(setting_row("Every app in the phosphor",
                                "Each app's interface drawn in the phosphor, so anything you install matches the "
                                "desktop, whatever it is made with. Its pictures (photos, websites' images, video, "
                                "artwork) keep the colours chosen above, and so do fullscreen games and films.",
                                self.every))
        self.color_apps = QLineEdit()
        self.color_apps.setMinimumWidth(240)
        self.color_apps.editingFinished.connect(
            lambda: self._apply("set_color_apps", [x for x in self.color_apps.text().replace(" ", "").split(",") if x]))
        l.addWidget(setting_row("Keep colours for",
                                "Only these show the colours chosen above (and anything fullscreen): AIWS, the "
                                "terminals and games by default. Add an app here for photo or video work "
                                "(window names, comma-separated; name* for a prefix)", self.color_apps))
        self.web_apps = QLineEdit()
        self.web_apps.setMinimumWidth(240)
        self.web_apps.editingFinished.connect(
            lambda: self._apply("set_web_apps", [x for x in self.web_apps.text().replace(" ", "").split(",") if x]))
        l.addWidget(setting_row("Web pages",
                                "Browsers and web apps: every image, logo and video on a page keeps the colours "
                                "chosen above, the page itself turns phosphor (window names; name* for a prefix)",
                                self.web_apps))
        self.mono_apps = QLineEdit()
        self.mono_apps.setPlaceholderText("org.kde.discover, steam")
        self.mono_apps.setMinimumWidth(240)
        self.mono_apps.editingFinished.connect(
            lambda: self._apply("set_phosphor_apps", [x for x in self.mono_apps.text().replace(" ", "").split(",") if x]))
        l.addWidget(setting_row("Always in phosphor",
                                "Apps you want drawn entirely in the phosphor, pictures too - none by default: every "
                                "app's pictures get the paper colour (window names, comma-separated; name* for a "
                                "prefix)", self.mono_apps))
        self.lay.addWidget(c)

        c, l = card("Screensaver", "Digital rain in the phosphor over the blurred desktop. Any key or a mouse "
                                   "move ends it; the lock screen still comes at its own time.")
        self.saver_on = ToggleSwitch(True)
        self.saver_on.toggled.connect(lambda on: self._apply("set_screensaver_on", on))
        l.addWidget(setting_row("Screensaver", "On or off", self.saver_on))
        self.saver = QSpinBox()
        self.saver.setRange(1, 240)
        self.saver.setSuffix(" min")
        self.saver.editingFinished.connect(lambda: self._apply("set_screensaver", self.saver.value()))
        l.addWidget(setting_row("Start after", "This long without input", self.saver))
        self.saver_where = QComboBox()
        self.saver_where.addItem("Every screen", "all")
        self.saver_where.addItem("Main screen only", "primary")
        self.saver_where.currentIndexChanged.connect(
            lambda _i: self._apply("set_screensaver_screens", self.saver_where.currentData()))
        l.addWidget(setting_row("Screens", "Where the rain falls", self.saver_where))
        self.saver_videos = QCheckBox("Even then")
        self.saver_videos.toggled.connect(lambda on: self._apply("set_screensaver_videos", on))
        l.addWidget(setting_row("While a video or call plays",
                                "Normally a playing film, call or game holds the screensaver off (a browser tab "
                                "playing in the background counts too). Tick to start it anyway", self.saver_videos))
        prev = QPushButton("Preview")
        prev.clicked.connect(lambda: self._apply("screensaver_preview"))
        l.addWidget(setting_row("Try it", "Shows it now; any key or a mouse move ends it", prev))
        self.lay.addWidget(c)

        c, l = card("Picture", "Brightness, contrast and gamma of everything on screen, on top of the colours: "
                               "for an OLED or a dim room. Contrast 0 keeps the paper look's soft blacks.")
        self.picture: dict[str, tuple[QSlider, QLabel]] = {}
        for name, title, desc in (("brightness", "Brightness", "30 % .. 200 % (100: as it is)"),
                                  ("contrast", "Contrast", "0: soft paper blacks · 100: deep blacks"),
                                  ("gamma", "Gamma", "Above 100 darker midtones · below 100 lighter")):
            lo, hi = {"brightness": (30, 200), "contrast": (0, 100), "gamma": (40, 250)}[name]
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setSingleStep(5)
            sl.setPageStep(10)
            sl.setMinimumWidth(240)
            val = label("", "kvVal")
            sl.valueChanged.connect(lambda v, lab=val: lab.setText(f"{v}%"))
            sl.valueChanged.connect(lambda _v, n=name: self._picture(n))
            pw = QWidget()
            ph = QHBoxLayout(pw)
            ph.setContentsMargins(0, 0, 0, 0)
            ph.addWidget(sl, 1)
            ph.addWidget(val)
            l.addWidget(setting_row(title, desc, pw))
            self.picture[name] = (sl, val)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._picture_reset)
        l.addWidget(setting_row("Back to the defaults", "Brightness 100 %, contrast 0 %, gamma 100 %", reset))
        self.lay.addWidget(c)

        # the paper: how the Muted and Blend colours look like colour e-paper / NXTPAPER
        from .. import retro as _retro
        c, l = card("Paper", "How the Muted and Blend colours look like colour e-paper or a TCL NXTPAPER screen. "
                             "Start from a real screen, then tune it; Contrast above sets how deep the ink is.")
        self.paper_preset = QComboBox()
        for pid, (title, _vals) in _retro.PAPER_PRESETS.items():
            self.paper_preset.addItem(title, pid)
        self.paper_preset.addItem("Custom", "custom")
        self.paper_preset.activated.connect(self._paper_preset)
        l.addWidget(setting_row("Like", "A preset after a real screen: picking one sets everything below", self.paper_preset))
        self.paper: dict[str, tuple[QSlider, QLabel]] = {}
        for name, title, desc, unit in (
                ("warmth", "Warmth", "The front light: cool (blue-white) · 0 neutral · warm (an e-reader's amber)", ""),
                ("white", "Paper white", "How light the page is: real e-paper is a light grey, never a lit white", "%"),
                ("colour", "Colour", "The strongest colour the page holds: low like Kaleido's watercolour, high like NXTPAPER", "%"),
                ("grain", "Texture", "The matte surface: a fine grain fixed to the screen (0: smooth)", "%")):
            lo, hi, _d = _retro.PAPER[name]
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(lo, hi)
            sl.setSingleStep(5)
            sl.setPageStep(10)
            sl.setMinimumWidth(240)
            val = label("", "kvVal")
            sl.valueChanged.connect(lambda v, lab=val, u=unit: lab.setText(f"{v:+d}" if not u else f"{v}{u}"))
            sl.valueChanged.connect(lambda _v, n=name: self._paper(n))
            pw = QWidget()
            ph = QHBoxLayout(pw)
            ph.setContentsMargins(0, 0, 0, 0)
            ph.addWidget(sl, 1)
            ph.addWidget(val)
            l.addWidget(setting_row(title, desc, pw))
            self.paper[name] = (sl, val)
        self.paper_ink = ToggleSwitch(False)
        self.paper_ink.toggled.connect(lambda _v: self._paper("ink"))
        l.addWidget(setting_row("E Ink dithering", "Only 16 levels a colour, like E Ink's 4,096 colours: photos and "
                                                   "gradients get its fine dot pattern", self.paper_ink))
        self.lay.addWidget(c)

        c, l = card("CRT", "Scanlines, a phosphor glow and darker edges over everything on screen, games and videos "
                           "included. Subtle by default; 0 switches it off.")
        self.crt = QSlider(Qt.Orientation.Horizontal)
        self.crt.setRange(0, 100)
        self.crt.setSingleStep(5)
        self.crt.setPageStep(10)
        self.crt.setMinimumWidth(240)
        self.crt_val = label("", "kvVal")
        self.crt.valueChanged.connect(lambda v: self.crt_val.setText("off" if v == 0 else f"{v}%"))
        self.crt.valueChanged.connect(lambda _v: self._crt())
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.crt, 1)
        h.addWidget(self.crt_val)
        l.addWidget(setting_row("Strength", "Applies at once", w))
        self.crt_note = label("", "small", wrap=True)
        l.addWidget(self.crt_note)
        self.lay.addWidget(c)

        c, l = card("Everything follows")
        for t in ("Login screen: WELCOME BACK!, with the UNIX PC's soft keys (F1 picks the desktop).",
                  "Boot screen and start-up: a phosphor power-on self test.",
                  "Lock screen: SYSTEM LOCKED, typed like a terminal.",
                  "Window frames with _ □ X, the terminal font, phosphor line icons, square outlined widgets.",
                  "Terminals, editors, btop and the Hyprland desktop take the phosphor palette.",
                  "Every app's icon redrawn as a phosphor line icon, apps installed later too.",
                  "Command line: aiws retro on|off · color green|amber|white|#rrggbb · "
                  "colors blend|phosphor|muted|full · color-strength 0..100 · brightness 30..200 · "
                  "contrast 0..100 · gamma 40..250 · glass on|off · crt 0..100"):
            l.addWidget(label("• " + t, "muted", wrap=True))
        self.lay.addWidget(c)
        self.lay.addStretch(1)

    def refresh(self) -> None:
        super().refresh()
        gen = self.new_gen()

        def work():
            from .. import retro
            return retro.status()

        self.win.runner.run(work, done=lambda st: gen == self._gen and self._fill(st))

    def _fill(self, st: dict) -> None:
        self.st = st
        if not st.get("installed"):
            self.state.setText("AIWS Retro is not installed (sudo zypper in aiws-retro).")
        elif st.get("running"):
            self.state.setText("This is AIWS Retro.")
        else:
            self.state.setText("This is " + ("openSUSE Plasma" if desktop.current() == "kde" else
                                             DE_NAMES.get(desktop.current() or "", "another desktop"))
                               + (". AIWS Retro starts at the next login." if st.get("enabled") else "."))
        self.to_retro.setEnabled(bool(st.get("installed")) and not st.get("running"))
        self.to_plasma.setEnabled(bool(st.get("running")) or bool(st.get("enabled")))
        col = st.get("color", "#33ff66")
        self.swatch.setStyleSheet(f"background: {col}; border: 1px solid {BORDER2}; border-radius: 0;")
        self.hexlbl.setText(col)
        mine = st.get("accents") or {}
        for name, (sw, auto) in self.accent_btns.items():
            hexv = (st.get("accent_colours") or {}).get(name, "#000000")
            sw.setStyleSheet(f"QPushButton {{ background: {hexv}; border: 1px solid {BORDER2}; border-radius: 0; }}")
            sw.setToolTip(f"{hexv} · " + ("your colour" if name in mine else "from the phosphor"))
            auto.setEnabled(name in mine)
        self._fill_fonts(st.get("font") or "", st.get("font_default") or "")
        for k, rb in self.modes.items():
            rb.blockSignals(True)
            rb.setChecked(k == st.get("colors", "blend"))
            rb.blockSignals(False)
        self.glass.blockSignals(True)
        self.glass.setChecked(bool(st.get("glass")))
        self.glass.blockSignals(False)
        for w, v in ((self.l_icons, bool(st.get("launcher_icons"))), (self.stripe, bool(st.get("bar_stripe", True)))):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        self.pager.blockSignals(True)
        self.pager.setCurrentIndex(max(0, self.pager.findData(st.get("pager", "grid"))))
        self.pager.blockSignals(False)
        for name, box in self.bar.items():
            box.blockSignals(True)
            box.setCurrentIndex(max(0, box.findData(st.get(f"bar_{name}"))))
            box.blockSignals(False)
        self.stripe.setEnabled(st.get("bar_position", "bottom") == "bottom")
        if not self.mono_apps.hasFocus():
            self.mono_apps.setText(", ".join(st.get("phosphor_apps") or []))
        if not self.color_apps.hasFocus():
            self.color_apps.setText(", ".join(st.get("color_apps") or []))
        if not self.saver.hasFocus():
            self.saver.blockSignals(True)
            self.saver.setValue(int(st.get("screensaver_wait", st.get("screensaver", 3)) or 3))
            self.saver.blockSignals(False)
        for w, v in ((self.saver_on, bool(st.get("screensaver_on", True))),
                     (self.saver_videos, bool(st.get("screensaver_videos", False)))):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        self.saver.setEnabled(bool(st.get("screensaver_on", True)))
        self.saver_where.blockSignals(True)
        self.saver_where.setCurrentIndex(max(0, self.saver_where.findData(st.get("screensaver_screens", "all"))))
        self.saver_where.blockSignals(False)
        if not self.web_apps.hasFocus():
            self.web_apps.setText(", ".join(st.get("web_apps") or []))
        self.every.blockSignals(True)
        self.every.setChecked(bool(st.get("phosphor_all", True)))
        self.every.blockSignals(False)
        if not self.strength.isSliderDown() and "strength" not in self._live_pending:
            self.strength.blockSignals(True)
            self.strength.setValue(int(st.get("color_strength", 60)))
            self.strength.blockSignals(False)
        self.strength_val.setText(f"{self.strength.value()}%")
        self.strength_row.setEnabled(st.get("colors", "blend") == "blend")
        for name, (sl, val) in self.picture.items():
            if not sl.isSliderDown() and name not in self._live_pending:
                sl.blockSignals(True)
                sl.setValue(int(st.get(name, {"brightness": 100, "contrast": 0, "gamma": 100}[name])))
                sl.blockSignals(False)
                val.setText(f"{sl.value()}%")
        for name, (sl, val) in self.paper.items():
            if not sl.isSliderDown() and f"paper_{name}" not in self._live_pending and f"paper_{name}" in st:
                sl.blockSignals(True)
                sl.setValue(int(st[f"paper_{name}"]))
                sl.blockSignals(False)
                val.setText(f"{sl.value():+d}" if name == "warmth" else f"{sl.value()}%")
        if "paper_ink" in st and "paper_ink" not in self._live_pending:
            self.paper_ink.blockSignals(True)
            self.paper_ink.setChecked(bool(st["paper_ink"]))
            self.paper_ink.blockSignals(False)
        i = self.paper_preset.findData(st.get("paper_preset", "custom"))
        if i >= 0:
            self.paper_preset.setCurrentIndex(i)
        if not self.crt.isSliderDown() and "crt" not in self._live_pending:
            self.crt.blockSignals(True)
            self.crt.setValue(int(st.get("crt", 40)))
            self.crt.blockSignals(False)
        self.crt_val.setText("off" if self.crt.value() == 0 else f"{self.crt.value()}%")
        self.crt_note.setText("" if st.get("effect") else
                              "The CRT effect (kwin6-effect-aiws-retro) is not installed: the setting is kept "
                              "and applies once it is.")

    def _switch(self, on: bool) -> None:
        what = "AIWS Retro" if on else "openSUSE Plasma"
        if QMessageBox.question(self, f"Switch to {what}",
                                f"Switch to {what}? This logs out and straight back in: open apps close, "
                                "so save your work first.") != QMessageBox.StandardButton.Yes:
            return
        subprocess.Popen(aiws_cmd("retro", "on" if on else "off", "--yes"), start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _color(self, hexv: str) -> None:
        def work():
            from .. import retro
            return retro.set_color(hexv)

        self.swatch.setStyleSheet(f"background: {hexv}; border: 1px solid {BORDER2}; border-radius: 3px;")
        self.hexlbl.setText(hexv)
        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _fill_fonts(self, current: str, default: str) -> None:
        """The installed monospaced fonts (asked once), the current one selected."""
        if not getattr(self, "_fonts", None):
            from .. import retro
            self._fonts = retro.fonts_installed() or [default]
        names = list(self._fonts)
        for f in (default, current):
            if f and f not in names:
                names.append(f)
        names.sort(key=str.lower)
        self.font_box.blockSignals(True)
        self.font_box.clear()
        for f in names:
            self.font_box.addItem(f + ("  (default)" if f == default else ""), f)
        self.font_box.setCurrentIndex(max(0, self.font_box.findData(current or default)))
        self.font_box.blockSignals(False)

    def _font_chosen(self, _i: int) -> None:
        f = self.font_box.currentData()
        if f and f != self.st.get("font"):
            self._apply("set_font", "default" if f == self.st.get("font_default") else f)

    def _accent_pick(self, name: str) -> None:
        now = (self.st.get("accent_colours") or {}).get(name, "#33ff66")
        c = QColorDialog.getColor(QColor(now), self, name.capitalize())
        if c.isValid():
            self._apply("set_accent", name, c.name())

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self.st.get("color", "#33ff66")), self, "Phosphor colour")
        if c.isValid():
            self._color(c.name())

    def _apply(self, fn: str, *args) -> None:
        def work():
            from .. import retro
            return getattr(retro, fn)(*args)

        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _glass(self, on: bool) -> None:
        def work():
            from .. import retro
            return retro.set_glass(on)

        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _live(self, key: str, fn) -> None:
        """Apply a setting while its control moves (a slider dragged, clicked or stepped with
        the keys): one job at a time, the latest value wins - jobs side by side could land
        an older value last."""
        self._live_pending[key] = fn
        if not self._live_busy:
            self._live_next()

    def _live_next(self) -> None:
        if not self._live_pending:
            self._live_busy = False
            return
        self._live_busy = True
        todo = list(self._live_pending.values())
        self._live_pending.clear()

        def work():
            notes = []
            for fn in todo:
                notes = fn()
            return notes

        self.win.runner.run(work, done=lambda _n: self._live_next(), error=lambda _e: self._live_next())

    def _strength(self) -> None:
        v = self.strength.value()

        def work():
            from .. import retro
            return retro.set_color_strength(v)

        self._live("strength", work)

    def _colors(self, mode: str) -> None:
        def work():
            from .. import retro
            return retro.set_colors(mode)

        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _picture(self, name: str) -> None:
        v = self.picture[name][0].value()

        def work():
            from .. import retro
            return retro.set_picture(name, v)

        self._live(name, work)

    def _paper(self, name: str) -> None:
        v = int(self.paper_ink.isChecked()) if name == "ink" else self.paper[name][0].value()
        self.paper_preset.setCurrentIndex(self.paper_preset.findData("custom"))

        def work():
            from .. import retro
            return retro.set_paper(name, v)

        self._live(f"paper_{name}", work)

    def _paper_preset(self, _i: int) -> None:
        pid = self.paper_preset.currentData()
        if pid == "custom":
            return

        def work():
            from .. import retro
            return retro.set_paper_preset(pid)

        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _picture_reset(self) -> None:
        def work():
            from .. import retro
            notes = []
            for name, (_lo, _hi, default) in retro.PICTURE.items():
                notes = retro.set_picture(name, default)
            return notes

        self.win.runner.run(work, done=lambda _notes: self.refresh())

    def _crt(self) -> None:
        v = self.crt.value()

        def work():
            from .. import retro
            return retro.set_crt(v)

        self._live("crt", work)


NAV = [
    ("overview", "Overview", ("go-home-symbolic", "user-home-symbolic", "computer-symbolic"), "⌂", OverviewPage),
    ("agents", "Agents", ("utilities-terminal-symbolic", "terminal-symbolic"), "❯", AgentsPage),
    ("models", "Local Models", ("applications-science-symbolic", "brain-symbolic"), "◆", ModelsPage),
    ("monitor", "Monitor", ("utilities-system-monitor-symbolic", "view-statistics-symbolic",
                            "office-chart-area-symbolic"), "∿", MonitorPage),
    ("updates", "Updates", ("system-software-update-symbolic", "view-refresh-symbolic"), "↻", UpdatesPage),
    ("security", "Account & Security", ("security-high-symbolic", "channel-secure-symbolic",
                                        "system-lock-screen-symbolic"), "⚿", SecurityPage),
    ("desktop", "Desktop", ("preferences-desktop-display-symbolic", "video-display-symbolic",
                            "computer-symbolic"), "▭", DesktopPage),
    ("appearance", "Appearance & Desk", ("palette-symbolic", "draw-brush-symbolic", "preferences-desktop-wallpaper-symbolic",
                                         "applications-graphics-symbolic"), "◐", AppearancePage),
    ("retro", "AIWS Retro", ("video-display-symbolic", "computer-symbolic", "utilities-terminal-symbolic"), "▣",
     RetroPage),
    ("apps", "Apps", ("applications-all-symbolic", "view-app-grid-symbolic", "package-x-generic"), "▦", AppsPage),
    ("plugins", "Plugins", ("application-x-addon-symbolic", "plugins-symbolic", "preferences-plugin"), "⧉",
     PluginsPage),
    ("gaming", "Gaming", ("applications-games-symbolic", "input-gaming-symbolic", "applications-games"), "◎",
     GamingPage),
    ("hands", "AI Hands", ("input-mouse-symbolic", "hand-symbolic", "tool-pointer-symbolic"), "✋", HandsPage),
    ("health", "Health", ("security-high-symbolic", "emblem-ok-symbolic", "dialog-information-symbolic"), "✚",
     HealthPage),
    ("about", "About", ("help-about-symbolic", "dialog-information-symbolic"), "i", AboutPage),
]


class ControlCenter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("AIWS Control Center")
        self.setWindowIcon(QIcon.fromTheme("aiws", QIcon(app_logo(64))))
        self.runner = Runner(self)
        self.qs = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, "aiws", "control-center")

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(236)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 20, 0, 14)
        sl.setSpacing(10)
        brand = QHBoxLayout()
        brand.setContentsMargins(22, 0, 16, 6)
        brand.setSpacing(12)
        logo = QLabel()
        logo.setPixmap(app_logo(38))
        brand.addWidget(logo)
        bv = QVBoxLayout()
        bv.setSpacing(0)
        brand_lbl = label("OpenSUSE AIWS", "brand")
        if RETRO:
            glow(brand_lbl, radius=16)
        bv.addWidget(brand_lbl)
        bv.addWidget(label("Control Center", "brandSub"))
        brand.addLayout(bv, 1)
        sl.addLayout(brand)
        sl.addSpacing(6)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setIconSize(QSize(20, 20))
        self.nav.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        self.pages: dict[str, Page] = {}
        self.order: list[str] = []
        for key, text, icons, glyph, cls in NAV:
            it = QListWidgetItem(make_icon(icons, glyph, "#9aa4ae", 20, selected=GREEN_HI), "  " + text)
            it.setSizeHint(QSize(0, 42))
            self.nav.addItem(it)
            page = cls(self)
            self.pages[key] = page
            self.order.append(key)
            self.stack.addWidget(page)
        self.nav.currentRowChanged.connect(self._switch)
        sl.addWidget(self.nav, 1)
        foot = label(f"v{__version__} · openSUSE Tumbleweed", "sideFoot")
        foot.setContentsMargins(24, 0, 0, 0)
        sl.addWidget(foot)

        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self.status_lbl = QLabel("Ready")
        self.statusBar().addWidget(self.status_lbl, 1)
        self.statusBar().setSizeGripEnabled(False)
        self._toast_timer = QTimer(self)
        self._toast_timer.setSingleShot(True)
        self._toast_timer.timeout.connect(lambda: self.status_lbl.setText("Ready"))

        # live sampler on its own thread
        self.sampler_thread = QThread(self)
        self.sampler = Sampler()
        self.sampler.moveToThread(self.sampler_thread)
        self.sampler_thread.started.connect(self.sampler.start)
        self.sampler.sample.connect(self.pages["monitor"].on_sample)
        self.sampler_thread.start()

        # warm up hardware detection (lspci, nvidia-smi) off the GUI thread
        self.runner.run(hw.machine, done=lambda _m: None, error=lambda e: None)

        geo = self.qs.value("geometry")
        if geo is None or not self.restoreGeometry(geo):
            self.resize(1200, 780)
        self.setMinimumSize(980, 620)
        last = str(self.qs.value("page", "overview"))
        self.nav.setCurrentRow(self.order.index(last) if last in self.order else 0)
        app = QApplication.instance()
        app.applicationStateChanged.connect(self._app_state)
        self._last_focus_refresh = time.monotonic()
        # Overview data is cheap to keep warm
        if last != "overview":
            self.pages["overview"].refresh()

    # -- navigation
    def _switch(self, row: int) -> None:
        if row < 0:
            return
        self.stack.setCurrentIndex(row)
        self.qs.setValue("page", self.order[row])
        self.pages[self.order[row]].on_shown()

    def goto(self, key: str) -> None:
        if key in self.order:
            self.nav.setCurrentRow(self.order.index(key))

    def current_page(self) -> Page:
        return self.stack.currentWidget()

    def _app_state(self, state) -> None:
        if state == Qt.ApplicationState.ApplicationActive and time.monotonic() - self._last_focus_refresh > 2:
            self._last_focus_refresh = time.monotonic()
            page = self.current_page()
            if not isinstance(page, MonitorPage):
                page.refresh()

    # -- feedback
    def toast(self, msg: str, ms: int = 6000) -> None:
        self.status_lbl.setText(msg)
        self._toast_timer.start(ms)

    def error(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, f"{title}.\n\n{text}" if text else title)

    def info(self, title: str, text: str) -> None:
        QMessageBox.information(self, title, text)

    def ask(self, title: str, text: str, *, ok: str = "OK", danger: bool = False) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
        box.setWindowTitle(title)
        box.setText(title)
        box.setInformativeText(text)
        yes = box.addButton(ok, QMessageBox.ButtonRole.AcceptRole)
        yes.setProperty("kind", "danger" if danger else "primary")
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel if danger else yes)
        box.exec()
        return box.clickedButton() is yes

    # -- actions shared by pages
    def terminal(self, argv: list[str], *, title: str = "AIWS", app_id: str = "aiws", keep: bool = True) -> None:
        full = hold(argv) if keep else argv

        def work():
            return desktop.open_terminal(full, cwd=str(Path.home()), title=title, app_id=app_id)

        self.toast(f"Opened in {title} terminal: {' '.join(argv[-3:]) if len(argv) > 3 else ' '.join(argv)}")
        self.runner.run(work, error=lambda e: self.error(
            "Could not open a terminal", f"{e}\n\nPick an installed terminal on the Desktop page.\n"
                                         f"Command: {shlex.join(argv)}"))

    def launch_agent(self, agent_id: str, installed: bool | None = None) -> None:
        def work():
            a = agents.get(agent_id)
            if not a.installed:
                return False
            agents.launch(a.id, window=True)
            return True

        def done(ok):
            if ok:
                self.toast(f"Launched {agent_id} in a new terminal window")
            else:  # install first, visibly
                self.terminal(aiws_cmd("agent", agent_id), title="AIWS Agent", app_id="aiws-agent", keep=True)

        self.runner.run(work, done=done, error=lambda e: self.error("Could not launch the agent", e))

    # -- lifetime
    def closeEvent(self, e) -> None:
        mp: ModelsPage = self.pages["models"]
        if mp.pulling and not self.ask("A download is running",
                                       f"{mp.pulling} is still downloading. Quit anyway? "
                                       "Already-fetched layers are kept.", ok="Quit"):
            e.ignore()
            return
        mp._cancel = True
        self.qs.setValue("geometry", self.saveGeometry())
        self.qs.sync()
        QMetaObject.invokeMethod(self.sampler, "stop", Qt.ConnectionType.BlockingQueuedConnection)
        self.sampler_thread.quit()
        self.sampler_thread.wait(3000)
        self.runner.pool.clear()
        self.runner.pool.waitForDone(2500)
        super().closeEvent(e)


# ---- application ----------------------------------------------------------------

# ---- the retro skin (inside AIWS Retro) ----------------------------------------------
# The Control Center is one more window of the phosphor workstation: the desktop's own
# colours (one phosphor tint, darker panels, highlighted bars), its VGA bitmap font for
# headings, square 1 px frames like every window, and the lock screen's colour stripe
# under each page title. The CRT effect's colour mode then treats it like everything else.

_RETRO_UI: dict = {}


def _retro_ui() -> dict:
    if not _RETRO_UI:
        try:
            from .. import retro
            _RETRO_UI.update(retro.palette())
        except Exception:  # noqa: BLE001 - the green phosphor then
            from .. import retro_art
            _RETRO_UI.update(retro_art.palette(retro_art.DEFAULT_TINT, retro_art.FONT))
    return _RETRO_UI


def glow(w: QWidget, color: str | None = None, radius: int = 24) -> None:
    """Neon: a soft halo of the phosphor around it (titles, the colour stripe, swatches)."""
    eff = QGraphicsDropShadowEffect(w)
    eff.setColor(QColor(color or _retro_ui()["ui"]["fg"]))
    eff.setBlurRadius(radius)
    eff.setOffset(0, 0)
    w.setGraphicsEffect(eff)


def retro_qss() -> str:
    p = _retro_ui()
    u, rb = p["ui"], list(p["retro"].get("rainbow") or ())
    fams = set(QFontDatabase.families())
    pixel = p["retro"].get("pixel_font", "Mx437 IBM VGA 8x16")
    head = f'"{pixel}"' if pixel in fams else f'"{p["retro"]["font"]}"'

    def rgba(c: str, a: float) -> str:
        return f"rgba({int(c[1:3], 16)},{int(c[3:5], 16)},{int(c[5:7], 16)},{a})"
    # the stripe: hard colour bands along the bottom of the page title (as on the lock screen)
    stops = ["stop:0 transparent", "stop:0.80 transparent"]
    if rb:
        n = len(rb)
        for i, c in enumerate(rb):
            a, b = 0.80 + 0.20 * i / n, 0.80 + 0.20 * (i + 1) / n
            stops += [f"stop:{a + 0.0005:.4f} {c}", f"stop:{b:.4f} {c}"]
    stripe = "qlineargradient(x1:0, y1:0, x2:0, y2:1, " + ", ".join(stops) + ")"
    return f"""
QMainWindow, QDialog {{ background-color: {u["bg0"]}; }}
QFrame#sidebar {{ background: {u["bg1"]}; border-right: 1px solid {u["line"]}; }}
QLabel#brand {{ font-family: {head}; font-size: 16px; color: {u["fg"]}; }}
QLabel#brandSub, QLabel#sideFoot {{ color: {u["fg_dim"]}; }}
QListWidget#nav::item {{ color: {u["fg_dim"]}; border-radius: 0; }}
QListWidget#nav::item:hover {{ background: {u["bg2"]}; color: {u["fg"]}; }}
QListWidget#nav::item:selected {{ background: {u["bg3"]}; color: {u["accent_bright"]}; border-left: 3px solid {u["fg"]}; }}
QLabel#pageTitle {{ font-family: {head}; font-size: 32px; color: {u["fg"]}; padding-bottom: 14px; background: {stripe}; }}
QLabel#pageSub {{ color: {u["fg_dim"]}; }}
QFrame#card, QFrame#hero {{ background: {u["bg1"]}; border: 1px solid {u["line"]}; border-radius: 0; }}
QFrame#warnBox {{ background: {rgba(u["fg"], 0.06)}; border: 1px solid {u["fg"]}; border-radius: 0; }}
QFrame#infoBox {{ background: {rgba(u["fg"], 0.04)}; border: 1px solid {u["line"]}; border-radius: 0; }}
QLabel#cardTitle {{ font-family: {head}; font-size: 16px; color: {u["fg"]}; }}
QLabel#cardSub, QLabel#muted, QLabel#small, QLabel#rowDesc, QLabel#kvKey, QLabel#tileCaption,
QLabel#tileSub {{ color: {u["fg_dim"]}; }}
QLabel#rowTitle, QLabel#kvVal, QLabel#tileValue, QLabel#mono, QLabel#bigTitle {{ color: {u["fg"]}; }}
QPushButton {{ background: {u["bg2"]}; border: 1px solid {u["line"]}; border-radius: 0; color: {u["fg"]}; }}
QPushButton:hover {{ background: {u["bg3"]}; border-color: {u["fg"]}; }}
QPushButton:disabled {{ color: {u["fg_faint"]}; border-color: {u["bg3"]}; }}
QPushButton[kind="primary"] {{ background: {u["fg"]}; border-color: {u["fg"]}; color: {u["bg0"]}; }}
QPushButton[kind="primary"]:hover {{ background: {u["accent_bright"]}; border-color: {u["accent_bright"]}; }}
QLabel[badge] {{ border-radius: 0; background: {u["bg3"]}; color: {u["fg"]}; }}
QLabel[badge="bad"] {{ background: {u["fg"]}; color: {u["bg0"]}; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTextEdit {{ background: {u["bg0"]}; border: 1px solid {u["line"]};
    border-radius: 0; color: {u["fg"]}; selection-background-color: {u["fg_dim"]}; selection-color: {u["bg0"]}; }}
QCheckBox::indicator, QRadioButton::indicator {{ border: 1px solid {u["fg_dim"]}; background: {u["bg0"]}; border-radius: 0; }}
QCheckBox::indicator:checked, QRadioButton::indicator:checked {{ background: {u["fg"]}; }}
QSlider::groove:horizontal {{ height: 4px; background: {u["bg3"]}; }}
QSlider::handle:horizontal {{ width: 12px; margin: -6px 0; background: {u["fg"]}; border: 1px solid {u["bg0"]}; border-radius: 0; }}
QSlider::sub-page:horizontal {{ background: {u["fg_dim"]}; }}
QScrollBar:vertical {{ background: {u["bg0"]}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {u["line"]}; min-height: 24px; border-radius: 0; }}
QStatusBar {{ color: {u["fg_dim"]}; border-top: 1px solid {u["line"]}; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle(QStyleFactory.create("Fusion"))
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG, QPalette.ColorRole.WindowText: TEXT, QPalette.ColorRole.Base: INPUT,
        QPalette.ColorRole.AlternateBase: SURFACE, QPalette.ColorRole.ToolTipBase: SURFACE2,
        QPalette.ColorRole.ToolTipText: TEXT, QPalette.ColorRole.PlaceholderText: DIM,
        QPalette.ColorRole.Text: TEXT, QPalette.ColorRole.Button: "#21262d", QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.BrightText: "#ffffff", QPalette.ColorRole.Highlight: GREEN,
        QPalette.ColorRole.HighlightedText: "#0b1206", QPalette.ColorRole.Link: TEAL,
        QPalette.ColorRole.LinkVisited: TEAL, QPalette.ColorRole.Light: "#30363d",
        QPalette.ColorRole.Midlight: "#262c34", QPalette.ColorRole.Mid: "#1d2229",
        QPalette.ColorRole.Dark: "#0a0d10", QPalette.ColorRole.Shadow: "#000000",
    }
    for role, c in roles.items():
        pal.setColor(role, QColor(c))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.WindowText, QPalette.ColorRole.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor("#4f5863"))
    app.setPalette(pal)
    fams = set(QFontDatabase.families())
    font = QFont(app.font())
    for fam in ("Noto Sans", "Inter", "Cantarell", "Source Sans 3", "Source Sans Pro", "DejaVu Sans"):
        if fam in fams:
            font = QFont(fam)
            break
    font.setPointSizeF(10)
    app.setFont(font)
    try:
        extra = asset_qss()
    except Exception:  # noqa: BLE001 - arrows are cosmetic
        extra = ""
    if RETRO:
        mono = next((f for f in ("IBM Plex Mono", "DejaVu Sans Mono") if f in fams), None)
        if mono:
            f2 = QFont(mono)
            f2.setPointSizeF(9.5)
            app.setFont(f2)
        extra += retro_qss()
    app.setStyleSheet(QSS + extra)


def build_app(argv: list[str] | None = None) -> QApplication:
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv[:1])
    app.setApplicationName("AIWS Control Center")
    app.setApplicationDisplayName("AIWS Control Center")
    app.setOrganizationName("aiws")
    app.setApplicationVersion(__version__)
    ensure_icon_theme()
    app.setWindowIcon(QIcon.fromTheme("aiws", QIcon(app_logo(64))))
    apply_theme(app)
    return app


def main() -> int:
    paths.ensure_user_dirs()
    app = build_app()
    win = ControlCenter()
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

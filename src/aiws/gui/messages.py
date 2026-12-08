"""Messages: your phone's texts and RCS chats in one window (aiws phone messages).

SMS / MMS conversations come from KDE Connect (the phone's message store); RCS chats come
from the phone's message notifications, kept by aiws-phone.service (src/aiws/phonemsg.py).
A chat that exists as both (same contact) is shown as one conversation.
Replies: RCS through the phone's own notification reply (sent by Google Messages, as RCS);
otherwise SMS through KDE Connect, and the box says which one before you send.
"""
from __future__ import annotations

import subprocess
import sys
import time

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QPlainTextEdit, QPushButton, QSizePolicy,
                               QSplitter, QVBoxLayout, QWidget)

from .. import paths, phonemsg as pm
from . import control_center as cc

APP_ID = "aiws-messages"


def when(ms: int) -> str:
    if not ms:
        return ""
    t = time.localtime(ms / 1000)
    now = time.localtime()
    if t.tm_yday == now.tm_yday and t.tm_year == now.tm_year:
        return time.strftime("%H:%M", t)
    return time.strftime("%b %d", t)


class Bubble(QFrame):
    def __init__(self, text: str, incoming: bool, meta: str, width: int):
        super().__init__()
        self.setObjectName("bubbleIn" if incoming else "bubbleOut")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 6)
        lay.setSpacing(2)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setMaximumWidth(width)
        lay.addWidget(body)
        m = QLabel(meta)
        m.setObjectName("bubbleMeta")
        lay.addWidget(m, 0, Qt.AlignmentFlag.AlignRight)


class Messages(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Messages")
        self.resize(1100, 720)
        self.bus = None
        self.con = pm.connect()
        self.devices: list[dict] = []
        self.names: dict[str, str] = {}             # normalized number -> contact name
        self.sms_threads: dict[tuple[str, int], dict] = {}   # (device, thread) -> latest message
        self.sms_msgs: dict[tuple[str, int], dict[int, dict]] = {}
        self.convs: list[dict] = []
        self.current: dict | None = None
        self._last_rcs = None

        root = QWidget()
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        self.phone = QLabel("Looking for your phone…")
        self.phone.setObjectName("muted")
        bar.addWidget(self.phone, 1)
        b = QPushButton("New message")
        b.clicked.connect(self.new_message)
        bar.addWidget(b)
        b = QPushButton("Google Messages for Web")
        b.setToolTip("Full RCS history, including what you sent from the phone")
        b.clicked.connect(lambda: __import__("aiws.phone", fromlist=["x"]).open_web())
        bar.addWidget(b)
        outer.addLayout(bar)

        split = QSplitter()
        self.list = QListWidget()
        self.list.setObjectName("convList")
        self.list.setMinimumWidth(280)
        self.list.currentRowChanged.connect(self.open_row)
        split.addWidget(self.list)
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.head = QLabel("")
        self.head.setObjectName("threadHead")
        rl.addWidget(self.head)
        self.thread = QListWidget()
        self.thread.setObjectName("thread")
        self.thread.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.thread.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        rl.addWidget(self.thread, 1)
        box = QHBoxLayout()
        box.setContentsMargins(12, 8, 12, 4)
        self.entry = QPlainTextEdit()
        self.entry.setPlaceholderText("Message")
        self.entry.setFixedHeight(64)
        box.addWidget(self.entry, 1)
        self.send = QPushButton("Send")
        self.send.setProperty("kind", "primary")
        self.send.clicked.connect(self.do_send)
        box.addWidget(self.send)
        rl.addLayout(box)
        self.send.setEnabled(False)          # until a conversation is picked
        self.entry.setEnabled(False)
        self.how = QLabel("")
        self.how.setObjectName("muted")
        self.how.setContentsMargins(14, 0, 14, 10)
        rl.addWidget(self.how)
        split.addWidget(right)
        split.setSizes([330, 770])
        outer.addWidget(split, 1)
        self.setCentralWidget(root)
        self.setStyleSheet(f"""
            QLabel#muted {{ color: {cc.MUTED}; }}
            QLabel#threadHead {{ font-size: 12pt; font-weight: 600; padding: 12px 16px;
                                 border-bottom: 1px solid {cc.BORDER}; }}
            QListWidget#convList {{ background: {cc.SIDEBAR}; border: none; border-right: 1px solid {cc.BORDER}; }}
            QListWidget#convList::item {{ padding: 10px 12px; border-bottom: 1px solid {cc.BORDER}; }}
            QListWidget#convList::item {{ color: {cc.TEXT}; }}
            QListWidget#convList::item:selected {{ background: {cc.SURFACE2}; color: {cc.TEXT}; }}
            QListWidget#thread {{ background: {cc.BG}; border: none; }}
            QFrame#bubbleIn {{ background: {cc.SURFACE2}; border-radius: 14px; }}
            QFrame#bubbleOut {{ background: #1f4a2a; border-radius: 14px; }}
            QLabel#bubbleMeta {{ color: {cc.DIM}; font-size: 8pt; }}
        """)

        self.pump = QTimer(self)
        self.pump.timeout.connect(self._pump)
        self.pump.start(30)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._poll_rcs)
        self.poll.start(2000)
        QTimer.singleShot(50, self.start)

    # -- KDE Connect -----------------------------------------------------------------
    def _pump(self) -> None:
        try:
            from gi.repository import GLib
            ctx = GLib.MainContext.default()
            for _ in range(50):
                if not ctx.pending():
                    break
                ctx.iteration(False)
        except Exception:  # noqa: BLE001
            pass

    def start(self) -> None:
        try:
            self.bus = pm._bus()
        except Exception as e:  # noqa: BLE001
            self.phone.setText(f"KDE Connect is not available ({e})")
            self.refresh()
            return
        self.bus.signal_subscribe(pm.SERVICE, pm.IFACE_CONV, None, None, None, 0, self._on_conv)
        self.devices = pm.paired_devices(self.bus)
        if not self.devices:
            self.phone.setText("No phone connected: open KDE Connect on the phone (same Wi-Fi) and pair it in "
                               "System Settings > KDE Connect. Chats kept earlier are below.")
        for d in self.devices:
            self.names.update(pm.number_names(d["id"]))
            path = f"{pm.ROOT}/devices/{d['id']}"
            try:
                pm._call(self.bus, path, pm.IFACE_CONV, "requestAllConversationThreads")
                for m in pm._call(self.bus, path, pm.IFACE_CONV, "activeConversations")[0]:
                    self._sms(d["id"], pm.parse_message(m))
            except Exception as e:  # noqa: BLE001
                self.phone.setText(f"{d['name']}: {e}")
        if self.devices:
            names = ", ".join(d["name"] for d in self.devices)
            hint = "" if self.names else ("   ·   Names: allow Contacts for KDE Connect on the phone "
                                          "(KDE Connect app > the PC > Plugin settings > Contacts)")
            self.phone.setText(f"Connected: {names}{hint}")
        self.refresh()

    def _on_conv(self, _c, _s, path, _i, signal, params) -> None:
        dev = path.rsplit("/", 1)[-1]
        if signal in ("conversationCreated", "conversationUpdated"):
            m = pm.parse_message(params.unpack()[0])
            self._sms(dev, m)
            if self.current and self.current.get("sms") == (dev, m["thread"]):
                self.render()
            self.refresh(keep=True)
        elif signal == "conversationLoaded" and self.current and self.current.get("sms") == (dev, params.unpack()[0]):
            self.render()

    def _sms(self, dev: str, m: dict) -> None:
        key = (dev, m["thread"])
        self.sms_msgs.setdefault(key, {})[m["uid"] if m["uid"] is not None else m["date"]] = m
        cur = self.sms_threads.get(key)
        if not cur or m["date"] >= cur["date"]:
            self.sms_threads[key] = m

    def _poll_rcs(self) -> None:
        sig = self.con.execute("SELECT MAX(id), COUNT(*) FROM msgs").fetchone() + \
            self.con.execute("SELECT GROUP_CONCAT(COALESCE(reply_id,'-')) FROM convs").fetchone()
        if sig != self._last_rcs:
            first = self._last_rcs is None
            self._last_rcs = sig
            if not first:
                self.refresh(keep=True)
                if self.current and self.current.get("rcs"):
                    self.render()

    # -- conversations -----------------------------------------------------------------
    def _display(self, addresses: list[str]) -> str:
        return ", ".join(self.names.get(pm.normalize_number(a), a) for a in addresses) or "(no number)"

    def build(self) -> list[dict]:
        out: dict[str, dict] = {}
        for (dev, thread), m in self.sms_threads.items():
            title = self._display(m["addresses"])
            out[f"sms:{dev}:{thread}"] = {"title": title, "ts": m["date"], "last": m["body"] or "(attachment)",
                                         "unread": 0 if m["read"] or not m["incoming"] else 1,
                                         "sms": (dev, thread), "addresses": m["addresses"], "device": dev,
                                         "rcs": None, "can_rcs": False}
        by_title = {(c["device"], c["title"]): k for k, c in out.items()}
        by_number = {(c["device"], pm.normalize_number(c["addresses"][0])): k for k, c in out.items()
                     if len(c["addresses"]) == 1}
        for r in pm.rcs_conversations(self.con):
            k = by_title.get((r["device"], r["title"])) or by_number.get((r["device"], pm.normalize_number(r["title"])))
            if k and not r["group"]:
                c = out[k]
                c["rcs"], c["can_rcs"] = r["key"], r["can_reply_rcs"]
                c["unread"] += r["unread"]
                if r["ts"] > c["ts"]:
                    c["ts"], c["last"] = r["ts"], r["last"]
            else:
                out[r["key"]] = {"title": r["title"], "ts": r["ts"], "last": r["last"], "unread": r["unread"],
                                 "sms": None, "addresses": [], "device": r["device"], "rcs": r["key"],
                                 "can_rcs": r["can_reply_rcs"], "group": r["group"]}
        for k, c in out.items():
            c["key"] = k
        return sorted(out.values(), key=lambda c: c["ts"], reverse=True)

    def refresh(self, keep: bool = False) -> None:
        cur = self.current["key"] if (keep and self.current) else None
        self.convs = self.build()
        self.list.blockSignals(True)
        self.list.clear()
        sel = -1
        for i, c in enumerate(self.convs):
            badge = f"  ●{c['unread']}" if c["unread"] else ""
            kind = "chat" if c["rcs"] and not c["sms"] else ("text + chat" if c["rcs"] else "text")
            last = (c["last"] or "").replace("\n", " ")
            it = QListWidgetItem(f"{c['title']}{badge}\n{last[:60]}\n{when(c['ts'])} · {kind}")
            it.setSizeHint(QSize(0, 78))
            self.list.addItem(it)
            if c["key"] == cur:
                sel = i
        self.list.blockSignals(False)
        if sel >= 0:
            self.list.setCurrentRow(sel)
        elif not self.convs:
            self.head.setText("No messages yet")
            self.how.setText("Texts from your phone show up here, and chat (RCS) messages from the moment "
                             "this PC first sees them.")

    def open_row(self, row: int) -> None:
        if row < 0 or row >= len(self.convs):
            return
        self.current = self.convs[row]
        c = self.current
        if c["sms"] and self.bus:
            dev, thread = c["sms"]
            try:
                pm._call(self.bus, f"{pm.ROOT}/devices/{dev}", pm.IFACE_CONV, "requestConversation",
                         (thread, 0, 200), "(xii)")
            except Exception:  # noqa: BLE001
                pass
        if c["rcs"] and c["unread"]:
            pm.mark_read(self.con, c["rcs"])
            QTimer.singleShot(0, lambda: self.refresh(keep=True))     # the dot goes
        self.render()

    def render(self) -> None:
        c = self.current
        if not c:
            return
        self.head.setText(c["title"])
        msgs = []
        if c["sms"]:
            for m in self.sms_msgs.get(c["sms"], {}).values():
                body = m["body"] or ""
                if m["attachments"]:
                    body = (body + "\n" if body else "") + f"[{m['attachments']} attachment(s): open on the phone]"
                msgs.append({"ts": m["date"], "incoming": m["incoming"], "body": body, "via": "SMS"})
        if c["rcs"]:
            sms_bodies = {(m["body"], m["ts"] // 60000) for m in msgs}
            for m in pm.rcs_messages(self.con, c["rcs"]):
                if (m["body"], m["ts"] // 60000) in sms_bodies:
                    continue          # an SMS also shown as a notification
                via = {"rcs": "chat", "rcs-reply": "chat, from this PC", "sms-fallback": "SMS, from this PC"}[m["via"]]
                body = m["body"] if not (c.get("group") and m["incoming"]) else f"{m['sender']}: {m['body']}"
                msgs.append({"ts": m["ts"], "incoming": m["incoming"], "body": body, "via": via})
        msgs.sort(key=lambda m: m["ts"])
        self.thread.clear()
        width = max(300, int(self.thread.width() * 0.68))
        for m in msgs[-400:]:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(12, 4, 12, 4)
            bub = Bubble(m["body"], m["incoming"], f"{when(m['ts'])} · {m['via']}", width)
            bub.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
            if m["incoming"]:
                h.addWidget(bub)
                h.addStretch(1)
            else:
                h.addStretch(1)
                h.addWidget(bub)
            it = QListWidgetItem()
            it.setSizeHint(row.sizeHint())
            self.thread.addItem(it)
            self.thread.setItemWidget(it, row)
        self.thread.scrollToBottom()
        self._how()

    def _how(self) -> None:
        c = self.current
        mode = self.reply_mode(c)
        text = {"rcs": "Sends as a chat (RCS) through your phone's Messages app",
                "sms-thread": "Sends as a text (SMS) through your phone",
                "sms-number": "This chat's notification is gone on the phone, so this sends as a text (SMS) "
                              "to its number. For a chat reply: Google Messages for Web",
                None: ("This group chat's notification is gone on the phone: reply in Google Messages for Web "
                       "(button above)") if c and c.get("group") else
                      ("This chat's notification is gone on the phone: reply in Google Messages for Web "
                       "(button above), or allow Contacts for KDE Connect on the phone to text them from here")}
        self.how.setText(text[mode])
        self.send.setEnabled(mode is not None)
        self.entry.setEnabled(mode is not None)

    def reply_mode(self, c: dict | None) -> str | None:
        if not c:
            return None
        if c["rcs"] and c["can_rcs"]:
            return "rcs"
        if c["sms"]:
            return "sms-thread"
        if c["rcs"] and not c.get("group") and self._number_for(c["title"]):
            return "sms-number"
        return None

    def _number_for(self, title: str) -> str | None:
        if pm.normalize_number(title) and len(pm.normalize_number(title)) >= 7 and \
                not any(ch.isalpha() for ch in title):
            return title
        return next((n for n, name in self.names.items() if name == title), None)

    def do_send(self) -> None:
        c = self.current
        text = self.entry.toPlainText().strip()
        if not c or not text:
            return
        mode = self.reply_mode(c)
        try:
            if mode == "rcs":
                row = self.con.execute("SELECT device, reply_id FROM convs WHERE key=?", (c["rcs"],)).fetchone()
                pm._call(self.bus, f"{pm.ROOT}/devices/{row[0]}/notifications", pm.IFACE_NOTIFS, "sendReply",
                         (row[1], text), "(ss)")
                pm.add_outgoing(self.con, c["rcs"], text, "rcs-reply")
            elif mode == "sms-thread":
                dev, thread = c["sms"]
                from gi.repository import GLib
                self.bus.call_sync(pm.SERVICE, f"{pm.ROOT}/devices/{dev}", pm.IFACE_CONV, "replyToConversation",
                                   GLib.Variant("(xsav)", (thread, text, [])), None, 0, 10000, None)
            elif mode == "sms-number":
                num = self._number_for(c["title"])
                subprocess.run(["kdeconnect-cli", "-d", c["device"], "--send-sms", text, "--destination", num],
                               check=True, timeout=20)
                pm.add_outgoing(self.con, c["rcs"], text, "sms-fallback")
            else:
                return
        except Exception as e:  # noqa: BLE001
            self.how.setText(f"Not sent: {e}")
            return
        self.entry.clear()
        self.render()

    def new_message(self) -> None:
        if not self.devices:
            self.how.setText("No phone connected")
            return
        num, ok = QInputDialog.getText(self, "New message", "Phone number:")
        if not ok or not num.strip():
            return
        text, ok = QInputDialog.getMultiLineText(self, "New message", f"Text to {num.strip()}:")
        if not ok or not text.strip():
            return
        r = subprocess.run(["kdeconnect-cli", "-d", self.devices[0]["id"], "--send-sms", text.strip(),
                            "--destination", num.strip()], capture_output=True, text=True, timeout=20)
        self.how.setText("Sent as a text (SMS)" if r.returncode == 0 else f"Not sent: {r.stderr.strip()}")


def main() -> int:
    paths.ensure_user_dirs()
    QGuiApplication.setDesktopFileName(APP_ID)
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Messages")
    app.setApplicationDisplayName("Messages")
    cc.apply_theme(app)
    app.setWindowIcon(QIcon.fromTheme("internet-chat"))
    w = Messages()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

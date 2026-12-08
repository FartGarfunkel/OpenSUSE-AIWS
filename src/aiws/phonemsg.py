"""Your phone's texts and RCS chats on the desktop, through KDE Connect.

KDE Connect shows two things from the phone:
  * SMS / MMS conversations (the phone's message store; KDE Connect's SMS window), and
  * the phone's notifications, live, with a Reply field.
Google Messages keeps RCS chats ("chat messages") out of the phone's message store, so they
reach the PC only as notifications: shown for a few seconds, then gone. This module keeps
them: `aiws phone watch` (aiws-phone.service, every graphical login) records every message
notification from the phone's messaging app in ~/.local/share/aiws/phone/messages.sqlite.
The Messages window (aiws phone messages, src/aiws/gui/messages.py) shows those chats next to
the SMS conversations, and answers:
  * an RCS chat through the phone's own notification reply: Google Messages sends it, as RCS;
  * when that notification is gone: by SMS through KDE Connect (to the chat's number, when
    the phone's contacts are synced), clearly marked;
  * an SMS conversation through KDE Connect, as KDE Connect's SMS window does.
Messages you type on the phone itself in an RCS chat raise no notification and so do not
appear here; Google Messages for Web (a button in the window) has the full history.

Nothing leaves this PC: the store is a local file only you can read (0600).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from pathlib import Path

from . import paths

SERVICE = "org.kde.kdeconnect"
ROOT = "/modules/kdeconnect"
IFACE_DEV = "org.kde.kdeconnect.device"
IFACE_NOTIFS = "org.kde.kdeconnect.device.notifications"
IFACE_NOTIF = "org.kde.kdeconnect.device.notifications.notification"
IFACE_CONV = "org.kde.kdeconnect.device.conversations"
IFACE_SMS = "org.kde.kdeconnect.device.sms"
IFACE_CONTACTS = "org.kde.kdeconnect.device.contacts"
DB = Path(os.environ.get("AIWS_PHONE_DB") or paths.SHARE / "phone" / "messages.sqlite")
# the phone's messaging apps (app label as KDE Connect reports it); `phone.message_apps` adds more
MESSAGE_APPS = ("Messages", "Google Messages", "Messages by Google", "Samsung Messages")


def message_apps() -> set[str]:
    from . import settings
    extra = settings.get("phone.message_apps", []) or []
    return set(MESSAGE_APPS) | {str(x) for x in extra}


# ---- the store ---------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS convs (
  key TEXT PRIMARY KEY,          -- rcs:<device>:<title>
  device TEXT NOT NULL,
  title TEXT NOT NULL,
  is_group INTEGER NOT NULL DEFAULT 0,
  last_ts INTEGER NOT NULL DEFAULT 0,
  unread INTEGER NOT NULL DEFAULT 0,
  reply_id TEXT,                 -- the live notification's reply id (an RCS reply goes through it)
  notif_id TEXT                  -- its public id on the device (gone = no RCS reply possible)
);
CREATE TABLE IF NOT EXISTS msgs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  conv TEXT NOT NULL,
  ts INTEGER NOT NULL,           -- ms since the epoch
  incoming INTEGER NOT NULL,
  sender TEXT,
  body TEXT NOT NULL,
  via TEXT NOT NULL              -- rcs (kept from a notification) | rcs-reply | sms-fallback
);
CREATE INDEX IF NOT EXISTS msgs_conv ON msgs(conv, ts);
CREATE TABLE IF NOT EXISTS notifs (
  device TEXT NOT NULL,
  internal_id TEXT NOT NULL,     -- the phone's notification key: stable across updates/reconnects
  lines TEXT NOT NULL,           -- JSON: the message lines already kept from it
  PRIMARY KEY (device, internal_id)
);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or DB
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p.parent, 0o700)              # AIWS's own folder; a shared one (tests) is left as it is
    except OSError:
        pass
    new = not p.exists()
    con = sqlite3.connect(str(p), timeout=10)
    if new:
        os.chmod(p, 0o600)
    con.executescript(SCHEMA)
    return con


def conv_key(device: str, title: str) -> str:
    return f"rcs:{device}:{title.strip()}"


def split_lines(text: str) -> list[str]:
    """A conversation notification's text: one message per line (Android MessagingStyle)."""
    return [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]


def new_lines(seen: list[str], lines: list[str]) -> list[str]:
    """The lines of an updated notification that were not kept before. Android re-sends the
    latest part of the conversation, oldest first: what follows the longest overlap between
    the end of what was kept and the start of the new text is new ("ok" twice still counts
    twice). No overlap (more arrived than the notification shows): every line not kept lately."""
    if not seen:
        return list(lines)
    for cut in range(min(len(seen), len(lines)), 0, -1):
        if seen[-cut:] == lines[:cut]:
            return lines[cut:]
    recent = set(seen[-50:])
    return [ln for ln in lines if ln not in recent]


SELF_PREFIX = re.compile(r"^(You|Me|Ich|Moi|Yo|Tú)\s*:\s*", re.I)


def keep_notification(con: sqlite3.Connection, device: str, n: dict, now_ms: int | None = None) -> int:
    """Store what a message notification adds. n: appName, title, text, ticker, internalId,
    publicId, isGroupConversation, replyId. Returns the number of new messages kept."""
    title = (n.get("title") or "").strip()
    if not title or (n.get("appName") or "") not in message_apps():
        return 0
    lines = split_lines(n.get("text") or "")
    if not lines:
        return 0
    now_ms = now_ms or int(time.time() * 1000)
    iid = n.get("internalId") or n.get("publicId") or title
    row = con.execute("SELECT lines FROM notifs WHERE device=? AND internal_id=?", (device, iid)).fetchone()
    seen = json.loads(row[0]) if row else []
    fresh = new_lines(seen, lines)
    key = conv_key(device, title)
    # a reply sent from this PC comes back in the updated notification: not an incoming message
    since = now_ms - 15 * 60 * 1000
    mine = [r[0] for r in con.execute("SELECT body FROM msgs WHERE conv=? AND incoming=0 AND ts>=?", (key, since))]
    kept = []
    for ln in fresh:
        bare = SELF_PREFIX.sub("", ln)
        if bare in mine:
            mine.remove(bare)
            continue
        kept.append(ln)
    added = fresh
    fresh = kept
    group = bool(n.get("isGroupConversation"))
    con.execute("INSERT INTO convs(key, device, title, is_group) VALUES(?,?,?,?) ON CONFLICT(key) DO NOTHING",
                (key, device, title, int(group)))
    for i, ln in enumerate(fresh):
        sender, body = title, ln
        if group:            # group chats: "Name: message"
            m = re.match(r"^([^:]{1,60}):\s+(.*)$", ln)
            if m:
                sender, body = m.group(1), m.group(2)
        con.execute("INSERT INTO msgs(conv, ts, incoming, sender, body, via) VALUES(?,?,?,?,?,?)",
                    (key, now_ms + i, 1, sender, body, "rcs"))
    con.execute("INSERT INTO notifs(device, internal_id, lines) VALUES(?,?,?) "
                "ON CONFLICT(device, internal_id) DO UPDATE SET lines=excluded.lines",
                (device, iid, json.dumps((seen + added)[-100:])))
    con.execute("UPDATE convs SET reply_id=?, notif_id=?, is_group=MAX(is_group, ?), "
                "last_ts=CASE WHEN ? > 0 THEN ? ELSE last_ts END, unread=unread+? WHERE key=?",
                (n.get("replyId") or None, n.get("publicId"), int(group), len(fresh), now_ms, len(fresh), key))
    con.commit()
    return len(fresh)


def notification_gone(con: sqlite3.Connection, device: str, public_id: str) -> None:
    """The phone dismissed it (read there, or swiped): no RCS reply through it any more."""
    con.execute("UPDATE convs SET reply_id=NULL, notif_id=NULL WHERE device=? AND notif_id=?", (device, public_id))
    con.commit()


def add_outgoing(con: sqlite3.Connection, key: str, body: str, via: str) -> None:
    now = int(time.time() * 1000)
    con.execute("INSERT INTO msgs(conv, ts, incoming, sender, body, via) VALUES(?,?,?,?,?,?)",
                (key, now, 0, "", body, via))
    con.execute("UPDATE convs SET last_ts=? WHERE key=?", (now, key))
    con.commit()


def rcs_conversations(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT key, device, title, is_group, last_ts, unread, reply_id FROM convs "
                       "ORDER BY last_ts DESC").fetchall()
    out = []
    for key, device, title, group, ts, unread, reply in rows:
        last = con.execute("SELECT body FROM msgs WHERE conv=? ORDER BY ts DESC, id DESC LIMIT 1", (key,)).fetchone()
        out.append({"key": key, "device": device, "title": title, "group": bool(group), "ts": ts,
                    "unread": unread, "can_reply_rcs": bool(reply), "last": last[0] if last else ""})
    return out


def rcs_messages(con: sqlite3.Connection, key: str) -> list[dict]:
    return [{"ts": ts, "incoming": bool(inc), "sender": s or "", "body": b, "via": via}
            for ts, inc, s, b, via in con.execute(
                "SELECT ts, incoming, sender, body, via FROM msgs WHERE conv=? ORDER BY ts, id", (key,))]


def mark_read(con: sqlite3.Connection, key: str) -> None:
    con.execute("UPDATE convs SET unread=0 WHERE key=?", (key,))
    con.commit()


# ---- contacts (synced by KDE Connect's contacts plugin as vCards) ----------------------------

def normalize_number(n: str) -> str:
    d = re.sub(r"[^\d+]", "", n or "")
    if d.startswith("+1") and len(d) == 12:
        d = d[2:]
    elif d.startswith("1") and len(d) == 11:
        d = d[1:]
    return d.lstrip("+")


def contacts(device: str, base: Path | None = None) -> dict[str, list[str]]:
    """name -> phone numbers, from ~/.local/share/kpeoplevcard/kdeconnect-<device>/*.vcf."""
    base = base or Path(os.environ.get("XDG_DATA_HOME", paths.USER_HOME / ".local" / "share")) / "kpeoplevcard"
    out: dict[str, list[str]] = {}
    for f in sorted((base / f"kdeconnect-{device}").glob("*.vcf")):
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        name = next((m.group(1).strip() for m in re.finditer(r"^FN[^:]*:(.*)$", text, re.M)), "")
        nums = [m.group(1).strip() for m in re.finditer(r"^TEL[^:]*:(.*)$", text, re.M)]
        if name and nums:
            out.setdefault(name, []).extend(nums)
    return out


def number_names(device: str) -> dict[str, str]:
    return {normalize_number(n): name for name, nums in contacts(device).items() for n in nums}


# ---- KDE Connect over D-Bus (Gio) ------------------------------------------------------------

def _bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _call(bus, path: str, iface: str, method: str, args=None, sig: str | None = None, timeout_ms: int = 10000):
    from gi.repository import GLib
    params = GLib.Variant(sig, args) if sig else None
    res = bus.call_sync(SERVICE, path, iface, method, params, None, 0, timeout_ms, None)
    return res.unpack() if res is not None else ()


def _prop(bus, path: str, iface: str, name: str):
    try:
        return _call(bus, path, "org.freedesktop.DBus.Properties", "Get", (iface, name), "(ss)")[0]
    except Exception:  # noqa: BLE001
        return None


def paired_devices(bus=None) -> list[dict]:
    bus = bus or _bus()
    try:
        ids = _call(bus, ROOT, "org.kde.kdeconnect.daemon", "devices", (True, True), "(bb)")[0]
    except Exception:  # noqa: BLE001 - kdeconnectd not running
        return []
    return [{"id": d, "name": _prop(bus, f"{ROOT}/devices/{d}", IFACE_DEV, "name") or d} for d in ids]


def read_notification(bus, device: str, public_id: str) -> dict:
    path = f"{ROOT}/devices/{device}/notifications/{public_id}"
    n = {"publicId": public_id}
    for k in ("appName", "title", "text", "ticker", "internalId", "replyId", "isGroupConversation", "isConversation"):
        n[k] = _prop(bus, path, IFACE_NOTIF, k)
    return n


def parse_message(m) -> dict:
    """KDE Connect's ConversationMessage struct: (event, body, [(address,)], date, type, read,
    threadID, uID, subID, [(partID, mimeType, base64, uniqueIdentifier)])."""
    event, body, addrs, date, mtype, read, thread, uid, sub, atts = (list(m) + [None] * 10)[:10]
    return {"event": event, "body": body or "", "addresses": [a[0] if isinstance(a, (list, tuple)) else a
                                                              for a in (addrs or [])],
            "date": int(date or 0), "incoming": mtype == 1, "read": bool(read), "thread": int(thread or 0),
            "uid": uid, "attachments": len(atts or [])}


# ---- the watcher (aiws-phone.service) ---------------------------------------------------------

def watch() -> int:
    """Keep every message notification from the phone(s). Runs for the whole graphical login;
    follows KDE Connect restarts and phones coming and going."""
    try:
        from gi.repository import GLib
    except ImportError:
        print("aiws phone watch: python3-gobject is missing")
        return 1
    bus = _bus()
    con = connect()
    apps = message_apps()

    def device_of(path: str) -> str:
        m = re.match(rf"^{ROOT}/devices/([^/]+)/notifications$", path or "")
        return m.group(1) if m else ""

    def on_notif(_conn, _sender, path, _iface, signal, params):
        dev = device_of(path)
        if not dev:
            return
        try:
            if signal in ("notificationPosted", "notificationUpdated"):
                pid = params.unpack()[0]
                n = read_notification(bus, dev, pid)
                if (n.get("appName") or "") in apps:
                    keep_notification(con, dev, n)
            elif signal == "notificationRemoved":
                notification_gone(con, dev, params.unpack()[0])
            elif signal == "allNotificationsRemoved":
                con.execute("UPDATE convs SET reply_id=NULL, notif_id=NULL WHERE device=?", (dev,))
                con.commit()
        except Exception as e:  # noqa: BLE001 - one bad notification never stops the watcher
            print(f"aiws phone watch: {signal}: {e!r}", flush=True)

    def sweep() -> bool:
        """Notifications already on screen when the watcher (or a phone) came up."""
        for d in paired_devices(bus):
            try:
                for pid in _call(bus, f"{ROOT}/devices/{d['id']}/notifications", IFACE_NOTIFS,
                                 "activeNotifications")[0]:
                    n = read_notification(bus, d["id"], pid)
                    if (n.get("appName") or "") in apps:
                        keep_notification(con, d["id"], n)
            except Exception:  # noqa: BLE001
                continue
        return True

    bus.signal_subscribe(SERVICE, IFACE_NOTIFS, None, None, None, 0, on_notif)
    # KDE Connect (re)started, a phone came back: pick up what is already showing
    bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", "/org/freedesktop/DBus",
                         SERVICE, 0, lambda *a: GLib.timeout_add_seconds(5, lambda: sweep() and False))
    bus.signal_subscribe(SERVICE, "org.kde.kdeconnect.daemon", "deviceVisibilityChanged", ROOT, None, 0,
                         lambda *a: GLib.timeout_add_seconds(5, lambda: sweep() and False))
    sweep()
    print("aiws phone watch: keeping message notifications from: " + ", ".join(sorted(apps)), flush=True)
    GLib.MainLoop().run()
    return 0

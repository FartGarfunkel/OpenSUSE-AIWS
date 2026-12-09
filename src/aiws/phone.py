"""Your phone on the desktop: KDE Connect, texts and RCS chats.

  aiws phone                 KDE Connect: firewall, paired phones, chats kept so far
  aiws phone messages        Messages: Google Messages (RCS + SMS, photos, GIFs, sending pictures) as a
                             desktop app with tray, notifications and unread badge
  aiws phone kdeconnect      the phone's texts through KDE Connect alone (+ chats kept from notifications)
  aiws phone web             Google Messages for Web in an app window (full RCS history)
  aiws phone watch           keep the phone's message notifications (aiws-phone.service)
  aiws phone firewall        open KDE Connect's ports (1714-1764) in the firewall (asks for root)

KDE Connect's own SMS window shows only what Android shares with other apps (SMS, MMS);
Google Messages keeps RCS chats to itself, so they reached the PC only as notifications
that vanish. aiws-phone.service keeps them, and Messages shows them with the texts
(src/aiws/phonemsg.py, src/aiws/gui/messages.py).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import paths, util

MESSAGES_URL = "https://messages.google.com/web/conversations"
# browsers with an app-window mode (--app): own window, own taskbar icon, no tabs
APP_BROWSERS = ("vivaldi", "vivaldi-stable", "chromium", "chromium-browser", "google-chrome-stable",
                "google-chrome", "brave-browser", "brave", "microsoft-edge-stable")
FLATPAK_APP_BROWSERS = ("com.vivaldi.Vivaldi", "org.chromium.Chromium", "com.google.Chrome", "com.brave.Browser")


def _run(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def firewall_open() -> bool | str | None:
    """True/False for firewalld's runtime config; None when firewalld is not running (nothing
    blocks); "unknown" when it runs but will not tell this login (e.g. over SSH)."""
    if not shutil.which("firewall-cmd"):
        return None
    if _run(["systemctl", "is-active", "--quiet", "firewalld"])[0] != 0:
        return None                     # no firewall running: nothing blocks
    rc, out = _run(["firewall-cmd", "--state"])
    if rc != 0:
        return "unknown"
    # the active zone(s) of this PC's network: without root, firewall-cmd may still answer
    # --list-services (polkit allows reading); if it cannot, report unknown
    rc, out = _run(["firewall-cmd", "--list-services"])
    if rc != 0:
        return "unknown"
    return "kdeconnect" in out.split()


def devices() -> list[dict]:
    if not shutil.which("kdeconnect-cli"):
        return []
    rc, out = _run(["kdeconnect-cli", "--list-devices", "--id-name-only"])
    rc2, avail = _run(["kdeconnect-cli", "--list-available", "--id-only"])
    rc3, paired = _run(["kdeconnect-cli", "--list-paired", "--id-only"])
    reach, pair = set(avail.split()), set(paired.split())
    res = []
    for line in out.splitlines():
        if not line.strip():
            continue
        did, _, name = line.partition(" ")
        res.append({"id": did, "name": name.strip() or did, "reachable": did in reach, "paired": did in pair})
    return res


def status() -> dict:
    kept = {"chats": 0, "messages": 0}
    try:
        from . import phonemsg
        if phonemsg.DB.exists():
            con = phonemsg.connect()
            kept = {"chats": con.execute("SELECT COUNT(*) FROM convs").fetchone()[0],
                    "messages": con.execute("SELECT COUNT(*) FROM msgs").fetchone()[0]}
    except Exception:  # noqa: BLE001
        pass
    watching = subprocess.call(["systemctl", "--user", "is-active", "--quiet", "aiws-phone.service"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) == 0
    return {"kdeconnect": bool(shutil.which("kdeconnect-cli")), "firewall_open": firewall_open(),
            "devices": devices(), "messages_browser": bool(_app_browser()), "kept": kept, "watching": watching}


def ensure_watch_service() -> list[str]:
    """Every login: turn aiws-phone.service on once where KDE Connect is installed (a package
    update does not enable new user services; a fresh install does). If you turn it off
    later, it stays off."""
    from . import paths as _paths
    mark = _paths.STATE / "phone-watch-enabled"
    if mark.exists() or not shutil.which("kdeconnect-cli"):
        return []
    rc = subprocess.call(["systemctl", "--user", "enable", "--now", "aiws-phone.service"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if rc != 0:
        return []
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.touch()
    return ["phone: keeping text and chat notifications for Messages (aiws-phone.service)"]


# ---- Messages: Google Messages as an app window of your browser -----------------------------
# Google refuses sign-in inside embedded web engines ("This browser or app may not be secure"),
# so Messages runs in a real browser (Vivaldi by default, any Chromium-based one) as an app
# window: no tabs, no address bar, its own taskbar entry. AIWS adds what a browser tab lacks:
# one window (opening Messages again brings it forward), the Messages name and icon on the
# taskbar, and a minimized start at login once you have used it, so messages arrive live.

MSG_URL = "https://messages.google.com/web/conversations"
MSG_MATCH = "messages.google.com__web"          # in the app window's class, whichever browser
MSG_USED = paths.STATE / "messages-app-used"


def _kwin_js(js: str) -> list[str]:
    """Run a KWin script; return what it logged with the AIWSMSG mark (KWin scripts cannot
    return values; their console goes to the journal)."""
    import tempfile
    import time
    q = shutil.which("qdbus6") or shutil.which("qdbus")
    if not q:
        return []
    since = time.time() - 1
    name = f"aiwsmsg{os.getpid()}"
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False,
                                     dir=os.environ.get("XDG_RUNTIME_DIR") or None) as f:
        f.write(js)
        path = f.name
    try:
        rc, sid = _run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.loadScript", path, name])
        if rc != 0 or not sid.strip():
            return []
        _run([q, "org.kde.KWin", f"/Scripting/Script{sid.strip()}", "org.kde.kwin.Script.run"])
        out: list[str] = []
        for _ in range(10):
            time.sleep(0.15)
            rc, log = _run(["journalctl", "--user", "--since", f"@{since:.0f}", "-o", "cat", "--no-pager",
                            "-g", f"AIWSMSG {name}"], timeout=5)
            out = [ln.split(f"AIWSMSG {name} ", 1)[1] for ln in log.splitlines() if f"AIWSMSG {name} " in ln]
            if out:
                break
        _run([q, "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting.unloadScript", name])
        return out
    finally:
        os.unlink(path)


def _kwin_messages(action: str) -> str | None:
    """action: activate | minimize | none (only look). The Messages window's class when there is one."""
    name = f"aiwsmsg{os.getpid()}"
    do = {"activate": "w.minimized = false; workspace.activeWindow = w;", "minimize": "w.minimized = true;"}.get(action, "")
    js = ("var hit = null; workspace.windowList().forEach(function (w) {"
          f" if (!hit && w.normalWindow && String(w.resourceClass).indexOf('{MSG_MATCH}') >= 0) {{ hit = w; {do} }} }});"
          f" console.info('AIWSMSG {name} ' + (hit ? hit.resourceClass : '-'));")
    out = _kwin_js(js)
    return out[0] if out and out[0] != "-" else None


def _hypr_messages() -> str | None:
    rc, out = _run(["hyprctl", "clients", "-j"])
    try:
        for c in json.loads(out or "[]"):
            if MSG_MATCH in str(c.get("class", "")):
                return c.get("address")
    except ValueError:
        pass
    return None


def _messages_launcher(wm_class: str) -> None:
    """Your copy of the Messages launcher names the browser's app window, so the taskbar
    shows Messages with its icon (Plasma matches windows to launchers by this)."""
    src = next((c for c in (Path("/usr/share/applications/aiws-messages.desktop"),
                            paths.DATA / "phone" / "aiws-messages.desktop") if c.is_file()), None)
    if src is None:
        return
    dst = Path(os.environ.get("XDG_DATA_HOME") or paths.USER_HOME / ".local" / "share") / "applications" / "aiws-messages.desktop"
    text = src.read_text()
    text = re.sub(r"^StartupWMClass=.*$", f"StartupWMClass={wm_class}", text, flags=re.M)
    try:
        if dst.is_file() and dst.read_text() == text:
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(text)
    except OSError:
        pass


def open_messages(argv: list[str] | None = None) -> int:
    """Messages: Google Messages in your browser as an app window (one window; minimized
    at login with --background, once used). No Chromium-based browser: a normal browser
    window; no browser at all: the KDE Connect window."""
    import time
    from . import desktop
    argv = argv or []
    background = "--background" in argv
    if background and not MSG_USED.exists():
        return 0                                   # never used: nothing to start at login
    de = desktop.current()
    # already open: bring it forward (or leave it be at login)
    if de == "kde" and (cls := _kwin_messages("activate" if not background else "none")):
        _messages_launcher(cls)
        return 0
    if de == "hyprland" and (addr := _hypr_messages()):
        if not background:
            _run(["hyprctl", "dispatch", "focuswindow", f"address:{addr}"])
        return 0
    b = _app_browser()
    if not b:
        if background:
            return 0
        if shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", MSG_URL], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return 0
        return open_kdeconnect()
    cmd = [*b, f"--app={MSG_URL}"]
    if de == "hyprland" and background:
        _run(["hyprctl", "dispatch", "exec", "[workspace special:minimized silent] " + " ".join(cmd)])
    else:
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    MSG_USED.parent.mkdir(parents=True, exist_ok=True)
    MSG_USED.touch()
    if de == "kde":
        for _ in range(60):                        # the window takes a moment (a cold browser: longer)
            time.sleep(0.5)
            cls = _kwin_messages("minimize" if background else "none")
            if cls:
                _messages_launcher(cls)
                break
    return 0


def open_kdeconnect() -> int:
    """The phone's texts (KDE Connect) and the chats kept from its notifications."""
    try:
        import gi  # noqa: F401
        from .gui import messages
    except ImportError:
        return open_web()
    return messages.main()


def _app_browser() -> list[str] | None:
    for b in APP_BROWSERS:
        if shutil.which(b):
            return [b]
    if shutil.which("flatpak"):
        rc, out = _run(["flatpak", "list", "--app", "--columns=application"])
        for app in FLATPAK_APP_BROWSERS:
            if app in out.split():
                return ["flatpak", "run", app]
    return None


def open_web() -> int:
    b = _app_browser()
    if b:
        cmd = [*b, f"--app={MESSAGES_URL}", "--class=aiws-messages", "--name=aiws-messages"]
    else:      # a Firefox-style browser: a normal window
        cmd = ["xdg-open", MESSAGES_URL]
    subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


def _print_status(st: dict) -> None:
    if not st["kdeconnect"]:
        print("KDE Connect is not installed: sudo zypper in kdeconnect-kde")
    else:
        fw = st["firewall_open"]
        print("KDE Connect")
        print("  firewall: " + {True: "open for KDE Connect", False: "BLOCKED: run  aiws phone firewall",
                                None: "not blocking", "unknown": "cannot check from here (run it on the desktop)"}[fw])
        if not st["devices"]:
            print("  no phone seen yet: install KDE Connect on the phone (Play Store / F-Droid), same Wi-Fi,"
                  " then pair from the phone or from System Settings > KDE Connect")
        for d in st["devices"]:
            print(f"  {d['name']}: {'paired' if d['paired'] else 'not paired'}"
                  f"{', connected' if d['reachable'] else ', not reachable now'}")
    k = st.get("kept", {})
    print("Texts and chats")
    print(f"  chats kept from notifications: {k.get('chats', 0)} ({k.get('messages', 0)} messages); "
          f"keeping new ones: {'yes' if st.get('watching') else 'no (systemctl --user enable --now aiws-phone)'}")
    print("  open: Messages in the app menu (aiws phone messages); full RCS history: aiws phone web")


def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub in ("messages", "rcs", "sms"):
        return open_messages([a for a in argv if a.startswith("--")])
    if sub == "kdeconnect":
        return open_kdeconnect()
    if sub == "web":
        return open_web()
    if sub == "watch":
        from . import phonemsg
        return phonemsg.watch()
    if sub == "firewall":
        return util.privileged("kdeconnect-firewall", check=False)
    if sub != "status":
        util.die(f"unknown: aiws phone {sub} (status | messages | kdeconnect | web | watch | firewall)")
    st = status()
    if "--json" in argv:
        print(json.dumps(st))
        return 0
    _print_status(st)
    return 0

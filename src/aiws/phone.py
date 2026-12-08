"""Your phone on the desktop: KDE Connect + Google Messages (RCS).

  aiws phone                 KDE Connect: is the firewall open, which phones are paired/reachable
  aiws phone messages        Messages: Google Messages for Web in its own app window (RCS chats,
                             group chats, pictures; pair once with the QR code in the phone's
                             Messages app > Device pairing)
  aiws phone firewall        open KDE Connect's ports (1714-1764) in the firewall (asks for root)

Why two pieces: Android hands SMS and MMS to other apps, so KDE Connect's SMS window shows
those, but Google Messages keeps RCS chats ("chat messages", blue bubbles) to itself; no
app on the phone or the PC can read them. RCS on a PC works two ways, both set up here:
  * KDE Connect mirrors the phone's notifications, RCS ones included, and its notification
    has a Reply field: answer any chat without touching the phone.
  * Messages (Google Messages for Web) shows the full conversations, RCS included.
"""
from __future__ import annotations

import json
import shutil
import subprocess

from . import util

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
    rc, out = _run(["firewall-cmd", "--state"])
    if rc != 0:
        return None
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
    return {"kdeconnect": bool(shutil.which("kdeconnect-cli")), "firewall_open": firewall_open(),
            "devices": devices(), "messages_browser": bool(_app_browser())}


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


def open_messages() -> int:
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
    print("RCS chats (Google Messages)")
    print("  reply from the desktop: in the phone's notification (KDE Connect > Notifications sync on)")
    print("  full conversations: aiws phone messages  (Messages in the app menu; pair once with the QR code"
          " in Messages > Device pairing)")


def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub in ("messages", "rcs", "sms"):
        return open_messages()
    if sub == "firewall":
        return util.privileged("kdeconnect-firewall", check=False)
    if sub != "status":
        util.die(f"unknown: aiws phone {sub} (status | messages | firewall)")
    st = status()
    if "--json" in argv:
        print(json.dumps(st))
        return 0
    _print_status(st)
    return 0

"""Account security modes: passwordless (AIWS default) or classic passwords.

Passwordless = sudo and polkit never ask (local session), automatic login,
no lock-screen password. Classic = sudo/polkit ask for YOUR password (not
root's), login screen and lock screen ask too. Switchable at any time.
"""
from __future__ import annotations

import getpass
import grp
import os
import re
import shutil
import subprocess

from . import desktop, util

NOPASS_GROUP = "aiws-nopass"


def _in_group(user: str, group: str) -> bool:
    try:
        g = grp.getgrnam(group)
    except KeyError:
        return False
    if user in g.gr_mem:
        return True
    try:
        import pwd
        return pwd.getpwnam(user).pw_gid == g.gr_gid
    except KeyError:
        return False


def autologin_user() -> str:
    try:
        with open("/etc/sysconfig/displaymanager", encoding="utf-8") as f:
            m = re.search(r'^DISPLAYMANAGER_AUTOLOGIN="([^"]*)"', f.read(), re.M)
            return m.group(1) if m else ""
    except OSError:
        return ""


def lockscreen_enabled() -> bool | None:
    de = desktop.current()
    if de == "kde":
        q = shutil.which("kreadconfig6") or shutil.which("kreadconfig5")
        if q:
            out = util.capture([q, "--file", "kscreenlockerrc", "--group", "Daemon",
                                "--key", "Autolock", "--default", "true"]).strip()
            return out.lower() != "false"
    if de == "gnome" and shutil.which("gsettings"):
        return util.capture(["gsettings", "get", "org.gnome.desktop.screensaver", "lock-enabled"]).strip() == "true"
    if de == "hyprland":  # AIWS Hyprland session: `aiws-hypr lock` never locks in passwordless mode
        return not is_passwordless()
    return None


def set_lockscreen(enabled: bool) -> None:
    de = desktop.current()
    v = "true" if enabled else "false"
    if de == "kde":
        w = shutil.which("kwriteconfig6") or shutil.which("kwriteconfig5")
        if w:
            for key in ("Autolock", "LockOnResume"):
                subprocess.call([w, "--file", "kscreenlockerrc", "--group", "Daemon", "--key", key, v])
    elif de == "gnome" and shutil.which("gsettings"):
        subprocess.call(["gsettings", "set", "org.gnome.desktop.screensaver", "lock-enabled", v])
    elif de == "xfce" and shutil.which("xfconf-query"):
        subprocess.call(["xfconf-query", "-c", "xfce4-screensaver", "-p", "/lock/enabled",
                         "-n", "-t", "bool", "-s", v])


def is_passwordless(user: str | None = None) -> bool:
    """Passwordless mode is on for this user (member of aiws-nopass)."""
    return _in_group(user or getpass.getuser(), NOPASS_GROUP)


def status() -> dict:
    user = getpass.getuser()
    nopass = is_passwordless(user)
    return {
        "user": user,
        "passwordless": nopass,
        "sudo_without_password": util.can_sudo_silently(),
        "autologin": autologin_user() == user,
        "lockscreen": lockscreen_enabled(),
        "desktop": desktop.current(),
    }


def set_autologin(on: bool, *, gui: bool = False) -> None:
    if on:
        util.privileged("autologin-enable", getpass.getuser(), gui=gui)
    else:
        util.privileged("autologin-disable", gui=gui)


def set_passwordless(on: bool, *, autologin: bool = True, lockscreen: bool = True,
                     gui: bool = False) -> None:
    user = getpass.getuser()
    if on:
        util.privileged("nopass-enable", user, gui=gui)
        if autologin:
            util.privileged("autologin-enable", user, gui=gui)
        if lockscreen:
            set_lockscreen(False)
        util.say("Passwordless mode is ON: no sudo or admin password prompts, automatic login, no lock-screen password.")
    else:
        util.privileged("nopass-disable", user, gui=gui)
        if autologin:
            util.privileged("autologin-disable", gui=gui)
        if lockscreen:
            set_lockscreen(True)
        util.say("Passwordless mode is OFF: sudo and admin dialogs ask for your own password; "
                 "login and lock screen ask too.")
    if os.environ.get("AIWS_SHELL_LOADED"):
        util.say("Open a new terminal for the shell part to follow.")

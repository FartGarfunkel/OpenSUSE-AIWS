"""Safety rails that are always on, whatever the access level.

* Gates: settings hands.enabled / hands.input / hands.screen / hands.root /
  hands.browser (all true by default; each can be switched off).
* Kill switch: `aiws hands stop` (Meta+Ctrl+Escape) creates STOP_FLAG and
  signals every running server; they kill the commands in flight, release held
  modifier keys and refuse every tool except hands_status until
  `aiws hands resume`.
* Audit log: one JSON line per tool call in ~/.local/state/aiws/hands.log.
* Indicator: while a tool touches the screen, input or browser, a persistent
  notification "AI is using your desktop" (with a Stop button) is shown, and
  each server's state file says in_control=true, which `aiws status --json`
  (and so the Plasma widget and waybar) reports as hands.in_control.

stdlib only: status.py imports summary() on every widget poll.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from .. import paths, settings

STOP_FLAG = paths.STATE / "hands-stopped"
AUDIT_LOG = paths.STATE / "hands.log"
SERVERS = paths.STATE / "hands"          # one <pid>.json per running server
LOG_MAX = 5 * 1024 * 1024
CAPS = ("input", "screen", "root", "browser")
IDLE_S = 20                              # indicator stays this long after the last action


class Blocked(Exception):
    """A tool refused to run: switched off or stopped by the user."""


# ---- gates --------------------------------------------------------------------

def setting(cap: str) -> bool:
    return bool(settings.get(f"hands.{cap}", True))


def stopped() -> bool:
    return STOP_FLAG.exists()


def check(cap: str | None) -> None:
    if stopped():
        raise Blocked("STOPPED: the user pressed the AI kill switch (Meta+Ctrl+Escape). Desktop control is "
                      "paused until they run `aiws hands resume`. Do not retry or work around this; "
                      "tell the user and wait.")
    if not setting("enabled"):
        raise Blocked("AIWS Hands is switched off (setting hands.enabled=false). "
                      "The user can turn it on with: aiws settings set hands.enabled true")
    if cap and not setting(cap):
        raise Blocked(f"The user has switched off this kind of access (setting hands.{cap}=false). "
                      f"They can allow it with: aiws settings set hands.{cap} true")


# ---- audit --------------------------------------------------------------------

def _short(v: Any, n: int = 300) -> Any:
    if isinstance(v, str) and len(v) > n:
        return v[:n] + f"…(+{len(v) - n} chars)"
    if isinstance(v, dict):
        return {k: _short(x, n) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_short(x, n) for x in v[:50]]
    return v


_log_lock = threading.Lock()


def audit(tool: str, args: dict, ok: bool, ms: int, note: str = "", client: str = "") -> None:
    entry = {"t": round(time.time(), 3), "pid": os.getpid(), "client": client, "tool": tool,
             "args": _short(args), "ok": ok, "ms": ms}
    if note:
        entry["note"] = note[:400]
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with _log_lock:
        try:
            AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
            if AUDIT_LOG.exists() and AUDIT_LOG.stat().st_size > LOG_MAX:
                os.replace(AUDIT_LOG, AUDIT_LOG.with_suffix(".log.1"))
            fd = os.open(AUDIT_LOG, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass


def tail(n: int = 30) -> list[dict]:
    try:
        lines = AUDIT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


# ---- commands in flight (cancelled by the kill switch) --------------------------

_procs: set[subprocess.Popen] = set()
_plock = threading.Lock()


def run(argv: list[str] | str, *, timeout: float = 30, input: str | bytes | None = None,
        env: dict | None = None, cwd: str | None = None, shell: bool = False,
        text: bool = True) -> tuple[int, Any, Any]:
    """subprocess.run with tracking, so `aiws hands stop` can kill it. Returns (rc, out, err)."""
    p = subprocess.Popen(argv, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=text, shell=shell,
                         env={**os.environ, **(env or {})}, cwd=cwd, start_new_session=True)
    with _plock:
        _procs.add(p)
    try:
        try:
            out, err = p.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill(p)
            out, err = p.communicate()
            if text:
                err = (err or "") + f"\n[timed out after {timeout:g}s]"
            return 124, out, err
        if text and p.returncode < 0 and stopped():
            err = (err or "") + "\n[cancelled by the kill switch]"
        return p.returncode, out, err
    finally:
        with _plock:
            _procs.discard(p)


def _kill(p: subprocess.Popen) -> None:
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            p.wait(timeout=1)
            return
        except subprocess.TimeoutExpired:
            continue


def cancel_all() -> int:
    with _plock:
        procs = list(_procs)
    for p in procs:
        threading.Thread(target=_kill, args=(p,), daemon=True).start()
    return len(procs)


# ---- per-server state + indicator ------------------------------------------------

def _state_file(pid: int | None = None) -> Path:
    return SERVERS / f"{pid or os.getpid()}.json"


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _write_state(data: dict) -> None:
    try:
        SERVERS.mkdir(parents=True, exist_ok=True)
        f = _state_file()
        tmp = f.with_name(f".{f.name}.tmp")
        tmp.write_text(json.dumps(data))
        os.replace(tmp, f)
    except OSError:
        pass


def servers() -> list[dict]:
    """Running hands servers (stale state files are removed)."""
    out = []
    try:
        files = list(SERVERS.glob("*.json"))
    except OSError:
        return out
    for f in files:
        try:
            pid = int(f.stem)
            d = json.loads(f.read_text())
        except (ValueError, OSError):
            continue
        if not _alive(pid):
            try:
                f.unlink()
            except OSError:
                pass
            continue
        d["pid"] = pid
        out.append(d)
    return out


def summary() -> dict:
    """For `aiws status --json` (Plasma widget) and waybar: cheap, no imports beyond stdlib."""
    now = time.time()
    srv = servers()
    active = [s for s in srv if s.get("in_control") and now - s.get("last", 0) < IDLE_S + 5]
    return {
        "installed": True,
        "enabled": setting("enabled"),
        "access": {c: setting(c) for c in CAPS},
        "stopped": stopped(),
        "servers": len(srv),
        "in_control": bool(active) and not stopped(),
        "in_control_by": sorted({s.get("client") or "agent" for s in active}),
        "last_tool": max(active, key=lambda s: s.get("last", 0)).get("tool") if active else "",
    }


class Indicator:
    """The visible 'AI is using your desktop' notification with a Stop button."""

    def __init__(self, client: str = "") -> None:
        self.client = client
        self.nid = 0
        self.last = 0.0
        self.tool = ""
        self.lock = threading.Lock()
        self.monitor: subprocess.Popen | None = None
        self._timer: threading.Thread | None = None
        _write_state({"client": client, "in_control": False, "started": time.time()})

    # Notifications over gdbus (glib2-tools), so the server needs no D-Bus binding.
    def _notify(self) -> int:
        gdbus = shutil.which("gdbus")
        if not gdbus or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return 0
        who = self.client or "Your AI agent"
        body = (f"{who} is controlling the screen, keyboard or browser. "
                "Press Meta+Ctrl+Esc (or Stop) to take back control at once.")
        hints = "{'urgency': <byte 2>, 'resident': <true>, 'desktop-entry': <'aiws'>}"
        try:
            r = subprocess.run([gdbus, "call", "--session", "--dest", "org.freedesktop.Notifications",
                                "--object-path", "/org/freedesktop/Notifications", "--method",
                                "org.freedesktop.Notifications.Notify", "AIWS", str(self.nid), "aiws",
                                "AI is using your desktop", body, "['stop', 'Stop the AI']", hints, "0"],
                               capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            return 0
        m = re.search(r"uint32 (\d+)", r.stdout)
        return int(m.group(1)) if m else 0

    def _close(self) -> None:
        gdbus = shutil.which("gdbus")
        if gdbus and self.nid:
            subprocess.run([gdbus, "call", "--session", "--dest", "org.freedesktop.Notifications",
                            "--object-path", "/org/freedesktop/Notifications", "--method",
                            "org.freedesktop.Notifications.CloseNotification", str(self.nid)],
                           capture_output=True, timeout=3, check=False)
        self.nid = 0
        if self.monitor:
            self.monitor.terminate()
            self.monitor = None

    def _watch_stop_button(self) -> None:
        """Clicking 'Stop the AI' on the notification == the kill switch."""
        gdbus = shutil.which("gdbus")
        if not gdbus or self.monitor:
            return
        try:
            self.monitor = subprocess.Popen(
                [gdbus, "monitor", "--session", "--dest", "org.freedesktop.Notifications",
                 "--object-path", "/org/freedesktop/Notifications"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        except OSError:
            return
        mon = self.monitor

        def reader() -> None:
            for line in mon.stdout:  # type: ignore[union-attr]
                m = re.search(r"ActionInvoked \(uint32 (\d+), '([^']*)'\)", line)
                if m and int(m.group(1)) == self.nid and m.group(2) == "stop":
                    stop_everything(reason="notification button")
                    return
        threading.Thread(target=reader, daemon=True).start()

    def touch(self, tool: str) -> None:
        with self.lock:
            self.last = time.time()
            self.tool = tool
            if not self.nid:
                self.nid = self._notify()
                if self.nid:
                    self._watch_stop_button()
            _write_state({"client": self.client, "in_control": True, "last": self.last, "tool": tool})
            if not self._timer or not self._timer.is_alive():
                self._timer = threading.Thread(target=self._expire, daemon=True)
                self._timer.start()

    def _expire(self) -> None:
        while True:
            time.sleep(1)
            with self.lock:
                if time.time() - self.last >= IDLE_S or stopped():
                    self.release_locked()
                    return

    def release_locked(self) -> None:
        self._close()
        _write_state({"client": self.client, "in_control": False, "last": self.last, "tool": self.tool})

    def release(self) -> None:
        with self.lock:
            self.release_locked()

    def shutdown(self) -> None:
        self.release()
        try:
            _state_file().unlink()
        except OSError:
            pass


# ---- the kill switch ------------------------------------------------------------

MODIFIER_UP = ["29:0", "97:0", "42:0", "54:0", "56:0", "100:0", "125:0", "126:0"]


def release_keys() -> None:
    """Never leave Ctrl/Shift/Alt/Meta held down after a cancelled key combo."""
    from . import inputs
    if shutil.which("ydotool") and inputs.socket_path():
        subprocess.run(["ydotool", "key", *MODIFIER_UP], env={**os.environ, "YDOTOOL_SOCKET": inputs.socket_path()},
                       capture_output=True, timeout=3, check=False)


def stop_everything(reason: str = "kill switch") -> int:
    """Set the flag, signal every server, kill this user's ydotool clients."""
    paths.STATE.mkdir(parents=True, exist_ok=True)
    STOP_FLAG.write_text(json.dumps({"t": time.time(), "reason": reason}))
    n = 0
    for s in servers():
        if s["pid"] == os.getpid():
            continue
        try:
            os.kill(s["pid"], signal.SIGUSR1)
            n += 1
        except OSError:
            pass
    cancel_all()
    if shutil.which("pkill"):
        subprocess.run(["pkill", "-u", str(os.getuid()), "-x", "ydotool"], capture_output=True, check=False)
    release_keys()
    audit("kill-switch", {"reason": reason}, True, 0)
    return n


def resume() -> None:
    try:
        STOP_FLAG.unlink()
    except FileNotFoundError:
        pass
    audit("resume", {}, True, 0)

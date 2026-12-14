"""AIWS Core: keeps the machine responsive, healthy and bootable.

Runs as root (aiws-core.service). Plain deterministic rules make every
change; no language model ever runs a root action. The AI part is
`aiws doctor`, which hands a collected report to your agent or a local
model to explain and suggest fixes, with you in the loop.

  Memory      zram swap, model work in aiws-inference.slice (can never
              starve the desktop), PSI watch: unload idle models first,
              then warn before the kernel OOM killer has to act.
  Speed       performance power profile while a local model is generating
              (on AC power), back to what you had when it goes idle.
  Health      restarts known-safe services that failed, frees disk space
              (snapper cleanup, zypper cache, journal) before it runs out,
              reports btrfs device errors.
  GPU         a program that hangs the graphics card twice in 15 minutes is
              stopped and blocked for 15 minutes (a failed GPU reset needs
              a power-off to recover).
  Rollback    every boot must reach a working desktop. Two failed boots
              in a row after an update → automatic snapper rollback to the
              last snapshot that booted fine, then reboot.

State for `aiws core status`, the HUD and Control Center:
/var/lib/aiws/core/state.json (world-readable), events in events.jsonl.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

STATE_DIR = Path("/var/lib/aiws/core")    # /var is its own subvolume: survives rollbacks
STATE = STATE_DIR / "state.json"
EVENTS = STATE_DIR / "events.jsonl"
BOOT = STATE_DIR / "boot.json"
CONFIG = Path("/etc/aiws/core.json")

DEFAULTS = {
    "memory_guard": True,
    "psi_some_unload": 25.0,        # % avg10 memory stall → unload idle models
    "psi_full_warn": 10.0,          # % avg10 full stall → warn the user
    "auto_performance": True,
    "heal_services": True,
    "safe_restart": ["NetworkManager.service", "bluetooth.service", "ollama.service", "cups.service",
                     "avahi-daemon.service", "chronyd.service", "power-profiles-daemon.service",
                     "upower.service", "firewalld.service", "snapper-timeline.service"],
    "disk_min_free_pct": 10.0,
    "auto_rollback": True,
    "crash_notify": True,
    "boot_ok_grace_s": 90,
    "max_failed_boots": 2,
    "gpu_guard": True,              # stop a program that keeps hanging the GPU (GpuGuard)
    "gpu_hang_limit": 2,
    "gpu_hang_window_s": 900,
    "gpu_quarantine_s": 900,
    "interval_s": 10,
    "health_every_s": 300,
}


# ---- small helpers -------------------------------------------------------------

def cfg() -> dict:
    try:
        return {**DEFAULTS, **json.loads(CONFIG.read_text())}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def sh(*cmd: str, timeout: float = 120) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def event(kind: str, msg: str, level: str = "info", **extra) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    rec = {"t": int(time.time()), "kind": kind, "level": level, "msg": msg, **extra}
    with open(EVENTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    os.chmod(EVENTS, 0o644)
    # keep the log short
    try:
        lines = EVENTS.read_text().splitlines()
        if len(lines) > 500:
            EVENTS.write_text("\n".join(lines[-400:]) + "\n")
    except OSError:
        pass
    print(f"[{level}] {kind}: {msg}", flush=True)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def psi(resource: str = "memory") -> dict:
    out = {}
    try:
        for line in Path(f"/proc/pressure/{resource}").read_text().splitlines():
            kind, *vals = line.split()
            out[kind] = {k: float(v) for k, v in (x.split("=") for x in vals)}
    except OSError:
        pass
    return out


# ---- memory ---------------------------------------------------------------------

OLLAMA = "http://127.0.0.1:11434"


def _ollama(path: str, body: dict | None = None, timeout: float = 3) -> dict:
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode() if body else None,
                                 method="POST" if body else "GET", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def loaded_models() -> list[dict]:
    try:
        return _ollama("/api/ps").get("models", [])
    except Exception:  # noqa: BLE001
        return []


def ollama_busy() -> bool:
    """A model is generating right now: the ollama runner is burning CPU/GPU."""
    rc, out = sh("ps", "-C", "ollama", "-o", "%cpu=", timeout=5)
    try:
        return sum(float(x) for x in out.split()) > 60.0
    except ValueError:
        return False


class MemoryGuard:
    def __init__(self):
        self.last_unload = 0.0
        self.last_warn = 0.0

    def tick(self, c: dict) -> dict:
        p = psi("memory")
        some = p.get("some", {}).get("avg10", 0.0)
        full = p.get("full", {}).get("avg10", 0.0)
        now = time.time()
        if c["memory_guard"] and some >= c["psi_some_unload"] and now - self.last_unload > 60:
            models = loaded_models()
            if models and not ollama_busy():
                for m in models:
                    try:
                        _ollama("/api/generate", {"model": m["name"], "keep_alive": 0}, timeout=20)
                    except Exception:  # noqa: BLE001
                        pass
                event("memory", f"memory pressure {some:.0f}%: unloaded idle models "
                      + ", ".join(m["name"] for m in models), "warn")
                self.last_unload = now
        if full >= c["psi_full_warn"] and now - self.last_warn > 300:
            event("memory", f"the system is stalling on memory ({full:.0f}% full stall). "
                  "Close something heavy or use a smaller model.", "warn")
            self.last_warn = now
        return {"psi_some": some, "psi_full": full}


# ---- performance ------------------------------------------------------------------

def on_ac() -> bool:
    supplies = list(Path("/sys/class/power_supply").glob("*"))
    mains = [s for s in supplies if (s / "type").exists() and (s / "type").read_text().strip() == "Mains"]
    if not mains:
        return True  # desktops
    return any((s / "online").read_text().strip() == "1" for s in mains if (s / "online").exists())


class PerfGovernor:
    def __init__(self):
        self.saved: str | None = None
        self.idle_since = 0.0

    def tick(self, c: dict) -> dict:
        from . import perfmode
        if perfmode.is_on():
            # AI Performance mode owns the power settings; (re)apply after boot
            if not perfmode.SAVED.exists():
                event("power", "AI Performance mode: " + "; ".join(perfmode.apply()))
            self.saved, self.idle_since = None, 0.0
            return {"ai_performance": True}
        if not c["auto_performance"] or not shutil.which("powerprofilesctl"):
            return {"ai_performance": False}
        rc, cur = sh("powerprofilesctl", "get", timeout=5)
        busy = ollama_busy()
        if busy and on_ac() and cur != "performance" and self.saved is None:
            self.saved = cur
            sh("powerprofilesctl", "set", "performance", timeout=5)
            event("power", f"local model generating: performance profile (was {cur})")
        elif not busy and self.saved is not None:
            if not self.idle_since:
                self.idle_since = time.time()
            elif time.time() - self.idle_since > 120:
                sh("powerprofilesctl", "set", self.saved, timeout=5)
                event("power", f"models idle: back to {self.saved}")
                self.saved, self.idle_since = None, 0.0
        if busy:
            self.idle_since = 0.0
        return {"power_profile": cur, "boosted": self.saved is not None}


# ---- health ---------------------------------------------------------------------------

def _prune_coredumps(days: int) -> None:
    """Crash dumps can be hundreds of MB each; keep only the recent ones."""
    cutoff = time.time() - days * 86400
    for f in Path("/var/lib/systemd/coredump").glob("core.*"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass


class CrashWatch:
    """New crash dumps (systemd-coredump) become events; the user session turns
    them into a notification with "Diagnose with AI" for that very crash."""

    QUIET_S = 600            # the same program is reported at most every 10 min
    # Desktop helpers that go down with their compositor (logging out, the Hyprland desktop
    # next to Plasma stopping) and often abort on the way: logged, never a crash alert.
    # Lock screens are not on this list.
    SESSION_HELPERS = {"hypridle", "hyprpolkitagent", "waybar", "mako", "swaybg", "xwaylandvideobridge",
                       "wl-paste", "cliphist", "Xwayland", "drkonqi-coredump-launcher", "hyprsunset"}

    def __init__(self):
        self.since = time.time()          # only crashes from now on
        self.last_seen: dict[str, float] = {}

    def tick(self, c: dict) -> dict:
        if not c.get("crash_notify", True) or not shutil.which("coredumpctl"):
            return {}
        rc, out = sh("coredumpctl", "--json=short", "--no-pager", f"--since=@{int(self.since)}", timeout=15)
        if rc != 0 or not out.lstrip().startswith("["):
            return {}
        try:
            dumps = json.loads(out)
        except ValueError:
            return {}
        newest = self.since
        for d in dumps:
            t = float(d.get("time", 0)) / 1e6
            if t <= self.since:
                continue
            newest = max(newest, t)
            exe = str(d.get("exe") or "?")
            name = os.path.basename(exe)
            if time.time() - self.last_seen.get(exe, 0) < self.QUIET_S:
                continue
            self.last_seen[exe] = time.time()
            sig = d.get("sig")
            signame = {6: "abort", 11: "segmentation fault", 7: "bus error", 8: "arithmetic error",
                       4: "illegal instruction", 5: "trap"}.get(int(sig or 0), f"signal {sig}")
            if name in self.SESSION_HELPERS:
                event("session", f"{name} ended with its desktop ({signame})", "info", exe=exe)
                continue
            event("crash", f"{name} crashed ({signame})", "warn", exe=exe, pid=d.get("pid"), uid=d.get("uid"))
        self.since = newest
        return {}


class GpuGuard:
    """A program that hangs the GPU again and again is stopped before the card is lost.

    Every hang makes the driver reset the GPU, and a reset can fail: on December 13, 2026 a
    game engine under development hung an RX 6950 XT 18 times in 15 minutes (agents kept
    relaunching it), the last reset failed ("GPU Recovery Failed") and the screens stayed
    black until a hard power-off. So: the kernel names the process behind each hang
    (amdgpu "Process NAME pid N", i915/xe "GPU HANG ... in NAME [N]", NVIDIA Xid "pid=N,
    name=NAME"); the first hang is a warning; a second by the same program within
    `gpu_hang_window_s` stops it and keeps it from starting for `gpu_quarantine_s`.
    The desktop itself (compositors, shells) is never stopped, only reported."""

    PATTERNS = (
        re.compile(r"amdgpu [0-9a-f:.]+:\s+Process (?P<name>.+?) pid (?P<pid>\d+) thread"),
        re.compile(r"GPU HANG: ecode [^,]+, in (?P<name>\S+) \[(?P<pid>\d+)\]"),
        re.compile(r"NVRM: Xid \([^)]*\): (?:8|13|31|32|43|45|69|79|109|119), pid=(?P<pid>\d+), name=(?P<name>[^,]+)"),
    )
    FAILED = re.compile(r"GPU Recovery Failed|GPU reset end with ret = -|Xid \([^)]*\): 79,")
    NEVER_STOP = {"kwin_wayland", "kwin_x11", "Xwayland", "Xorg", "plasmashell", "gnome-shell", "Hyprland",
                  "sway", "quickshell", "qs", "sddm", "sddm-greeter", "gdm", "systemd", "init"}

    def __init__(self):
        self.cursor = ""
        self.hangs: dict[str, list[float]] = {}
        self.blocked: dict[str, float] = {}     # program name → until
        self.stopped_pids: set[int] = set()

    @staticmethod
    def _exe_name(pid: int, fallback: str) -> str:
        try:
            return os.path.basename(os.readlink(f"/proc/{pid}/exe")).removesuffix(" (deleted)")
        except OSError:
            return fallback.strip()

    @staticmethod
    def _procs(name: str) -> list[int]:
        """User processes running the program `name` (never root's)."""
        out = []
        for d in Path("/proc").iterdir():
            if not d.name.isdigit():
                continue
            try:
                if d.stat().st_uid == 0:
                    continue
                if os.path.basename(os.readlink(d / "exe")).removesuffix(" (deleted)") == name:
                    out.append(int(d.name))
            except OSError:
                continue
        return out

    def _kernel_lines(self) -> list[str]:
        if not shutil.which("journalctl"):
            return []
        args = ["journalctl", "-k", "-o", "cat", "--no-pager", "--show-cursor"]
        args += [f"--after-cursor={self.cursor}"] if self.cursor else ["-n", "0"]
        rc, out = sh(*args, timeout=15)
        lines = out.splitlines()
        if lines and lines[-1].startswith("-- cursor: "):
            self.cursor = lines.pop()[len("-- cursor: "):]
        return lines if rc == 0 else []

    def _stop(self, name: str, why: str) -> None:
        pids = [p for p in self._procs(name) if p not in self.stopped_pids]
        for p in pids:
            try:
                os.kill(p, 9)
                self.stopped_pids.add(p)
            except OSError:
                pass
        if pids:
            event("gpu", why, "error", exe=name, pids=pids)

    def tick(self, c: dict) -> dict:
        if not c.get("gpu_guard", True):
            return {}
        now = time.time()
        window, limit = float(c.get("gpu_hang_window_s", 900)), int(c.get("gpu_hang_limit", 2))
        quarantine = float(c.get("gpu_quarantine_s", 900))
        failed = False
        for line in self._kernel_lines():
            if self.FAILED.search(line):
                if failed:
                    continue
                failed = True
                event("gpu", "the graphics card did not recover from a reset. If the screens stay black, "
                             "a full power-off brings it back.", "error")
                continue
            for pat in self.PATTERNS:
                m = pat.search(line)
                if not m:
                    continue
                pid = int(m.group("pid"))
                name = self._exe_name(pid, m.group("name"))
                times = [t for t in self.hangs.get(name, []) if now - t < window] + [now]
                self.hangs[name] = times
                if name in self.NEVER_STOP:
                    event("gpu", f"the GPU hung in {name} (part of the desktop; not stopped)", "warn", exe=name)
                elif len(times) >= limit:
                    self.blocked[name] = now + quarantine
                    self._stop(name, f"stopped {name}: it hung the graphics card {len(times)} times in "
                                     f"{int(window // 60)} min, and every GPU reset risks the card not coming back. "
                                     f"{name} is blocked for {int(quarantine // 60)} min (or until "
                                     "`sudo systemctl restart aiws-core`).")
                else:
                    event("gpu", f"{name} hung the graphics card (the driver reset it). If it happens again "
                                 f"within {int(window // 60)} min, AIWS Core stops it.", "warn", exe=name, pid=pid)
                break
        for name, until in list(self.blocked.items()):
            if now >= until:
                del self.blocked[name]
                self.hangs.pop(name, None)
                event("gpu", f"{name} may run again (its GPU block ended)", "info")
                continue
            self._stop(name, f"stopped {name} again: blocked for another {int((until - now) // 60) + 1} min "
                             "after hanging the graphics card")
        return {"gpu_blocked": sorted(self.blocked)}


class Health:
    def __init__(self):
        self.restarted: dict[str, float] = {}
        self.last = 0.0
        self.report: dict = {}

    # crash-report helpers (one per crash): failing to process a crash is not a system problem
    IGNORE_FAILED = ("drkonqi-coredump-processor@", "systemd-coredump@")

    def failed_units(self) -> list[str]:
        rc, out = sh("systemctl", "list-units", "--state=failed", "--no-legend", "--plain", timeout=10)
        units = [line.split()[0] for line in out.splitlines() if line.strip()]
        return [u for u in units if not u.startswith(self.IGNORE_FAILED)]

    def heal_services(self, c: dict, failed: list[str]) -> None:
        for u in failed:
            if u not in c["safe_restart"]:
                continue
            if time.time() - self.restarted.get(u, 0) < 3600:
                continue
            self.restarted[u] = time.time()
            sh("systemctl", "reset-failed", u, timeout=10)
            rc, out = sh("systemctl", "restart", u, timeout=60)
            event("heal", f"{u} had failed; restarted it ({'ok' if rc == 0 else 'still failing'})",
                  "info" if rc == 0 else "warn", unit=u)

    def disk(self, c: dict) -> dict:
        st = os.statvfs("/")
        free_pct = 100.0 * st.f_bavail / st.f_blocks
        if free_pct < c["disk_min_free_pct"]:
            before = free_pct
            sh("snapper", "--no-dbus", "cleanup", "number", timeout=600)
            sh("zypper", "-n", "clean", "--all", timeout=300)
            sh("journalctl", "--vacuum-size=300M", timeout=120)
            _prune_coredumps(days=3)
            sh("btrfs", "balance", "start", "-dusage=10", "/", timeout=1800)
            st = os.statvfs("/")
            free_pct = 100.0 * st.f_bavail / st.f_blocks
            event("disk", f"disk was {before:.0f}% free; cleaned old snapshots, package cache and "
                  f"journal → {free_pct:.0f}% free", "warn" if free_pct < c["disk_min_free_pct"] else "info")
        return {"disk_free_pct": round(free_pct, 1)}

    def btrfs_errors(self) -> int:
        rc, out = sh("btrfs", "device", "stats", "-c", "/", timeout=20)
        if rc in (0, 64):  # 64: non-zero counters
            errs = sum(int(n) for n in re.findall(r"\s(\d+)$", out, re.M))
            if errs and not self.report.get("btrfs_errors"):
                event("disk", f"btrfs reports {errs} device errors: back up your data and check the drive "
                      "(smartctl -a)", "error")
            return errs
        return 0

    def tick(self, c: dict) -> dict:
        if time.time() - self.last < c["health_every_s"]:
            return self.report
        self.last = time.time()
        failed = self.failed_units()
        if c["heal_services"]:
            self.heal_services(c, failed)
            failed = self.failed_units()
        self.report = {"failed_units": failed, **self.disk(c), "btrfs_errors": self.btrfs_errors(),
                       "checked": int(self.last)}
        return self.report


# ---- boot health & rollback ---------------------------------------------------------

def current_snapshot() -> int | None:
    """Snapshot number of the running root (@/.snapshots/N/snapshot)."""
    rc, out = sh("btrfs", "subvolume", "get-default", "/", timeout=10)
    m = re.search(r"\.snapshots/(\d+)/snapshot", out)
    if m:
        return int(m.group(1))
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            f = line.split()
            if f[4] == "/":
                m = re.search(r"\.snapshots/(\d+)/snapshot", f[3])
                return int(m.group(1)) if m else None
    except (OSError, IndexError):
        pass
    return None


def booted_readonly_snapshot() -> bool:
    """User picked an old snapshot in the boot menu: never act then."""
    return sh("findmnt", "-no", "OPTIONS", "/", timeout=5)[1].split(",")[0] == "ro"


def updates_since(snap: int) -> bool:
    rc, out = sh("snapper", "--no-dbus", "--jsonout", "list", "--disable-used-space", timeout=30)
    try:
        snaps = json.loads(out).get("root", [])
    except ValueError:
        return False
    return any(s.get("number", 0) > snap and "zypp" in (s.get("description", "") + s.get("cleanup", "")
                                                       + json.dumps(s.get("userdata") or {}))
               for s in snaps)


def boot_start(c: dict) -> int:
    """Early in boot. Count attempts; roll back after repeated failures."""
    b = _read_json(BOOT)
    b.setdefault("failed_boots", 0)
    cur = current_snapshot()
    if b.get("pending_boot") and b.get("snapshot") == cur:
        b["failed_boots"] = b.get("failed_boots", 0) + 1
    elif b.get("snapshot") != cur:
        b["failed_boots"] = 0
    b.update({"pending_boot": True, "snapshot": cur, "boot_started": int(time.time())})
    good = b.get("known_good")
    if (c["auto_rollback"] and b["failed_boots"] >= c["max_failed_boots"] and good and cur and good != cur
            and not booted_readonly_snapshot() and updates_since(good)):
        event("rollback", f"{b['failed_boots']} boots in a row never reached a working desktop after an "
              f"update. Rolling back to snapshot {good}, the last one that booted fine.", "error",
              from_snapshot=cur, to_snapshot=good)
        rc, out = sh("snapper", "--no-dbus", "rollback", str(good), timeout=300)
        if rc == 0:
            b.update({"failed_boots": 0, "pending_boot": False, "rolled_back_from": cur,
                      "rolled_back_at": int(time.time())})
            _write_json(BOOT, b)
            sh("systemctl", "reboot", timeout=10)
            return 0
        event("rollback", f"rollback failed: {out[-300:]}", "error")
    _write_json(BOOT, b)
    return 0


def boot_ok(c: dict) -> int:
    """After the desktop is up: confirm this snapshot as known-good."""
    critical = ["dbus.service", "systemd-logind.service"]
    rc, dm = sh("systemctl", "is-active", "display-manager.service", timeout=10)
    if rc != 0:
        rc2, dm2 = sh("systemctl", "is-active", "display-manager-legacy.service", timeout=10)
        dm = dm2 if rc2 == 0 else dm
        rc = rc2
    bad = [u for u in critical if sh("systemctl", "is-active", u, timeout=10)[0] != 0]
    has_dm = sh("systemctl", "cat", "display-manager.service", timeout=10)[0] == 0 or \
        sh("systemctl", "cat", "display-manager-legacy.service", timeout=10)[0] == 0
    if bad or (has_dm and rc != 0):
        event("boot", f"boot not healthy: display manager {dm or 'inactive'}, failed: {', '.join(bad) or '-'}",
              "error")
        return 1
    b = _read_json(BOOT)
    cur = current_snapshot()
    b.update({"pending_boot": False, "failed_boots": 0, "known_good": cur or b.get("known_good"),
              "known_good_at": int(time.time())})
    _write_json(BOOT, b)
    if b.pop("rolled_back_from", None):
        event("rollback", f"rolled back to snapshot {cur} and booted fine. The broken update is still in "
              "snapper; run `aiws doctor` to see what went wrong.", "warn")
        _write_json(BOOT, b)
    return 0


# ---- daemon ---------------------------------------------------------------------------

def run_daemon() -> int:
    mem, perf, health, crashes, gpu = MemoryGuard(), PerfGovernor(), Health(), CrashWatch(), GpuGuard()
    event("core", "AIWS Core started")
    while True:
        c = cfg()
        st = {"t": int(time.time()), "version": 1}
        for name, part in (("memory", mem), ("perf", perf), ("health", health), ("crash", crashes),
                           ("gpu", gpu)):
            try:
                st.update(part.tick(c))
            except Exception as e:  # noqa: BLE001 - one bad check must not stop the guard
                st[f"{name}_error"] = str(e)
        st["boot"] = _read_json(BOOT)
        st["models_loaded"] = [m.get("name") for m in loaded_models()]
        _write_json(STATE, st)
        time.sleep(c["interval_s"])


def main(argv: list[str]) -> int:
    if os.geteuid() != 0:
        print("aiws-core must run as root (it is started by aiws-core.service)")
        return 1
    cmd = argv[0] if argv else "daemon"
    c = cfg()
    if cmd == "daemon":
        return run_daemon()
    if cmd == "boot-start":
        return boot_start(c)
    if cmd == "boot-ok":
        return boot_ok(c)
    if cmd in ("perf-on", "perf-off"):
        from . import perfmode
        notes = perfmode.set_mode(cmd == "perf-on", by=os.environ.get("AIWS_BY", "root"))
        event("power", ("AI Performance mode ON: " if cmd == "perf-on" else "AI Performance mode OFF: ")
              + ("; ".join(notes) or "nothing to change"))
        print(json.dumps({"on": cmd == "perf-on", "notes": notes}))
        return 0
    if cmd == "health":
        print(json.dumps(Health().tick({**c, "health_every_s": 0}), indent=1))
        return 0
    print("usage: aiws-core daemon|boot-start|boot-ok|health|perf-on|perf-off")
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))

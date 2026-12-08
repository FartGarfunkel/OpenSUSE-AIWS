"""Gaming, SteamOS style (package aiws-gaming):

  aiws game                 is this PC ready to play? (GPU driver, Vulkan, 32-bit, Steam, GameMode...)
  aiws game mode            Steam Game Mode: Steam's console interface full screen (gamescope),
                            as on SteamOS; Steam's Power menu > Switch to Desktop comes back
  aiws game desktop         leave Game Mode for the desktop it was started from
  aiws game driver          NVIDIA: install NVIDIA's own driver now (needs the internet; AMD and
                            Intel need nothing, their drivers are part of the system)

Game Mode is gamescope-session-steam (Tumbleweed's build of ChimeraOS's session). AIWS
supplies the OS side: /usr/lib/os-session-select (what Steam's "Switch to Desktop" calls)
and the login manager switch (aiws session). With automatic login the switch is direct;
with a password the login screen comes up with Game Mode (or the desktop) preselected.

NVIDIA: until NVIDIA's driver is installed, the open drivers run the card (nouveau + NVK
Vulkan from Mesa, on the ISO). On the first boot with the internet, aiws-gpu-driver.service
installs NVIDIA's driver the openSUSE way (openSUSE-repos-Tumbleweed-NVIDIA, then the
packages that match the card), unless that would need a Secure Boot key enrolled by hand
(older cards on the closed driver): then the open driver stays and `aiws game` says why.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import desktop, paths, util

GAME_SESSION = "gamescope-session-steam.desktop"
SESSION_DIRS = ("/usr/share/wayland-sessions", "/usr/local/share/wayland-sessions")
RETURN_FILE = paths.STATE / "game-mode-return"          # the desktop Game Mode came from
DRIVER_DONE = Path("/var/lib/aiws/gpu-driver-done")
DRIVER_LOG = Path("/var/log/aiws/gpu-driver.log")
NVIDIA_REPO_PKG = "openSUSE-repos-Tumbleweed-NVIDIA"
NVIDIA_REPO_ALIAS = "repo-non-free"
PCI = Path("/sys/bus/pci/devices")
VENDOR = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel", "0x1af4": "virtio", "0x1234": "qemu",
          "0x15ad": "vmware", "0x80ee": "virtualbox"}


# ---- what is in this PC -----------------------------------------------------------------

def _read(p: Path) -> str:
    try:
        return p.read_text().strip()
    except OSError:
        return ""


def display_gpus(root: Path = PCI) -> list[dict]:
    """Every display controller (PCI class 03xx), driver loaded or not."""
    out = []
    for dev in sorted(root.glob("*")):
        if not _read(dev / "class").startswith("0x03"):
            continue
        vendor = VENDOR.get(_read(dev / "vendor"), _read(dev / "vendor"))
        drv = dev / "driver"
        out.append({"pci": dev.name, "vendor": vendor, "device": _read(dev / "device"),
                    "driver": os.path.basename(os.path.realpath(drv)) if drv.exists() else ""})
    return out


def has_nvidia(gpus: list[dict] | None = None) -> bool:
    return any(g["vendor"] == "nvidia" for g in (display_gpus() if gpus is None else gpus))


def _rpm_has(*names: str) -> list[str]:
    if not shutil.which("rpm"):
        return []
    r = subprocess.run(["rpm", "-q", "--qf", "%{NAME}\n", *names], capture_output=True, text=True)
    # installed: a line with just the name; missing: "package NAME is not installed"
    return [x.strip() for x in r.stdout.splitlines() if x.strip() in names]


def nvidia_driver_installed() -> bool:
    return bool(_rpm_has("nvidia-gl-G06", "nvidia-gl-G07", "nvidia-video-G06", "nvidia-video-G07"))


def vulkan_devices() -> list[str]:
    """Vulkan device names (vulkaninfo --summary), software rasterizers left out."""
    if not shutil.which("vulkaninfo"):
        return []
    try:
        out = subprocess.run(["vulkaninfo", "--summary"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_vulkan_summary(out)


def parse_vulkan_summary(text: str) -> list[str]:
    names = re.findall(r"^\s*deviceName\s*=\s*(.+?)\s*$", text, flags=re.M)
    return [n for n in names if not re.search(r"llvmpipe|lavapipe|softpipe", n, re.I)]


def secure_boot() -> bool | None:
    """True/False when known (mokutil or the EFI variable), None when not an EFI boot."""
    if shutil.which("mokutil"):
        try:
            out = subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True, timeout=10).stdout
            if "enabled" in out:
                return True
            if "disabled" in out:
                return False
        except (OSError, subprocess.SubprocessError):
            pass
    for v in Path("/sys/firmware/efi/efivars").glob("SecureBoot-*"):
        try:
            return v.read_bytes()[-1:] == b"\x01"
        except OSError:
            return None
    return None if not Path("/sys/firmware/efi").exists() else False


def session_file() -> str | None:
    return GAME_SESSION if any((Path(d) / GAME_SESSION).is_file() for d in SESSION_DIRS) else None


def status() -> dict:
    gpus = display_gpus()
    import grp
    try:     # this session's groups: a group added since takes effect after a restart (the user manager keeps the old ones)
        groups = {grp.getgrgid(g).gr_name for g in os.getgroups()}
    except (KeyError, OSError):
        groups = set()
    max_map = _read(Path("/proc/sys/vm/max_map_count"))
    st = {
        "gpus": gpus,
        "vulkan": vulkan_devices(),
        "vulkan_32bit": any(Path(p).exists() for p in ("/usr/lib/libvulkan.so.1",)),
        "nvidia": has_nvidia(gpus),
        "nvidia_driver": nvidia_driver_installed(),
        "steam": bool(shutil.which("steam")),
        "game_mode": bool(session_file()),
        "os_session_select": Path("/usr/lib/os-session-select").exists(),
        "gamemode": bool(shutil.which("gamemoderun")),
        "gamemode_group": "gamemode" in groups,
        "mangohud": bool(shutil.which("mangohud")),
        "gamescope": bool(shutil.which("gamescope")),
        "ntsync": Path("/dev/ntsync").exists(),
        "max_map_count": int(max_map) if max_map.isdigit() else 0,
        "controllers": Path("/usr/lib/udev/rules.d/60-steam-input.rules").exists(),
        "driver_note": _read(Path("/var/lib/aiws/gpu-driver-note")),
    }
    return st


def _print_status(st: dict) -> None:
    color = os.isatty(1) and not os.environ.get("NO_COLOR")
    ok, no = ("\033[32m✓\033[0m", "\033[33m•\033[0m") if color else ("✓", "•")
    def line(good: bool, text: str) -> None:
        print(f"  {ok if good else no} {text}")
    print("Gaming on this PC")
    for g in st["gpus"]:
        line(bool(g["driver"]), f"GPU {g['pci']} {g['vendor'].upper()} (driver: {g['driver'] or 'none loaded'})")
    if st["vulkan"]:
        line(True, "Vulkan: " + ", ".join(dict.fromkeys(st["vulkan"])))
    else:
        line(False, "Vulkan: no hardware Vulkan device found (a virtual machine, or the GPU driver is missing)")
    line(st["vulkan_32bit"], "32-bit Vulkan/OpenGL for Steam and Proton")
    if st["nvidia"]:
        if st["nvidia_driver"]:
            line(True, "NVIDIA driver installed")
        else:
            line(False, "NVIDIA: open driver (nouveau/NVK) for now; NVIDIA's driver installs on the first boot "
                        "with the internet, or now: aiws game driver")
        if st["driver_note"]:
            print(f"      {st['driver_note']}")
    line(st["steam"], "Steam (Proton runs Windows games: Steam > Settings > Compatibility)")
    line(st["game_mode"] and st["os_session_select"], "Steam Game Mode (SteamOS-style session): aiws game mode")
    line(st["gamemode"], "GameMode (CPU/GPU boost while a game runs)"
         + ("" if st["gamemode_group"] else "; takes full effect after the next restart"))
    line(st["mangohud"], "MangoHud (FPS overlay: Steam launch option `mangohud %command%`)")
    line(st["gamescope"], "gamescope (upscaling, frame limits, HDR)")
    line(st["ntsync"], "NTSYNC (faster Windows games under Proton/Wine)")
    line(st["max_map_count"] >= 1048576, f"vm.max_map_count = {st['max_map_count']} (large games need >= 1048576)")
    line(st["controllers"], "controllers: Steam Input, Steam Deck, DualSense, Xbox, Switch Pro")


# ---- Game Mode <-> desktop ---------------------------------------------------------------

def _current_kind() -> str:
    raw = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    if "gamescope" in raw:
        return "game"
    return {"kde": "plasma", "hyprland": "hyprland"}.get(desktop.current(), "plasma")


def to_game_mode(force: bool = False) -> int:
    from . import session
    if not session_file():
        util.die("Steam Game Mode is not installed (sudo zypper in aiws-gaming)")
    if _current_kind() == "game":
        return 0
    # gamescope draws with Vulkan straight to the screen: without a GPU that has it (a virtual
    # machine, a missing driver) Game Mode would only flash a few times and fall back here
    if not force and not vulkan_devices():
        msg = ("Game Mode needs a graphics card with Vulkan, and none is working here"
               + (" yet: NVIDIA's driver installs on the first boot with the internet (aiws game driver)"
                  if has_nvidia() and not nvidia_driver_installed() else
                  " (a virtual machine, or the graphics driver is missing)") + ". Steam itself works on the desktop.")
        util.notify("Game Mode", msg)
        util.die(msg)
    RETURN_FILE.parent.mkdir(parents=True, exist_ok=True)
    RETURN_FILE.write_text(_current_kind() + "\n")
    if util.privileged("session-next", GAME_SESSION, gui=True, check=False) != 0:
        util.die("could not switch the login to Game Mode")
    util.notify("Game Mode", "Steam Game Mode starts in a moment. Back: Steam > Power > Switch to Desktop.")
    return session._logout()


def return_target() -> str:
    from . import session
    want = _read(RETURN_FILE) or "plasma"
    avail = session.available()
    if want in avail:
        return avail[want]
    return avail.get("plasma") or next(iter(avail.values()), "plasmawayland.desktop")


def to_desktop() -> int:
    """Steam's Switch to Desktop (/usr/lib/os-session-select) or `aiws game desktop`."""
    rc = util.privileged("session-next", return_target(), check=False)
    if _current_kind() == "game" and shutil.which("steam"):
        subprocess.Popen(["steam", "-shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    return rc


# ---- NVIDIA's driver (root) --------------------------------------------------------------

def _log(msg: str) -> None:
    try:
        DRIVER_LOG.parent.mkdir(parents=True, exist_ok=True)
        with DRIVER_LOG.open("a") as fh:
            fh.write(time.strftime("%F %T ") + msg + "\n")
    except OSError:
        pass
    print(msg, flush=True)


def _zypper(*args: str, timeout: int = 3600) -> tuple[int, str]:
    env = {**os.environ, "ZYPP_LOCK_TIMEOUT": "3600", "LC_ALL": "C"}
    try:
        r = subprocess.run(["zypper", "-n", "--gpg-auto-import-keys", *args], capture_output=True, text=True,
                           timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    rc = 0 if r.returncode in (0, 102, 106, 107) else r.returncode
    return rc, r.stdout + r.stderr


def planned_packages(zypper_out: str) -> list[str]:
    """Package names from zypper's 'The following N NEW packages are going to be installed:' blocks."""
    names, grab = [], False
    for line in zypper_out.splitlines():
        if re.match(r"^The following .*(NEW packages?|package(s)?) (is|are) going to be (installed|upgraded)", line):
            grab = True
            continue
        if grab:
            if not line.strip():
                grab = False
                continue
            names += line.split()
    return names


def closed_kmp(pkgs: list[str]) -> list[str]:
    """NVIDIA kernel modules that are not signed by openSUSE (need a key enrolled by hand under Secure Boot)."""
    return [p for p in pkgs if re.match(r"^nvidia-driver-G0\d+-kmp", p) or
            (re.match(r"^nvidia-.*-kmp-", p) and "signed" not in p)]


def install_nvidia_driver(firstboot: bool = False) -> int:
    """Root. 0 = installed or nothing to do; 1 = failed (retried next boot); 2 = left on the open driver."""
    if os.geteuid() != 0:
        util.die("runs as root (aiws game driver asks for it)")
    note = Path("/var/lib/aiws/gpu-driver-note")
    if not has_nvidia():
        _log("no NVIDIA graphics: AMD and Intel drivers are part of the system, nothing to install")
        return 0
    if nvidia_driver_installed():
        _log("NVIDIA's driver is installed")
        note.unlink(missing_ok=True)
        return 0
    from .apps import online
    if not online():
        _log("offline: NVIDIA's driver installs on the next boot with the internet (the open driver runs until then)")
        return 1
    if not _rpm_has(NVIDIA_REPO_PKG):
        rc, out = _zypper("install", "--no-recommends", NVIDIA_REPO_PKG)
        if rc:
            _log(f"could not add NVIDIA's repository ({NVIDIA_REPO_PKG}):\n{out[-1500:]}")
            return 1
    _zypper("refresh", timeout=900)
    rc, out = _zypper("install-new-recommends", "--dry-run", "--repo", NVIDIA_REPO_ALIAS)
    pkgs = planned_packages(out)
    if rc or not pkgs:
        _log(f"NVIDIA's repository offers nothing for this card (rc={rc}); the open driver stays:\n{out[-1500:]}")
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text("This NVIDIA card runs the open driver (NVIDIA's repository has no driver for it).\n")
        return 2
    unsigned = closed_kmp(pkgs)
    if unsigned and secure_boot():
        msg = ("This NVIDIA card needs NVIDIA's closed driver, whose kernel module needs a Secure Boot key enrolled "
               "by hand at the next boot. AIWS never asks that on its own: the open driver stays. To switch: turn "
               "Secure Boot off in the firmware settings, then run `aiws game driver`.")
        _log(msg + " (" + ", ".join(unsigned) + ")")
        note.parent.mkdir(parents=True, exist_ok=True)
        note.write_text(msg + "\n")
        return 2
    _log("installing NVIDIA's driver: " + ", ".join(pkgs))
    rc, out = _zypper("install-new-recommends", "--auto-agree-with-licenses", "--repo", NVIDIA_REPO_ALIAS)
    if rc or not nvidia_driver_installed():
        _log(f"NVIDIA driver install failed (rc={rc}); the open driver stays, retried next boot:\n{out[-2500:]}")
        return 1
    note.unlink(missing_ok=True)
    _log("NVIDIA's driver is installed: it takes over after a restart")
    try:
        from . import core
        core.event("gpu", "NVIDIA's graphics driver is installed. Restart to use it (games and AI get the full GPU).",
                   "info", notify=True)
    except Exception:  # noqa: BLE001
        pass
    return 0


def driver_firstboot() -> int:
    """aiws-gpu-driver.service: every boot until done (or until AIWS decided to keep the open driver)."""
    if DRIVER_DONE.exists():
        return 0
    deadline = time.time() + 900
    from .apps import online
    if has_nvidia() and not nvidia_driver_installed():
        while not online() and time.time() < deadline:
            time.sleep(15)
    rc = install_nvidia_driver(firstboot=True)
    if rc in (0, 2):
        DRIVER_DONE.parent.mkdir(parents=True, exist_ok=True)
        DRIVER_DONE.touch()
    return 0


def add_gamemode_group(user: str | None = None) -> None:
    """Root: GameMode's CPU governor / GPU boost without a password dialog (its polkit rule
    trusts the gamemode group) and its nice limit."""
    import grp
    import pwd
    try:
        grp.getgrnam("gamemode")
    except KeyError:
        return
    users = [user] if user else [p.pw_name for p in pwd.getpwall()
                                 if 1000 <= p.pw_uid < 60000 and not p.pw_shell.endswith(("nologin", "false"))]
    for u in users:
        subprocess.call(["usermod", "-aG", "gamemode", u], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---- CLI -------------------------------------------------------------------------------

def main(argv: list[str]) -> int:
    words = [a for a in argv if not a.startswith("-")]
    sub = words[0] if words else "status"
    if sub in ("mode", "gamemode", "steam"):
        return to_game_mode(force="--force" in argv)
    if sub in ("desktop", "exit"):
        return to_desktop()
    if sub == "driver":
        if "--firstboot" in argv:
            return driver_firstboot()
        if os.geteuid() == 0:
            return install_nvidia_driver()
        if not has_nvidia():
            print("No NVIDIA graphics here: AMD and Intel drivers are part of the system, nothing to install.")
            return 0
        return util.privileged("gpu-driver", check=False)
    if sub == "groups" and os.geteuid() == 0:
        add_gamemode_group(words[1] if len(words) > 1 else None)
        return 0
    if sub != "status":
        util.die(f"unknown: aiws game {sub} (status | mode | desktop | driver)")
    st = status()
    if "--json" in argv:
        print(json.dumps(st))
        return 0
    _print_status(st)
    return 0

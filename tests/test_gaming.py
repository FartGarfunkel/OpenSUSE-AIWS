"""Gaming, SteamOS style (aiws game, aiws-gaming): GPU detection from a fake /sys, zypper
output parsing for NVIDIA's driver, the Secure Boot rule, Game Mode's session switch
(os-session-select, aiws-privileged session-next), the package and ISO wiring.
No network, no root.

Run: python3 -m pytest tests/  (or python3 tests/test_gaming.py)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import gaming  # noqa: E402

SPEC = (ROOT / "packaging" / "aiws.spec").read_text()


def fake_pci(root: Path, slot: str, cls: str, vendor: str, driver: str | None = None) -> None:
    d = root / "devices" / slot
    d.mkdir(parents=True)
    (d / "class").write_text(cls + "\n")
    (d / "vendor").write_text(vendor + "\n")
    (d / "device").write_text("0x2684\n")
    if driver:
        drv = root / "drivers" / driver
        drv.mkdir(parents=True, exist_ok=True)
        (d / "driver").symlink_to(drv)


class Detect(unittest.TestCase):
    def test_display_gpus(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t)
            fake_pci(r, "0000:01:00.0", "0x030000", "0x10de")               # NVIDIA, no driver yet
            fake_pci(r, "0000:00:02.0", "0x030000", "0x8086", "i915")
            fake_pci(r, "0000:00:1f.3", "0x040300", "0x8086", "snd_hda_intel")  # audio: not a GPU
            g = gaming.display_gpus(r / "devices")
            self.assertEqual([(x["vendor"], x["driver"]) for x in g], [("intel", "i915"), ("nvidia", "")])
            self.assertTrue(gaming.has_nvidia(g))
            self.assertFalse(gaming.has_nvidia([x for x in g if x["vendor"] != "nvidia"]))

    def test_vulkan_summary_skips_software(self):
        text = ("GPU0:\n\tdeviceName         = AMD Radeon RX 7800 XT (RADV NAVI32)\n"
                "GPU1:\n\tdeviceName         = llvmpipe (LLVM 21.1.0, 256 bits)\n")
        self.assertEqual(gaming.parse_vulkan_summary(text), ["AMD Radeon RX 7800 XT (RADV NAVI32)"])


class NvidiaDriver(unittest.TestCase):
    OUT = """Loading repository data...
Reading installed packages...
Resolving package dependencies...

The following 6 NEW packages are going to be installed:
  nvidia-common-G07 nvidia-compute-G07 nvidia-gl-G07 nvidia-gl-G07-32bit
  nvidia-open-driver-G07-signed-kmp-default nvidia-video-G07

The following package requires a system reboot:
  nvidia-open-driver-G07-signed-kmp-default

6 new packages to install.
"""

    def test_planned_packages(self):
        p = gaming.planned_packages(self.OUT)
        self.assertIn("nvidia-gl-G07-32bit", p)
        self.assertIn("nvidia-open-driver-G07-signed-kmp-default", p)
        self.assertEqual(len(p), 6)
        self.assertEqual(gaming.planned_packages("Nothing to do.\n"), [])

    def test_singular_header(self):
        out = "The following NEW package is going to be installed:\n  nvidia-video-G06\n\n"
        self.assertEqual(gaming.planned_packages(out), ["nvidia-video-G06"])

    def test_closed_kmp_needs_a_key(self):
        self.assertEqual(gaming.closed_kmp(gaming.planned_packages(self.OUT)), [])
        self.assertEqual(gaming.closed_kmp(["nvidia-driver-G06-kmp-default", "nvidia-gl-G06"]),
                         ["nvidia-driver-G06-kmp-default"])


class GameModeSwitch(unittest.TestCase):
    helper = (ROOT / "system" / "libexec" / "aiws-privileged").read_text()

    def test_privileged_allows_game_session(self):
        m = re.search(r"session-next\)(.*?);;", self.helper, re.S)
        self.assertIn("gamescope-session-steam.desktop", m.group(1))
        self.assertIn("gpu-driver)", self.helper)
        self.assertIn("|gpu-driver", self.helper)

    def test_session_name_matches_package(self):
        self.assertEqual(gaming.GAME_SESSION, "gamescope-session-steam.desktop")

    def test_os_session_select(self):
        f = ROOT / "data" / "gaming" / "os-session-select"
        self.assertTrue(os.access(f, os.X_OK))
        subprocess.run(["bash", "-n", str(f)], check=True)
        with tempfile.TemporaryDirectory() as t:     # "gamescope": stays, calls nothing
            r = subprocess.run(["/bin/bash", str(f), "gamescope"], capture_output=True, text=True,
                               env={"PATH": t})
            self.assertEqual(r.returncode, 0)
        self.assertIn("exec /usr/bin/aiws game desktop", f.read_text())

    def test_return_target_defaults_to_plasma(self):
        from aiws import session
        orig_avail, orig_file = session.available, gaming.RETURN_FILE
        try:
            with tempfile.TemporaryDirectory() as t:
                gaming.RETURN_FILE = Path(t) / "ret"
                session.available = lambda: {"plasma": "plasmawayland.desktop", "hyprland": "aiws-hyprland.desktop"}
                self.assertEqual(gaming.return_target(), "plasmawayland.desktop")
                gaming.RETURN_FILE.write_text("hyprland\n")
                self.assertEqual(gaming.return_target(), "aiws-hyprland.desktop")
                session.available = lambda: {"plasma": "plasmawayland.desktop"}
                self.assertEqual(gaming.return_target(), "plasmawayland.desktop")
        finally:
            session.available, gaming.RETURN_FILE = orig_avail, orig_file


class Packaging(unittest.TestCase):
    def test_gaming_subpackage(self):
        for need in ("Requires:       steam\n", "Requires:       gamescope-session-steam\n",
                     "Requires:       gamescope-session-steam-generic\n", "Requires:       gamemoded\n",
                     "Recommends:     libvulkan_radeon-32bit\n", "Recommends:     libvulkan_nouveau-32bit\n",
                     "%{_prefix}/lib/os-session-select\n", "Recommends:     %{name}-gaming\n"):
            self.assertIn(need, SPEC)

    def test_gpu_driver_service_enabled(self):
        self.assertIn("enable aiws-gpu-driver.service", (ROOT / "system" / "presets" / "90-aiws.preset").read_text())
        self.assertIn("%{_unitdir}/aiws-gpu-driver.service", SPEC)
        unit = (ROOT / "system" / "systemd" / "aiws-gpu-driver.service").read_text()
        self.assertIn("ExecStart=/usr/bin/aiws game driver --firstboot", unit)
        self.assertIn("ConditionPathExists=!/var/lib/aiws/gpu-driver-done", unit)

    def test_sysctl_like_steamos(self):
        conf = (ROOT / "data" / "gaming" / "90-aiws-gaming.conf").read_text()
        self.assertIn("vm.max_map_count = 2147483642", conf)


class IsoResolver(unittest.TestCase):
    """iso/resolve_deps.py: Steam comes from non-oss; NVIDIA-only conditionals never break it."""

    @staticmethod
    def primary(pkgs) -> str:
        """pkgs: (name, requires[, provides]); a requirement/provide may be (cap, ver) = exact version."""
        def entry(x):
            if isinstance(x, tuple):
                return f'<rpm:entry name="{x[0]}" flags="EQ" epoch="0" ver="{x[1]}"/>'
            return f'<rpm:entry name="{x}"/>'
        body = []
        for name, req, *prov in pkgs:
            reqs = "".join(entry(r) for r in req)
            provs = "".join(entry(p) for p in (prov[0] if prov else []))
            body.append(f'<package type="rpm"><name>{name}</name><arch>x86_64</arch>'
                        f'<version epoch="0" ver="1" rel="1"/><location href="x86_64/{name}-1-1.x86_64.rpm"/>'
                        f'<format><rpm:provides><rpm:entry name="{name}"/>{provs}</rpm:provides>'
                        f'<rpm:requires>{reqs}</rpm:requires></format></package>')
        return ('<?xml version="1.0"?><metadata xmlns="http://linux.duke.edu/metadata/common" '
                'xmlns:rpm="http://linux.duke.edu/metadata/rpm">' + "".join(body) + "</metadata>")

    def test_nonoss_and_conditionals(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "dvd.xml").write_text(self.primary([("glibc", [])]))
            (d / "oss.xml").write_text(self.primary([("libvulkan1-32bit", ["glibc"])]))
            (d / "non.xml").write_text(self.primary([("steam", ["libvulkan1-32bit",
                                                                 "(nvidia-gl-G06-32bit if nvidia-gl-G06)"])]))
            r = subprocess.run([sys.executable, "-I", str(ROOT / "iso" / "resolve_deps.py"), str(d / "dvd.xml"),
                                str(d / "oss.xml"), "--also", f"{d / 'non.xml'}=https://example.org/non-oss", "steam"],
                               capture_output=True, text=True, check=True)
            rows = [line.split("\t") for line in r.stdout.splitlines()]
            self.assertIn(["steam", "x86_64", "https://example.org/non-oss/x86_64/steam-1-1.x86_64.rpm"], rows)
            self.assertIn(["libvulkan1-32bit", "x86_64", "x86_64/libvulkan1-32bit-1-1.x86_64.rpm"], rows)
            self.assertNotIn("BROKEN", r.stderr)

    def test_exact_version_not_met_by_dvd(self):
        """Lutris needs typelib(GnomeDesktop) = 3.0; the DVD's GnomeDesktop 4.0 must not count."""
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "dvd.xml").write_text(self.primary([
                ("typelib-1_0-GnomeDesktop-4_0", [], [("typelib(GnomeDesktop)", "4.0")])]))
            (d / "oss.xml").write_text(self.primary([
                ("lutris", [("typelib(GnomeDesktop)", "3.0"), "typelib(Gtk)"]),
                ("typelib-1_0-GnomeDesktop-3_0", [], [("typelib(GnomeDesktop)", "3.0")]),
                ("typelib-1_0-Gtk-3_0", [], ["typelib(Gtk)"])]))
            r = subprocess.run([sys.executable, "-I", str(ROOT / "iso" / "resolve_deps.py"), str(d / "dvd.xml"),
                                str(d / "oss.xml"), "lutris"], capture_output=True, text=True, check=True)
            names = {line.split("\t")[0] for line in r.stdout.splitlines()}
            self.assertEqual(names, {"lutris", "typelib-1_0-GnomeDesktop-3_0", "typelib-1_0-Gtk-3_0"})
            self.assertNotIn("BROKEN", r.stderr)

    def test_conditional_switched_on_by_an_addition(self):
        """kinfocenter6 (DVD): (clinfo if libOpenCL1); wine pulls libOpenCL1 -> clinfo rides along."""
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "dvd.xml").write_text(self.primary([("kinfocenter6", ["(clinfo if libOpenCL1)"])]))
            (d / "oss.xml").write_text(self.primary([
                ("wine", ["libOpenCL1"]), ("libOpenCL1", []), ("clinfo", ["libOpenCL1"]), ("unrelated", [])]))
            r = subprocess.run([sys.executable, "-I", str(ROOT / "iso" / "resolve_deps.py"), str(d / "dvd.xml"),
                                str(d / "oss.xml"), "wine"], capture_output=True, text=True, check=True)
            names = {line.split("\t")[0] for line in r.stdout.splitlines()}
            self.assertEqual(names, {"wine", "libOpenCL1", "clinfo"})


if __name__ == "__main__":
    unittest.main()

"""Omarchy's shell on the AIWS Hyprland desktop (aiws-omarchy).

- ~/.config/omarchy/shell.json: the whole of Omarchy's defaults, with the shell's own idle
  and lock off (AIWS's hypridle never asks for a password in passwordless mode) and the
  dock pinned with what is installed; refreshed only while it is exactly what AIWS wrote
- the pacman stand-in answers package questions from rpm and declines installs
- aiws-hypr: the bar falls back to Waybar; Super + Space opens Omarchy's menu only while
  its shell runs; swaybg stays off under it
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
HYPR = (ROOT / "bin" / "aiws-hypr").read_text()
OVR = ROOT / "data" / "omarchy-overrides" / "bin"


def _config_script() -> str:
    body = HYPR.split("omarchy_shell_config() {", 1)[1]
    return re.search(r"<<'PY'\n(.*?)\nPY\n", body, re.S).group(1)


class ShellConfig(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.cfg = self.d / "omarchy" / "shell.json"
        self.stamp = self.d / "state" / "omarchy-shell-json.sha256"
        self.defaults = self.d / "defaults.json"
        self.defaults.write_text(json.dumps({
            "version": 1, "idle": {"screensaver": 150, "lock": 300},
            "bar": {"position": "top", "layout": {"left": [{"id": "omarchy.menu"}]}},
            "dock": {"position": "bottom", "pinned": ["folio", "omarchy-browser"]}, "plugins": []}))

    def run_(self):
        env = dict(os.environ, HOME=str(self.d), PATH="/usr/bin:/bin")
        subprocess.run([sys.executable, "-I", "-", str(self.cfg), str(self.stamp), str(self.defaults)],
                       input=_config_script(), text=True, check=True, env=env)
        return json.loads(self.cfg.read_text())

    def test_full_defaults_with_aiws_idle(self):
        c = self.run_()
        self.assertEqual(c["idle"], {"screensaver": 0, "lock": 0})
        self.assertEqual(c["bar"]["layout"]["left"], [{"id": "omarchy.menu"}])   # whole bar kept
        self.assertEqual(c["dock"]["position"], "bottom")
        self.assertNotIn("omarchy-browser", c["dock"]["pinned"])               # not on this system
        self.assertEqual(c["version"], 1)

    def test_users_changes_stay(self):
        self.run_()
        c = json.loads(self.cfg.read_text())
        c["bar"]["position"] = "bottom"                                         # changed in the shell
        self.cfg.write_text(json.dumps(c))
        self.defaults.write_text(self.defaults.read_text().replace('"top"', '"left"'))
        self.assertEqual(self.run_()["bar"]["position"], "bottom")

    def test_refreshed_while_untouched(self):
        self.run_()
        self.defaults.write_text(self.defaults.read_text().replace('"top"', '"left"'))  # Omarchy update
        self.assertEqual(self.run_()["bar"]["position"], "left")


@unittest.skipUnless(shutil.which("rpm"), "needs rpm")
class PacmanStandIn(unittest.TestCase):
    def setUp(self):
        # only what the stand-in needs: no notify-send (no notification on this desktop)
        self.bin = pathlib.Path(tempfile.mkdtemp())
        for tool in ("rpm", "bash", "grep", "sort", "stat", "head", "tail", "mv", "cat"):
            src = shutil.which(tool)
            if src:
                (self.bin / tool).symlink_to(src)
        self.env = {"PATH": str(self.bin), "XDG_RUNTIME_DIR": tempfile.mkdtemp(), "LC_ALL": "C"}

    def pacman(self, *args):
        return subprocess.run(["bash", str(OVR / "pacman"), *args], env=self.env, capture_output=True, text=True,
                              timeout=60)

    def test_query(self):
        self.assertEqual(self.pacman("-Q", "rpm").returncode, 0)
        self.assertEqual(self.pacman("-Q", "--", "rpm", "bash").returncode, 0)
        self.assertNotEqual(self.pacman("-Q", "surely-not-installed-xyz").returncode, 0)
        self.assertIn("rpm", self.pacman("-Qq").stdout.split())
        self.assertEqual(self.pacman("-Qi").stdout, "")

    def test_installs_declined(self):
        r = self.pacman("-S", "--needed", "foo")
        self.assertEqual(r.returncode, 1)
        self.assertIn("zypper", r.stderr)


class Session(unittest.TestCase):
    def test_fallback_to_waybar(self):
        start = HYPR.split("start_bar() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('launch waybar', start)
        self.assertLess(start.index("omarchy_shell_running && return 0"), start.index("launch waybar"))

    def test_launcher_and_wallpaper(self):
        launcher = HYPR.split("cmd_launcher() {", 1)[1].split("\n}\n", 1)[0]
        self.assertLess(launcher.index("omarchy_shell_running"), launcher.index("fuzzel"))
        wallpaper = HYPR.split("cmd_wallpaper() {", 1)[1].split("\n}\n", 1)[0]
        self.assertLess(wallpaper.index("omarchy_shell_running"), wallpaper.index("launch swaybg"))

    def test_setting_default(self):
        d = json.loads((ROOT / "data" / "settings-default.json").read_text())
        self.assertEqual(d["hyprland"]["shell"], "waybar")

    def test_every_direct_arch_command_has_a_stand_in(self):
        for c in ("omarchy-update-available", "omarchy-update", "omarchy-channel-current", "omarchy-boot-backend",
                  "omarchy-boot-sync", "omarchy-kernel", "omarchy-snapshot", "omarchy-provision-owner",
                  "omarchy-agent", "omarchy-install-ai-cli", "omarchy-agent-account-add",
                  "omarchy-remove-launcher-entry", "omarchy-sudo-passwordless",
                  "omarchy-setup-security-passwordless-login", "omarchy-setup-security-fingerprint",
                  "omarchy-setup-security-fingerprint-enroll", "pacman", "pacman-conf"):
            f = OVR / c
            self.assertTrue(f.is_file() and os.access(f, os.X_OK), c)
            r = subprocess.run(["bash", "-n", str(f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()

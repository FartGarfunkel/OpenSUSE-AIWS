"""Omarchy's own apps on AIWS.

- the generated specs are current, public-Qt-API only (the objdump check is in every
  spec), and Folio's FileManager1 service is dropped (Plasma keeps Dolphin)
- every app the meta package recommends has a spec, and none needs a package AIWS
  doesn't build (omarchy-local-ai is ours)
- ~/.config/hyprland-mimeapps.list: written for installed apps only, left alone when
  it is the user's own, removed when the apps are gone
- Omarchy's colors.toml: an Omarchy theme's own colours verbatim; AIWS Geeko mapped
  to every name the apps read
- omarchy-notification-send: options and actions parse like Omarchy's script
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "packaging" / "omarchy-apps"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

import specgen  # noqa: E402
from aiws import omarchy_apps, theme  # noqa: E402

SPEC = (ROOT / "packaging" / "aiws.spec").read_text()


class Specs(unittest.TestCase):
    def test_current(self):
        r = subprocess.run([sys.executable, str(ROOT / "packaging/omarchy-apps/specgen.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_public_api_and_plasma_safe(self):
        for name, a in specgen.APPS.items():
            text = specgen.spec(name, a)
            if a.get("template") == "engine":
                self.assertIn("BuildArch:      noarch", text)
                continue
            if a.get("template") == "cargo":
                self.assertIn("cargo build --frozen", text)
                continue
            self.assertIn("Qt_6_PRIVATE_API", text, name)          # the check is there
            self.assertIn(f"--target {name}", text)                # no test binaries
            self.assertRegex(a["sha256"], r"^[0-9a-f]{64}$")
        folio = specgen.spec("folio", specgen.APPS["folio"])
        self.assertIn("rm -f %{buildroot}%{_datadir}/dbus-1/services/org.freedesktop.FileManager1.service", folio)
        self.assertIn("NO_CACHEGEN", folio)

    def test_folio_portal_gets_usein(self):
        """xdg-desktop-portal wants UseIn= in every portal file (upstream's has none); the
        spec adds the AIWS Hyprland session's desktop name, so Plasma keeps its own chooser."""
        session = (ROOT / "data/hypr/session/aiws-hyprland.desktop").read_text()
        self.assertIn("Hyprland", re.search(r"^DesktopNames=(.*)$", session, re.M).group(1).split(";"))
        lines = [x for x in specgen.APPS["folio"]["install_extra"] if not x.startswith(("#", "rm "))]
        with tempfile.TemporaryDirectory() as d:
            portal = pathlib.Path(d, "xdg-desktop-portal/portals/folio.portal")
            portal.parent.mkdir(parents=True)
            portal.write_text("[portal]\nDBusName=org.freedesktop.impl.portal.desktop.folio\n"
                              "Interfaces=org.freedesktop.impl.portal.FileChooser;")   # no final newline
            script = "\n".join(lines).replace("%{buildroot}%{_datadir}", d)
            subprocess.run(["sh", "-e", "-c", script], check=True)
            subprocess.run(["sh", "-e", "-c", script], check=True)          # idempotent
            text = portal.read_text()
        self.assertEqual(text.count("UseIn="), 1)
        self.assertRegex(text, r"\[portal\]\nUseIn=Hyprland;\n")
        self.assertIn("UseIn=Hyprland;", specgen.spec("folio", specgen.APPS["folio"]))

    def test_meta_package_matches(self):
        block = SPEC.split("%package omarchy-apps", 1)[1].split("%description omarchy-apps", 1)[0]
        recommended = re.findall(r"^Recommends:\s+(omarchy-\S+)", block, re.M)
        self.assertTrue(recommended)
        packages = {f"omarchy-{n}" for n in specgen.APPS}
        self.assertEqual(set(recommended) - packages, set())
        for name, a in specgen.APPS.items():
            for r in a.get("requires", []):
                if r.startswith("omarchy-"):
                    self.assertIn(r, packages)

    def test_notification_command_packaged(self):
        self.assertIn("%{_bindir}/omarchy-notification-send", SPEC)
        self.assertTrue(os.access(ROOT / "bin" / "omarchy-notification-send", os.X_OK))


class HyprlandDefaults(unittest.TestCase):
    def setUp(self):
        self.apps = pathlib.Path(tempfile.mkdtemp())
        self.cfg = pathlib.Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.cfg)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.target = self.cfg / "hyprland-mimeapps.list"

    def run_(self):
        return omarchy_apps.hyprland_defaults((str(self.apps),))

    def test_only_installed_apps(self):
        self.assertEqual(self.run_(), [])
        self.assertFalse(self.target.exists())
        (self.apps / "folio.desktop").write_text("[Desktop Entry]\n")
        self.assertTrue(self.run_())
        text = self.target.read_text()
        self.assertIn("inode/directory=folio.desktop", text)
        self.assertNotIn("omaview", text)
        self.assertEqual(self.run_(), [])                         # unchanged: no rewrite

    def test_users_file_kept(self):
        self.target.write_text("[Default Applications]\ninode/directory=thunar.desktop\n")
        (self.apps / "folio.desktop").write_text("[Desktop Entry]\n")
        self.assertEqual(self.run_(), [])
        self.assertIn("thunar", self.target.read_text())

    def test_removed_with_the_apps(self):
        (self.apps / "omaview.desktop").write_text("[Desktop Entry]\n")
        self.run_()
        (self.apps / "omaview.desktop").unlink()
        self.assertTrue(self.run_())
        self.assertFalse(self.target.exists())

    def test_no_hyprland_files_no_error(self):
        """Installed without aiws-hyprland (or the file missing): quietly nothing, never an
        exception (one used to stop the rest of the login's theme step)."""
        (self.apps / "folio.desktop").write_text("[Desktop Entry]\n")
        with mock.patch.object(omarchy_apps, "TEMPLATES", (self.cfg / "nope.list",)):
            self.assertEqual(self.run_(), [])

    def test_packaged_where_the_code_looks(self):
        spec = (pathlib.Path(__file__).resolve().parents[1] / "packaging" / "aiws.spec").read_text()
        self.assertIn("data/hypr/hyprland-mimeapps.list %{buildroot}%{_datadir}/aiws/hypr/", spec)
        self.assertIn(pathlib.Path("/usr/share/aiws/hypr/hyprland-mimeapps.list"), omarchy_apps.TEMPLATES)


class ThemeFile(unittest.TestCase):
    KEYS = ("accent", "background", "foreground", "selection", "lighter_background", "dark_background")

    def test_omarchy_theme_verbatim(self):
        p = theme.palette("omarchy-tokyo-night")
        c = theme.omarchy_colors(p)
        self.assertEqual(c["accent"], "#7aa2f7")
        self.assertEqual(c["mode"], "dark")

    def test_every_theme_complete(self):
        for t in theme.themes():
            c = theme.omarchy_colors(theme.palette(t["id"]))
            for k in self.KEYS:
                self.assertRegex(c.get(k, ""), r"^#[0-9a-fA-F]{6}$", f"{t['id']} {k}")

    def test_written_once(self):
        d = pathlib.Path(tempfile.mkdtemp()) / "theme"
        with mock.patch.object(theme, "OMARCHY_THEME", d):
            self.assertTrue(theme.apply_omarchy_apps(theme.palette("aiws-geeko")))
            self.assertIn('accent = "#73ba25"', (d / "colors.toml").read_text())
            self.assertEqual(theme.apply_omarchy_apps(theme.palette("aiws-geeko")), [])


class OmarchyTree(unittest.TestCase):
    """aiws-omarchy: the pinned Omarchy release + data/omarchy-overrides (built from the
    cached tarball; skipped when it has not been downloaded)."""
    LOCK = (ROOT / "packaging/omarchy.lock").read_text()

    @classmethod
    def setUpClass(cls):
        tag = re.search(r"^tag=(\S+)", cls.LOCK, re.M).group(1)
        tarball = pathlib.Path(os.environ.get("AIWS_SRC_CACHE", pathlib.Path.home() / ".cache/aiws-build/omarchy-src"),
                               f"omarchy-{tag}.tar.gz")
        if not tarball.is_file():
            raise unittest.SkipTest(f"{tarball} not downloaded (packaging/omarchy-fetch.sh)")
        cls.OM = pathlib.Path(tempfile.mkdtemp()) / "omarchy"
        subprocess.run(["bash", str(ROOT / "packaging/omarchy-tree.sh"), str(tarball), str(cls.OM), str(ROOT)],
                       check=True)

    def test_spec_sources_unique(self):
        nums = re.findall(r"(?m)^Source(\d+):", SPEC)
        self.assertEqual(len(nums), len(set(nums)), nums)
        n = re.search(r"(?m)^Source(\d+):\s+omarchy-%\{omarchy_tag\}\.tar\.gz", SPEC).group(1)
        self.assertIn(f"omarchy-tree.sh %{{SOURCE{n}}} ", SPEC)

    def test_spec_tag_matches_lock(self):
        tag = re.search(r"^tag=(\S+)", self.LOCK, re.M).group(1)
        self.assertIn(f"%{{!?omarchy_tag:%define omarchy_tag {tag}}}", SPEC)

    def test_tree(self):
        self.assertTrue((self.OM / "LICENSE.omarchy").is_file())
        self.assertFalse((self.OM / "default/hypr").exists())               # AIWS has its own
        self.assertNotIn("OmarchyLoadPatch", (self.OM / "shell/shell.qml").read_text().splitlines()[0])
        for f in ("default/games/vibes-server.mjs", "default/games/vibes/three.min.js",
                  "default/agents/skills/omarchy-make-game/SKILL.md", "bin/omarchy-games-vibes-launch"):
            self.assertTrue((self.OM / f).is_file(), f)

    def test_interpreters_installable(self):
        # every script's interpreter becomes an RPM requirement of aiws-omarchy
        ok = {"/bin/bash", "/bin/sh", "/usr/bin/bash", "/usr/bin/python3", "/usr/bin/env"}
        for f in self.OM.rglob("*"):
            if f.is_file() and not f.is_symlink() and os.access(f, os.X_OK):
                head = f.read_bytes()[:80]
                if head.startswith(b"#!"):
                    interp = head[2:].split(b"\n")[0].split()[0].decode()
                    self.assertIn(interp, ok, f.relative_to(self.OM))

    def test_overrides_win(self):
        for f in (ROOT / "data/omarchy-overrides/bin").iterdir():
            self.assertEqual((self.OM / "bin" / f.name).read_text(), f.read_text(), f.name)
            self.assertTrue(os.access(self.OM / "bin" / f.name, os.X_OK))

    def test_game_vibes_helpers_exist(self):
        server = (self.OM / "default/games/vibes-server.mjs").read_text()
        called = set(re.findall(r"runOmarchy\('([a-z-]+)'", server))
        called |= set(re.findall(r"path\.join\(OMARCHY_BIN, '([a-z-]+)'\)", server))
        launch = (self.OM / "bin/omarchy-games-vibes-launch").read_text()
        # (omarchy-game-vibes*: names of its runtime files, not commands)
        called |= set(re.findall(r"\b(omarchy-[a-z-]+)\b", launch)) - {"omarchy-game-vibes",
                                                                        "omarchy-game-vibes-ready"}
        for c in called:
            f = self.OM / "bin" / c
            self.assertTrue(f.is_file() and os.access(f, os.X_OK), f"missing: {c}")

    def test_menu_entry(self):
        entry = (ROOT / "data/applications/omarchy-game-vibes.desktop").read_text()
        self.assertRegex(entry, r"(?m)^Exec=aiws-omarchy omarchy-games-vibes-launch$")
        icon = re.search(r"(?m)^Icon=/usr/lib/aiws/omarchy/(\S+)$", entry).group(1)
        self.assertTrue((self.OM / icon).is_file(), icon)
        self.assertIn("%{_datadir}/applications/omarchy-game-vibes.desktop", SPEC)


def _shim():
    path = str(ROOT / "bin" / "omarchy-notification-send")
    loader = importlib.machinery.SourceFileLoader("omarchy_notification_send", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class NotificationShim(unittest.TestCase):
    def test_omasnap_click_to_edit(self):
        o = _shim().parse(["-g", "x", "Screenshot saved", "Click to edit", "--image", "/tmp/a.png",
                           "--exec", "/usr/bin/omasnap", "file:///tmp/a.png"])
        self.assertEqual(o["texts"], ["Screenshot saved", "Click to edit"])
        self.assertEqual(o["exec"], ["/usr/bin/omasnap", "file:///tmp/a.png"])
        self.assertEqual(o["image"], "/tmp/a.png")

    def test_actions_with(self):
        o = _shim().parse(["Saved", "--image", "/tmp/a.png", "--action", "Open", "xdg-open",
                           "--action", "Edit", "omasnap", "--recent", "7", "--with", "/tmp/a.png"])
        self.assertEqual(o["actions"], [("Open", ["xdg-open"]), ("Edit", ["omasnap", "--recent", "7"])])
        self.assertEqual(o["with"], ["/tmp/a.png"])

    def test_equals_form_and_usage(self):
        o = _shim().parse(["--app-name=omasnap", "-u", "normal", "Hi"])
        self.assertEqual((o["app"], o["urgency"]), ("omasnap", "normal"))
        with self.assertRaises(SystemExit):
            _shim().parse(["-u"])


if __name__ == "__main__":
    unittest.main()

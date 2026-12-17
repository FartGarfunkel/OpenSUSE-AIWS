"""The AIWS look outside Glass: window icons and the agent TUI themes.

- every window class / app id AIWS opens has a .desktop entry (no generic Wayland "W")
- the AIWS terminal icon ships in every size the spec installs
- _toml_set (Grok's config.toml) never overrides the user and never breaks the file
- the kitty icon override is a copy of kitty's entry with only Icon= changed, and a
  kitty.desktop the user made is left alone
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import os
import pathlib
import re
import sys
import tempfile
import tomllib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

from aiws import settings, theme  # noqa: E402


class FakeSettings:
    def __init__(self):
        self.d = {}

    def get(self, k, default=None):
        return self.d.get(k, default)

    def set(self, k, v):
        self.d[k] = v


class WindowIcons(unittest.TestCase):
    def app_ids(self) -> set[str]:
        ids = set()
        pats = [r'app_id="(aiws[a-z0-9-]*)"', r'"--class", "(aiws[a-z0-9-]*)"', r"--class[ =](aiws[a-z0-9-]*)",
                r'_CLASS = "(aiws[a-z0-9-]*)"', r'setDesktopFileName\("(aiws[a-z0-9.-]*)"\)']
        for base in ("src", "bin", "data/hypr"):
            for f in (ROOT / base).rglob("*"):
                if f.is_file() and f.suffix in ("", ".py", ".lua", ".sh", ".jsonc"):
                    text = f.read_text(errors="replace")
                    for p in pats:
                        ids |= set(re.findall(p, text))
        # app_id=f"aiws-{which}" (monitor/models) and the default of open_terminal()
        return ids | {"aiws", "aiws-monitor", "aiws-models"}

    def test_every_window_has_an_entry(self):
        # data/phone and data/gaming: entries with system icons (internet-chat, steam)
        have = {p.stem for d in ("data/applications", "data/phone", "data/gaming")
                for p in (ROOT / d).glob("*.desktop")}
        missing = sorted(self.app_ids() - have)
        self.assertEqual(missing, [], "windows that would show the generic 'W' icon")

    def test_terminal_icon_sizes(self):
        spec = (ROOT / "packaging/aiws.spec").read_text()
        sizes = re.search(r"for n in ([0-9 ]+); do\n\s+install -Dm0644 data/icons/aiws-terminal", spec).group(1).split()
        for n in sizes:
            self.assertTrue((ROOT / f"data/icons/aiws-terminal/{n}.png").is_file(), n)

    def test_entries_point_at_shipped_icons(self):
        shipped = {"aiws", "aiws-terminal"}
        for f in (ROOT / "data/applications").glob("*.desktop"):
            icon = re.search(r"^Icon=(.+)$", f.read_text(), re.M).group(1)
            if f.name.startswith("omarchy-"):
                # Omarchy's pieces keep Omarchy's own icons (aiws-omarchy: applications/icons)
                self.assertTrue(icon.startswith("/usr/lib/aiws/omarchy/applications/icons/"), f.name)
                continue
            self.assertIn(icon, shipped, f.name)


class TuiGlass(unittest.TestCase):
    def test_panel_colours_match_the_tui(self):
        from aiws import glass
        src = (ROOT / "src/aiws/tui/monitor.py").read_text()
        bg = re.search(r'^BG = "(#[0-9a-f]{6})"', src, re.M).group(1)
        surface = re.search(r'^SURFACE = "(#[0-9a-f]{6})"', src, re.M).group(1)
        self.assertEqual(glass.TUI_BACKGROUNDS, (bg, surface))
        self.assertEqual(glass.kitty_tui_glass(1.0), "")
        self.assertEqual(glass.kitty_tui_glass(0.8), f"{bg}@0.8 {surface}@0.8")


class SoftwareRendering(unittest.TestCase):
    def check(self, info):
        from aiws import glass
        import subprocess as sp
        run, which = glass.subprocess.run, glass.shutil.which
        glass.shutil.which = lambda n: "/usr/bin/qdbus6"
        glass.subprocess.run = lambda *a, **k: sp.CompletedProcess(a, 0, stdout=info, stderr="")
        try:
            return glass.software_rendering()
        finally:
            glass.subprocess.run, glass.shutil.which = run, which

    def test_detects(self):
        self.assertTrue(self.check("Compositing Type: OpenGL ES\nOpenGL renderer string: llvmpipe (LLVM 23.1.6, 256 bits)\n"))
        self.assertTrue(self.check("Compositing Type: QPainter\n"))
        self.assertFalse(self.check("Compositing Type: OpenGL\nOpenGL renderer string: Mesa Intel(R) HD Graphics 520 (SKL GT2)\n"))
        self.assertFalse(self.check(""))                                        # no KWin: assume a real GPU


class SharedTerminals(unittest.TestCase):
    def test_command(self):
        import shlex
        from aiws import shared
        inner = "sh -c 'aiws banner; AIWS_GREETING=1 exec /usr/bin/fish -l'"
        get, which = shared.settings.get, shared.shutil.which
        try:
            shared.shutil.which = lambda n: "/usr/bin/" + n
            shared.settings.get = lambda k, d=None: True
            argv = shlex.split(shared.command("desk", inner))
            self.assertEqual(argv[1:], ["term-attach", "desk", inner])       # survives kitty's session parsing
            shared.settings.get = lambda k, d=None: False
            self.assertEqual(shared.command("desk", inner), inner)            # sharing off: unchanged
        finally:
            shared.settings.get, shared.shutil.which = get, which

    def test_tmux_conf(self):
        conf = (ROOT / "data/tmux/aiws.conf").read_text()
        for line in ("set -g status off", "set -g prefix None", "set -g window-size latest", "client-focus-in"):
            self.assertIn(line, conf)


class AgentThemes(unittest.TestCase):
    def setUp(self):
        self.fake = FakeSettings()
        self._get, self._set = settings.get, settings.set
        settings.get, settings.set = self.fake.get, self.fake.set
        self.tmp = pathlib.Path(tempfile.mkdtemp())

    def tearDown(self):
        settings.get, settings.set = self._get, self._set

    def test_grok_terminal_theme(self):
        p = self.tmp / "config.toml"
        p.write_text('[cli]\ninstaller = "internal"\n\n# keep me\n[mcp_servers.aiws-hands]\ncommand = "/usr/bin/aiws"\n')
        self.assertTrue(theme._toml_set(p, "ui", "theme", "terminal", "o"))
        self.assertTrue(theme._toml_set(p, "features", "terminal_theme", True, "o"))
        data = tomllib.loads(p.read_text())
        self.assertEqual(data["ui"]["theme"], "terminal")
        self.assertIs(data["features"]["terminal_theme"], True)
        self.assertIn("# keep me", p.read_text())
        self.assertEqual(data["mcp_servers"]["aiws-hands"]["command"], "/usr/bin/aiws")
        self.assertFalse(theme._toml_set(p, "ui", "theme", "terminal", "o"))      # idempotent

    def test_user_choice_wins(self):
        p = self.tmp / "config.toml"
        theme._toml_set(p, "ui", "theme", "terminal", "o")
        p.write_text(p.read_text().replace('"terminal"', '"tokyonight"'))      # picked in /theme
        self.assertFalse(theme._toml_set(p, "ui", "theme", "terminal", "o"))
        self.assertEqual(tomllib.loads(p.read_text())["ui"]["theme"], "tokyonight")
        q = self.tmp / "own.toml"
        q.write_text('[ui]\ntheme = "rosepine"\n')                              # set before AIWS
        self.assertFalse(theme._toml_set(q, "ui", "theme", "terminal", "o2"))

    def test_never_breaks_the_file(self):
        for body in ('ui.theme = "dark"\n', "broken = \n", 'ui = "not a table"\n'):
            p = self.tmp / "x.toml"
            p.write_text(body)
            theme._toml_set(p, "ui", "theme", "terminal", "o3")
            self.assertEqual(p.read_text(), body)

    def test_existing_section(self):
        p = self.tmp / "c.toml"
        p.write_text('[ui]\nscrollback = "x"\n[other]\na = 1\n')
        self.assertTrue(theme._toml_set(p, "ui", "theme", "terminal", "o4"))
        self.assertEqual(tomllib.loads(p.read_text()), {"ui": {"theme": "terminal", "scrollback": "x"}, "other": {"a": 1}})


class KittyIcon(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.sys = self.tmp / "usr/share"
        (self.sys / "applications").mkdir(parents=True)
        (self.sys / "applications/kitty.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=kitty\nIcon=kitty\nExec=kitty\n\n"
            "[Desktop Action new]\nName=New\nIcon=kitty\nExec=kitty\n")
        self._home, self._env = theme.paths.USER_HOME, os.environ.get("XDG_DATA_DIRS")
        theme.paths.USER_HOME = self.tmp / "home"
        os.environ["XDG_DATA_DIRS"] = str(self.sys)
        self.dst = self.tmp / "home/.local/share/applications/kitty.desktop"
        self._refresh = theme._refresh_app_cache
        theme._refresh_app_cache = lambda: None                                  # not the real desktop

    def tearDown(self):
        theme._refresh_app_cache = self._refresh
        theme.paths.USER_HOME = self._home
        if self._env is None:
            os.environ.pop("XDG_DATA_DIRS", None)
        else:
            os.environ["XDG_DATA_DIRS"] = self._env

    def test_override(self):
        self.assertTrue(theme._terminal_icons())
        text = self.dst.read_text()
        self.assertEqual(re.findall(r"^Icon=(.*)$", text, re.M), ["aiws-terminal", "aiws-terminal"])
        self.assertIn("X-AIWS-Owned=true", text.split("[Desktop Action")[0])
        self.assertIn("Exec=kitty", text)
        self.assertFalse(theme._terminal_icons())                               # unchanged: no rewrite

    def test_users_own_entry_is_kept(self):
        self.dst.parent.mkdir(parents=True)
        self.dst.write_text("[Desktop Entry]\nName=my kitty\nIcon=my-cat\nExec=kitty\n")
        theme._terminal_icons()
        self.assertIn("Icon=my-cat", self.dst.read_text())

    def test_removed_with_kitty(self):
        theme._terminal_icons()
        (self.sys / "applications/kitty.desktop").unlink()
        theme._terminal_icons()
        self.assertFalse(self.dst.exists())


if __name__ == "__main__":
    unittest.main()

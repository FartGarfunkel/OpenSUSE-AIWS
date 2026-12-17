"""Floating workspaces on AIWS Hyprland (Omarchy 4.6's workspace modes).

Static checks (no Hyprland here): the pieces that have to agree with each other do.
- Super + L / Super + Alt + L call aiws.workspace_layout; Super + M / Super + Shift + M
  minimize and bring back
- the title bar has Omarchy 4.6's buttons in its order, the − one minimizing through
  aiws.minimize (so the window remembers its workspace)
- workspace-modes.lua is loaded last in default/aiws.lua (after the desk settings)
- the Waybar counter: config module, signal number and the Lua side agree
- aiws-hypr has the layout/minimized commands the bar and the menu call
- the one-time Waybar migration adds the counter to an old copy, once
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

from aiws import theme  # noqa: E402

HYPR = ROOT / "data" / "hypr"
MODES = (HYPR / "default" / "workspace-modes.lua").read_text()
TILING = (HYPR / "default" / "bindings" / "tiling.lua").read_text()
BARS = (HYPR / "default" / "titlebars.lua").read_text()
MAIN = (HYPR / "default" / "aiws.lua").read_text()
WAYBAR = (HYPR / "user" / "waybar" / "config.jsonc").read_text()
AIWS_HYPR = (ROOT / "bin" / "aiws-hypr").read_text()


def _jsonc(text: str) -> dict:
    return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.M))


class Keys(unittest.TestCase):
    def test_layout_keys(self):
        self.assertRegex(TILING, r'bind\("SUPER \+ L",[^\n]*aiws\.workspace_layout\("next"\)')
        self.assertRegex(TILING, r'bind\("SUPER \+ ALT \+ L",[^\n]*aiws\.workspace_layout\("back"\)')
        self.assertNotIn("general = { layout = next_layout }", TILING)      # the old session-wide cycle

    def test_minimize_keys(self):
        self.assertRegex(TILING, r'bind\("SUPER \+ M",[^\n]*aiws\.minimize\(\)')
        self.assertRegex(TILING, r'bind\("SUPER \+ SHIFT \+ M",[^\n]*aiws-hypr minimized')


class TitleBars(unittest.TestCase):
    def test_buttons_in_omarchy_order(self):
        icons = re.findall(r'\{ icon = "(.)", action = ', BARS)
        self.assertEqual(icons, ["×", "◫", "□", "−"])
        self.assertIn("hyprctl eval 'aiws.minimize()'", BARS)
        self.assertNotIn('special:minimized\\", follow = false })\'"', BARS)   # bypassed the memory

    def test_modes_know_bar_height(self):
        h = re.search(r"bar_height = (\d+)", BARS).group(1)
        self.assertIn(f"local TITLEBAR_HEIGHT = {h}", MODES)


class Loading(unittest.TestCase):
    def test_loaded_after_desk(self):
        desk = MAIN.index('aiws.require_optional("hypr.aiws.desk")')
        modes = MAIN.index('require("default.workspace-modes").load()')
        self.assertGreater(modes, desk)

    def test_api(self):
        for fn in ("aiws.workspace_mode", "aiws.workspace_layout", "aiws.workspace_layout_default",
                   "aiws.minimize", "aiws.restore_minimized"):
            self.assertIn(f"function {fn}(", MODES)
        self.assertIn("aiws.floating_apps_changed = sync_open_rules", MODES)
        helpers = (HYPR / "default" / "helpers.lua").read_text()
        self.assertIn("aiws.floating_apps = {", helpers)
        self.assertIn("aiws.floating_apps_changed()", helpers)

    def test_desk_workspace_kept(self):
        self.assertIn("not (id == 1 and desk_on())", MODES)


class Bar(unittest.TestCase):
    def test_counter_signal_matches(self):
        cfg = _jsonc(WAYBAR)
        self.assertIn("custom/minimized", cfg["modules-left"])
        m = cfg["custom/minimized"]
        self.assertEqual(m["exec"], "aiws-hypr minimized --count")
        self.assertIn(f"-RTMIN+{m['signal']} -x waybar", MODES)
        signals = [v.get("signal") for v in cfg.values() if isinstance(v, dict) and v.get("signal")]
        self.assertEqual(len(signals), len(set(signals)))

    def test_commands_exist(self):
        for cmd in ("layout) cmd_layout", "minimized) cmd_minimized"):
            self.assertIn(cmd, AIWS_HYPR)
        self.assertIn('"Workspace layout") cmd_menu layout', AIWS_HYPR)

    def test_migration_once(self):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "waybar").mkdir()
        old = ('{\n  "modules-left": ["custom/aiws-menu", "hyprland/workspaces"],\n'
               '  "modules-center": ["clock", "custom/aiws"],\n  "custom/aiws": {\n    "exec": "x"\n  }\n}\n')
        (d / "waybar" / "config.jsonc").write_text(old)
        (d / "waybar" / "style.css").write_text("")
        store = {}
        with mock.patch.object(theme, "HYPR_AIWS", d), \
                mock.patch.object(theme.settings, "get", lambda k, default=None: store.get(k, default)), \
                mock.patch.object(theme.settings, "set", lambda k, v: store.__setitem__(k, v)):
            self.assertTrue(theme._waybar_minimized())
            new = _jsonc((d / "waybar" / "config.jsonc").read_text())
            self.assertEqual(new["modules-left"], ["custom/aiws-menu", "hyprland/workspaces", "custom/minimized"])
            self.assertEqual(new["custom/minimized"]["signal"], 9)
            self.assertIn("#custom-minimized", (d / "waybar" / "style.css").read_text())
            self.assertFalse(theme._waybar_minimized())          # once


if __name__ == "__main__":
    unittest.main()

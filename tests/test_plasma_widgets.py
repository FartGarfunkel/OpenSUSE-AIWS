"""The AIWS Plasma widgets and the panel scripts.

- every widget in data/plasma/plasmoids is installed by the spec and listed in %files,
  and its metadata Id is its directory name
- the Desktops widget: the config keys its QML and config page use are declared in
  main.xml (an undeclared key silently reads as undefined)
- the panel scripts format with the arguments the Python side gives them
- a wrong desktops style is refused before plasmashell is touched
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import pathlib
import re
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

from aiws import plasma  # noqa: E402

PLASMOIDS = ROOT / "data" / "plasma" / "plasmoids"
SPEC = (ROOT / "packaging" / "aiws.spec").read_text()
DESKTOPS = PLASMOIDS / plasma.DESKTOPS_PLUGIN


class Packaging(unittest.TestCase):
    def test_every_widget_is_packaged(self):
        dirs = sorted(d.name for d in PLASMOIDS.iterdir() if d.is_dir())
        self.assertIn(plasma.DESKTOPS_PLUGIN, dirs)
        for name in dirs:
            meta = json.loads((PLASMOIDS / name / "metadata.json").read_text())
            self.assertEqual(meta["KPlugin"]["Id"], name)
            self.assertIn(f"data/plasma/plasmoids/{name} ", SPEC, f"{name} not copied in %install")
            self.assertIn(f"\n%{{_datadir}}/plasma/plasmoids/{name}\n", SPEC, f"{name} not in %files")
            self.assertTrue((PLASMOIDS / name / "contents" / "ui" / "main.qml").is_file())


class DesktopsWidget(unittest.TestCase):
    def test_config_keys_declared(self):
        xml = (DESKTOPS / "contents" / "config" / "main.xml").read_text()
        declared = set(re.findall(r'<entry name="(\w+)"', xml))
        qml = (DESKTOPS / "contents" / "ui" / "main.qml").read_text()
        used = set(re.findall(r"Plasmoid\.configuration\.(\w+)", qml))
        page = (DESKTOPS / "contents" / "ui" / "ConfigGeneral.qml").read_text()
        used |= set(re.findall(r"property \w+ cfg_(\w+)", page))
        self.assertTrue(used)
        self.assertEqual(used - declared, set())

    def test_styles_match(self):
        page = (DESKTOPS / "contents" / "ui" / "ConfigGeneral.qml").read_text()
        offered = set(re.findall(r'value: "(\w+)"', page))
        layouts = {"grid", "row"}                     # the Arrange box, not styles
        self.assertEqual((offered - layouts) | {"pager"}, set(plasma.DESKTOP_STYLES))
        self.assertTrue(layouts <= offered)
        xml = (DESKTOPS / "contents" / "config" / "main.xml").read_text()
        self.assertIn("<default>boxes</default>", xml)
        self.assertRegex(xml, r'<entry name="layout"[^>]*>\s*<default>grid</default>')

    def test_no_uncallable_api(self):
        # VirtualDesktopInfo.requestActivate is not invokable from QML (Plasma 6.8): KWin's D-Bus
        qml = (DESKTOPS / "contents" / "ui" / "main.qml").read_text()
        self.assertNotIn("vdi.requestActivate(", qml)
        self.assertIn('member: "setCurrentDesktop"', qml)


class Scripts(unittest.TestCase):
    def test_desktops_script_formats(self):
        for style in plasma.DESKTOP_STYLES:
            s = plasma.DESKTOPS_SCRIPT % {"style": json.dumps(style), "ours": json.dumps(plasma.DESKTOPS_PLUGIN),
                                          "stock": json.dumps(plasma.STOCK_PAGER)}
            self.assertIn(json.dumps(style), s)
            self.assertNotIn("%(", s)

    def test_top_bar_script_formats(self):
        s = plasma.TOP_BAR_SCRIPT % {"on": "true", "id": -1, "hide": "false", "session": "true",
                                     "desktops": json.dumps("dots")}
        self.assertNotIn("%(", s)
        self.assertIn('"dots" === "pager"', s)

    def test_bad_style_refused(self):
        notes = plasma.desktops_style("grid")
        self.assertTrue(notes and notes[0].startswith("error"))


if __name__ == "__main__":
    unittest.main()

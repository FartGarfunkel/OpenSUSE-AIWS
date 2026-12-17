"""aiws plugins: Omarchy plugins on every desktop (src/aiws/plugins.py, the hosted shell's patch
packaging/omarchy-hosted.py, the Plasma bar item and system/libexec/aiws-plugin-slot). No root."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import importlib.util
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aiws import plugins  # noqa: E402

SLOT = ROOT / "system" / "libexec" / "aiws-plugin-slot"


def _hosted():
    spec = importlib.util.spec_from_file_location("omarchy_hosted", ROOT / "packaging" / "omarchy-hosted.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _omarchy_tarball() -> Path | None:
    tag = next(l.split("=", 1)[1].strip() for l in (ROOT / "packaging" / "omarchy.lock").read_text().splitlines()
               if l.startswith("tag="))
    f = Path(os.environ.get("AIWS_SRC_CACHE", Path.home() / ".cache/aiws-build/omarchy-src")) / f"omarchy-{tag}.tar.gz"
    return f if f.exists() else None


class HostedPatch(unittest.TestCase):
    def test_applies_to_the_pinned_omarchy_once(self):
        tb = _omarchy_tarball()
        if not tb:
            self.skipTest("the pinned Omarchy release is not in the build cache (packaging/omarchy-fetch.sh)")
        mod = _hosted()
        with tempfile.TemporaryDirectory() as d:
            with tarfile.open(tb) as t:
                for m in t.getmembers():
                    rel = m.name.split("/", 1)[-1]
                    if rel in mod.PATCHES:
                        m.name = rel
                        t.extract(m, d, filter="data")
            self.assertEqual(sorted(mod.patch(Path(d))), sorted(mod.PATCHES))
            bar = (Path(d) / "shell/plugins/bar/Bar.qml").read_text()
            for want in ("aiwsHosted", "aiwsHostedBar", "omarchy-slots.json", "omarchy-bar.json",
                         "exclusionMode = ExclusionMode.Ignore", "aiwsScreenModel(Quickshell.screens)"):
                self.assertIn(want, bar)
            self.assertIn('Quickshell.env("AIWS_OMARCHY_SHELL_JSON")', (Path(d) / "shell/shell.qml").read_text())
            self.assertIn('property: "watchFiles"', (Path(d) / "shell/shell.qml").read_text())
            with self.assertRaises(SystemExit):        # never twice
                mod.patch(Path(d))

    def test_every_change_is_inert_outside_plasma(self):
        # the Hyprland session's shell is the stock one: each change hangs on the hosted mode
        for rel, pairs in _hosted().PATCHES.items():
            for old, new in pairs:
                added = new.replace(old.strip(), "") if old.strip() in new else new
                self.assertTrue("aiws" in added.lower(), (rel, old[:60]))

    def test_tree_build_applies_it(self):
        self.assertIn("omarchy-hosted.py", (ROOT / "packaging" / "omarchy-tree.sh").read_text())


class Configs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.p = [mock.patch.object(plugins, "CONF", d), mock.patch.object(plugins, "PLUGINS", d / "plugins"),
                  mock.patch.object(plugins, "PLASMA_JSON", d / "shell-plasma.json"),
                  mock.patch.object(plugins, "HYPR_JSON", d / "shell.json"),
                  mock.patch.object(plugins, "OMARCHY", d / "omarchy")]
        for p in self.p:
            p.start()
        self.d = d

    def tearDown(self):
        for p in self.p:
            p.stop()
        self.tmp.cleanup()

    def test_plasma_config_keeps_only_plugin_widgets_and_plasma_parts_off(self):
        (self.d / "shell-plasma.json").write_text(json.dumps({
            "version": 1, "bar": {"id": "x.bar", "position": "bottom", "background": "glassy", "layout": {
                "left": [{"id": "omarchy.menu"}], "right": [{"id": "crmne.omastats", "x": 1}, {"id": "omarchy.clock"}],
                "center": ["a.b"]}},
            "disabledPlugins": ["omarchy.weather"], "plugins": [{"id": "omarchy.dock"}, {"id": "x.service"}]}))
        c = plugins.plasma_config()
        self.assertNotIn("id", c["bar"])
        self.assertEqual(c["bar"]["position"], "bottom")
        self.assertEqual(c["bar"]["background"], "none")
        self.assertEqual(c["bar"]["layout"]["left"], [{"id": "crmne.omastats", "x": 1}, {"id": "a.b"}])
        self.assertTrue(all(c["bar"]["layout"][s] == [] for s in c["bar"]["layout"] if s != "left"))
        for off in plugins.PLASMA_OFF + ["omarchy.weather"]:
            self.assertIn(off, c["disabledPlugins"])
        self.assertEqual(c["plugins"], [{"id": "x.service"}])
        self.assertEqual(plugins.enabled_ids(c), ["crmne.omastats", "a.b", "x.service"])

    def test_turning_on_and_off(self):
        widget = {"id": "a.w", "kinds": ["service", "bar-widget"], "barWidget": {"defaultSection": "center"}}
        service = {"id": "a.s", "kinds": ["service"]}
        c = plugins.plasma_config()
        self.assertTrue(plugins._set_enabled(c, widget, True, "left"))
        self.assertFalse(plugins._set_enabled(c, widget, True, "left"))   # once
        self.assertTrue(plugins._set_enabled(c, service, True, "left"))
        self.assertEqual(c["bar"]["layout"]["left"], [{"id": "a.w"}])
        self.assertEqual(c["plugins"], [{"id": "a.s"}])
        self.assertEqual(plugins.default_section(widget), "centerEnd")      # Omarchy: center -> centerEnd
        self.assertTrue(plugins._set_enabled(c, widget, False, "left"))
        self.assertEqual(c["bar"]["layout"]["left"], [])

    def test_hyprland_config_starts_from_omarchys_defaults(self):
        (self.d / "omarchy/config/omarchy").mkdir(parents=True)
        (self.d / "omarchy/config/omarchy/shell.json").write_text(json.dumps({"version": 1, "bar": {"layout": {
            "right": [{"id": "omarchy.audio"}]}}}))
        c = plugins.hypr_config()
        plugins._set_enabled(c, {"id": "a.w", "kinds": ["bar-widget"]}, True, "right")
        self.assertEqual(c["bar"]["layout"]["right"], [{"id": "omarchy.audio"}, {"id": "a.w"}])

    def _plugin(self, pid="me.thing", **extra):
        d = self.d / "src" / pid
        d.mkdir(parents=True)
        (d / "W.qml").write_text("import QtQuick\nItem {}\n")
        m = {"schemaVersion": 1, "id": pid, "name": "Thing", "kinds": ["bar-widget"], "entryPoints": {"barWidget": "W.qml"}}
        m.update(extra)
        (d / "manifest.json").write_text(json.dumps(m))
        return d

    def test_validate(self):
        with mock.patch.object(plugins.shutil, "which", return_value=None):
            self.assertEqual(plugins.validate(self._plugin())["id"], "me.thing")
            for bad in ({"id": "omarchy.clock"}, {"id": "../x"}, {"schemaVersion": 2}, {"kinds": []},
                        {"entryPoints": {"barWidget": "../../etc/passwd"}}):
                d = self._plugin(f"b{len(str(bad))}.x" if "id" not in bad else "tmp.p" + str(abs(hash(str(bad))))[:6], **bad)
                with self.assertRaises(plugins.PluginError, msg=str(bad)):
                    plugins.validate(d)

    def test_only_https_git_urls(self):
        for url in ("git@github.com:a/b.git", "http://x/y", "https://x/y; rm -rf ~", "file:///tmp/x", "https://x/../y z"):
            with self.assertRaises(plugins.PluginError):
                plugins.add(url, enable=False)


class Marketplace(unittest.TestCase):
    def test_install_command(self):
        p = {"installCommand": "omarchy pkg aur add ai-usagebar-bin && omarchy plugin add https://github.com/a/b.git --enable"}
        self.assertEqual(plugins.install_url(p), "https://github.com/a/b.git")
        self.assertEqual(plugins.install_extra(p), ["omarchy pkg aur add ai-usagebar-bin"])
        self.assertIsNone(plugins.install_url({"installCommand": "", "repo": "javascript:alert(1)"}))
        self.assertEqual(plugins.install_url({"repo": "https://github.com/c/d"}), "https://github.com/c/d")

    def test_plasma_notes(self):
        self.assertIn("Hyprland only", plugins.plasma_note({"kind": "Bar"}))
        self.assertIn("Hyprland", plugins.plasma_note({"kind": "Bar widget", "tags": "['hyprland']"}))
        self.assertEqual(plugins.plasma_note({"kind": "Bar widget", "tags": "['ai']"}), "")


class SlotHelper(unittest.TestCase):
    def run_slot(self, *args, home, run):
        env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(run))
        return subprocess.run([sys.executable, "-IS", str(SLOT), *args], env=env, capture_output=True, text=True,
                              timeout=20)

    def test_set_unset_and_stale_items(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as r:
            self.assertEqual(self.run_slot("set", "a.w", "DP-3", "top", "36", "1650", home=h, run=r).returncode, 0)
            f = Path(r) / "aiws" / "omarchy-slots.json"
            d = json.loads(f.read_text())
            self.assertEqual(d["screens"], {"DP-3": {"edge": "top", "thickness": 36}})
            self.assertEqual(d["slots"], {"DP-3": {"a.w": 1650}})
            d["seen"]["DP-3/a.w"] = time.time() - 600          # a panel gone without a word
            d["slots"]["DP-3"]["a.w"] = 1650
            f.write_text(json.dumps(d))
            self.run_slot("set", "b.w", "DP-1", "bottom", "40", "10", home=h, run=r)
            d = json.loads(f.read_text())
            self.assertEqual(d["slots"], {"DP-1": {"b.w": 10}})
            self.assertEqual(list(d["screens"]), ["DP-1"])
            self.run_slot("unset", "b.w", "DP-1", home=h, run=r)
            self.assertEqual(json.loads(f.read_text())["slots"], {})
            self.assertEqual(self.run_slot("set", "a", "DP-3", "middle", "1", "1", home=h, run=r).returncode, 2)

    def test_wait_answers_with_the_length(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as r:
            (Path(r) / "aiws").mkdir()
            (Path(r) / "aiws" / "omarchy-bar.json").write_text(json.dumps({"DP-3": {"a.w": 307}}))
            out = self.run_slot("wait", "DP-3", "a.w", "0", home=h, run=r)
            self.assertEqual(out.stdout.strip(), "307")

    def test_list_for_the_items_settings(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as r:
            base = Path(h) / ".config" / "omarchy" / "plugins"
            for pid, kinds, bw in (("a.w", ["bar-widget"], {"displayName": "Widget A"}), ("b.s", ["service"], {}),
                                   ("c.bar", ["bar", "bar-widget"], {}), ("d.x", ["bar-widget", "service"], {})):
                (base / pid).mkdir(parents=True)
                (base / pid / "manifest.json").write_text(json.dumps({"id": pid, "name": pid.upper(), "kinds": kinds,
                                                                      "barWidget": bw}))
            out = json.loads(self.run_slot("list", home=h, run=r).stdout)
            self.assertEqual(out, [{"id": "a.w", "name": "Widget A"}, {"id": "d.x", "name": "D.X"}])

    def test_a_panel_on_another_edge_moves_the_bar(self):
        with tempfile.TemporaryDirectory() as h, tempfile.TemporaryDirectory() as r:
            cfg = Path(h) / ".config" / "omarchy" / "shell-plasma.json"
            cfg.parent.mkdir(parents=True)
            cfg.write_text(json.dumps({"version": 1, "bar": {"position": "top", "layout": {"left": [{"id": "a.w"}]}}}))
            fake = Path(h) / "bin"
            fake.mkdir()
            (fake / "systemctl").write_text("#!/bin/sh\necho \"$@\" >> \"$HOME/systemctl.log\"\n")
            (fake / "systemctl").chmod(0o755)
            env = dict(os.environ, HOME=h, XDG_RUNTIME_DIR=r, PATH=f"{fake}:{os.environ['PATH']}")
            subprocess.run([sys.executable, "-IS", str(SLOT), "set", "a.w", "DP-3", "bottom", "36", "5"], env=env,
                           check=True, timeout=20)
            self.assertEqual(json.loads(cfg.read_text())["bar"]["position"], "bottom")
            self.assertIn("restart --no-block aiws-plugins.service", (Path(h) / "systemctl.log").read_text())


class Pieces(unittest.TestCase):
    def test_bar_item_is_shown_by_the_panel(self):
        d = ROOT / "data/plasma/plasmoids/org.opensuse.aiws.plugin"
        self.assertEqual(json.loads((d / "metadata.json").read_text())["KPlugin"]["Id"], plugins.APPLET)
        qml = (d / "contents/ui/main.qml").read_text()
        # a compact representation alone is never shown on the panel (it stayed empty)
        self.assertIn("preferredRepresentation: fullRepresentation", qml)
        self.assertNotIn("compactRepresentation:", qml)
        self.assertIn(plugins.SLOT_HELPER, qml)
        self.assertIn('name="pluginId"', (d / "contents/config/main.xml").read_text())
        # added from Plasma's widget list: it asks which plugin, and turns that one on (no second item)
        self.assertIn("PICK A PLUGIN", qml)
        self.assertIn('internalAction("configure")', qml)
        self.assertIn("plugins on \" + q(root.pluginId) + \" --no-bar", qml)
        self.assertIn("configGeneral.qml", (d / "contents/config/config.qml").read_text())
        self.assertIn("aiws-plugin-slot list", (d / "contents/ui/configGeneral.qml").read_text())

    def test_glass_never_blurs_the_hosted_bar(self):
        self.assertIn("quickshell", (ROOT / "src/aiws/glass.py").read_text().split('"WindowClasses"', 1)[1][:200])
        self.assertIn("keep_unblurred()", (ROOT / "src/aiws/plugins.py").read_text().split("def host()", 1)[1])

    def test_packaged(self):
        spec = (ROOT / "packaging/aiws.spec").read_text()
        for want in ("org.opensuse.aiws.plugin", "aiws-plugin-slot", "Recommends:     ai-usagebar"):
            self.assertIn(want, spec)
        self.assertTrue((ROOT / "system/systemd/user/aiws-plugins.service").exists())
        self.assertIn("build-ai-usagebar.sh", (ROOT / "iso/publish-repo.sh").read_text())
        lock = (ROOT / "packaging/ai-usagebar.lock").read_text()
        self.assertIn("signing_key=AE42EF5D73DD92E248815C95B65CCCAF64A99438", lock)


if __name__ == "__main__":
    unittest.main()

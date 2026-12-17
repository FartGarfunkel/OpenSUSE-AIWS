"""Updates riding along with zypper: the libzypp commit plugin (debounce, first-boot
skip, no PAM login session per transaction) and the stamp aiws update leaves for it.
No root, nothing started: subprocess is mocked.

Run: python3 -m pytest tests/  (or python3 tests/test_update.py)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import importlib.machinery
import importlib.util
import json
import os
import pwd
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import paths, update  # noqa: E402


def load_plugin():
    path = str(ROOT / "system" / "zypp" / "aiws-commit-plugin")
    loader = importlib.machinery.SourceFileLoader("aiws_commit_plugin", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


plugin = load_plugin()


class PluginHost(unittest.TestCase):
    """Omarchy's shell hosting plugins on the Plasma bar is restarted after its packages change
    (hosted, it ignores its own files changing: a reload halfway through an update left the
    bar empty)."""

    def test_touched(self):
        step = lambda n, stage="ok": {"type": "+", "stage": stage, "solvable": {"n": n}}
        self.assertTrue(plugin.touched(json.dumps({"TransactionStepList": [step("x"), step("aiws-omarchy")]}),
                                       plugin.PLUGIN_HOST_PACKAGES))
        self.assertTrue(plugin.touched(json.dumps({"TransactionStepList": [step("noctalia-qs")]}),
                                       plugin.PLUGIN_HOST_PACKAGES))
        self.assertFalse(plugin.touched(json.dumps({"TransactionStepList": [step("aiws-omarchy", "todo")]}),
                                        plugin.PLUGIN_HOST_PACKAGES))
        self.assertFalse(plugin.touched(json.dumps({"TransactionStepList": [step("aiws")]}),
                                        plugin.PLUGIN_HOST_PACKAGES))
        self.assertTrue(plugin.touched('not json, but "aiws-omarchy" is in it', plugin.PLUGIN_HOST_PACKAGES))

    def test_restarts_only_a_running_host(self):
        pw = mock.Mock(pw_uid=1000, pw_gid=1000, pw_dir="/home/x", pw_name="x")
        body = json.dumps({"TransactionStepList": [{"stage": "ok", "solvable": {"n": "aiws-omarchy"}}]})
        with mock.patch.object(plugin, "in_chroot_or_installer", return_value=False), \
                mock.patch.object(plugin, "users", return_value=[pw]), \
                mock.patch.object(plugin.subprocess, "run") as run:
            plugin.plugins_restart(body)
        cmd = run.call_args[0][0]
        self.assertEqual(cmd[-5:], ["/usr/bin/systemctl", "--user", "try-restart", "--no-block", "aiws-plugins.service"])
        self.assertEqual(cmd[0], "/usr/bin/setpriv")               # as the user, no PAM session
        with mock.patch.object(plugin, "in_chroot_or_installer", return_value=False), \
                mock.patch.object(plugin, "users", return_value=[pw]), \
                mock.patch.object(plugin.subprocess, "run") as run:
            plugin.plugins_restart(json.dumps({"TransactionStepList": [{"stage": "ok", "solvable": {"n": "vim"}}]}))
        run.assert_not_called()


class Changed(unittest.TestCase):
    def test_real_change(self):
        body = json.dumps({"TransactionStepList": [{"type": "+", "stage": "ok", "solvable": {"n": "x"}}]})
        self.assertTrue(plugin.changed(body))

    def test_nothing_done(self):
        self.assertFalse(plugin.changed(json.dumps({"TransactionStepList": []})))
        failed = [{"type": "+", "stage": "err"}, {"type": "-", "stage": "todo"}]
        self.assertFalse(plugin.changed(json.dumps({"TransactionStepList": failed})))

    def test_unknown_body_counts_as_change(self):
        self.assertTrue(plugin.changed("not json"))
        self.assertTrue(plugin.changed(json.dumps({})))
        self.assertTrue(plugin.changed(json.dumps([1, 2])))


class Trigger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.home = d / "home"
        self.home.mkdir()
        self.run_user = d / "run"
        (self.run_user / "1000").mkdir(parents=True)
        (self.run_user / "1000" / "bus").touch()
        self.pw = pwd.struct_passwd(("alice", "x", 1000, 1000, "", str(self.home), "/bin/bash"))
        self.calls = []
        self.firstboot = "inactive"

        def fake_run(cmd, **kw):
            self.calls.append((cmd, kw))
            out = ""
            if cmd[:1] == ["loginctl"]:
                out = "1000 alice no active\n0 root no active\n"
            elif cmd[:2] == ["systemctl", "is-active"]:
                out = self.firstboot + "\n"
            return mock.Mock(stdout=out, returncode=0)

        self.patches = [
            mock.patch.object(plugin, "RUN_USER", str(self.run_user)),
            mock.patch.object(plugin, "in_chroot_or_installer", return_value=False),
            mock.patch.object(plugin.subprocess, "run", side_effect=fake_run),
            mock.patch.object(plugin.pwd, "getpwuid", side_effect=lambda uid: self.pw),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def queued(self):
        return [c for c in self.calls if "systemd-run" in " ".join(c[0])]

    def stamp(self, age):
        f = self.home / plugin.STAMP
        f.parent.mkdir(parents=True, exist_ok=True)
        f.touch()
        t = time.time() - age
        os.utime(f, (t, t))

    def test_queues_as_the_user_without_a_login_session(self):
        plugin.trigger()
        q = self.queued()
        self.assertEqual(len(q), 1)
        cmd, kw = q[0]
        self.assertEqual(cmd[:5], ["/usr/bin/setpriv", "--reuid=1000", "--regid=1000", "--init-groups", "--"])
        self.assertNotIn("--machine", " ".join(cmd))
        self.assertIn(f"--unit={plugin.COALESCE}", cmd)
        self.assertIn(f"--on-active={plugin.DELAY}", cmd)
        self.assertEqual(cmd[-4:], ["/usr/bin/systemctl", "--user", "start", plugin.UNIT])
        env = kw["env"]
        self.assertEqual(env["XDG_RUNTIME_DIR"], f"{self.run_user}/1000")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], f"unix:path={self.run_user}/1000/bus")
        self.assertEqual(env["HOME"], str(self.home))

    def test_debounced_after_a_recent_update(self):
        self.stamp(3600)
        plugin.trigger()
        self.assertEqual(self.queued(), [])
        self.calls.clear()
        self.stamp(plugin.DEBOUNCE + 60)
        plugin.trigger()
        self.assertEqual(len(self.queued()), 1)

    def test_skipped_during_first_boot_installs(self):
        for state in ("active", "activating"):
            self.firstboot = state
            self.calls.clear()
            plugin.trigger()
            self.assertEqual(self.queued(), [])
            self.assertFalse(any(c[0][:1] == ["loginctl"] for c in self.calls))

    def test_no_session_bus_no_call(self):
        (self.run_user / "1000" / "bus").unlink()
        plugin.trigger()
        self.assertEqual(self.queued(), [])

    def test_setting_off(self):
        cfg = self.home / ".config" / "aiws"
        cfg.mkdir(parents=True)
        (cfg / "settings.json").write_text(json.dumps({"updates": {"agents_on_zypper": False}}))
        plugin.trigger()
        self.assertEqual(self.queued(), [])

    def test_stamp_name_matches_update(self):
        self.assertEqual(plugin.STAMP, f".local/state/aiws/{update.AGENTS_STAMP}")


class Stamp(unittest.TestCase):
    """aiws update stamps before its own zypper dup, so that run's transactions
    do not queue a second agents update."""

    def test_stamped_before_the_system_part(self):
        with tempfile.TemporaryDirectory() as d:
            seen = []

            def fake_system(yes):
                seen.append((Path(d) / update.AGENTS_STAMP).exists())
                return 0

            gets = {"apps.auto_update": False, "agents.auto_update": True}
            with mock.patch.object(paths, "STATE", Path(d)), \
                    mock.patch.object(paths, "UPDATE_LOG", Path(d) / "update.log"), \
                    mock.patch.object(update.settings, "load", return_value={"updates": {"flatpak": False, "notify": False}}), \
                    mock.patch.object(update.settings, "get", side_effect=lambda k, default=None: gets.get(k, default)), \
                    mock.patch.object(update, "system", side_effect=fake_system), \
                    mock.patch.object(update, "better_blur", return_value=0), \
                    mock.patch.object(update, "retro_effect", return_value=0), \
                    mock.patch.object(update, "strata", return_value=0), \
                    mock.patch.object(update.agents, "preinstall_pending"), \
                    mock.patch.object(update.agents, "update", return_value=0), \
                    mock.patch.object(update.agents, "link_instructions"), \
                    mock.patch.object(update.agents, "link_skills"), \
                    mock.patch("aiws.status.write_updates"), \
                    mock.patch.object(update.util, "say"):
                self.assertEqual(update.run(do_system=True, do_agents=True, yes=True), 0)
            self.assertEqual(seen, [True])

    def test_system_only_leaves_no_stamp(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(paths, "STATE", Path(d)), \
                    mock.patch.object(paths, "UPDATE_LOG", Path(d) / "update.log"), \
                    mock.patch.object(update.settings, "load", return_value={"updates": {"flatpak": False, "notify": False}}), \
                    mock.patch.object(update.settings, "get", return_value=False), \
                    mock.patch.object(update, "system", return_value=0), \
                    mock.patch.object(update, "better_blur", return_value=0), \
                    mock.patch.object(update, "retro_effect", return_value=0), \
                    mock.patch("aiws.status.write_updates"), \
                    mock.patch.object(update.util, "say"):
                update.run(do_system=True, do_agents=False, yes=True)
            self.assertFalse((Path(d) / update.AGENTS_STAMP).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)

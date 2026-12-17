"""Boot health + automatic rollback logic of AIWS Core (no root, all mocked).

Run: python3 -m pytest tests/  (or python3 tests/test_core_boot.py)
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from aiws import core  # noqa: E402


class BootLogic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = [
            mock.patch.object(core, "STATE_DIR", d),
            mock.patch.object(core, "BOOT", d / "boot.json"),
            mock.patch.object(core, "EVENTS", d / "events.jsonl"),
            mock.patch.object(core, "booted_readonly_snapshot", return_value=False),
        ]
        for p in self.patches:
            p.start()
        self.calls = []
        self.snapshot = 10
        self.updated = True

        def fake_sh(*cmd, timeout=0):
            self.calls.append(cmd)
            if cmd[:2] == ("systemctl", "is-active"):
                return (0, "active") if self.healthy else (3, "failed")
            if cmd[:2] == ("systemctl", "cat"):
                return 0, ""
            if "rollback" in cmd:
                return 0, ""
            return 0, ""
        self.healthy = True
        self.patches += [mock.patch.object(core, "sh", side_effect=fake_sh),
                         mock.patch.object(core, "current_snapshot", side_effect=lambda: self.snapshot),
                         mock.patch.object(core, "updates_since", side_effect=lambda s: self.updated)]
        for p in self.patches[-3:]:
            p.start()
        self.cfg = dict(core.DEFAULTS)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def boot(self, healthy=True):
        self.healthy = healthy
        core.boot_start(self.cfg)
        if healthy:
            core.boot_ok(self.cfg)

    def state(self):
        return json.loads(core.BOOT.read_text())

    def rollbacks(self):
        return [c for c in self.calls if "rollback" in c]

    def test_first_boot_ever(self):
        core.boot_start(self.cfg)          # used to KeyError on 'failed_boots'
        self.assertEqual(self.state()["failed_boots"], 0)

    def test_first_boot_without_snapshots(self):
        self.snapshot = None               # live media / non-btrfs
        self.boot(healthy=False)
        self.boot(healthy=False)
        self.boot(healthy=False)
        self.assertEqual(self.rollbacks(), [])

    def test_good_boot_marks_known_good(self):
        self.boot()
        self.assertEqual(self.state()["known_good"], 10)
        self.assertEqual(self.state()["failed_boots"], 0)

    def test_two_failed_boots_after_update_roll_back(self):
        self.boot()                        # snapshot 10 works
        self.snapshot = 12                 # update -> new default snapshot
        self.boot(healthy=False)           # boot 1 fails
        self.boot(healthy=False)           # boot 2 fails
        self.assertEqual(self.rollbacks(), [])
        core.boot_start(self.cfg)          # boot 3 start: 2 failures counted -> rollback
        self.assertEqual(len(self.rollbacks()), 1)
        self.assertIn("10", self.rollbacks()[0])

    def test_one_failed_boot_does_not_roll_back(self):
        self.boot()
        self.snapshot = 12
        self.boot(healthy=False)
        core.boot_start(self.cfg)
        self.assertEqual(self.rollbacks(), [])

    def test_no_rollback_without_an_update(self):
        self.boot()
        self.snapshot = 12
        self.updated = False               # failures not caused by a package update
        for _ in range(3):
            self.boot(healthy=False)
        self.assertEqual(self.rollbacks(), [])

    def test_disabled(self):
        self.cfg["auto_rollback"] = False
        self.boot()
        self.snapshot = 12
        for _ in range(3):
            self.boot(healthy=False)
        self.assertEqual(self.rollbacks(), [])

    def test_readonly_snapshot_never_acts(self):
        self.boot()
        self.snapshot = 12
        with mock.patch.object(core, "booted_readonly_snapshot", return_value=True):
            for _ in range(3):
                self.boot(healthy=False)
        self.assertEqual(self.rollbacks(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)

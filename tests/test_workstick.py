"""aiws work: restoring the AIWS work from an install stick (iso/write-stick.sh --work). No root."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("AIWS_HOME", str(ROOT))
from aiws import workstick  # noqa: E402


class Find(unittest.TestCase):
    def test_finds_mounted_partition_with_manifest(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "aiws-work.json").write_text("{}")
            tree = {"blockdevices": [{"name": "/dev/sdb", "label": None, "children": [
                {"name": "/dev/sdb1", "label": "EFIBOOT", "mountpoint": None},
                {"name": "/dev/sdb3", "label": "AIWS-WORK", "mountpoint": t}]}]}
            with mock.patch.object(workstick, "_run", lambda cmd, timeout=60: (0, json.dumps(tree))):
                self.assertEqual(workstick.find(), {"dev": "/dev/sdb3", "mount": t})

    def test_no_stick(self):
        tree = {"blockdevices": [{"name": "/dev/sda", "label": None}]}
        with mock.patch.object(workstick, "_run", lambda cmd, timeout=60: (0, json.dumps(tree))):
            self.assertIsNone(workstick.find())


class Restore(unittest.TestCase):
    def test_restore_once_never_over_existing(self):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            stick, home = t / "stick", t / "home"
            (stick / "OpenSUSE-AIWS" / ".git").mkdir(parents=True)
            (stick / "OpenSUSE-AIWS" / "README.md").write_text("aiws")
            (stick / "build-cache" / "extra-rpms").mkdir(parents=True)
            (stick / "build-cache" / "extra-rpms" / "x.rpm").write_text("rpm")
            (stick / "keys").mkdir()
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as tar:
                data = b"key"
                ti = tarfile.TarInfo("./private-keys-v1.d")
                ti.type = tarfile.DIRTYPE
                tar.addfile(ti)
                ti = tarfile.TarInfo("./pubring.kbx")
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))
            (stick / "keys" / "aiws-build-gnupg.tar.gz").write_bytes(buf.getvalue())
            (stick / "aiws-work.json").write_text(json.dumps({"project": "OpenSUSE-AIWS",
                                                              "dest": "Documents/AI Projects/OpenSUSE-AIWS"}))
            home.mkdir()
            env = {"XDG_CACHE_HOME": str(home / ".cache")}
            with mock.patch.object(workstick, "find", lambda: {"dev": "/dev/sdb3", "mount": str(stick)}), \
                    mock.patch.object(workstick.paths, "USER_HOME", home), \
                    mock.patch.object(workstick, "DONE", home / "done"), \
                    mock.patch.object(workstick.util, "privileged", lambda *a, **k: 0), \
                    mock.patch.object(workstick.util, "notify", lambda *a, **k: None), \
                    mock.patch.dict(os.environ, env):
                os.environ.pop("AIWS_GNUPGHOME", None)
                workstick.restore(auto=True)
                dest = home / "Documents" / "AI Projects" / "OpenSUSE-AIWS"
                self.assertEqual((dest / "README.md").read_text(), "aiws")
                self.assertTrue((home / ".cache" / "aiws-build" / "extra-rpms" / "x.rpm").exists())
                key = home / ".local/share/aiws-build/gnupg"
                self.assertTrue((key / "pubring.kbx").exists())
                self.assertEqual(key.stat().st_mode & 0o777, 0o700)
                self.assertTrue((home / "done").exists())
                (dest / "README.md").write_text("mine")              # a second restore leaves it
                workstick.restore(auto=True)
                self.assertEqual((dest / "README.md").read_text(), "mine")



class WriteStick(unittest.TestCase):
    def test_copy_to_the_stick_never_fills_the_whole_dirty_page_pool(self):
        # a multi-GB buffered copy to a slow stick stalled every program writing to disk
        # (OpenCode's service missed its health check): the stick's share is capped, and
        # restored on exit, before the first copy
        s = (ROOT / "iso" / "write-stick.sh").read_text()
        cap = s.index('tee "$BDI/max_bytes"')
        self.assertIn('tee "$BDI/strict_limit"', s[:cap])
        self.assertLess(cap, s.index('rsync -a --exclude'))
        trap = s[s.index("trap 'bdi_restore;"):]
        self.assertLess(s.index("trap 'bdi_restore;"), s.index('rsync -a --exclude'))
        self.assertIn('tee "$BDI/max_ratio"', s[s.index("bdi_restore() {"):])
        self.assertIn("umount", trap.splitlines()[0])

if __name__ == "__main__":
    unittest.main()

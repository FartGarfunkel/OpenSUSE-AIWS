"""AIWS Core's GPU guard: a program that keeps hanging the GPU is stopped (no root, all mocked).

Lines are the real kernel messages from December 13, 2026 (RX 6950 XT, 18 hangs, failed reset).
Run: python3 -m pytest tests/  (or python3 tests/test_core_gpu.py)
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

HANG = "amdgpu 0000:03:00.0:  Process {name} pid {pid} thread kosmos:cs0 pid {pid}"
TIMEOUT = "amdgpu 0000:03:00.0: ring gfx_0.0.0 timeout, signaled seq=49126058, emitted seq=49126061"


class GpuGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.patches = [mock.patch.object(core, "STATE_DIR", d), mock.patch.object(core, "EVENTS", d / "events.jsonl")]
        for p in self.patches:
            p.start()
        self.events = d / "events.jsonl"
        self.g = core.GpuGuard()
        self.lines: list[str] = []
        self.g._kernel_lines = lambda: self.lines
        self.g._exe_name = lambda pid, fallback: "kosmos" if fallback in ("main", "kosmos") else fallback
        self.running = {"kosmos": [111, 222]}
        self.g._procs = lambda name: list(self.running.get(name, []))
        self.killed = []
        self.kill = mock.patch.object(core.os, "kill", side_effect=lambda p, s: self.killed.append(p))
        self.kill.start()
        self.c = dict(core.DEFAULTS)

    def tearDown(self):
        self.kill.stop()
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def evs(self):
        return [json.loads(x) for x in self.events.read_text().splitlines()] if self.events.exists() else []

    def feed(self, *lines):
        self.lines = list(lines)
        st = self.g.tick(self.c)
        self.lines = []
        return st

    def test_first_hang_warns_only(self):
        self.feed(TIMEOUT, HANG.format(name="kosmos", pid=111))
        self.assertEqual(self.killed, [])
        self.assertEqual([e["level"] for e in self.evs()], ["warn"])

    def test_second_hang_stops_and_blocks(self):
        self.feed(HANG.format(name="kosmos", pid=111))
        # the kernel names the process by its main thread ("main") but it is the same program
        st = self.feed(HANG.format(name="main", pid=222))
        self.assertEqual(sorted(self.killed), [111, 222])
        self.assertEqual(st["gpu_blocked"], ["kosmos"])
        self.assertEqual(self.evs()[-1]["level"], "error")
        # relaunched while blocked: stopped on sight
        self.running["kosmos"] = [333]
        self.feed()
        self.assertIn(333, self.killed)

    def test_block_ends(self):
        self.feed(HANG.format(name="kosmos", pid=111))
        self.feed(HANG.format(name="kosmos", pid=111))
        self.g.blocked["kosmos"] = 0          # time is up
        self.running["kosmos"] = [444]
        st = self.feed()
        self.assertEqual(st["gpu_blocked"], [])
        self.assertNotIn(444, self.killed)

    def test_desktop_never_stopped(self):
        self.running["kwin_wayland"] = [5]
        for _ in range(3):
            self.feed(HANG.format(name="kwin_wayland", pid=5))
        self.assertEqual(self.killed, [])

    def test_failed_reset_reported_once(self):
        self.feed("amdgpu 0000:03:00.0: GPU reset end with ret = -62",
                  "amdgpu 0000:03:00.0: GPU Recovery Failed: -62")
        self.assertEqual([e["level"] for e in self.evs()], ["error"])

    def test_off_switch(self):
        self.c["gpu_guard"] = False
        self.feed(HANG.format(name="kosmos", pid=111), HANG.format(name="kosmos", pid=111))
        self.assertEqual(self.killed, [])


if __name__ == "__main__":
    unittest.main()

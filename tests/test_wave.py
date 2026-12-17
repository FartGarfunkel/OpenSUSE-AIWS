"""Wave Terminal with AIWS (src/aiws/wave.py).

- waveai.json: one "aiws-" mode per local model, the user's own modes kept, stale ones gone
- termthemes.json gets the palette; settings.json term:theme only when the user has none
- a file that is not JSON is never touched
- outside Wave (no wsh / no Wave terminal) AIWS keeps using kitty/tmux
"""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
_T = tempfile.mkdtemp()
for _v in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
    os.environ[_v] = os.path.join(aiws_test_env.ROOT, _v.lower())

from aiws import theme, wave  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = pathlib.Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.cfg)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.d = self.cfg / "waveterm"
        self.d.mkdir()                                   # Wave has been run once

    def read(self, name):
        return json.loads((self.d / name).read_text())


class AiModes(Base):
    def test_modes_merge(self):
        (self.d / "waveai.json").write_text(json.dumps({"my-openrouter": {"ai:provider": "openrouter"},
                                                         "aiws-old-model": {"ai:model": "old"}}))
        self.assertTrue(wave.sync_ai_modes(["qwen3:8b", "nomic-embed-text:latest"]))
        d = self.read("waveai.json")
        self.assertIn("my-openrouter", d)
        self.assertNotIn("aiws-old-model", d)
        self.assertNotIn("aiws-nomic-embed-text-latest", d)          # embeddings can't chat
        m = d["aiws-qwen3-8b"]
        self.assertEqual(m["ai:model"], "qwen3:8b")
        self.assertEqual(m["ai:endpoint"], "http://localhost:11434/v1/chat/completions")
        self.assertEqual(m["ai:apitype"], "openai-chat")
        self.assertEqual(wave.sync_ai_modes(["qwen3:8b"]), [])          # unchanged: no rewrite

    def test_not_json_untouched(self):
        (self.d / "waveai.json").write_text("{ broken")
        self.assertEqual(wave.sync_ai_modes(["qwen3:8b"]), [])
        self.assertEqual((self.d / "waveai.json").read_text(), "{ broken")

    def test_no_wave_no_files(self):
        self.d.rmdir()
        with mock.patch.object(wave.shutil, "which", return_value=None), \
                mock.patch.object(wave.Path, "exists", return_value=False):
            self.assertEqual(wave.sync_ai_modes(["qwen3:8b"]), [])
        self.assertFalse(self.d.exists())


class Theme(Base):
    def test_theme_and_default_once(self):
        p = theme.palette("omarchy-nord")
        self.assertTrue(wave.apply_theme(p))
        t = self.read("termthemes.json")["aiws"]
        self.assertEqual(t["red"], p["ansi"]["red"])
        self.assertTrue(t["background"].startswith(p["terminal"]["background"]))
        self.assertEqual(self.read("settings.json")["term:theme"], "aiws")
        (self.d / "settings.json").write_text(json.dumps({"term:theme": "dracula"}))
        wave.apply_theme(theme.palette("aiws-geeko"))
        self.assertEqual(self.read("settings.json")["term:theme"], "dracula")      # the user's choice
        self.assertEqual(self.read("termthemes.json")["aiws"]["green"], theme.palette("aiws-geeko")["ansi"]["green"])


class Inside(unittest.TestCase):
    def test_outside_wave(self):
        with mock.patch.dict(os.environ, {"TERM_PROGRAM": "kitty"}, clear=False):
            os.environ.pop("WAVETERM_BLOCKID", None)
            self.assertFalse(wave.inside())

    def test_inside_needs_wsh(self):
        with mock.patch.dict(os.environ, {"TERM_PROGRAM": "waveterm"}), \
                mock.patch.object(wave.shutil, "which", return_value=None):
            self.assertFalse(wave.inside())


if __name__ == "__main__":
    unittest.main()

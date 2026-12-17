"""The start-menu emblem as terminal art: shipped data matches, lines line up."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from aiws import termlogo  # noqa: E402


class TermLogoTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "data/branding" / termlogo.JSON).read_text())

    def test_all_sizes_shipped(self):
        for n in termlogo.SIZES:
            grid = self.data[str(n)]
            self.assertEqual(len(grid[0]), n)
            self.assertEqual(len(grid) % 2, 0)
            self.assertTrue(any(c for row in grid for c in row), "emblem is not empty")

    def test_rendered_lines_have_equal_visible_width(self):
        for n in termlogo.SIZES:
            lines = termlogo.render(self.data[str(n)])
            widths = {len(re.sub(r"\033\[[0-9;]*m", "", ln)) for ln in lines}
            self.assertEqual(widths, {n})

    def test_picks_biggest_that_fits_and_needs_truecolor(self):
        os.environ["COLORTERM"] = "truecolor"
        self.assertEqual(termlogo.logo(28)[1], 26)
        self.assertEqual(termlogo.logo(100)[1], 30)
        self.assertIsNone(termlogo.logo(10))
        os.environ["COLORTERM"] = ""
        os.environ["TERM"] = "xterm"
        os.environ.pop("KONSOLE_VERSION", None)
        self.assertIsNone(termlogo.logo(100))


if __name__ == "__main__":
    unittest.main()

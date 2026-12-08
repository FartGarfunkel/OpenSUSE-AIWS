"""Glass colour scheme: only the title bar colours turn translucent."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from aiws import glass  # noqa: E402

BASE = """[ColorEffects:Disabled]
Color=56,56,56

[Colors:Header]
BackgroundAlternate=32,35,38
BackgroundNormal=41,44,48
ForegroundNormal=252,252,252

[Colors:Header][Inactive]
BackgroundAlternate=41,44,48
BackgroundNormal=32,35,38

[Colors:Window]
BackgroundNormal=32,35,38

[General]
ColorScheme=BreezeDark
Name=Breeze Dark

[WM]
activeBackground=39,44,49
activeForeground=252,252,252
inactiveBackground=32,36,40
"""


class GlassSchemeTest(unittest.TestCase):
    def setUp(self):
        self.out = glass.glass_scheme(BASE, 0.75)

    def test_title_bars_translucent(self):
        self.assertIn("[Colors:Header]\nBackgroundAlternate=32,35,38,191\nBackgroundNormal=41,44,48,191", self.out)
        self.assertIn("[Colors:Header][Inactive]\nBackgroundAlternate=41,44,48,191\nBackgroundNormal=32,35,38,191",
                      self.out)
        self.assertIn("activeBackground=39,44,49,191", self.out)
        self.assertIn("inactiveBackground=32,36,40,191", self.out)

    def test_content_and_text_stay_solid(self):
        self.assertIn("[Colors:Window]\nBackgroundNormal=32,35,38\n", self.out)
        self.assertIn("ForegroundNormal=252,252,252\n", self.out)
        self.assertIn("activeForeground=252,252,252\n", self.out)

    def test_named_as_its_own_scheme(self):
        self.assertIn("ColorScheme=AIWSGlass", self.out)
        self.assertIn("Name=AIWS Glass", self.out)

    def test_idempotent_alpha(self):
        again = glass.glass_scheme(self.out, 0.5)
        self.assertIn("BackgroundNormal=41,44,48,128", again)
        self.assertNotIn(",191,", again)


if __name__ == "__main__":
    unittest.main()

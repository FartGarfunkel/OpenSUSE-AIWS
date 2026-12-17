"""Glass colour scheme: only the title bar colours turn translucent."""
import aiws_test_env  # noqa: E402,F401  - temp XDG folders; must come before any aiws import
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


class GlassKeysTest(unittest.TestCase):
    def test_frost_uses_better_blur_and_spares_the_desk(self):
        keys = {(f, "/".join(g), k): v for f, g, k, v in glass.kde_keys(True)}
        self.assertEqual(keys[("kwinrc", "Plugins", "blurEnabled")], "false")
        self.assertEqual(keys[("kwinrc", "Plugins", "better_blur_dxEnabled")], "true")
        self.assertEqual(keys[("kwinrc", "Effect-better-blur-dx", "BlurNonMatching")], "true")
        self.assertIn("aiws-desktop-shell", keys[("kwinrc", "Effect-better-blur-dx", "WindowClasses")])
        self.assertEqual(keys[("kwinrc", "Plugins", "aiws-glassEnabled")], "true")

    def test_without_better_blur_the_stock_blur_stays(self):
        keys = {(f, "/".join(g), k): v for f, g, k, v in glass.kde_keys(False)}
        self.assertEqual(keys[("kwinrc", "Plugins", "blurEnabled")], "true")
        self.assertNotIn(("kwinrc", "Plugins", "better_blur_dxEnabled"), keys)

    def test_glass_script_keeps_fullscreen_media_and_desk_solid(self):
        js = (Path(__file__).resolve().parent.parent / "data/kwin/aiws-glass/contents/code/main.js").read_text()
        self.assertIn("w.fullScreen", js)
        for cls in ("aiws-desktop-shell", "vlc", "obs", "blender"):
            self.assertIn(f'"{cls}"', js)
        # Steam's games stay solid; the Steam client is see-through like any app
        self.assertIn('cls.startsWith("steam_app_")', js)
        self.assertNotIn('"steam",', js)


if __name__ == "__main__":
    unittest.main()

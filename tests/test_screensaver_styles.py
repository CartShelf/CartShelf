"""PC screensaver styles (owner, 2026-11-25): the lamp and the slideshow. Posters went to the desk editor instead; a config saved
while they were a style reads as the lamp."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import screensaver as ss  # noqa: E402


class StylesTests(unittest.TestCase):
    def test_lamp_and_slideshow_only(self):
        self.assertEqual([k for k, _ in ss.STYLES], ["lamp", "art"])

    def test_a_saved_posters_style_is_the_lamp(self):
        cfg = SimpleNamespace(profile="pc", screensaver_style="posters", screensaver_minutes=5)
        self.assertEqual(ss.style_of(cfg), "lamp")
        self.assertEqual(ss.from_config(cfg, art=[ss.Art("/a.png")]).mode, ss.DIM)


if __name__ == "__main__":
    unittest.main()

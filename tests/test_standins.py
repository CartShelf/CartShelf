"""Stand-in carts are drawn once, kept across ArtCache.clear() and cached on disk (2026-11-22: the
RG SP's Systems page had 56-114 ms frames redrawing them after every game)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art  # noqa: E402


class StandinTests(unittest.TestCase):
    def setUp(self):
        pygame.display.init()
        pygame.display.set_mode((720, 480))
        pygame.font.init()
        art.reset_fonts()
        art._standins.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "standins"

    def tearDown(self):
        art._standins.clear()
        pygame.quit()
        self.tmp.cleanup()

    def test_drawn_once_kept_across_clear_and_plain(self):
        with mock.patch.object(art, "render_media", wraps=art.render_media) as draw:
            a = art.standin("gba", "GBA", cache_dir=self.dir)
            cache = art.ArtCache(cache_dir=Path(self.tmp.name) / "labels")
            cache.placeholder_base("gba", "GBA")
            cache.clear()                                  # before a game
            self.assertFalse("gba" in cache.placeholders)
            cache.placeholder_base("gba", "GBA")
            self.assertEqual(draw.call_count, 1)           # never drawn again
        self.assertIs(cache.placeholders["gba"], a)
        self.assertTrue(a.get_flags() & pygame.SRCALPHA)   # a plain copy, not a screen-format one
        self.assertEqual(len(list(self.dir.glob("gba-GBA-*.rsc"))), 1)

    def test_a_fresh_start_loads_it_from_disk(self):
        art.standin("snes", "SNES", cache_dir=self.dir)
        art._standins.clear()                              # as if CartShelf restarted
        with mock.patch.object(art, "render_media", side_effect=AssertionError("drawn again")):
            b = art.standin("snes", "SNES", cache_dir=self.dir)
        self.assertGreater(b.get_width(), 10)

    def test_other_cart_pictures_or_version_mean_a_new_drawing(self):
        art.standin("gba", "GBA", cache_dir=self.dir)
        key1 = art._standin_key("gba", "GBA", art.BASE_H)
        with mock.patch.object(art, "STANDIN_VERSION", art.STANDIN_VERSION + 1):
            self.assertNotEqual(art._standin_key("gba", "GBA", art.BASE_H), key1)
        old = list(art._cart_dirs)
        try:
            art.set_cart_dirs([Path(self.tmp.name) / "own carts"] + old)
            self.assertEqual(art._standins, {})            # forgotten in memory too
            self.assertNotEqual(art._standin_key("gba", "GBA", art.BASE_H), key1)
        finally:
            art.set_cart_dirs(old)

    def test_no_part_files_left(self):
        art.standin("n64", "N64", cache_dir=self.dir)
        self.assertEqual([p for p in self.dir.iterdir() if ".part" in p.name], [])


if __name__ == "__main__":
    unittest.main()

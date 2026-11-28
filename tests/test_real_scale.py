"""Real-life proportions on shelves mixing shapes (owner's pick, 2026-11-23): art.REAL_MM / art.real_scale."""
import math
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, ui  # noqa: E402
from cartshelf.config import PROJECT_ROOT  # noqa: E402


class RealScaleTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((8, 8))
        art.set_cart_dirs([PROJECT_ROOT / "assets" / "carts"])

    def tearDown(self):
        pygame.quit()

    def height(self, media):
        usual = min(ui.MAX_H, ui.MAX_W / art.media_aspect(media))
        return usual * art.real_scale(media)

    def size(self, media):
        return self.height(media) * math.sqrt(art.media_aspect(media))

    def test_every_shape_has_a_size(self):
        self.assertEqual(set(art.REAL_MM), set(art.MEDIA))
        self.assertLessEqual(art.UNSURE_MM | art.OWN_MM, set(art.REAL_MM))

    def test_never_bigger_than_today(self):
        for m in art.REAL_MM:
            self.assertGreater(art.real_scale(m), 0.2, m)
            self.assertLessEqual(art.real_scale(m), 1.0, m)

    def test_discs_floppy_nes_and_deck_keep_their_size(self):
        for m in ("disc", "cd", "dvd", "floppy", "nes", "port", "stream"):
            self.assertAlmostEqual(art.real_scale(m), 1.0, 2, m)

    def test_big_shapes_are_true_to_the_disc(self):
        for m in ("snes", "n64", "md", "sms", "gcdisc"):
            real = math.sqrt(art.REAL_MM[m][0] * art.REAL_MM[m][1]) / 120
            self.assertAlmostEqual(self.size(m) / self.size("disc"), real, 2, m)
        self.assertAlmostEqual(self.height("gcdisc") / ui.MAX_H, 0.67, 2)     # the owner's earlier pick, unchanged

    def test_small_cards_keep_a_readable_size_and_their_order(self):
        self.assertTrue(95 <= self.height("nds") <= 105, self.height("nds"))     # true scale would be 65
        self.assertTrue(99 <= self.height("switchcard") <= 109)                  # true scale: 59
        order = sorted(art.REAL_MM, key=lambda m: art.REAL_MM[m][0] * art.REAL_MM[m][1])
        sizes = [self.size(m) for m in order if m not in ("floppy", "nes")]      # these two reach the usual box
        self.assertEqual(sizes, sorted(sizes))

    def test_a_shape_without_a_size_keeps_its_usual_height(self):
        self.assertEqual(art.real_scale("someday"), 1.0)


if __name__ == "__main__":
    unittest.main()

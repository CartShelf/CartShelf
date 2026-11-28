"""Kiosk screens draw on a dummy display, at both canvas scales."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, kiosk as K, kiosk_look as L, scale  # noqa: E402


class LookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def setUp(self):
        pygame.init()
        art.reset_fonts()

    def tearDown(self):
        scale.set_scale(1)

    def _changed(self, size, draw):
        c = pygame.Surface(size)
        c.fill((90, 60, 40))
        before = pygame.image.tobytes(c, "RGB")
        draw(c)
        return pygame.image.tobytes(c, "RGB") != before

    def test_screens_draw_at_each_size(self):
        k = K.Kiosk(True)
        e = K.ComboEntry(k)
        for s, size in ((1, (720, 480)), (1, (852, 480)), (1.5, (1280, 720))):
            scale.set_scale(s)
            self.assertTrue(self._changed(size, lambda c: L.draw_notice(c, k)), size)
            self.assertTrue(self._changed(size, lambda c: L.draw_combo_entry(c, e)), size)
            e.update(lambda b: b in ("a", "b"))
            e.message = "Hold at least 2 buttons."
            self.assertTrue(self._changed(size, lambda c: L.draw_combo_entry(c, e)), size)
            self.assertTrue(self._changed(size, lambda c: L.draw_lock_icon(c, 10, 10)), size)

    def test_long_combo_fits_the_card(self):
        k = K.Kiosk(True, ("select", "l2", "r2", "x"))
        scale.set_scale(1)
        c = pygame.Surface((720, 480))
        L.draw_notice(c, k)      # must not raise


if __name__ == "__main__":
    unittest.main()

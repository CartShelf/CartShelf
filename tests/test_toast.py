"""Pop-ups (2026-11-21, owner chose option A): a small card at the top left in the menu look,
clear of the chosen cart; "Label: value" shows the value in a coloured pill."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class ToastTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def test_pop_up_is_a_card_at_the_top_left(self):
        from cartshelf import menu_look as ml
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.enter_shelf(0)
        app.notify("Sort: Release year", 5)
        r.draw(app.canvas, app)
        card = r._toast_card("Sort: Release year")
        x, y = r.TOAST_AT
        self.assertLess(x + card.get_width(), app.canvas.get_width() // 2)   # stays at the left
        self.assertLessEqual(y + card.get_height(), 60)                      # above the carts
        # the coloured bar on the card's left edge, in the menu colours
        got = app.canvas.get_at((x + 10, y + card.get_height() // 2))[:3]
        for a, b in zip(got, ml.colour(3)):
            self.assertAlmostEqual(a, b, delta=12)

    def test_over_a_menu_page_it_is_at_the_bottom_right(self):
        """Owner's pick B, 2026-11-23: it lay on the logo and the heading."""
        from unittest import mock
        from cartshelf import menu_look as ml
        from cartshelf.ui import TOAST_OVER
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.on_action("start")
        w = app.canvas.get_width()
        for words, line in (("Found 489 games", ml.HINT_Y), ("Sort: Release year", ml.HINT_Y), ("Nothing was downloaded, " * 4, ml.HELP_Y)):
            app.toast = None
            r.draw(app.canvas, app)
            bare = app.canvas.copy()
            app.notify(words, 5)
            app.toast_in = None
            r.draw(app.canvas, app)
            card = r._toast_card(words, True)
            self.assertEqual(app.canvas.get_at((w - 24 - card.get_width() // 3, line - card.get_height() // 2 + 4))[:3], TOAST_OVER[:3])
            for x in range(0, w, 9):                                        # the top of the page is as it was
                for y in range(0, 90, 7):
                    self.assertEqual(app.canvas.get_at((x, y)), bare.get_at((x, y)))
            if line == ml.HINT_Y:                                           # clear of the hints
                self.assertGreater(w - 24 - card.get_width(), 320)
            else:
                self.assertLess(line + card.get_height() // 2, ml.HINT_Y - 8)
        for menu, entry, remote, device, want in ((None, None, False, "pad", False), (mock.Mock(preview=True), None, False, "pad", False),
                                                  (mock.Mock(preview=False), None, False, "pad", True),
                                                  (mock.Mock(preview=False), None, True, "touch", False),
                                                  (mock.Mock(preview=False), None, True, "pad", True),
                                                  (mock.Mock(preview=False), object(), False, "pad", False)):
            got = r._toast_over_menu(mock.Mock(menu=menu, entry=entry, input=mock.Mock(remote=remote, last_device=device)))
            self.assertEqual(got, want)

    def test_plain_and_long_messages_fit(self):
        r = self.app.renderer
        plain = r._toast_card("Added to Favorites")
        long = r._toast_card("Dry run: " + "x" * 400)
        self.assertLessEqual(long.get_width(), r.w - 2 * r.TOAST_AT[0])
        self.assertGreater(plain.get_width(), 60)


if __name__ == "__main__":
    unittest.main()

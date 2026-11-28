"""The dimmed desk behind the START menu is drawn once and kept while the selection only moves (tile grid left / right
/ up / down, the L / R jumps): rebuilding it on every sideways move was the 83-102 ms "Systems page, menu" frames on
the RG SP (perf.log 2026-11-22). Anything that can change a setting still redraws it, and the kept picture is exactly
what a rebuild would draw."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import first_run  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class MenuBackdropTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = load_config(str(ROOT / "dev_roms"), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                          profile="rg34xx-sp")
        first_run.apply(cfg)              # the desk scene with stickers: the costly backdrop
        self.app = App(cfg, headless=True)
        for i in range(10):
            self.app.update(1 / 60, time.monotonic() + i / 60)
        self.app.mode = "home"
        self.app._menu_place = None
        self.app.open_menu()
        self.app.toast = None
        self.app.render()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_moving_on_the_tiles_keeps_the_backdrop(self):
        app = self.app
        self.assertTrue(app.menu.tiles)
        kept = app.renderer._backdrop
        self.assertIsNotNone(kept)
        for a in ("right", "right", "left", "down", "up", "l", "r"):
            app.menu_action(a)
            app.render()
            self.assertIs(app.renderer._backdrop, kept, a)
        app.menu.glide = None                               # (the highlight has arrived)
        app.render()
        shown = pygame.image.tobytes(app.canvas, "RGB")
        app.renderer._backdrop = None                       # the same frame from a fresh backdrop
        app.render()
        self.assertEqual(shown, pygame.image.tobytes(app.canvas, "RGB"))

    def test_left_right_on_a_settings_row_still_redraws(self):
        app = self.app
        app.menu.sel = [i.label for i in app.menu.items].index("Games & Library")
        app.menu_action("a")                                # opening a page redraws (as before)
        app.render()
        menu = app.menu
        self.assertFalse(menu.tiles)
        self.assertIsNotNone(app.renderer._backdrop)
        app.menu_action("left")                             # a row page's left / right can change a value
        self.assertIsNone(app.renderer._backdrop)
        app.render()
        self.assertIsNotNone(app.renderer._backdrop)
        app.menu_action("a")
        self.assertIsNone(app.renderer._backdrop)


if __name__ == "__main__":
    unittest.main()

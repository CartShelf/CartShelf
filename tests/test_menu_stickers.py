"""Desk stickers behind menu pages are drawn darker (owner, 2026-11-22: "stronger dimming", so the menu's text
reads clearly); the desk behind them and every other pixel stay as they were."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import first_run, ui  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class MenuStickerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        cfg = load_config(str(ROOT / "dev_roms"), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                          profile="rg34xx-sp")
        first_run.apply(cfg)              # the house wall with Gumbo and the rocket
        self.app = App(cfg, headless=True)
        for i in range(10):
            self.app.update(1 / 60, time.monotonic() + i / 60)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def menu_frame(self):
        app = self.app
        app._menu_place = None                # START opens on the tiles (it remembers the last page)
        app.open_menu()
        app.menu.sel = [i.label for i in app.menu.items].index("Games & Library")
        app.menu_action("a")
        app.renderer._backdrop = None
        app.toast = None
        app.render()
        frame = app.canvas.copy()
        app.menu = None
        app.renderer._backdrop = None
        return frame

    def test_stickers_darker_everything_else_unchanged(self):
        self.assertEqual(len(self.app.desk), 2)
        now = self.menu_frame()
        with mock.patch.object(ui, "MENU_STICKER_DIM", (255, 255, 255, 255)):   # the old look
            old = self.menu_frame()
        darker = same = 0
        for y in range(0, 480, 2):
            for x in range(0, 720, 2):
                a, b = now.get_at((x, y))[:3], old.get_at((x, y))[:3]
                if a == b:
                    same += 1
                else:
                    self.assertLessEqual(sum(a), sum(b), (x, y))            # only ever darker
                    darker += 1
        self.assertGreater(darker, 200)                                      # the stickers
        self.assertGreater(same, 0.85 * (240 * 360))                         # the desk, rows, text: as before (the window light
        #                                                                      is on the stickers' sheet, so it dims with them)

    def test_the_desk_view_itself_is_unchanged(self):
        self.app.mode = "home"
        self.app.render()
        a = self.app.canvas.copy()
        with mock.patch.object(ui, "MENU_STICKER_DIM", (0, 0, 0, 255)):
            self.app.render()
        self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(self.app.canvas, "RGB"))


if __name__ == "__main__":
    unittest.main()

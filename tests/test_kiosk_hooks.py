"""Kiosk mode wired in (kiosk.py / kiosk_look.py by their own session; hook note kiosk-hooks-2026-11-22.md): off by
default; when on, START opens only the allowed rows, Cart Studio and Hide do nothing, the combo + START unlocks
until the menu closes, and System > Advanced > Kiosk mode turns it on (showing the unlock buttons) or picks them."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class KioskHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "A.gba").write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app = self.make()

    def make(self):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                  headless=True)
        app.cfg.animations = False
        return app

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def on_shelf(self):
        self.app.menu = None
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))

    def test_off_by_default_nothing_hidden(self):
        self.assertFalse(self.app.kiosk.enabled)
        self.app.on_action("start")
        labels = [i.label for i in self.app.menu.items]
        self.assertIn("Look", labels)

    def test_locked_shows_only_the_allowed_rows_and_gates_features(self):
        self.app.kiosk.set_enabled(True)
        self.on_shelf()
        self.app.on_action("start")
        self.assertEqual([i.label for i in self.app.menu.items], ["This game", "Display & Sound", "Power"])   # (handheld: Power, 2026-12-18)
        self.app.menu = None
        self.app.open_studio()
        self.assertIsNone(self.app.studio)                                # Cart Studio blocked
        self.app.set_hidden(self.app.game, True)
        self.assertEqual(self.app.state.hidden, [])                       # Hide blocked
        page = menus.this_game(self.app, self.app.game).load()
        self.assertEqual([i.label for i in page.items], ["Favorite"])

    def test_the_combo_and_start_unlock_until_the_menu_closes(self):
        self.app.kiosk.set_enabled(True)
        self.on_shelf()
        self.app.input.down.update({"y", "l2", "r2"})
        self.app.on_action("start")
        self.app.input.down.clear()
        self.assertFalse(self.app.kiosk.locked)
        self.assertIn("Look", [i.label for i in self.app.menu.items])    # the full menu
        self.app.menu = None
        self.app.update(1 / 60, 0)
        self.assertTrue(self.app.kiosk.locked)                            # closed: locked again

    def test_turning_it_on_shows_the_buttons_and_saves(self):
        page = menus.advanced(self.app)
        self.assertLessEqual(len(page.items), 7)
        if any(i.label == "Security" for i in page.items):              # the handheld: Kiosk mode is under Security (2026-12-08)
            page = next(i for i in page.items if i.label == "Security").action()
        kiosk_page = next(i for i in page.items if i.label == "Kiosk mode").action()
        switch = kiosk_page.items[0]
        switch.change(True)
        self.assertEqual(self.app.kiosk_screen, "notice")
        self.app.render()
        self.app.on_action("a")
        self.assertIsNone(self.app.kiosk_screen)
        self.assertTrue(self.make().cfg.kiosk)                            # saved in config.json

    def test_picking_new_unlock_buttons(self):
        self.app.ask_kiosk_combo()
        self.app.input.down.update({"a", "x"})
        self.app.update(1 / 60, 0)
        self.app.render()
        self.app.on_action("start")
        self.app.input.down.clear()
        self.assertIsNone(self.app.combo_entry)
        self.assertEqual(self.app.kiosk.combo, ("a", "x"))
        self.assertEqual(list(self.make().cfg.kiosk_combo), ["a", "x"])
        self.app.ask_kiosk_combo()
        self.app.on_action("b")                                            # B alone cancels
        self.assertIsNone(self.app.combo_entry)

    def test_scraper_keys_moved_to_accounts(self):
        from cartshelf import art_menus
        self.assertIn("ScreenScraper", [i.label for i in menus.accounts(self.app).items])        # the keys are on its page (2026-11-30)
        self.assertIn("Developer ID", [i.label for i in art_menus.screenscraper(self.app).items])
        self.assertNotIn("Scraper keys", [i.label for i in menus.advanced(self.app).items + menus.accounts(self.app).items])


if __name__ == "__main__":
    unittest.main()

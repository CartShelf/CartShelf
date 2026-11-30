"""ScreenScraper's page (owner's pick A, 2026-11-30): the sign-in and the keys on one page, Test last and dim until the developer ID and password
are in. It was the sign-in on one page and the keys on "Scraper keys", a row further down Accounts. Made-up values only."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art_menus, menus  # noqa: E402


class Page(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "gba" / "A.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch("cartshelf.pc.installed_launchers", lambda: set()), \
                mock.patch("cartshelf.pc.esde_install", return_value=None), mock.patch.object(pygame.mouse, "set_visible"):
            self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.app.mode = "home"

    def test_one_page_with_the_keys_and_test_last(self):
        page = art_menus.screenscraper(self.app).load()
        self.assertEqual([i.label for i in page.items], ["User", "Password", "Developer ID", "Developer password", "TheGamesDB key", "Test sign-in"])
        self.assertTrue(page.form)                                         # rows, then one big button
        self.assertEqual([i.label for i in menus.accounts(self.app).items if "Scraper" in i.label], ["ScreenScraper"])

    def test_test_is_dim_until_the_keys_are_in(self):
        acc, test = self.app.accounts, art_menus.screenscraper(self.app).items[-1]
        acc.ss_devid = acc.ss_devpassword = ""
        self.assertFalse(menus.choosable(test))
        acc.ss_devid = "made-up-id"
        self.assertFalse(menus.choosable(test))
        acc.ss_devpassword = "made-up-pass"
        self.assertTrue(menus.choosable(test))                             # (the user's own sign-in can stay empty)

    def test_typed_values_are_kept(self):
        page = art_menus.screenscraper(self.app).load()
        with mock.patch.object(type(self.app.accounts), "save"):
            page.items[2].change(" made-up-id ")
        self.assertEqual(self.app.accounts.ss_devid, "made-up-id")

    def test_it_draws(self):
        self.app.menu = art_menus.screenscraper(self.app).load()
        self.app.render()


if __name__ == "__main__":
    unittest.main()

"""Replace all art and Sign out ask first (owner, 2026-11-25). Fake presses only: no art is looked up, no real sign-in is there."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"
    ART = ("Art & trailers", "Replace all art")

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        for n in ("Alpha.nes", "Bravo.nes", "Charlie.nes"):
            (roms / "nes" / n).write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"), mock.patch.object(menus, "ASK_REST", 0)):
            p.start()
            self.addCleanup(p.stop)
        self.a = App(load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.art = mock.Mock()
        self.a.start_art = self.art
        self.a.accounts.ss_user, self.a.accounts.ss_devid, self.a.accounts.tgdb_key = "someone", "id", "key"

    def press(self, label):
        self.a.menu.sel = next(i for i, it in enumerate(self.a.menu.items) if it.label == label)
        self.a.on_action("a")
        self.a.render()

    def art_page(self):
        self.a.menu = menus.library_page(self.a).load()
        for label in self.ART:
            self.press(label)

    def accounts(self):
        self.a.menu = menus.accounts(self.a).load()

    def signed_in(self):
        acc = self.a.accounts
        return (acc.ss_user, acc.ss_devid, acc.tgdb_key) == ("someone", "id", "key")


class Asks:
    def test_replace_all_art_asks_and_cancel_is_chosen(self):
        self.art_page()
        menu = self.a.menu
        self.assertEqual((menu.title, menu.paragraph, [i.label for i in menu.items]),
                         ("Replace all art?", ("Looks up all 3 games again and puts new pictures over the ones CartShelf downloaded.", "The old ones can't be brought back."), ["Cancel", "Replace all art"]))
        self.assertEqual(menu.items[menu.sel].label, "Cancel")
        self.a.on_action("a")                                   # A again, as if held: nothing
        self.assertEqual(self.a.menu.title, self.ART[0])
        self.art.assert_not_called()

    def test_back_and_start_do_nothing(self):
        for key, after in (("b", self.ART[0]), ("start", None)):
            self.art_page()
            self.a.on_action(key)
            self.assertEqual(self.a.menu.title if self.a.menu else None, after)
            self.accounts()
            self.press("Sign out (forget all)")
            self.a.on_action(key)
            self.assertEqual(self.a.menu.title if self.a.menu else None, "Accounts" if after else None)
        self.art.assert_not_called()
        self.assertTrue(self.signed_in())

    def test_replace_all_art_does_it(self):
        self.art_page()
        games = self.a.all_games()
        self.a.on_action("down")
        self.a.on_action("a")
        self.art.assert_called_once_with(games, True)
        self.assertIsNone(self.a.menu)

    def test_sign_out_asks_and_does_it(self):
        self.accounts()
        self.press("Sign out (forget all)")
        menu = self.a.menu
        self.assertEqual((menu.title, menu.items[menu.sel].label, menu.items[-1].label), ("Sign out?", "Cancel", "Sign out"))
        self.press("Cancel")
        self.assertEqual((self.a.menu.title, self.signed_in()), ("Accounts", True))
        self.press("Sign out (forget all)")
        self.press("Sign out")
        self.assertEqual((self.a.menu.title, self.a.accounts.ss_user, self.a.accounts.ss_devid, self.a.accounts.tgdb_key), ("Accounts", "", "", ""))

    def test_the_words_fit(self):
        from cartshelf.art import ellipsize, font
        from cartshelf.scale import px
        many = [object()] * 12345
        self.a.all_games = lambda: many
        self.art_page()
        pages = [self.a.menu]
        self.accounts()
        self.press("Sign out (forget all)")
        for page in (*pages, self.a.menu):
            for it in page.items:
                self.assertEqual(ellipsize(it.label, font(px(20)), px(360)), it.label)

    def test_a_single_game(self):
        self.a.all_games = lambda: [object()]
        self.art_page()
        self.assertTrue(self.a.menu.paragraph[0].startswith("Looks up the game again and"))


class OnThePc(Asks, Base):
    def test_a_click_outside_is_cancel(self):
        self.accounts()
        self.press("Sign out (forget all)")
        self.a.render()
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.a.pointer.handle(self.a, pygame.event.Event(t, pos=(self.a.canvas.get_width() // 2, 20), button=1, touch=False))
        self.assertEqual((self.a.menu.title, self.signed_in()), ("Accounts", True))

    def test_the_last_row_by_the_mouse(self):
        self.accounts()
        self.press("Sign out (forget all)")
        self.a.render()
        at = next(r.center for r, k, i in pointer._shown if k == "row" and i == len(self.a.menu.items) - 1)
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.a.pointer.handle(self.a, pygame.event.Event(t, pos=at, button=1, touch=False))
        self.assertEqual((self.a.menu.title, self.a.accounts.ss_user), ("Accounts", ""))


class OnTheHandheld(Asks, Base):
    profile = "rg34xx-sp"
    ART = ("Download art", "Replace all art")


del Base

if __name__ == "__main__":
    unittest.main()

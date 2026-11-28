"""The Cart colour row (menus.cart_colour_row) opens the Cart Editor on the PC and the phone, B there comes back (owner, 2026-11-25); the handheld keeps the
sliders' page. Since 2026-11-28 (owner's pick A2) it is no longer on This game (Y on the shelf opens the Cart Editor); the PC's made-up games' page keeps it,
so its behaviour is tried here on a page it is put on."""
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

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "snes").mkdir(parents=True)
        for n in ("Alpha", "Bravo"):
            (base / "roms" / "snes" / f"{n}.sfc").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False
        self.a.enter_shelf([s.id for s in self.a.shelves].index("snes"))
        self.a.fx.clear()

    def page(self):
        a = self.a
        a.open_menu()
        while a.menu.parent is not None:
            a.menu = a.menu.parent
        a.menu.sel = [i.label for i in a.menu.items].index("This game")
        a.on_action("a")
        a.menu.items.append(menus.cart_colour_row(a, a.game))         # (as the made-up games' page has it)
        a.menu.sel = [i.label for i in a.menu.items].index("Cart colour")
        return a.menu

    def rows(self, menu):
        return [i.label for i in menu.items]


class OnThePc(Base):
    def test_not_on_this_game_any_more(self):
        self.assertNotIn("Cart colour", self.rows(menus.this_game(self.a, self.a.game)))

    def test_there_and_back(self):
        page = self.page()
        self.a.on_action("a")
        st = self.a.studio
        self.assertEqual((self.a.menu, st.game.key, st.options()[st.sel]), (None, self.a.game.key, "shell"))
        self.a.render()
        self.a.on_action("b")
        self.assertEqual((self.a.studio, self.a.menu is page, page.items[page.sel].label), (None, True, "Cart colour"))
        self.assertIsNone(self.a.studio_move)
        self.a.render()
        self.a.on_action("b")
        self.assertEqual(self.a.menu.title, "Main Menu")

    def test_a_page_of_the_editor_goes_back_to_the_editor_first(self):
        page = self.page()
        self.a.on_action("a")
        self.a.on_action("a")                                   # Shell colour
        self.assertNotEqual(self.a.studio.page, "list")
        self.a.on_action("b")
        self.assertEqual((self.a.studio.page, self.a.menu), ("list", None))
        self.a.on_action("b")
        self.assertIs(self.a.menu, page)

    def test_start_and_y_leave_it_all(self):
        for key in ("start", "y"):
            self.page()
            self.a.on_action("a")
            self.a.on_action(key)
            self.assertEqual((self.a.studio, self.a.menu), (None, None), key)
            self.a.studio_move = None

    def test_opened_by_y_it_goes_back_to_the_shelf(self):
        self.page()
        self.a.on_action("a")
        self.a.on_action("start")                               # (its page is forgotten)
        self.a.studio_move = None
        self.a.on_action("y")
        self.assertIsNotNone(self.a.studio)
        self.a.on_action("b")
        self.assertEqual((self.a.studio, self.a.menu), (None, None))

    def test_something_moves(self):
        page = self.page()
        with mock.patch.object(self.a.fx, "active", lambda t: True):
            self.a.menu.items[self.a.menu.sel].action()
        self.assertEqual((self.a.studio, self.a.menu), (None, page))

    def test_not_the_cart_in_view(self):
        other = next(g for g in self.a.library["snes"] if g.key != self.a.game.key)
        self.a.menu = menus.this_game(self.a, other).load()
        menus.cart_colour_row(self.a, other).action()
        self.assertEqual((self.a.studio, self.a.menu.title), (None, "Cart colour"))

    def test_the_sliders_are_in_theme(self):
        page = menus.colour_systems(self.a).load()
        sub = next(i for i in page.items if i.label == "This game's cart").action().load()
        self.assertTrue({"Colour", "Hue", "Richness", "Brightness", "Finish", "Use for all SNES", "Reset this cart"} <= set(self.rows(sub)), self.rows(sub))
        self.a.mode = "home"
        self.assertNotIn("This game's cart", self.rows(menus.colour_systems(self.a)))

    def test_a_game_started_from_outside_forgets_the_page(self):
        self.page()
        self.a.on_action("a")
        self.a.close_studio()
        self.assertEqual((self.a.menu, self.a.studio_back), (None, None))

    def test_a_locked_kiosk_has_no_such_row(self):
        self.a.kiosk.set_enabled(True)
        self.a.kiosk.relock()
        self.assertNotIn("Cart colour", self.rows(menus.this_game(self.a, self.a.game).load()))


class OnTheHandheld(Base):
    profile = "rg34xx-sp"

    def test_as_it_was(self):
        self.page()
        self.a.on_action("a")
        self.assertEqual((self.a.studio, self.a.menu.title), (None, "Cart colour"))
        self.assertIn("This game's cart", self.rows(menus.colour_systems(self.a)))      # (its sliders' home since This game lost the row)


del Base

if __name__ == "__main__":
    unittest.main()

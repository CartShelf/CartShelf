"""Hide a system (owner, 2026-11-25, menu-mocks/hide-system): allowed with games; its games stay in All Games, Favorites, folders, search and Recently
Played; back in Games & Library > Shelves > Hidden games and systems; shown again when nothing else would be on the Systems page."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import add_system, hold_menu, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        import threading                    # (before the folder goes: a second start's quiet rescan may still be saving the library there)
        self.addCleanup(lambda: [t.join(10) for t in threading.enumerate() if t.name in ("quiet-rescan", "rescan")])
        self.base = Path(tmp.name)
        for sid, ext in (("gb", "gb"), ("snes", "sfc")):
            (self.base / "roms" / sid).mkdir(parents=True)
            for n in ("Moss Lantern", "Amber Harbor"):
                (self.base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.a = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.addCleanup(lambda: self.assertTrue(self.a.renderer.art.stop(10.0)))   # (before the folder goes: a label file was still being written)
        self.a.cfg.animations = False
        self.a.cfg.demo_games = False
        self.a.build_shelves()

    def ids(self):
        return [s.id for s in self.a.shelves]

    def at(self, sid):
        self.a.mode, self.a.menu = "home", None
        self.a.home_i = self.ids().index(sid)

    def hide(self, sid="gb"):
        self.at(sid)
        self.a.open_menu()
        while self.a.menu.parent is not None:
            self.a.menu = self.a.menu.parent
        tiles = [i.label for i in self.a.menu.items]
        self.assertEqual(tiles[0], "This system")
        self.a.menu.sel = 0
        self.a.on_action("a")
        page = self.a.menu
        labels = [i.label for i in page.items]
        if self.profile == "rg34xx-sp":       # the handheld: its Settings / Controls / Shortcuts too (game_pages.py, owner 2026-12-19)
            self.assertEqual(labels, ["System", "Games", "Download art", "Settings", "Controls", "Shortcuts", "Hide this system"])
            page.sel = labels.index("Hide this system")
        else:
            self.assertEqual(labels, ["System", "Games", "Download art", "Hide this system"])     # Download art: 2026-12-21
            page.sel = labels.index("Hide this system")
        self.assertEqual(page.items[page.sel].label, "Hide this system")
        self.a.on_action("a")


class Hiding(Base):
    def test_hide_and_back(self):
        self.hide()
        self.assertNotIn("gb", self.ids())
        self.assertEqual(self.a.toast[0], "Game Boy is hidden. Games & Library > Shelves brings it back.")
        self.assertEqual(add_system.hidden(self.a.cfg), {"gb"})
        lib = menus.library_page(self.a)
        shelves = next(i for i in lib.items if i.label == "Shelves").action()
        row = next(i for i in shelves.items if i.label.startswith("Hidden games and systems"))
        self.assertEqual(row.label, "Hidden games and systems (1)")
        page = row.action().load()
        self.assertEqual([i.label for i in page.items], ["Game Boy"])
        self.a.menu = page
        page.items[0].action()                                         # A: back at once (owner's pick A, 2026-11-30)
        self.assertIn("gb", self.ids())
        self.assertEqual(self.a.menu.paragraph, ("Nothing is hidden.",))  # it left the list
        a = self.make_again()
        self.assertIn("gb", [s.id for s in a.shelves])

    def make_again(self):
        return App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)

    def test_its_games_stay_where_else_they_are(self):
        game = self.a.library["gb"][0]
        self.a.state.favorites.append(game.key)
        self.a.state.recents.insert(0, game.key)
        self.a.cfg.all_games_shelf = True
        self.a.build_shelves()
        self.hide()
        for sid in ("favorites", "recents", "all"):
            self.assertIn(game.key, [g.key for g in next(s for s in self.a.shelves if s.id == sid).games], sid)
        self.a.open_search("moss")
        self.assertIn(game.key, [g.key for g in self.a.search.games])
        self.a.search = None
        with mock.patch.object(self.a, "start_launch") as went:
            self.a.state.recents = []
            self.a.build_shelves()
            self.a.play_from_recents(game)                 # (no Recently Played shelf: Favorites has it)
        went.assert_called_once_with(game)

    def test_survives_a_new_start_and_a_rescan(self):
        self.hide()
        self.assertNotIn("gb", [s.id for s in self.make_again().shelves])

    def test_nothing_else_left(self):
        self.hide("gb")
        self.hide("snes")
        self.assertTrue({"gb", "snes"} <= set(self.ids()))                     # an empty Systems page would help nobody
        self.assertEqual(add_system.hidden(self.a.cfg), {"gb", "snes"})

    def test_the_held_menu(self):
        self.at("snes")
        m = hold_menu.system_menu(self.a, self.a.shelves[self.a.home_i])
        self.assertEqual(m.items[-1].label, "Hide")
        m.items[-1].action()
        self.assertNotIn("snes", self.ids())
        for sid in ("favorites", add_system.ADD_ID):
            if sid in self.ids():
                self.at(sid)
                self.assertNotIn("Hide", [i.label for i in hold_menu.system_menu(self.a, self.a.shelves[self.a.home_i]).items])

    def test_no_tile_where_it_isnt_a_system(self):
        self.a.state.favorites.append(self.a.library["gb"][0].key)
        self.a.build_shelves()
        for sid in ("favorites", add_system.ADD_ID):
            if sid in self.ids():
                self.at(sid)
                self.assertNotIn("This system", [i.label for i in menus.main_menu(self.a).items], sid)

    def test_a_locked_kiosk(self):
        self.a.kiosk.set_enabled(True)
        self.a.kiosk.relock()
        self.at("gb")
        self.a.open_menu()
        while self.a.menu.parent is not None:
            self.a.menu = self.a.menu.parent
        self.assertNotIn("This system", [i.label for i in self.a.menu.items])

    def test_odd_values(self):
        for odd in (7, "gb", [1, None, "gb"], None):
            self.a.cfg.hidden_systems = odd
            self.a.build_shelves()
            self.assertEqual(add_system.hidden(self.a.cfg), {"gb"} if isinstance(odd, list) else set())

    def test_hidden_games_and_systems_page_pages(self):
        for g in list(self.a.library["snes"]):
            self.a.state.hidden.append(g.key)
        self.hide("gb")
        page = menus.hidden_page(self.a).load()
        self.assertEqual([i.label for i in page.items][:1], ["Game Boy"])
        self.assertEqual(len(page.items), 3)
        self.assertEqual(menus.hidden_page(self.a, 0).title, "Hidden games and systems")

    def test_a_brings_one_back_and_it_leaves_the_list(self):
        # owner's pick A, 2026-11-30 (review-hidden-page-before-after.png): no switches (On = hidden read the wrong way round)
        games = list(self.a.library["snes"])[:2]
        for g in games:
            self.a.set_hidden(g, True)
        self.hide("gb")
        page = menus.hidden_page(self.a).load()
        self.assertEqual(page.paragraph, (menus.HIDDEN_SAYS,))
        self.assertEqual([i.right for i in page.items], ["Bring back"] * 3)
        self.assertEqual([i.kind for i in page.items], ["action"] * 3)
        parent = page.parent = menus.library_page(self.a)
        self.a.menu, page.sel = page, 1
        self.a.menu_action("a")                                        # the first game
        self.assertFalse(self.a.state.is_hidden(games[0].key))
        self.assertIn("Back on its shelves", self.a.toast[0])
        self.assertEqual([i.label for i in self.a.menu.items], ["Game Boy", games[1].title])
        self.assertEqual((self.a.menu.sel, self.a.menu.parent), (1, parent))   # the cursor stays, B goes back as before
        self.a.menu.sel = 0
        self.a.menu_action("a")                                        # the system
        self.assertIn("gb", self.ids())
        self.assertIn("Back on the Systems page: Game Boy", self.a.toast[0])
        self.a.menu_action("a")
        self.assertEqual((self.a.menu.items, self.a.menu.paragraph), ([], ("Nothing is hidden.",)))


class OnTheHandheld(Hiding):
    profile = "rg34xx-sp"

    def test_the_menu_has_room(self):
        self.at("gb")
        self.assertLessEqual(len(menus.main_menu(self.a).items), 12)     # (4 x 3, owner 2026-12-18)


del Base

if __name__ == "__main__":
    unittest.main()

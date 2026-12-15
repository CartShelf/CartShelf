"""Add a system (add_system.py, owner 2026-11-23): the "+" bay on every build, its list, and taking a system off again."""
import json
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

from cartshelf import add_system, empty_shelf, menus, sorting  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class Base(unittest.TestCase):
    PROFILE = "rg34xx-sp"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for sid in ("nes", "snes"):
            (self.base / "roms" / sid).mkdir(parents=True)
            (self.base / "roms" / sid / f"Cart.{'sfc' if sid == 'snes' else sid}").write_bytes(b"x")
        for name in ("installed_launchers", "steam.games", "epic.games", "minecraft.games"):
            p = mock.patch(f"cartshelf.pc.{name}", (lambda *a: set()) if name == "installed_launchers" else (lambda *a: {}))
            p.start()
            self.addCleanup(p.stop)
        if self.PROFILE == "android":
            p = mock.patch("cartshelf.android.launch.is_installed", lambda p, jni=None: True)
            p.start()
            self.addCleanup(p.stop)
        self.app = self.make()
        self.addCleanup(pygame.quit)

    def make(self, **kw):
        cfg = load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, scale=1,
                          profile=self.PROFILE, **kw)
        return App(cfg, headless=True)

    def ids(self):
        return [s.id for s in self.app.shelves]

    def saved(self):
        return json.loads((self.base / "data" / "config.json").read_text())

    def at(self, sid):
        self.app.mode = "home"
        self.app.home_i = self.ids().index(sid)
        self.app.home_cam = float(self.app.home_i)

    def frame(self):
        self.app.renderer.draw(self.app.canvas, self.app)
        return pygame.image.tobytes(self.app.canvas, "RGB")


class SpTests(Base):
    def test_last_whatever_the_sort_and_empty_systems_hidden(self):
        for sort in ("default", "recent", "az", "games", "year"):
            self.app.cfg.systems_sort = sort
            self.app.build_shelves()
            self.assertEqual(self.ids()[-1], "add", sort)
            self.assertEqual(self.ids().count("add"), 1)
            self.assertNotIn("gba", self.ids())
        self.assertFalse(self.app.cfg.shown_systems)

    def test_a_opens_the_list_and_a_switch_adds_the_system(self):
        self.at("add")
        self.frame()
        self.app.on_action("a")
        self.assertEqual([i.label for i in self.app.menu.items], ["New custom folder", add_system.TITLE])
        self.app.menu.sel = 1
        self.frame()
        self.app.on_action("a")
        menu = self.app.menu
        self.assertEqual(menu.title, add_system.TITLE)
        names, page = [], menu
        while True:                                                                   # nothing scrolls: pages of 6
            self.assertLessEqual(len(page.items), 7)
            names += [i.label for i in page.items if i.kind == "toggle"]
            if page.items[-1].kind != "submenu":
                break
            page = page.items[-1].action()
        self.assertEqual(names, sorted((s.name for s in add_system.candidates(self.app)), key=str.casefold))
        self.assertNotIn("Ports", names)
        self.app.menu = menu = add_system.page(self.app, add_system.ROWS * (
            [s.id for s in add_system.candidates(self.app)].index("gba") // add_system.ROWS)).load()
        menu.sel = menu.pictures.index("gba")
        self.frame()
        self.app.on_action("right")
        self.assertEqual(self.saved()["shown_systems"], ["gba"])
        self.assertIn("gba", self.ids())
        self.assertEqual(self.ids()[-1], "add")
        self.app.on_action("b")
        self.assertEqual((self.app.menu, self.app.mode, self.app.shelf.id), (None, "home", "add"))      # still on the bay
        self.at("gba")
        self.app.on_action("a")                                                       # the plus page, Show empty systems off
        self.assertEqual((self.app.mode, self.app.shelf.id), ("shelf", "gba"))
        self.frame()
        self.assertIn("gba", [s.id for s in self.make().shelves])                     # kept

    def test_the_console_is_on_a_cream_card(self):
        """Owner's pick B, 2026-11-23: black consoles hardly showed on the black page."""
        from cartshelf import menu_look as ml
        from cartshelf.scale import px as P
        every = [s.id for s in add_system.candidates(self.app)]
        pages, menu = [], add_system.page(self.app)
        while True:                                                    # (Android's first page has the Wi-Fi row too: one system less)
            pages.append(menu)
            more = [i for i in menu.items if i.label == "More systems"]
            if not more:
                break
            menu = more[0].action()
        for sid in every:
            self.app.menu = menu = next(m for m in pages if sid in m.pictures).load()
            menu.sel = menu.pictures.index(sid)
            c = pygame.Surface((P(720), P(480)))
            add_system.draw_extra(self.app.renderer, c, menu)
            box = pygame.mask.from_threshold(c, (0, 0, 0), (1, 1, 1, 255))
            box.invert()
            r = box.get_bounding_rects()[0]
            self.assertEqual((r.right, r.y, r.h), (P(720) - P(34), P(6), P(72)), sid)
            self.assertEqual(c.get_at((r.x + 4, r.centery))[:3], ml.CREAM)
            self.assertGreater(r.x, P(350), sid)                        # clear of the heading
        self.app.menu = None

    def test_take_it_off_again_from_its_page_or_the_list(self):
        add_system.set_shown(self.app, "gba", True)
        for mode in ("home", "shelf"):
            self.at("gba")
            if mode == "shelf":
                self.app.on_action("a")
            self.app._menu_place = None                                               # (START reopens where it was left)
            self.app.open_menu()
            item = next(i for i in self.app.menu.items if i.label == add_system.THIS)
            self.app.menu.sel = self.app.menu.items.index(item)
            self.app.menu_action("a")
            self.frame()
            self.assertEqual(self.app.menu.items[self.app.menu.sel].label, "Take off the Systems page")
            self.app.menu_action("a")
            self.assertNotIn("gba", self.ids())
            self.assertEqual((self.app.mode, self.app.menu, self.saved()["shown_systems"]), ("home", None, []))
            self.frame()
            self.app.open_menu()                                                      # on its place: the page has gone
            self.assertNotEqual(self.app.menu.title, add_system.THIS)
            self.app.menu = None
            add_system.set_shown(self.app, "gba", True)

    def test_this_system_only_for_an_added_empty_one(self):
        for sid in ("nes", "add"):
            self.at(sid)
            self.assertIsNone(add_system.added_empty(self.app))
        self.app.cfg.show_empty_systems = True
        self.app.build_shelves()
        self.at("gba")
        self.assertIsNone(add_system.added_empty(self.app))                           # shown by the switch, not added

    def test_games_arrive_and_go(self):
        add_system.set_shown(self.app, "gba", True)
        (self.base / "roms" / "gba").mkdir()
        game = self.base / "roms" / "gba" / "New.gba"
        game.write_bytes(b"x")
        self.app.rescan()
        self.at("gba")
        self.assertIsNone(add_system.added_empty(self.app))
        self.assertIn("gba", [s.id for s in add_system.candidates(self.app)])                     # stays in the list
        game.unlink()
        self.app.rescan()
        self.assertIn("gba", self.ids())

    def test_hidden_games_are_not_an_empty_system(self):
        self.app.state.set_hidden(next(g.key for g in self.app.library["nes"]), True)
        self.app.build_shelves()
        self.assertNotIn("nes", [s.id for s in add_system.candidates(self.app)])

    def test_a_new_folder_from_the_bay(self):
        self.at("add")
        self.app.on_action("a")
        page = self.app.menu.items[0].action().load()
        self.app.menu = page
        self.frame()
        name = next(i for i in page.items if i.kind == "text")
        name.change("Platformers")
        next(i for i in page.items if i.kind == "action").action()
        self.frame()
        self.assertIn("Platformers", [s.title for s in self.app.shelves])
        self.assertEqual(self.ids()[-1], "add")

    def test_show_empty_systems_hides_the_row_the_bay_keeps_folders(self):
        self.app.cfg.show_empty_systems = True
        self.app.build_shelves()
        self.assertEqual(self.ids()[-1], "add")
        self.assertEqual([i.label for i in add_system.add_menu(self.app).items], ["New custom folder"])
        self.assertNotIn(add_system.TITLE, [i.label for i in self.shelves_page().items])

    def shelves_page(self):
        page = menus.library_page(self.app)
        return next(i for i in page.items if i.label == "Shelves").action()

    def test_the_shelves_page_and_the_add_button_setting(self):
        rows = [i.label for i in self.shelves_page().items]
        self.assertEqual(rows[0], add_system.MODE_TITLE)              # Systems without games (Y = Add a system)
        self.assertLessEqual(len(rows), 7)
        item = next(i for i in self.shelves_page().items if i.label == "Add button")
        item.load()
        self.assertTrue(item.value)                                                   # shown by default
        item.cycle(1)
        self.assertFalse(self.saved()["add_button"])
        self.assertNotIn("add", self.ids())
        self.assertEqual(self.shelves_page().items[0].label, add_system.MODE_TITLE)   # still reachable (its Y)

    def test_kiosk(self):
        self.app.kiosk.enabled = self.app.kiosk.can_lock = True
        self.app.update(1 / 60, 0)
        self.assertNotIn("add", self.ids())
        add_system.set_shown(self.app, "gba", True)
        self.at("gba")
        self.app.open_menu()
        self.assertNotIn(add_system.THIS, [i.label for i in self.app.menu.items])
        self.app.menu = None
        self.app.kiosk.enabled = False
        self.app.update(1 / 60, 0)
        self.assertEqual(self.ids()[-1], "add")

    def test_not_in_the_dots_and_skipped_by_up_down(self):
        self.assertEqual(add_system.dot_count(self.app), len(self.ids()) - 1)
        self.app.enter_shelf(self.ids().index("nes"))
        for _ in range(2 * len(self.ids())):
            self.app.on_action("down")
            self.assertTrue(self.app.shelf.games)
        with mock.patch.object(add_system, "dot_count", lambda app: len(app.shelves)):
            c1 = pygame.Surface(self.app.canvas.get_size())
            self.app.renderer._dots(c1, self.app)
        c2 = pygame.Surface(self.app.canvas.get_size())
        self.app.renderer._dots(c2, self.app)
        self.assertTrue(pygame.image.tobytes(c1, "RGB") != pygame.image.tobytes(c2, "RGB"))

    def test_systems_without_a_rom_folder_are_not_offered_and_the_bay_is_no_console(self):
        from cartshelf.record import replace
        self.app.systems = (*self.app.systems, replace(add_system.system(), id="store", name="A store"))
        self.assertNotIn("store", [s.id for s in add_system.candidates(self.app)])
        self.assertIsNone(self.app.shelves[-1].system)           # search, own pictures, bars: nothing counts it as one

    def test_an_empty_library_keeps_its_own_screen(self):
        self.app.library = {}
        self.app.build_shelves()
        self.assertEqual(self.app.shelves, [])
        self.frame()

    def test_a_hand_edited_config(self):
        for bad in (None, "gba", 3, {"gba": 1}, [1, None, "nope", "gba"]):
            self.app.cfg.shown_systems = bad
            self.app.build_shelves()
            self.assertEqual("gba" in self.ids(), isinstance(bad, list), bad)
        add_system.set_shown(self.app, "gbc", True)
        self.assertEqual(self.saved()["shown_systems"], ["nope", "gba", "gbc"])       # unknown ones are kept
        self.assertIsNot(self.make().cfg.shown_systems, self.make().cfg.shown_systems)

    def test_no_file_is_read_for_the_bays_picture(self):
        with mock.patch("cartshelf.consoles.load_picture", side_effect=AssertionError), \
                mock.patch("cartshelf.consoles.render_console", side_effect=AssertionError):
            pic = self.app.renderer.make_consoles().get_exact("add", 200)
        self.assertEqual(pic.get_height(), 200)

    def test_every_button_on_the_bay(self):
        self.at("add")
        for a in ("x", "y", "select", "l2", "r2", "up", "down"):
            self.app.on_action(a)
            self.assertEqual((self.app.mode, self.app.menu, self.app.studio), ("home", None, None), a)
            self.frame()
        self.app.on_action("right")
        self.assertEqual(self.app.shelf.id, "add")                                    # the end
        self.app.open_menu()
        self.frame()

    def test_with_bars_and_the_desk(self):
        self.at("add")
        for bar in ("off", "all", "carts"):
            for scene in ("shelf", "desk"):
                self.app.theme.bar_mode, self.app.theme.scene = bar, scene
                self.frame()


@unittest.skip("needs the Android files, not in this repository")
class AndroidTests(SpTests):
    PROFILE = "android"

    def test_wifi_first_and_nothing_scrolls(self):
        """Add games over Wi-Fi on this page too (manager, 2026-11-28, fewest clicks): first, with no picture; still at most 7 rows."""
        from cartshelf.android import wifi_look
        page = add_system.page(self.app)
        self.assertEqual(page.items[0].label, wifi_look.TITLE)
        self.assertIsNone(page.pictures[0])
        self.assertLessEqual(len(page.items), add_system.ROWS + 1)
        page.sel = 0
        add_system.draw_extra(self.app.renderer, pygame.Surface((10, 10)), page)          # no picture, no error
        with mock.patch.object(wifi_look, "open_page") as opened:
            page.items[0].action()
        self.assertTrue(opened.called)
        if len(page.items) > 1 and page.items[-1].label == "More systems":
            self.assertNotEqual(page.items[-1].action().items[0].label, wifi_look.TITLE)
        self.app.kiosk.can_lock = self.app.kiosk.enabled = True
        self.app.kiosk.unlocked = False
        if self.app.kiosk.locked:
            self.assertNotEqual(add_system.page(self.app).items[0].label, wifi_look.TITLE)

    def test_the_upright_line(self):
        from cartshelf import compact_look
        self.at("add")
        self.assertEqual(compact_look._items(self.app.renderer, self.app)[-1], "folders, systems")


class PcTests(Base):
    PROFILE = "pc"

    def test_last_whatever_the_sort_with_its_own_rows(self):
        for sort in ("default", "recent", "az", "games", "year"):
            self.app.cfg.systems_sort = sort
            self.app.build_shelves()
            self.assertEqual(self.ids()[-1], "add", sort)
        self.at("add")
        self.app.on_action("a")
        rows = [i.label for i in self.app.menu.items]
        self.assertEqual(rows, ["Add a program", "New custom folder", add_system.TITLE])
        self.assertEqual(add_system.subtitle(self.app, self.app.shelf), "programs, folders, systems")
        self.app.menu = None
        self.app.cfg.show_empty_systems = True
        self.app.build_shelves()
        self.assertEqual(self.ids()[-1], "add")                                       # programs and folders stay
        self.app.on_action("a")
        self.assertNotIn(add_system.TITLE, [i.label for i in self.app.menu.items])

    def test_kiosk_and_add_button(self):
        self.app.kiosk.enabled = self.app.kiosk.can_lock = True
        self.app.update(1 / 60, 0)
        self.assertNotIn("add", self.ids())
        self.app.kiosk.enabled = False
        self.app.cfg.add_button = False
        self.app.update(1 / 60, 0)
        self.assertNotIn("add", self.ids())

    def test_store_shelves_are_not_offered(self):
        self.assertFalse({"steam", "epic", "minecraft", "add"} & {s.id for s in add_system.candidates(self.app)})

    def test_its_bay_stays_one_of_its_dots(self):
        self.assertEqual(add_system.dot_count(self.app), len(self.ids()))

    def test_an_added_system_shows_its_plus_page(self):
        add_system.set_shown(self.app, "gba", True)
        self.at("gba")
        self.assertTrue(empty_shelf.shows(self.app, self.app.shelf))
        self.assertEqual(sorting.PINNED[0], "search")


if __name__ == "__main__":
    unittest.main()

"""A friend's crash (2026-11-24, 0.8.8): a page opened, the mouse moved before it was drawn, and a row of the page BEFORE was chosen on it, one it hasn't
got. What was drawn for another page never counts, a wrong number never ends CartShelf. Fake events only; nothing is launched."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import cart_shuffle, menu_look, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.keyboard import LAYERS  # noqa: E402
from cartshelf.menus import Item, Menu  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"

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
                  mock.patch.object(rom_setup, "candidates", lambda: []),          # (no folder of this PC is looked at)
                  mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.a = App(load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        told = getattr(menus, "_told", set())
        told.clear()
        self.addCleanup(told.clear)

    def draw(self, n=2):
        for _ in range(n):
            self.a.render()

    def event(self, kind, pos, button=1):
        more = {"buttons": (0, 0, 0), "rel": (1, 0)} if kind == pygame.MOUSEMOTION else {"button": button}
        self.a.pointer.hover_from = None
        self.a.pointer.handle(self.a, pygame.event.Event(kind, pos=pos, touch=False, **more))

    def move(self, pos):
        self.event(pygame.MOUSEMOTION, pos)

    def click(self, pos, button=1):
        self.event(pygame.MOUSEBUTTONDOWN, pos, button)
        self.event(pygame.MOUSEBUTTONUP, pos, button)

    def where(self, kind, arg):
        return next(r.center for r, k, a in pointer._shown or pointer._hits if (k, a) == (kind, arg))

    def page(self, n, tiles=False, does=None, kind="action", title="Page"):
        items = [Item(f"Row {i}", "action", action=(does or (lambda: None))) if kind == "action" else
                 Item(f"Row {i}", kind, options=[(1, "One"), (2, "Two")], get=lambda: 1, set=lambda v: None) for i in range(n)]
        return Menu(title, items, tiles=tiles).load()

    def ok(self):
        self.assertTrue(0 <= self.a.menu.sel < max(1, len(self.a.menu.items)), (self.a.menu.title, self.a.menu.sel))


class OrderOfEvents(Base):
    def test_the_crash(self):
        """Six rows, the last one chosen, a page of two comes; the mouse moves before it is drawn, then again before the second frame."""
        small = self.page(2)
        self.a.menu = self.page(6)
        self.draw()
        at = self.where("row", 5)
        self.a.menu = small
        self.move(at)
        self.assertEqual(small.sel, 0)
        self.draw(1)
        self.move(at)
        self.assertEqual(small.sel, 0)
        self.draw(1)
        self.move(self.where("row", 1))             # what is there now does
        self.assertEqual(small.sel, 1)

    def test_every_size_and_kind_after_every_other(self):
        for old_tiles in (False, True):
            for new_tiles in (False, True):
                for old_n in (1, 2, 5, 8, 12):
                    for new_n in (0, 1, 2, 5, 8, 12):
                        for drawn in (0, 1):
                            for act in ("move", "click", "right"):
                                new = self.page(new_n, new_tiles, title="New")
                                self.a.menu = self.page(old_n, old_tiles, title="Old")
                                self.draw()
                                spots = [(r.center, a) for r, k, a in pointer._shown if k in ("row", "tile")]
                                at, i = spots[-1]
                                self.move(at)
                                self.assertEqual(self.a.menu.sel, i)
                                self.a.menu = new
                                self.draw(drawn)
                                before = new.sel
                                if act == "move":
                                    self.move(at)
                                elif act == "click":
                                    self.click(at)
                                else:
                                    self.click(at, 3)
                                if drawn == 0 and act != "right":
                                    self.assertEqual((self.a.menu, new.sel), (new, before), (old_n, new_n, old_tiles, new_tiles, act))
                                self.draw(1)
                                if self.a.menu is not None:
                                    self.ok()

    def test_a_click_that_opens_a_page_and_the_mouse_goes_on(self):
        small = self.page(2, title="Small")
        self.a.menu = self.page(8, does=lambda: self.a.open_submenu(small))
        self.draw()
        at = self.where("row", 7)
        self.click(at)
        self.assertIs(self.a.menu, small)
        for k in range(4):                                             # no frame yet, many moves (a fast mouse), then frames between
            self.move((at[0] + k, at[1]))
        self.assertEqual(small.sel, 0)
        for k in range(3):
            self.draw(1)
            self.move((at[0] + 5 + k, at[1]))
            self.ok()
        self.a.on_action("b")
        self.assertEqual(self.a.menu.sel, 7)

    def test_the_second_click_of_a_fast_double_click(self):
        done = []
        small = self.page(4, does=lambda: done.append(1), title="Small")
        self.a.menu = self.page(4, does=lambda: self.a.open_submenu(small))
        self.draw()
        at = self.where("row", 3)
        self.click(at)
        self.click(at)                                                  # before the new page was ever drawn
        self.assertEqual((done, self.a.menu), ([], small))
        self.draw(1)
        self.click(self.where("row", 3))
        self.assertEqual(done, [1])

    def test_pressed_on_one_page_let_go_on_the_next(self):
        done = []
        self.a.menu = self.page(4)
        self.draw()
        at = self.where("row", 2)
        self.event(pygame.MOUSEBUTTONDOWN, at)
        self.a.menu = self.page(4, does=lambda: done.append(1))
        self.draw()
        self.event(pygame.MOUSEBUTTONUP, at)
        self.assertEqual((done, self.a.menu is not None), ([], True))

    def test_an_outside_click_of_the_page_before_closes_nothing(self):
        self.a.menu = self.page(8)
        self.draw()
        new = self.page(3)
        self.a.menu = new
        self.click((4, 4))
        self.assertIs(self.a.menu, new)
        self.draw(1)
        self.click((4, 4))
        self.assertIsNone(self.a.menu)

    def test_values_and_sliders(self):
        for kind in ("choice", "toggle", "slider"):
            self.a.menu = self.page(7, kind=kind)
            self.draw()
            for k, want in (("value", (6, 1)), ("slider", 6)):
                spot = [r.center for r, n, a in pointer._shown if n == k and a == want]
                if not spot:
                    continue
                self.a.menu = new = self.page(2, kind=kind)
                self.move(spot[0])
                self.click(spot[0])
                self.assertEqual(new.sel, 0, kind)
                self.draw(1)
                self.move(spot[0])
                self.draw(1)
                self.ok()

    def test_a_slider_held_while_another_page_comes(self):
        """PC's read: the drag went on on the new page's row: int("one")."""
        for kind in ("choice", "toggle", "text", "info", "action", "slider"):
            self.a.menu = self.page(5, kind="slider")
            self.draw()
            at = self.where("slider", 3)
            self.event(pygame.MOUSEBUTTONDOWN, at)
            new = Menu("New", [Item("Row", kind, options=[("one", "One"), ("two", "Two")], get=lambda: "one" if kind != "slider" else 40, set=lambda v: self.fail("changed"))
                               for _ in range(5)]).load()
            self.a.menu = new
            for dx in (20, 60, -40):
                self.move((at[0] + dx, at[1]))
                self.draw(1)
            self.event(pygame.MOUSEBUTTONUP, at)
            self.assertEqual((self.a.menu, new.sel), (new, 0), kind)

    def test_a_slider_still_follows_the_mouse(self):
        got = []
        self.a.menu = Menu("Page", [Item("Row", "slider", lo=0, hi=100, step=5, get=lambda: 0, set=got.append)]).load()
        self.draw()
        at = self.where("slider", 0)
        self.event(pygame.MOUSEBUTTONDOWN, at)
        self.move((at[0] + 30, at[1]))
        self.move((at[0] + 60, at[1]))
        self.assertGreater(len(set(got)), 1)

    def test_a_sticker_held_while_its_editor_closes(self):
        self.a.open_desk_editor()
        ed = self.a.desk_editor
        self.draw()
        ed.sheet = False
        (pointer._shown or pointer._hits).append((pygame.Rect(500, 300, 60, 60), "sticker", 0))
        stickers = [((530, 330), 0)]
        self.event(pygame.MOUSEBUTTONDOWN, stickers[0][0])
        self.assertIsNotNone(self.a.pointer.down.get("sticker"))
        self.a.desk_editor = None
        for k in range(1, 4):
            self.move((stickers[0][0][0] + 30 * k, stickers[0][0][1]))
        self.event(pygame.MOUSEBUTTONUP, stickers[0][0])

    def test_rows_that_went_from_the_same_page(self):
        self.a.menu = menu = self.page(8)
        self.draw()
        at = self.where("row", 7)
        del menu.items[3:]
        self.move(at)
        self.assertEqual(menu.sel, 0)
        self.click(at)
        self.draw(1)
        self.ok()

    def test_a_finger(self):
        self.a.menu = self.page(8)
        self.draw()
        x, y = self.where("row", 7)
        w, h = self.a.canvas.get_size()
        self.a.menu = new = self.page(2)
        for kind in (pygame.FINGERDOWN, pygame.FINGERUP):
            self.a.pointer.handle(self.a, pygame.event.Event(kind, x=x / w, y=y / h, dx=0, dy=0, finger_id=1, touch_id=1, pressure=1.0, window=None))
        self.assertEqual((self.a.menu, new.sel), (new, 0))
        self.draw(1)

    def test_the_shelf_under_a_menu_that_just_opened(self):
        self.a.mode = "home"
        self.a.enter_shelf([s.id for s in self.a.shelves].index("nes"))
        self.draw()
        at, i = next((r.center, a) for r, k, a in pointer._shown if k == "item" and a == self.a.index)
        self.a.menu = new = self.page(3)
        self.click(at)
        self.assertFalse(self.a.pending or self.a.fx.get("insert", self.a.t))
        self.assertIs(self.a.menu, new)

    def test_a_hover_waiting_for_its_time_is_over(self):
        self.a.mode = "home"
        self.draw()
        other = [(r.center, a) for r, k, a in pointer._shown if k == "item" and a != self.a.home_i]
        at, i = other[0]
        before = self.a.home_i
        self.a.pointer.handle(self.a, pygame.event.Event(pygame.MOUSEMOTION, pos=at, rel=(1, 0), buttons=(0, 0, 0), touch=False), now=100.0)
        self.assertIsNotNone(self.a.pointer.hover)
        self.a.menu = self.page(3)
        self.a.pointer.update(self.a, now=200.0)
        self.assertEqual(self.a.home_i, before)


class FirstStart(Base):
    def test_the_demo_question_and_the_rom_page(self):
        from cartshelf.pc import demo_games
        for found in ([(Path("C:/Games"), 4)], []):
            for label in (0, 1):
                self.a.cfg.demo_games = None
                with mock.patch.object(rom_setup, "games_in", lambda *a: "4"):
                    self.a.menu = demo_games.ask(self.a, lambda: rom_setup.page(self.a, found=found))
                self.draw()
                spot = self.where("row", label)
                self.click(spot)
                self.assertEqual(self.a.menu.title, "Your games")
                after = self.a.menu
                for y in range(0, 720, 24):
                    self.move((600, y))
                self.assertEqual(after.sel, 2 if found else 0)             # (the first choice: lines that only say something aren't any)
                self.draw()
                last = len(after.items) - 1
                self.move(self.where("row", last))
                self.assertEqual(after.sel, last)
                self.a.menu = demo_games.ask(self.a)                       # (the other way round, as after a ROM folder was chosen)
                if self.a.menu is None:
                    self.a.cfg.demo_games = None
                    self.a.menu = demo_games.ask(self.a)
                for y in range(0, 720, 24):
                    self.move((600, y))
                    self.draw(1)
                    self.ok()

    def test_after_a_rescan_the_page_before_it_is_forgotten(self):
        """While the rescan's bar shows nothing can be pressed: what is kept is the page before it."""
        self.a.menu = self.page(8)
        self.draw()
        at = self.where("row", 7)
        self.a.menu = None
        self.a.scanning = mock.Mock(finished=False, ready=lambda now: False, done=1, total=2, name="nes", fraction=lambda now: 0.5)
        with mock.patch("cartshelf.scan_look.draw"):
            self.draw(5)
        self.a.scanning = None
        self.a.menu = small = self.page(2)
        self.move(at)
        self.draw(1)
        self.move(at)
        self.draw(1)
        self.assertEqual(small.sel, 0)


class RealPages(Base):
    def test_every_page_under_start_after_its_own_parent(self):
        seen = set()

        def walk(menu, depth):
            self.a.menu = menu
            self.draw()
            self.ok()
            spots = [(r.center, a) for r, k, a in pointer._shown if k in ("row", "tile")]
            for i, item in enumerate(list(menu.items)):
                if item.kind != "submenu" or depth > 2 or (menu.title, item.label) in seen or item.label in menus.NO_WALK:
                    continue
                seen.add((menu.title, item.label))
                sub = item.action()
                if sub is None:
                    continue
                sub.parent = menu
                sub.load()
                chosen = sub.sel
                self.a.menu = menu
                self.draw()
                self.a.menu = sub
                for at, _ in spots:
                    self.move(at)
                self.assertEqual(sub.sel, chosen, sub.title)
                self.draw(1)
                for at, _ in spots:
                    self.move(at)
                    self.a.render()
                    if self.a.menu is not None:
                        self.ok()
                walk(sub, depth + 1)
        with mock.patch("cartshelf.pc.custom_menus.pick_file", side_effect=AssertionError), mock.patch("subprocess.Popen", side_effect=OSError):
            walk(menus.main_menu(self.a).load(), 0)
        self.assertGreater(len(seen), 12)

    def test_the_game_s_own_card(self):
        from cartshelf import game_card
        self.a.enter_shelf([s.id for s in self.a.shelves].index("nes"))
        self.a.menu = self.page(12, tiles=True)
        self.draw()
        spots = [r.center for r, k, a in pointer._shown if k == "tile"]
        self.a.menu = None
        self.draw()
        self.assertTrue(game_card.open_for(self.a, self.a.index))
        for at in spots:
            self.move(at)
            self.a.render()
            if self.a.menu is not None:
                self.ok()


class Keyboard(Base):
    def test_a_key_the_next_layer_hasn_t_got(self):
        self.a.open_keyboard("Name", "", lambda v: None)
        self.draw()
        at = self.where("entry-key", (3, 9))
        self.a.entry.layer = 2                                              # its row 3 has six keys
        self.assertEqual(len(LAYERS[2][3]), 6)
        self.move(at)
        self.a.on_action("a")                                               # (it ended CartShelf)
        self.click(at)
        self.draw()


class Pages(Base):
    """Full-screen pages are drawn once: their own places count at once, the menu's under them never."""
    def test_its_own_b_works_and_the_menu_s_rows_don_t(self):
        self.a.menu = menu = self.page(6)
        self.draw()
        row = self.where("row", 4)
        self.a.open_page(lambda c: menu_look.hints(c, [("B", "Back")]))
        self.click(row)
        self.assertIsNotNone(self.a.page)
        self.draw()
        self.click(row)
        self.assertIsNotNone(self.a.page)
        self.click(self.where("hint", "B"))
        self.assertIsNone(self.a.page)
        self.assertIs(self.a.menu, menu)
        self.move(row)
        self.assertEqual(menu.sel, 0)                                       # not drawn again yet
        self.draw()
        self.move(row)
        self.assertEqual(menu.sel, 4)


class NeverTheEnd(Base):
    def test_a_wrong_row_is_put_right_and_told_once(self):
        for tiles in (False, True):
            for n in (1, 3, 9, 14):
                for sel in (-3, n, n + 40):
                    for a in ("up", "down", "left", "right", "a", "b", "l", "r"):
                        menus._told.clear()
                        self.a.menu = Menu("Odd", self.page(n).items, sel=sel, top=sel, tiles=tiles, parent=Menu("Parent", self.page(2).items, sel=9))
                        with self.assertLogs("cartshelf.menus", "WARNING") as log:
                            self.a.on_action(a)
                            self.draw(1)
                        self.assertEqual(len([r for r in log.output if "Odd" in r]), 1)
                        self.ok()
        menus._told.clear()

    def test_a_list_that_became_shorter_while_scrolled(self):
        for n in (1, 2, 5, 8, 9):
            for sel, top in ((13, 6), (3, 6), (0, 0), (8, 6)):
                menu = self.page(14)
                menu.sel, menu.top = sel, top
                del menu.items[n:]
                self.a.menu = menu
                self.draw()
                self.ok()
                self.assertEqual(menu.top, max(0, min(menu.top, n - menu_look.ROWS)))

    def test_right_numbers_stay_as_they_are(self):
        for n in (1, 8, 14):
            for sel in range(n):
                menu = self.page(n)
                menu.sel = sel
                menu.top = max(0, sel - menu_look.ROWS + 1)
                was = menu.top
                menus.steady(menu)
                menu_look.draw(pygame.Surface((1280, 720)), menu)
                self.assertEqual((menu.sel, menu.top), (sel, was))
        self.assertEqual(menus._told, set())

    def test_a_card_without_rows(self):
        from cartshelf import game_card
        self.a.enter_shelf([s.id for s in self.a.shelves].index("nes"))
        self.draw()
        self.assertTrue(game_card.open_for(self.a, self.a.index))
        del self.a.menu.items[:]
        self.draw()
        self.a.on_action("b")

    def test_a_row_that_takes_rows_away(self):
        """PC's read: the last line of menu_action, where the page is remembered."""
        parent = Menu("Main Menu", self.page(3).items)
        menu = Menu("Page", [], parent=parent)
        menu.items = [Item(f"Row {i}", "action", action=lambda: menu.items.__delitem__(slice(2, None))) for i in range(8)]
        menu.sel = 7
        self.a.menu = menu
        self.a.on_action("a")
        self.ok()
        self.draw()

    def test_rows_that_go_while_the_highlight_glides(self):
        """PC's read: _tile_glide's old place. (motion.gliding draws a glide only with as many rows as it began with.)"""
        self.a.cfg.animations = True
        for level in ("calm", "full"):
            self.a.cfg.motion = level
            for tiles in (True, False):
                for keep in (1, 3, 6):
                    self.a.menu = menu = self.page(8, tiles=tiles)
                    menu.sel = 6
                    self.draw(1)
                    self.a.on_action("l" if not tiles else "left")
                    self.assertIsNotNone(menu.glide, (level, tiles))
                    self.draw(1)
                    del menu.items[keep:]
                    self.draw(2)
                    self.ok()

    def test_no_rows_at_all(self):
        self.a.menu = Menu("Empty", [], sel=4, top=2)
        self.draw()
        self.a.on_action("a")
        self.assertIsNone(self.a.menu)

    def test_the_kiosk_s_shorter_menu(self):
        self.a.menu = menu = menus.main_menu(self.a).load()
        menu.sel = len(menu.items) - 1
        self.draw()
        at = self.where("tile", menu.sel)
        self.a.kiosk.set_enabled(True)
        self.a.menu = menus.main_menu(self.a).load()
        self.move(at)
        self.draw(1)
        self.ok()

    def test_the_shuffle_page(self):
        cart_shuffle.ON[0] = True
        self.a.menu = cart_shuffle.page(self.a).load()
        for a in ("up", "a", "down", "a", "down", "right", "up", "up", "a"):
            self.a.on_action(a)
            self.draw(1)
            self.ok()


class NoGames(Base):
    """A shelf whose games all went while it was open, and that isn't one drawn empty: no press ends CartShelf."""
    def test_every_press_and_a_click_on_its_hints(self):
        self.a.mode = "home"
        self.a.enter_shelf([s.id for s in self.a.shelves].index("nes"))
        self.draw()
        shelf = self.a.shelf
        hints = [r.center for r, k, a in pointer._shown if k == "hint" and a == "A"]
        self.assertTrue(hints)
        del shelf.games[:]
        with mock.patch.object(self.a, "start_launch") as started:
            for a in ("a", "y", "x", "select", "left", "right", "l2", "r2", "up", "down"):
                self.a.on_action(a)
                self.draw(1)
                self.a.menu = self.a.search = self.a.studio = None
            self.a.mode, self.a.shelf_i = "shelf", self.a.shelves.index(shelf)
            self.click(hints[0])
        started.assert_not_called()
        self.a.on_action("b")
        self.assertEqual(self.a.mode, "home")


class Handheld(Base):
    profile = "rg34xx-sp"

    def test_no_pointer_the_same_guard(self):
        self.assertIsNone(self.a.pointer)
        self.a.menu = Menu("Odd", self.page(3).items, sel=7, top=5)
        with self.assertLogs("cartshelf.menus", "WARNING"):
            self.draw()
        self.ok()
        self.assertEqual((pointer._hits, pointer._shown), ([], []))


del Base

if __name__ == "__main__":
    unittest.main()

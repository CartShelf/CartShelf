"""A click between the keyboard's keys did a backspace (owner, 2026-11-25): with a menu under it, a click on nothing was B. Over a menu a click on
nothing does nothing; only on the menu itself it still is Back. Fake events only; nothing is launched."""
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import pointer  # noqa: E402
from cartshelf.menus import Item, Menu  # noqa: E402
from tests import test_pointer, test_stale_hits  # noqa: E402


def menu_page():
    parent = Menu("Main Menu", [Item("Row", action=lambda: None)])
    return Menu("Page", [Item(f"Row {i}", action=lambda: None) for i in range(3)], parent=parent).load()


class RealTests(test_stale_hits.Pages.__base__):
    """The App itself, the mouse and a finger on a PC's touch screen."""

    def finger(self, pos):
        window = getattr(self.a, "window", None)
        w, h = window.get_size() if window is not None else self.a.canvas.get_size()
        shown = getattr(self.a, "_shown", None) or (0, 0, w, h)
        cw, ch = self.a.canvas.get_size()
        x, y = shown[0] + (pos[0] + .5) * shown[2] / cw, shown[1] + (pos[1] + .5) * shown[3] / ch
        for kind in (pygame.FINGERDOWN, pygame.FINGERUP):
            self.a.pointer.handle(self.a, pygame.event.Event(kind, x=x / w, y=y / h, dx=0, dy=0, finger_id=1, touch_id=1))

    def both(self):
        return (("mouse", self.click), ("finger", self.finger))

    def keys(self):
        return {a: r for r, k, a in pointer._shown if k == "entry-key"}

    def outside(self):
        """Beside the block of keys, and the edges of the screen: nothing is drawn to be pressed there."""
        keys = self.keys()
        self.assertGreater(len(keys), 40)
        out = []
        for box in keys.values():
            out += [(box.right + 2, box.centery), (box.x - 3, box.centery), (box.centerx, box.bottom + 2), (box.centerx, box.y - 3)]
        w, h = self.a.canvas.get_size()
        out += [(3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4), (w // 2, 4), (w // 2, h - 3), (4, h // 2), (w // 2, h // 8)]
        return [p for p in out if not any(b.collidepoint(p) for b in keys.values())]

    def keyboard(self, menu):
        self.a.menu, self.got = menu, []
        self.a.open_keyboard("Name", "Amber Harbor", self.got.append)
        self.draw()

    def test_everything_beside_the_keys(self):
        for name, menu in (("over a menu", menu_page()), ("alone", None)):
            self.keyboard(menu)
            board, spots = self.a.entry, self.outside()
            self.assertGreater(len(spots), 30)
            for who, press in self.both():
                for pos in spots:
                    press(pos)
                    self.assertIs(self.a.entry, board, (name, who, pos))
                    self.assertEqual((board.value, board.layer, self.got), ("Amber Harbor", 0, []), (name, who, pos))
                    self.assertIs(self.a.menu, menu, (name, who, pos))
            self.a.entry = None

    def drawn(self, draw):
        """The keys as they are drawn, row by row: what pointer.keys was given."""
        got = {}
        with mock.patch.object(pointer, "keys", lambda rows, kind: got.setdefault(kind, [list(r) for r in rows])):
            draw()
        self.draw()
        return got

    def check_areas(self, kind, rows, board, typed):
        areas = {a: r for r, k, a in pointer._shown if k == kind}
        self.assertEqual(sorted(areas), [(r, c) for r, line in enumerate(rows) for c in range(len(line))])
        boxes = list(areas.values())
        for n, (pos, area) in enumerate(areas.items()):
            self.assertTrue(area.contains(rows[pos[0]][pos[1]]), pos)
            self.assertEqual(area.collidelistall(boxes), [n], pos)          # none reaches into another
        for r, line in enumerate(rows):
            self.assertEqual((areas[r, 0].left, areas[r, len(line) - 1].right), (line[0].left, line[-1].right))     # the block's own edge
            for c in range(len(line) - 1):
                self.assertEqual(areas[r, c].right, areas[r, c + 1].left)
        self.assertEqual({areas[0, c].top for c in range(len(rows[0]))}, {rows[0][0].top})
        last = len(rows) - 1
        self.assertEqual({areas[last, c].bottom for c in range(len(rows[last]))}, {rows[last][0].bottom})
        for who, press in self.both():                                      # every pixel of a gap types one of its two keys
            for c in range(len(rows[1]) - 1):
                a, b = rows[1][c], rows[1][c + 1]
                for x in range(a.right, b.left):
                    board().row, board().col = 0, 0
                    before = typed()
                    press((x, a.centery))
                    self.assertEqual(typed(), before + board().rows[1][c if x < areas[1, c].right else c + 1], (who, x))
                    self.a.on_action("b")

    def test_the_gaps_belong_to_the_keys_beside_them(self):
        self.keyboard(menu_page())
        rows = self.drawn(self.draw)["entry-key"]
        self.check_areas("entry-key", rows, lambda: self.a.entry, lambda: self.a.entry.value)
        self.assertEqual((self.a.entry.value, self.got), ("Amber Harbor", []))

    def test_the_search_keyboards_gaps_too(self):
        self.a.menu = None
        self.a.open_search("")
        rows = self.drawn(self.draw)["key"]
        self.check_areas("key", rows, lambda: self.a.search, lambda: self.a.search.query)

    def test_without_a_pointer_nothing_is_recorded(self):
        pointer.enable(False)
        pointer.keys([[pygame.Rect(0, 0, 9, 9)]], "key")
        self.assertEqual(pointer._hits, [])

    def test_the_keys_still_work(self):
        self.keyboard(menu_page())
        rows = self.a.entry.rows
        at = {rows[r][c]: box.center for (r, c), box in self.keys().items()}
        for who, press in self.both():
            board = self.a.entry
            press(at["q"])
            self.assertEqual(board.value, "Amber Harborq", who)
            press(at["DEL"])
            self.assertEqual(board.value, "Amber Harbor", who)
        self.click(at["OK"])
        self.assertEqual((self.a.entry, self.got), (None, ["Amber Harbor"]))

    def test_b_still_deletes_and_a_right_click_still_closes(self):
        self.keyboard(menu_page())
        self.a.on_action("b")
        self.assertEqual(self.a.entry.value, "Amber Harbo")
        menu = self.a.menu
        self.click((5, 5), button=3)
        self.assertIsNone(self.a.entry)
        self.assertEqual(self.got, [])
        self.assertIs(self.a.menu, menu)

    def test_once_it_is_closed_the_menu_is_left_by_a_click_again(self):
        for who, press in self.both():
            self.keyboard(menu_page())
            parent = self.a.menu.parent
            self.a.on_action("select")
            self.draw()
            press((self.a.canvas.get_width() // 2, 30))
            self.assertIs(self.a.menu, parent, who)

    def test_the_search_keyboard(self):
        self.a.menu = None
        self.a.open_search("amb")
        self.draw()
        keys = [r for r, k, _ in pointer._shown if k == "key"]
        self.assertTrue(keys)
        spots = [p for r in keys for p in ((r.right + 1, r.centery), (r.centerx, r.bottom + 1), (r.x - 2, r.centery))] + [(2, 2)]
        tried = 0
        for menu in (None, menu_page()):                  # (never over a menu today)
            self.a.menu = menu
            self.draw()
            for who, press in self.both():
                for pos in spots:
                    if pointer.at(pos) is None:
                        tried += 1
                        press(pos)
                        self.assertEqual(self.a.search.query, "amb", (who, pos))
                        self.assertIs(self.a.menu, menu, (who, pos))
        self.assertTrue(tried)

    def test_the_editors(self):
        self.a.enter_shelf(next(i for i, s in enumerate(self.a.shelves) if s.id == "nes"))
        self.a.fx.clear()
        tried = 0
        for name, attr, begin in (("cart", "studio", self.a.open_studio), ("desk", "desk_editor", self.a.open_desk_editor)):
            self.a.menu = None
            begin()
            what = getattr(self.a, attr)
            self.assertIsNotNone(what, name)
            for under in (None, menu_page()):
                self.a.menu = under
                self.draw()
                w, h = self.a.canvas.get_size()
                for who, press in self.both():
                    for pos in ((2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3)):
                        if pointer.at(pos) is None:
                            tried += 1
                            press(pos)
                            self.assertIs(getattr(self.a, attr), what, (name, who))
                            self.assertIs(self.a.menu, under, (name, who))
            setattr(self.a, attr, None)
        self.assertTrue(tried)

    def test_the_kiosk_cards(self):
        for screen in ("try", "notice", "combo"):
            for under in (None, menu_page()):
                self.a.menu = under
                if screen == "combo":
                    self.a.ask_kiosk_combo()
                else:
                    self.a.kiosk_screen = screen
                was = (self.a.kiosk_screen, self.a.combo_entry)
                self.draw()
                for who, press in self.both():
                    press((2, 2))
                    self.assertEqual((self.a.kiosk_screen, self.a.combo_entry), was, (screen, who))
                    self.assertIs(self.a.menu, under, (screen, who))
                self.a.kiosk_screen = self.a.combo_entry = None

    def test_a_page_is_not_left_by_a_click_beside_it(self):
        for under in (None, menu_page()):
            self.a.menu = under
            self.a.open_page(lambda c: None)
            page = self.a.page
            self.draw()
            for who, press in self.both():
                press((2, 2))
                self.assertIs(self.a.page, page, who)
            self.a.on_action("b")
            self.assertIsNone(self.a.page)
            self.assertIs(self.a.menu, under)


class RuleTests(test_pointer.Base):
    """Every thing that may stand over a menu, by itself."""

    def app(self, menu):
        app = test_pointer.FakeApp()
        app.menu = SimpleNamespace(items=[SimpleNamespace(kind="action")], sel=0) if menu else None
        pointer.enable(True)
        return app

    def test_each(self):
        for name in pointer.OVER_MENU:
            for menu in (False, True):
                app = self.app(menu)
                setattr(app, name, SimpleNamespace(rows=[["a"]], row=0, col=0))
                pointer.begin_frame(app)
                self.click(app, (640, 700))
                self.assertEqual(app.acts, [], (name, menu))

    def test_none_of_them(self):
        for menu, want in ((True, ["b"]), (False, [])):
            app = self.app(menu)
            pointer.begin_frame(app)
            self.click(app, (640, 700))
            self.assertEqual(app.acts, want)

    def test_nothing_that_may_be_open_was_forgotten(self):
        """Whatever the pointer knows as open is either over a menu or one of the kiosk cards."""
        for name in (*pointer.OPEN, *(k for k, _ in pointer.CLOSES)):
            self.assertIn(name, (*pointer.OVER_MENU, "kiosk_screen", "combo_entry", "menu"))


if __name__ == "__main__":
    unittest.main()

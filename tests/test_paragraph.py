"""Informational text isn't a menu option (owner, 2026-11-25): sentences are a paragraph, a line that only says something is passed over by the cursor, the
mouse, the wheel and a finger. Fake events only; nothing is launched."""
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import folders, menu_look, menus, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.menus import Item, Menu, info  # noqa: E402


def act(label="Row", **k):
    return Item(label, action=lambda: None, **k)


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        for n in ("Alpha.nes", "Bravo.nes"):
            (roms / "nes" / n).write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"), mock.patch.object(menus, "ASK_REST", 0)):
            p.start()
            self.addCleanup(p.stop)
        self.a = App(load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)

    def show(self, *items, **k):
        self.a.menu = Menu("Page", list(items), parent=Menu("Main Menu", [act()]), **k).load()
        self.a.render()
        return self.a.menu


class Cursor(Base):
    def test_it_passes_over_lines(self):
        m = self.show(info("A", lambda: "1"), act("one"), info("B", lambda: "2"), info("C", lambda: "3"), act("two"), info("D", lambda: "4"))
        self.assertEqual(m.sel, 1)                              # not on the first line
        for key, want in (("down", 4), ("down", 1), ("up", 4), ("up", 1), ("r", 4), ("l", 1)):
            self.a.on_action(key)
            self.assertEqual(m.sel, want, key)

    def test_one_choice_only(self):
        m = self.show(info("A", lambda: "1"), act("one"), info("B", lambda: "2"))
        for key in ("down", "up", "l", "r"):
            self.a.on_action(key)
            self.assertEqual(m.sel, 1)

    def test_a_line_that_has_more_to_say(self):
        m = self.show(act("one"), Item("FAIL x", "info", get=lambda: "cut", help="All of it."))
        self.a.on_action("down")
        self.assertEqual(m.sel, 1)

    def test_only_lines_scroll(self):
        m = self.show(*[info(f"L{i}", lambda i=i: str(i)) for i in range(14)])
        seen = set()
        for _ in range(13):
            self.a.on_action("down")
            self.a.render()
            seen.add(m.top)
        self.assertEqual(max(seen), 14 - menu_look.ROWS)
        self.a.on_action("a")
        self.assertIs(self.a.menu, m)

    def test_the_lines_at_both_ends_can_be_seen(self):
        m = self.show(*[info(f"L{i}", lambda: "") for i in range(3)], *[act(f"R{i}") for i in range(9)], *[info(f"E{i}", lambda: "") for i in range(3)])
        self.assertEqual((m.sel, m.top), (3, 0))
        for _ in range(8):
            self.a.on_action("down")
        self.a.render()
        self.assertEqual((m.sel, m.top), (11, 15 - menu_look.ROWS))
        for _ in range(8):
            self.a.on_action("up")
        self.a.render()
        self.assertEqual((m.sel, m.top), (3, 0))

    def test_rows_that_change(self):
        """A remembered place, rows that went, rows that became lines."""
        m = self.show(act("one"), act("two"), act("three"))
        m.sel = 2
        m.items[:] = [act("one"), info("A", lambda: ""), info("B", lambda: "")]
        self.a.render()
        self.assertEqual(m.sel, 0)
        m.sel = 7
        self.a.on_action("a")
        self.assertEqual(m.sel, 0)

    def test_a_list_that_fills_while_the_page_is_open(self):
        """As the Wi-Fi list: words first, then rows, then none; the cursor is where there is a choice."""
        m = self.show(paragraph=("Scanning ...",))
        self.a.on_action("down")
        m.items, m.paragraph = [info("Near", lambda: "3"), act("one"), act("two")], ()
        self.a.render()
        self.assertEqual(m.sel, 1)
        self.a.on_action("down")
        m.items = [info("Near", lambda: "1"), act("one")]
        self.a.on_action("up")                             # (a press before the next frame)
        self.assertEqual(m.sel, 1)
        m.items, m.paragraph = [], ("None found.",)
        self.a.render()
        self.a.on_action("up")
        self.assertIs(self.a.menu, m)
        self.a.on_action("b")
        self.assertIsNot(self.a.menu, m)

    def test_any_pages(self):
        """Made-up pages of every mix, any keys: never on a line when there is a choice, never beyond the rows, no crash."""
        rng = random.Random(7)
        for _ in range(150):
            items = [rng.choice((lambda: info("L", lambda: "x"), act, lambda: Item("T", "toggle", get=lambda: False, set=lambda v: None),
                                 lambda: Item("H", "info", get=lambda: "", help="more")))() for _ in range(rng.randint(1, 14))]
            m = self.show(*items, paragraph=tuple("Some words here. " * rng.randint(1, 9) for _ in range(rng.randint(0, 3))), sel=rng.randint(0, 20))
            for _ in range(12):
                self.a.on_action(rng.choice(("up", "down", "l", "r", "left", "right")))
                self.a.render()
                self.assertTrue(0 <= m.sel < len(items))
                if any(menus.choosable(i) for i in items):
                    self.assertTrue(menus.choosable(items[m.sel]))
                    self.assertTrue(m.top <= m.sel, (m.top, m.sel))
                self.assertTrue(0 <= m.top <= max(0, len(items) - 1))


class Mouse(Base):
    def at(self, i):
        return next((r.center for r, k, a in pointer._shown if k == "row" and a == i), None)

    def test_a_line_is_nothing_to_point_at(self):
        m = self.show(info("A", lambda: "1"), act("one"), info("B", lambda: "2"), act("two"))
        self.a.render()
        self.assertEqual([self.at(i) is not None for i in range(4)], [False, True, False, True])
        y = [r.centery for r, k, a in pointer._shown if k == "row"]
        x = self.at(1)[0]
        for pos in ((x, (y[0] + y[1]) // 2), (x, y[0] - (y[1] - y[0]) // 2)):              # the lines between and above
            for kind in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
                more = {"buttons": (0, 0, 0), "rel": (1, 0)} if kind == pygame.MOUSEMOTION else {"button": 1}
                self.a.pointer.handle(self.a, pygame.event.Event(kind, pos=pos, touch=False, **more))
            self.assertEqual((self.a.menu, m.sel), (m, 1))

    def test_a_hit_of_the_page_before(self):
        """What was drawn says row 0, the page has a line there now."""
        m = self.show(info("A", lambda: "1"), act("one"))
        self.assertFalse(self.a.pointer._choose(self.a, 0))
        self.assertEqual(m.sel, 1)
        self.a.pointer._click(self.a, (pygame.Rect(0, 0, 9, 9), "row", 0), (1, 1))
        self.assertEqual((self.a.menu, m.sel), (m, 1))

    def test_the_wheel(self):
        m = self.show(act("one"), info("A", lambda: ""), act("two"))
        self.a.pointer.handle(self.a, pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1, which=0, touch=False))
        self.assertEqual(m.sel, 2)

    def test_the_wheel_on_a_page_with_one_choice_or_none(self):
        for items, want in (([info("A", lambda: ""), act("one"), info("B", lambda: "")], {1}), ([info(f"L{i}", lambda: "") for i in range(3)], {0, 1, 2})):
            m = self.show(*items)
            for y in (-1, -1, 1, 1, 1, -1):
                self.a.pointer.handle(self.a, pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=y, which=0, touch=False))
                self.a.render()
                self.assertIn(m.sel, want)
                self.assertIs(self.a.menu, m)

    def test_a_finger_on_a_line(self):
        m = self.show(info("A", lambda: "1"), act("one"), info("B", lambda: "2"))
        self.a.render()
        w, h = self.a.canvas.get_size()
        row = next(r for r, k, a in pointer._shown if k == "row" and a == 1)
        for y in (row.centery - row.h, row.centery + row.h):              # the line above, the line below
            for kind in (pygame.FINGERDOWN, pygame.FINGERUP):
                self.a.pointer.handle(self.a, pygame.event.Event(kind, x=row.centerx / w, y=y / h, dx=0, dy=0, finger_id=1, touch_id=1))
            self.assertEqual((self.a.menu, m.sel), (m, 1))

    def test_the_paragraph_is_nothing_to_point_at(self):
        m = self.show(act("one"), act("two"), paragraph=("Some words.", "And more."))
        self.a.render()
        self.assertEqual(len([1 for _, k, _ in pointer._shown if k == "row"]), 2)
        self.assertIsNotNone(m)


class Paragraph(Base):
    def test_the_rows_begin_lower_and_fewer_fit(self):
        tops = []
        for words in ((), ("One line.",), ("One line.", "Two lines.")):
            self.show(*[act(f"R{i}") for i in range(12)], paragraph=words)
            self.a.render()
            rows = [r for r, k, _ in pointer._shown if k == "row"]
            tops.append((rows[0].top, len(rows)))
            self.assertLess(max(r.bottom for r in rows), menu_look.Px(menu_look.HELP_Y))      # clear of the help line
        self.assertEqual([n for _, n in tops], [8, 7, 6])
        self.assertTrue(tops[0][0] < tops[1][0] < tops[2][0])

    def test_long_sentences_are_wrapped_not_cut(self):
        words = "Looks up all games again and puts new pictures over the ones CartShelf downloaded, the old ones can't be brought back afterwards."
        lines = menu_look.paragraph(Menu("x", [], paragraph=(words,)), self.a.canvas.get_width())
        self.assertEqual(" ".join(lines), words)
        self.assertGreater(len(lines), 1)

    def test_a_long_path_is_parted(self):
        f, wide = menu_look.font(menu_look.Px(menu_look.PARA)), self.a.canvas.get_width() - menu_look.Px(120)
        for path in ("Found at: C:" + "/a_rather_long_folder_name" * 9 + "/mGBA.exe", "x" * 400, "D:" + chr(92) + "y" * 300):
            lines = menu_look.paragraph(Menu("x", [], paragraph=(path,)), self.a.canvas.get_width())
            self.assertEqual("".join(lines).replace(" ", ""), path.replace(" ", ""))
            self.assertTrue(all(f.size(ln)[0] <= wide for ln in lines), lines)
        self.show(act("one"), paragraph=("x" * 900,))                 # more than a page of it: the row is still there
        self.a.render()
        self.assertTrue([1 for _, k, _ in pointer._shown if k == "row"])

    def test_a_page_of_words_only(self):
        for key, stays in (("up", True), ("down", True), ("l", True), ("a", False), ("b", False)):
            m = self.show(paragraph=("No networks found.",))
            self.a.on_action(key)
            self.assertEqual(self.a.menu is m, stays, key)
        self.a.render()

    def test_every_row_can_still_be_reached(self):
        m = self.show(*[act(f"R{i}") for i in range(12)], paragraph=("Words. " * 60,) * 2)
        for i in range(12):
            self.a.render()
            self.assertTrue([1 for _, k, a in pointer._hits if k == "row" and a == m.sel], i)
            self.a.on_action("down")


class Pages(Base):
    """The pages whose sentences were rows."""

    def walk(self):
        for menu, item in menus.walk_items(self.a):
            yield menu, item

    def test_no_sentence_is_a_row(self):
        for menu, item in self.walk():
            if item.kind == "info" and not item.help and not getattr(menu, "numbered", False):
                item.load()
                self.assertTrue(item.shown(), (menu.title, item.label))          # a line has a value

    def test_delete_folder_asks_with_cancel_chosen(self):
        fid = folders.new(self.a.cfg.data_dir, "Puzzles", folders.COLOURS[0][0], [])
        self.a.build_shelves()
        shelf = next(s for s in self.a.shelves if s.id == folders.shelf_id(fid))
        self.a.menu = menus.this_folder(self.a, shelf).load()
        self.a.menu.sel = next(i for i, it in enumerate(self.a.menu.items) if it.label == "Delete folder")
        self.a.on_action("a")
        m = self.a.menu
        self.assertEqual((m.paragraph, m.items[m.sel].label), (("The folder Puzzles goes.", "Its games stay on their own shelves."), "Cancel"))
        self.a.on_action("a")
        self.assertEqual((self.a.menu.title, len(folders.load(self.a.cfg.data_dir)["folders"])), ("This folder", 1))
        self.a.on_action("a")
        self.a.on_action("down")
        self.a.on_action("a")
        self.assertEqual((self.a.menu, folders.load(self.a.cfg.data_dir)["folders"]), (None, []))

    def test_the_rom_page_opens_on_a_choice_that_changes_nothing(self):
        m = rom_setup.page(self.a, found=[(Path("D:/Games/roms"), 5)], first=False).load()
        menus.steady(m)
        self.assertEqual(m.items[m.sel].label, str(self.a.cfg.roms_dir))      # the folder in use: A opens the picker, nothing changes yet
        m = rom_setup.page(self.a, found=[(Path("D:/Games/roms"), 5)], first=True).load()
        menus.steady(m)
        self.assertEqual(m.items[m.sel].label, "Continue" if getattr(self.a, "build", "") == "pc" else "Use this")   # (PC: the places page, 2026-11-28)
        m = rom_setup.page(self.a, found=[], first=True).load()
        self.assertTrue(m.paragraph)

    def test_a_question_opens_on_no(self):
        from cartshelf.pc import custom_menus
        m = custom_menus._confirm(self.a, "Remove Pinecone Paint?", "It leaves CartShelf.", "Remove it", lambda: None).load()
        self.assertEqual((m.paragraph, m.items[m.sel].label), (("It leaves CartShelf.",), "Cancel"))


class OnTheHandheld(Cursor):
    profile = "rg34xx-sp"


class PagesOnTheHandheld(Pages):
    profile = "rg34xx-sp"


del Base

if __name__ == "__main__":
    unittest.main()

"""Two menus, pages, panels or cards are never open on top of each other (owner, 2026-11-23): the ones that open by themselves, after a button that
is held or a game that ended, only when nothing else is."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import hold_menu  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

NAMES = ("menu", "page", "switcher", "resume_prompt", "studio", "search", "entry", "wizard", "desk_editor", "kiosk_screen", "combo_entry",
         "loading", "scanning", "filter_pick")


class Base(unittest.TestCase):
    profile = "rg34xx-sp"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        roms = Path(tmp.name, "roms")
        for sid, names in (("gba", ("A", "B", "C", "D")), ("nes", ("E",))):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / f"{n}.{sid}").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(tmp.name, "data")), dry_run=True, profile=self.profile), headless=True)
        self.app.cfg.animations = False
        self.down = set()
        self.app.input.is_down = lambda a: a in self.down
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.app.fx.items.clear()
        self.app.state.recents = [g.key for g in self.app.shelf.games[:2]]
        self.app.build_shelves()

    def open(self):
        """What is open now."""
        return [n for n in NAMES if getattr(self.app, n, None) not in (None, False)]

    def pass_time(self, seconds, step=0.05):
        end = self.app.t + seconds
        while self.app.t < end:
            self.app.update(step, time.monotonic())

    def press(self, a):
        self.down.add(a)
        self.app.on_action(a)


class Held(Base):
    OTHERS = ("y", "l", "start")

    def test_every_pair_of_buttons(self):
        """One is held on, the other pressed shortly after it: at most one thing is open, and it stays one when the first is let go."""
        for first in ("r", "start", "select"):
            for second in ("y", "l", "start", "r", "select", "a"):
                for wait in (0.1, 0.3):
                    if second == first:
                        continue
                    with self.subTest(first=first, second=second, wait=wait):
                        self.setUp()
                        self.press(first)
                        self.pass_time(wait)
                        self.press(second)
                        for _ in range(30):
                            self.pass_time(0.05)
                            self.assertLessEqual(len(self.open()), 1, self.open())
                        self.down.clear()
                        self.pass_time(0.3)
                        self.assertLessEqual(len(self.open()), 1, self.open())

    def test_start_let_go_over_the_search(self):
        self.press("start")
        self.pass_time(0.1)
        self.press("l")
        self.assertEqual(self.open(), ["search"])
        self.down.discard("start")
        self.pass_time(0.2)
        self.assertEqual(self.open(), ["search"])               # no menu over it

    def test_r_held_into_the_cart_editor(self):
        self.press("r")
        self.pass_time(0.1)
        self.press("y")
        self.pass_time(1.5)
        self.assertEqual(self.open(), ["studio"])

    def test_select_held_into_the_search_spins_nothing(self):
        self.press("select")
        self.pass_time(0.1)
        self.press("l")
        self.pass_time(1.5)
        self.assertEqual(self.open(), ["search"])
        self.assertIsNone(self.app._spin)

    def test_alone_each_does_what_it_always_did(self):
        self.press("r")
        self.pass_time(1.2)
        self.assertEqual(self.open(), ["filter_pick"])
        self.setUp()
        self.press("start")
        self.pass_time(1.2)
        self.assertEqual(self.open(), ["switcher"])
        self.setUp()
        self.press("start")
        self.pass_time(0.1)
        self.down.clear()
        self.pass_time(0.1)
        self.assertEqual(self.open(), ["menu"])
        self.setUp()
        with mock.patch.object(self.app, "random_game") as spin:
            self.press("select")
            self.pass_time(1.2)
        spin.assert_called_once()
        self.setUp()
        was = self.app.sort_of("gba")
        self.press("r")
        self.down.clear()
        self.pass_time(0.1)
        self.assertNotEqual(self.app.sort_of("gba"), was)
        self.setUp()
        self.press("select")
        self.down.clear()
        self.pass_time(0.1)
        self.assertEqual(len(self.app.state.favorites), 1)

    def test_whatever_is_open_nothing_comes_over_it(self):
        for name in NAMES:
            with self.subTest(name):
                self.setUp()
                app = self.app
                thing = SimpleNamespace() if name != "kiosk_screen" else "notice"
                with mock.patch.object(app, name, thing, create=True):
                    self.assertTrue(app.covered())
                    app.open_filter_pick()
                    app.open_switcher()
                    got = [n for n in NAMES if n != name and getattr(app, n, None) not in (None, False)]
                self.assertEqual(got, [])
        self.assertFalse(self.app.covered())

    def test_the_list_is_the_tv_remotes(self):
        self.assertLessEqual(set(NAMES), set(hold_menu.OVER))


class GameEnded(Base):
    def test_a_failed_game_is_said_while_something_is_open(self):
        app, game = self.app, self.app.game
        app.open_menu()
        app._game_ended(game, False, "Emulator exited with code 1")
        self.assertEqual(self.open(), ["menu"])
        self.assertIn("code 1", app.toast[0])
        app.menu = None
        app._game_ended(game, False, "Emulator exited with code 1")
        self.assertEqual(self.open(), ["loading"])
        self.assertEqual(app.loading["error"], "Emulator exited with code 1")


class Mouse(Base):
    profile = "pc"

    def right(self):
        with mock.patch("cartshelf.pointer.at", return_value=(pygame.Rect(0, 0, 9, 9), "item", 1)):
            self.app.pointer._press(self.app, (5, 5), "mouse", 3, time.monotonic())

    def test_a_right_click_only_closes_what_is_open(self):
        app = self.app
        before = [s.id for s in app.shelves]
        for what, open_it in (("menu", app.open_menu), ("search", lambda: app.open_search("a")), ("studio", lambda: app.open_studio()),
                              ("switcher", app.open_switcher), ("filter_pick", app.open_filter_pick), ("page", app.open_stats),
                              ("combo_entry", app.ask_kiosk_combo), ("kiosk_screen", app.show_kiosk_notice)):
            with self.subTest(what):
                open_it()
                self.assertEqual(self.open(), [what])
                self.right()
                self.assertEqual(self.open(), [])
                self.assertEqual([s.id for s in app.shelves], before)       # the search showed no matches
        self.right()                                                        # the next one opens the card
        self.assertTrue(app.menu.card)
        self.right()
        self.assertEqual(self.open(), [])

    def test_a_right_click_never_confirms_what_is_typed(self):
        app, got = self.app, []
        app.open_menu()
        app.open_keyboard("Name", "half", got.append)
        self.right()
        self.assertEqual((got, self.open()), ([], ["menu"]))
        self.right()
        self.assertEqual(self.open(), [])

    def test_no_card_over_the_filter_picker(self):
        app = self.app
        app.open_filter_pick()
        self.assertEqual(self.open(), ["filter_pick"])
        self.assertFalse(app.pointer._carousel(app))
        self.right()
        self.assertEqual(self.open(), [])
        self.right()
        self.assertEqual(self.open(), ["menu"])
        self.assertTrue(app.menu.card)


class Kiosk(Base):
    def test_its_cards_are_in_the_menus_place(self):
        app = self.app
        app.open_menu()
        app.render()
        for what in ("notice", "combo"):
            if what == "notice":
                app.show_kiosk_notice()
            else:
                app.kiosk_screen = None
                app.ask_kiosk_combo()
            app.render()
            app.render()
            with mock.patch("cartshelf.kiosk_look.draw_notice"), mock.patch("cartshelf.kiosk_look.draw_combo_entry"):
                app.render()
            self.assertEqual({tuple(app.canvas.get_at((x, y)))[:3] for x in range(0, 720, 40) for y in range(0, 480, 40)}, {(18, 18, 26)}, what)


if __name__ == "__main__":
    unittest.main()

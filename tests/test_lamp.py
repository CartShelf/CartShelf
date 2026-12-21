"""#24: the lamp goes out (lamp.py)."""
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

from cartshelf import lamp, motion, screensaver  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("lamp",)
    SIZE = (720, 480)
    LITE = False

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo"):
            (base / "roms" / "gba" / f"{n}.gba").write_bytes(b"x")
        self.clock = 1000.0
        for target, name, value in ((motion, "MOVES", {"lite": self.MOVES, "pc": (), "android": ()}), (motion, "now", lambda: self.clock),
                                    (lamp, "lite", lambda app: self.LITE)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        a.cfg.motion = "full"
        if self.SIZE != (720, 480):
            a.canvas = pygame.Surface(self.SIZE)
            a.cfg.width, a.cfg.height = self.SIZE
            a.renderer = type(a.renderer)(a.cfg, a.theme)
        a.saver = screensaver.Saver("dim", 1, 60, clock=lambda: self.clock)
        a.enter_shelf([s.id for s in a.shelves].index("gba"))
        a.t += 10
        for g in a.shelf.games:
            a.renderer.art._base(g)
        a.renderer.art.scaled.clear()
        for _ in range(8):
            self.frame()

    def frame(self):
        a = self.app
        a.toast = None
        a.saver.update(busy=False)
        lamp.tick(a)
        a.render()
        return pixels(a.canvas)

    def idle(self):
        self.clock += 61
        return self.frame()

    def bright(self, x, y):
        return sum(self.app.canvas.get_at((int(x), int(y)))[:3])

    def out(self):
        self.idle()
        self.clock += 0.81
        return self.frame()


class LampTests(Base):
    def test_it_closes_to_a_pool_and_stays(self):
        lit = self.frame()
        self.assertEqual(self.idle(), lit)                      # the first frame is the shelf
        self.assertNotEqual(lamp.moving(self.app), self.LITE)
        seen = []
        for _ in range(8):
            self.clock += 0.1
            seen.append(self.frame())
        self.clock += 0.1
        last = self.frame()
        self.assertGreaterEqual(len(set(seen)), 5)
        self.assertFalse(lamp.moving(self.app))
        x, y, _ = self.app.lamp.pool
        self.assertGreater(self.bright(x, y), 100)
        w, h = self.SIZE
        for px, py in ((3, 3), (w - 4, 3), (3, h - 4), (w - 4, h - 4)):
            self.assertLess(self.bright(px, py), 40)
        with mock.patch.object(self.app.renderer, "draw", side_effect=AssertionError):      # nothing is drawn any more
            self.clock += 5
            self.assertEqual(self.frame(), last)

    def test_a_new_minute_draws_the_still_picture_again_once(self):
        """The bar clock in the spotlight follows the time (SP 6 2026-12-18: it stayed at the minute it went idle)."""
        self.out()
        for _ in range(3):
            self.clock += 0.1
            self.frame()
        if self.app.lamp.still is None:
            self.skipTest("this build keeps no still picture")
        with mock.patch.object(type(self.app.renderer), "clock_text", lambda r: "9:99"):
            drawn = []
            real = self.app.renderer.draw
            with mock.patch.object(self.app.renderer, "draw", side_effect=lambda *a, **k: (drawn.append(1), real(*a, **k))[1]):
                self.frame()
                self.frame()
                self.frame()
            self.assertEqual(len(drawn), 1)                   # once for the new minute, then the kept picture again
            self.assertEqual(self.app.lamp.clock, "9:99")

    def test_the_middle_is_as_it_was_and_it_only_gets_darker(self):
        lit = self.app.canvas.copy()
        self.out()
        x, y, _ = self.app.lamp.pool
        a, b = lit.get_at((int(x), int(y))), self.app.canvas.get_at((int(x), int(y)))
        self.assertLess(max(abs(a[k] - b[k]) for k in range(3)), 24)
        for px in range(0, self.SIZE[0], 37):
            for py in range(0, self.SIZE[1], 41):
                for k in range(3):
                    self.assertLessEqual(self.app.canvas.get_at((px, py))[k], lit.get_at((px, py))[k])

    def test_the_first_press_wakes_and_does_nothing_else(self):
        lit = self.frame()
        self.out()
        self.assertTrue(self.app.saver.note_input())
        first = self.frame()
        self.clock += 0.05
        second = self.frame()
        if not self.LITE:
            self.assertNotEqual(first, lit)
            self.assertNotEqual(first, second)
            self.assertTrue(lamp.moving(self.app))
        self.clock += 0.2
        self.assertEqual(self.frame(), lit)
        self.assertIsNone(self.app.lamp)

    def test_blank_afterwards_as_before(self):
        self.out()
        self.clock += 60
        self.frame()
        self.assertIsNone(self.app.lamp)
        self.assertEqual(max(pixels(self.app.canvas)), 0)

    def test_never_blank_goes_to_the_plain_dim(self):
        self.app.saver.blank_s = 0
        self.out()
        self.clock += 200
        self.frame()
        self.assertIsNotNone(self.app.lamp)
        self.clock += 100
        got = self.frame()
        self.assertIsNone(self.app.lamp)
        x, y, _ = lamp._pool(self.app)
        self.assertGreater(self.bright(x, y), 0)
        self.clock += 100
        self.assertEqual(self.frame(), got)

    def test_other_screens_calm_and_off_have_the_plain_dim(self):
        def menu():
            self.app.on_action("start")

        def studio():
            self.app.open_studio()

        def calm():
            self.app.cfg.motion = "calm"

        def off():
            self.app.cfg.animations = False
        for what in (menu, studio, calm, off):
            what()
            self.frame()
            self.idle()
            self.assertIsNone(self.app.lamp, what.__name__)
            self.assertEqual(self.app.saver.state, "dim")
            self.app.saver.note_input()
            self.app.menu = None
            self.app.close_studio()
            self.app.cfg.motion, self.app.cfg.animations = "full", True
            self.frame()

    def update_frame(self):
        """A whole frame as the App runs it (App.update: the saver, the idle closing the menu, the lamp), then drawn."""
        a = self.app
        a.toast = None
        a.update(0.05, self.clock)
        a.render()
        return pixels(a.canvas)

    def test_idle_closes_the_start_menu_and_the_shelf_it_was_opened_on_idles(self):
        """Owner 2026-12-21: no spotlight on a menu row; the menu closes, back to what was showing, which then idles."""
        a = self.app
        shelf_id, index = a.shelf.id, a.index
        a.on_action("start")
        a.menu.sel = 5
        a.menu_action("a")                                 # a page under the START menu
        self.update_frame()
        self.assertIsNotNone(a.menu)
        self.clock += 61
        self.update_frame()
        self.assertIsNone(a.menu)
        self.assertEqual((a.mode, a.shelf.id, a.index), ("shelf", shelf_id, index))
        self.assertIsNotNone(a.lamp)                       # the shelf's spotlight round its cart
        self.assertEqual(a.lamp.pool, lamp._pool(a))
        self.assertTrue(a.saver.note_input())              # the waking press does nothing else
        self.update_frame()
        self.assertIsNone(a.menu)
        self.assertEqual((a.mode, a.shelf.id, a.index), ("shelf", shelf_id, index))

    def test_idle_closes_the_menu_on_the_systems_page_too(self):
        a = self.app
        a.on_action("b")                                   # back to the Systems page
        self.update_frame()
        self.assertEqual(a.mode, "home")
        home_i = a.home_i
        a.on_action("start")
        self.update_frame()
        self.clock += 61
        self.update_frame()
        self.assertIsNone(a.menu)
        self.assertEqual((a.mode, a.home_i), ("home", home_i))

    def test_a_page_of_the_menu_closes_too(self):
        a = self.app
        a.on_action("start")
        a.open_page(lambda c: c.fill((40, 40, 40)))
        self.update_frame()
        self.clock += 61
        self.update_frame()
        self.assertIsNone(a.page)
        self.assertIsNone(a.menu)
        self.assertEqual(a.mode, "shelf")

    def test_before_idle_nothing_closes(self):
        a = self.app
        a.on_action("start")
        self.clock += 59
        self.update_frame()
        self.assertIsNotNone(a.menu)

    def test_a_menu_that_opens_itself_ends_it(self):
        self.out()
        self.app.on_action("start")
        self.frame()
        self.assertIsNone(self.app.lamp)

    def test_a_game_that_starts_ends_it(self):
        self.out()
        self.app.saver.update(busy=True)
        self.app.pending = (self.app.game, 1e9)
        lamp.tick(self.app)
        self.assertIsNone(self.app.lamp)

    def test_the_slideshow_waits_for_it(self):
        s = self.app.saver = screensaver.Saver("show", 1, 60, clock=lambda: self.clock, art=[screensaver.Art("x.png")])
        with mock.patch("cartshelf.screensaver_look.draw") as show:
            self.idle()
            self.assertEqual(s.state, "show")
            self.clock += 0.4
            self.frame()
            self.assertFalse(show.called)
            self.clock += 0.41
            self.frame()
            self.clock += 0.1
            self.frame()
            self.assertTrue(show.called)
            self.assertIsNone(self.app.lamp)
            self.assertAlmostEqual(s.clock() - s.started, 0.11, places=2)

    def test_the_systems_page(self):
        self.app.mode = "home"
        for _ in range(6):
            self.frame()
        self.out()
        self.assertIsNotNone(self.app.lamp)
        x, y, _ = self.app.lamp.pool
        self.assertAlmostEqual(x, self.SIZE[0] / 2)
        self.assertGreater(self.bright(x, y), self.bright(5, 5))

    def test_idle_again_while_the_light_comes_back(self):
        self.out()
        self.app.saver.note_input()
        self.frame()
        self.app.saver.last_input -= 61
        self.frame()
        m = self.app.lamp
        self.assertIsNone(m.woke)
        self.assertIsNone(m.still)


class WideTests(LampTests):
    SIZE = (852, 480)


class UprightTests(LampTests):
    SIZE = (480, 900)


class SpTests(LampTests):
    LITE = True

    def test_never_blank_goes_to_the_plain_dim(self):
        """SP (owner 2026-12-18): the spotlight stays until the handheld sleeps, never the plain dim or black."""
        self.app.saver.blank_s = 0
        self.out()
        self.clock += 1200
        self.frame()
        self.assertIsNotNone(self.app.lamp)
        self.assertIsNotNone(self.app.lamp.still)
        self.assertLessEqual(len(self.app.lamp.ready), lamp.STEPS)     # the steps, kept for the wake

    def test_other_screens_calm_and_off_have_the_plain_dim(self):
        """SP: other screens and Idle look = Dim have the plain dim; Motion Calm / Off keep the spotlight (Off: at once)."""
        def menu():
            self.app.on_action("start")

        def studio():
            self.app.open_studio()

        def dim():
            self.app.cfg.screensaver_style = "dim"
        for what in (menu, studio, dim):
            what()
            self.frame()
            self.idle()
            self.assertIsNone(self.app.lamp, what.__name__)
            self.assertEqual(self.app.saver.state, "dim")
            self.app.saver.note_input()
            self.app.menu = None
            self.app.close_studio()
            self.app.cfg.screensaver_style = "lamp"
            self.frame()
        for motion_ in ("calm", "off"):
            self.app.cfg.motion = motion_
            self.app.cfg.animations = motion_ != "off"
            self.idle()
            self.assertIsNotNone(self.app.lamp, motion_)
            if motion_ == "off":
                self.assertEqual(lamp.closed(self.app, self.app.lamp), 1.0)
            self.app.saver.note_input()
            self.frame()

    def test_the_light_opens_back_up_through_the_steps(self):
        """SP (owner 2026-12-19): not abrupt, not long: WAKE_SP back through the pictures made for the close."""
        lit = self.frame()
        self.idle()
        for _ in range(8):                               # it closes step by step, as on the SP
            self.clock += lamp.SECONDS / lamp.STEPS
            self.frame()
        made = len(self.app.lamp.ready)
        self.assertEqual(made, lamp.STEPS)
        self.app.saver.note_input()
        seen = []
        with mock.patch.object(lamp, "light", side_effect=AssertionError("made in the wake")):
            for _ in range(7):
                seen.append(self.frame())
                self.assertTrue(lamp.moving(self.app) or self.app.lamp is None)
                self.clock += lamp.WAKE_SP / 5
        self.assertEqual(len(self.app.lamp.ready) if self.app.lamp else made, made)
        self.assertGreaterEqual(len(set(seen)), 4)
        self.assertIsNone(self.app.lamp)
        self.assertEqual(self.frame(), lit)

    def test_steps(self):
        self.idle()
        seen = []
        for _ in range(30):
            seen.append(lamp.closed(self.app, self.app.lamp))
            self.clock += 0.03
        self.assertEqual(len(set(seen)), lamp.STEPS + 1)


class OffTests(Base):
    MOVES = ()

    def test_as_before(self):
        lit = self.frame()
        self.out()
        self.assertIsNone(self.app.lamp)
        self.app.saver.note_input()
        self.assertEqual(self.frame(), lit)


class AheadTests(Base):
    """SP: the steps are made in the last seconds before the dim."""
    LITE = True

    def test_one_picture_a_frame_and_the_same_ones(self):
        a = self.app
        a.saver.last_input = self.clock
        lamp.tick(a)
        self.assertIsNone(a.lamp_ahead)
        self.clock += a.saver.minutes * 60 - lamp.AHEAD + 0.1
        a.saver.update()
        counts = []
        for _ in range(9):
            lamp.tick(a)
            counts.append(len(a.lamp_ahead.ready))
        self.assertEqual(counts, [0, 1, 2, 3, 4, 5, 6, 6, 6])
        fresh = lamp.Lamp(pool=lamp._pool(a), size=a.canvas.get_size())
        for k, pic in a.lamp_ahead.ready.items():
            q = next(lamp.ease_in_out(n / lamp.STEPS) for n in range(1, 7) if round(lamp.ease_in_out(n / lamp.STEPS) * 200) == k)
            self.assertEqual(pixels(pic), pixels(lamp.picture(fresh, q)))
        self.clock += lamp.AHEAD
        a.saver.update()
        lamp.tick(a)
        self.assertEqual(len(a.lamp.ready), 6)
        self.assertIsNone(a.lamp_ahead)
        with mock.patch.object(lamp, "light", side_effect=AssertionError("made late")):
            for _ in range(10):
                lamp.draw(a)
                self.clock += 0.1
        self.assertIsNotNone(a.lamp.still)

    def test_a_press_throws_them_away_and_another_cart_starts_again(self):
        a = self.app
        self.clock = a.saver.last_input + a.saver.minutes * 60 - 1
        for _ in range(4):
            lamp.tick(a)
        self.assertEqual(len(a.lamp_ahead.ready), 3)
        a.saver.note_input()
        lamp.tick(a)
        self.assertIsNone(a.lamp_ahead)

    def test_made_for_the_shelf_while_a_menu_is_open(self):
        """The idle closes the menu (App._idle_closes_menu): the steps are the shelf's, made under it."""
        a = self.app
        a.on_action("start")
        self.clock = a.saver.last_input + a.saver.minutes * 60 - 1
        for _ in range(8):
            lamp.tick(a)
        self.assertEqual(len(a.lamp_ahead.ready), 6)
        a.menu = None
        self.assertEqual(a.lamp_ahead.pool, lamp._pool(a))

    def test_not_elsewhere(self):
        a = self.app
        self.clock = a.saver.last_input + a.saver.minutes * 60 - 1
        for change in (lambda: setattr(a.cfg, "screensaver_style", "dim"), lambda: setattr(a.saver, "minutes", 0)):
            change()
            lamp.tick(a)
            self.assertIsNone(a.lamp_ahead)
            a.cfg.screensaver_style = "lamp"
        with mock.patch.object(lamp, "lite", lambda app: False):
            a.saver.minutes = 1
            lamp.tick(a)
            self.assertIsNone(a.lamp_ahead)


if __name__ == "__main__":
    unittest.main()

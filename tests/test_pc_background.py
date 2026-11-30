"""PC: CartShelf as the desktop background (pc/background.py, owner 2026-11-23), headless, with a made-up Windows."""
import ctypes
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
import pygame  # noqa: E402

from cartshelf import backup, config, display_mode, menus  # noqa: E402
from cartshelf.pc import background, pause  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402

ME = 77
ROOT = Path(__file__).resolve().parent.parent
try:
    from cartshelf.pc import desk_win
    Monitor = desk_win.Monitor
except (ImportError, AttributeError, ValueError):            # not Windows
    desk_win = None
    from collections import namedtuple

    class Monitor(namedtuple("M", "id number rect work main")):
        name = "Display"
ONE = Monitor("id-one", 1, (0, 0, 1920, 1080), (0, 0, 1920, 1040), True)
TWO = Monitor("id-two", 2, (1920, 0, 4480, 1440), (1920, 0, 4480, 1400), False)


class FakeDesk:
    def __init__(self):
        self.mons, self.focus, self.front, self.icon, self.hooked = [ONE, TWO], 0, [], None, None
        self.log, self.small, self.locked, self.place_rect, self.answer = [], set(), set(), (100, 100, 900, 600), -1
        self.areas, self.low = [], []

    def monitors(self):
        return list(self.mons)

    def monitor_of(self, h):
        return self.mons[0] if self.mons else None

    def rect(self, h):
        return self.place_rect

    def foreground(self):
        return self.focus

    def taskbars(self):
        return []

    def auto_hides(self):
        return False

    def attach(self, h, tell, arrow=None):
        self.hooked, self.tell, self.arrow = h, tell, arrow
        return True

    def detach(self):
        self.hooked = self.icon = None

    def place(self, h, rect):
        self.log.append(("place", rect))

    def under(self, h, area):
        self.areas.append(area)
        return list(self.low)

    def sink(self, h):
        self.low = []
        self.log.append(("sink", h))

    def show_at(self, h, rect, focus=True):
        self.log.append(("show", rect, focus))

    def in_front(self, h, area):
        self.areas.append(area)
        return [x for x in self.front if x not in self.small]

    def owner_pid(self, h):
        return h * 10

    def iconic(self, h):
        return h in self.small

    def may_minimise(self, h):
        return h not in self.locked

    def minimise(self, h):
        self.log.append(("min", h))
        self.small.add(h)
        return True

    def put_back(self, h):
        self.log.append(("back", h))
        self.small.discard(h)
        return True

    def double_click(self):
        return 0.5

    def tray_on(self, h, tip):
        self.icon = tip
        return True

    def popup(self, h, rows):
        self.rows = rows
        return self.answer


class Base(unittest.TestCase):
    def setUp(self):
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name, "roms")
        (roms / "gba").mkdir(parents=True)
        for n in ("A", "B", "C"):
            (roms / "gba" / f"{n}.gba").write_bytes(b"")
        self.roms, self.data = str(roms), str(Path(tmp.name, "data"))
        with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            self.app = App(config.load_config(self.roms, self.data, True, True, 1, False), headless=True)
        self.addCleanup(pygame.quit)
        self.assertIsNone(self.app.back)                          # headless: never
        p = mock.patch.object(background.Background, "_hwnd", staticmethod(lambda: ME))
        p.start()
        self.addCleanup(p.stop)
        self.desk = FakeDesk()
        self.back = self.app.back = background.Background(self.app, self.desk)
        p = mock.patch.object(pause, "WAKE", 0.02)
        p.start()
        self.addCleanup(p.stop)
        self.app.nap = pause.Nap(self.app, SimpleNamespace(api=object(), paused=lambda now=None: False, look_now=lambda: None))
        pygame.event.clear()

    def on(self):
        self.desk.focus = ME
        self.assertTrue(self.back.turn_on())
        self.back.fresh_until = 0.0
        self.app.step()
        self.desk.log.clear()

    def key(self, k):
        return pygame.event.Event(pygame.KEYDOWN, key=k, mod=0, unicode="")


class OnAndOff(Base):
    def test_off_by_default_and_never_autostart(self):
        c = self.back.saved
        self.assertEqual((c.on, c.live, c.click, c.info), (False, False, "double", True))
        for f in ("background.py", "desk_win.py", "background_look.py"):
            self.assertNotIn("autostart", (ROOT / "cartshelf/pc" / f).read_text(encoding="utf-8").lower())
        from cartshelf.pc import autostart
        with mock.patch.object(autostart, "set_on") as put:
            self.on()
            self.back.leave()
            self.back.begin()
        put.assert_not_called()

    def test_on_goes_behind_on_the_work_area_and_leaving_is_the_old_window(self):
        self.on()
        self.assertTrue(self.back.on)
        self.assertEqual(self.back.area, ONE.work)
        self.assertEqual(self.back.saved.display, "id-one")
        self.assertTrue(self.back.saved.live)
        self.assertEqual(self.desk.icon, background.TIP)
        self.app.toggle_fullscreen()                               # F11
        self.assertFalse(self.back.on or self.back.saved.on or self.back.saved.live)
        self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")
        self.assertIsNone(self.desk.hooked)
        self.assertIsNone(self.desk.icon)
        self.assertIn(("show", (100, 100, 900, 600), True), self.desk.log)

    def test_an_old_place_that_is_on_no_display_is_not_used(self):
        self.desk.place_rect = (9000, 9000, 9900, 9600)
        self.on()
        self.back.leave()
        self.assertIn(("show", None, True), self.desk.log)

    def test_next_start_goes_on_but_not_after_a_crash(self):
        self.on()
        self.app.running = False
        with mock.patch.object(pygame, "quit"):
            self.app.run()
        self.assertFalse(self.back.saved.live)
        again = background.Background(self.app, self.desk)
        again.begin()
        self.assertTrue(again.on)
        crashed = background.Background(self.app, self.desk)       # live is still set: that one never ended
        crashed.begin()
        self.assertFalse(crashed.on or crashed.saved.on or crashed.saved.live)
        self.assertIn("close properly", crashed.late)

    def test_windows_ending_the_session_is_a_proper_end(self):
        self.on()
        self.back.tell("end", 0, 0)
        self.assertFalse(self.back.saved.live)
        self.assertTrue(self.back.saved.on)

    def test_windows_refusing_the_hook(self):
        with mock.patch.object(self.desk, "attach", return_value=False):
            self.back.turn_on()
        self.assertFalse(self.back.on or self.back.saved.on)

    def test_another_window_kind_leaves_it(self):
        self.on()
        self.app.set_display_mode("borderless")
        self.assertFalse(self.back.on)
        self.assertEqual(self.app.cfg.display_mode, "borderless")

    def test_a_hidden_taskbar_can_still_slide_out(self):
        self.assertEqual(background.area_of(ONE._replace(work=ONE.rect)), (2, 2, 1918, 1078))


class Input(Base):
    def test_only_with_focus_and_no_window_in_front(self):
        self.on()
        acts = []
        press = self.key(pygame.K_RIGHT)
        with mock.patch.object(self.app, "on_action", acts.append):
            for focus, front, want in ((ME, [], 1), (5, [], 0), (ME, [9], 0), (5, [9], 0)):
                acts.clear()
                self.desk.focus, self.desk.front = focus, front
                self.app.input.reset()
                with mock.patch.object(self.app, "_wait", lambda: [press]):
                    self.app.step()
                self.assertEqual(len(acts), want, (focus, front))

    def test_a_pad_button_without_focus_does_nothing(self):
        self.on()
        self.desk.focus = 5
        e = pygame.event.Event(pygame.JOYBUTTONDOWN, instance_id=0, button=0, joy=0)
        self.assertEqual(self.back.events([e], time.monotonic()), [])

    def test_unclear_counts_as_a_window_in_front(self):
        self.on()
        with mock.patch.object(self.desk, "in_front", side_effect=OSError):
            self.assertFalse(self.back.may_act(time.monotonic(), True))

    def test_only_its_display_is_looked_at(self):
        self.back.saved.display = "id-two"
        self.on()
        self.back.may_act(time.monotonic(), True)
        self.assertEqual(set(self.desk.areas), {TWO.work})

    def test_esc_on_systems_shows_the_bar_elsewhere_it_is_back(self):
        self.on()
        self.app.mode = "home"
        self.assertEqual(self.back.events([self.key(pygame.K_ESCAPE)], time.monotonic()), [])
        self.assertGreater(self.back.bar_until, time.monotonic() + 4)
        self.back.bar_until = 0.0
        self.app.mode = "shelf"
        self.assertEqual(len(self.back.events([self.key(pygame.K_ESCAPE)], time.monotonic())), 1)

    def test_f11_leaves_also_behind_a_window(self):
        self.on()
        self.desk.front = [9]
        self.back.events([self.key(pygame.K_F11)], time.monotonic())
        self.assertFalse(self.back.on)

    def test_quit_and_pads_coming_and_going_always_pass(self):
        self.on()
        self.desk.focus = 5
        ev = [pygame.event.Event(pygame.QUIT), pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0)]
        self.assertEqual(self.back.events(ev, time.monotonic()), ev)

    def test_off_it_touches_nothing(self):
        ev = [self.key(pygame.K_RIGHT)]
        self.assertIs(self.back.events(ev, 0.0), ev)


class Resting(Base):
    def test_no_focus_is_no_drawing_no_clip_no_prefetch_no_sound(self):
        self.on()
        self.desk.focus = 5
        self.app._bg = object()                                    # a download goes on; it is not a reason to draw
        try:
            with mock.patch.object(self.app, "render") as render, mock.patch.object(self.app, "update") as update, \
                    mock.patch.object(self.app, "present") as show, mock.patch.object(self.app.renderer, "prefetch") as pre, \
                    mock.patch.object(self.app.sounds, "play") as play, mock.patch.object(self.app, "stop_video") as stop:
                for _ in range(6):
                    self.app.step()
            self.assertEqual([m.call_count for m in (render, update, show, pre, play)], [0] * 5)
            stop.assert_called_once()
            self.assertTrue(self.app.renderer.art.paused)
        finally:
            self.app._bg = None
        self.desk.focus = ME
        with mock.patch.object(self.app, "render") as render:
            self.app.step()
        render.assert_called_once()
        self.assertFalse(self.app.renderer.art.paused)

    def test_the_first_seconds_are_drawn_even_without_focus(self):
        self.on()
        self.desk.focus = 5
        self.back.opened()
        with mock.patch.object(self.app, "render") as render:
            self.app.step()
        render.assert_called_once()

    def test_drawn_pictures_are_let_go_after_a_minute(self):
        self.on()
        with mock.patch.object(self.app.renderer.art, "clear") as clear, mock.patch.object(self.app.renderer, "warm_up") as warm:
            for t in (100.0, 130.0, 161.0, 200.0):
                self.back.napping(t)
            clear.assert_called_once()
            self.back.woke()
            warm.assert_called_once()
            self.back.napping(300.0)
            self.back.woke()
            warm.assert_called_once()

    def test_the_bar_is_taken_away_again_before_resting(self):
        self.on()
        self.desk.focus = 5
        self.back.tell("move", 300, 0)
        self.app.step()
        self.app.step()
        self.assertTrue(self.back.painted and self.back.hits)
        self.back.bar_until = 0.0
        self.assertTrue(self.back.awake(time.monotonic()))
        self.app.step()
        self.assertFalse(self.back.painted or self.back.awake(time.monotonic()))


class WaysOut(Base):
    def spot(self, name):
        r = next(r for r, what in self.back.hits if what == name)
        shown, (w, h) = self.app._shown, self.app.canvas.get_size()
        if shown is None:
            return r.center
        return shown[0] + r.centerx * shown[2] // w, shown[1] + r.centery * shown[3] // h

    def see(self):
        self.app.render()
        self.back.bar_from = 0.0
        self.back.draw(self.app.canvas)
        self.app.present()

    def test_the_bar_comes_at_the_top_edge_also_without_focus(self):
        self.on()
        self.desk.focus, self.desk.front = 5, [9]
        self.back.tell("move", 300, 200)
        self.back.tick(time.monotonic())
        self.assertFalse(self.back.shown(time.monotonic()))
        self.back.tell("move", 300, 2)
        self.back.tick(time.monotonic())
        self.see()
        self.assertEqual([n for _, n in self.back.hits], ["bar", background.CLOSE, background.LEAVE])
        at = self.spot(background.LEAVE)
        self.back.tell("left", *at)
        self.back.tick(time.monotonic())
        self.assertTrue(self.back.on and self.app.running)        # done when it is let go
        self.back.tell("up", *at)
        self.back.tick(time.monotonic())
        self.assertFalse(self.back.on)

    def test_close(self):
        self.on()
        self.back.show_bar(time.monotonic())
        self.see()
        at = self.spot(background.CLOSE)
        self.back.tell("left", *at)
        self.back.tick(time.monotonic())
        self.assertTrue(self.back.on and self.app.running)        # done when it is let go
        self.back.tell("up", *at)
        self.back.tick(time.monotonic())
        self.assertFalse(self.app.running)

    def test_a_locked_kiosk_has_no_close(self):
        self.on()
        self.app.kiosk = SimpleNamespace(locked=True)
        self.assertEqual(self.back.rows(), [background.LEAVE])

    def test_right_click_on_empty_space_and_behind_windows(self):
        self.on()
        self.app.mode = "home"
        for front, rows in (([], [background.LEAVE, background.CLOSE, background.MENU]), ([9], [background.LEAVE, background.CLOSE])):
            self.desk.front, self.back._look = front, (0.0, False)
            self.back.tell("right", 3, 300)
            self.back.tick(time.monotonic())
            self.assertIsNotNone(self.back.panel)
            self.see()
            self.assertEqual([n for _, n in self.back.hits], ["panel"] + rows)
            self.back.tell("left", 1, 1)                           # beside it: closed, nothing else
            self.back.tick(time.monotonic())
            self.assertIsNone(self.back.panel)
            self.assertTrue(self.back.on)
        self.assertEqual([x for x in self.desk.log if x[0] == "min"], [])

    def test_right_click_on_a_cart_is_its_card(self):
        self.on()
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.id == "gba"))
        self.app.fx.items.clear()
        self.app.render()                                 # (a cart is clicked where it was drawn: pointer.stale)
        with mock.patch("cartshelf.pointer.at", return_value=(None, "item", 1)), \
                mock.patch.object(self.app.pointer, "_carousel", return_value=True):
            self.back.tell("right", 300, 300)
            self.back.tick(time.monotonic())
        self.assertIsNone(self.back.panel)
        self.assertTrue(getattr(self.app.menu, "card", False))

    def test_the_icon_by_the_clock(self):
        self.on()
        self.desk.answer = 1
        self.back.tell("tray", 0, 0)
        self.back.tick(time.monotonic())
        self.assertEqual(self.desk.rows[:2], [background.TIP, background.LEAVE])
        self.assertFalse(self.back.on)

    def test_the_icon_comes_back_after_the_taskbar_did(self):
        self.on()
        self.back.tell("taskbar", 0, 0)
        self.back.tick(time.monotonic())
        self.assertEqual(self.desk.icon, background.TIP)


class Look(Base):
    """Hover, pressed, pad and keys (owner's OK of the mock-up, 2026-11-23)."""
    spot, see = WaysOut.spot, WaysOut.see

    def open_bar(self):
        self.on()
        self.desk.focus, self.desk.front = 5, [9]
        self.back.tell("move", 300, 2)
        self.back.tick(time.monotonic())
        self.see()

    def test_the_one_under_the_mouse_lights_up_and_out_again(self):
        self.open_bar()
        self.assertFalse(any(self.back.lit.get(n, 0) for n in (background.LEAVE, background.CLOSE)))        # at rest all alike
        self.back.tell("move", *self.spot(background.LEAVE))
        self.back.tick(time.monotonic())
        self.back.lit_at = time.monotonic() - background.LIT_S / 2
        self.back.draw(self.app.canvas)
        self.assertTrue(0.3 < self.back.lit[background.LEAVE] < 0.9)
        self.assertTrue(self.back.sliding())
        self.back.lit_at = 0.0
        self.back.draw(self.app.canvas)
        self.assertEqual((self.back.lit[background.LEAVE], self.back.lit.get(background.CLOSE, 0)), (1.0, 0))
        self.back.bar_from = 0.0
        self.assertFalse(self.back.sliding())                       # there: nothing moves any more
        self.back.tell("move", 5, 20)
        self.back.tick(time.monotonic())
        for _ in range(2):
            self.back.lit_at = 0.0
            self.back.draw(self.app.canvas)
        self.assertEqual(self.back.lit[background.LEAVE], 0.0)

    def test_all_alike_at_rest(self):
        self.open_bar()
        r = {n: x for x, n in self.back.hits}
        self.assertEqual(self.app.canvas.get_at((r[background.LEAVE].x + 14, r[background.LEAVE].y + 5)),
                         self.app.canvas.get_at((r[background.CLOSE].x + 14, r[background.CLOSE].y + 5)))

    def test_nothing_is_drawn_at_rest(self):
        self.open_bar()
        self.back.bar_until = 0.0
        self.app.step()
        self.assertFalse(self.back.lit or self.back.moving or self.back.painted)
        with mock.patch.object(self.app, "render") as render:
            for _ in range(4):
                self.app.step()
        render.assert_not_called()

    def test_let_go_somewhere_else_does_nothing(self):
        self.open_bar()
        self.back.tell("left", *self.spot(background.CLOSE))
        self.back.tick(time.monotonic())
        self.assertEqual(self.back.pressed, background.CLOSE)
        self.back.tell("up", 5, 400)
        self.back.tick(time.monotonic())
        self.assertIsNone(self.back.pressed)
        self.assertTrue(self.app.running and self.back.on)

    def test_a_lost_release_runs_nothing_later(self):
        self.open_bar()
        self.back.tell("left", *self.spot(background.CLOSE))
        self.back.tick(time.monotonic())                            # the release went elsewhere
        self.desk.front = []
        self.back._look = (0.0, False)
        self.back.tell("left", 5, 400)
        self.back.tell("up", *self.spot(background.CLOSE))
        self.back.tick(time.monotonic())
        self.assertTrue(self.app.running and self.back.on)

    def test_ctrl_f11_also_with_the_panel_or_the_bar_open(self):
        self.on()
        self.app.mode = "home"
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=pygame.KMOD_LCTRL, unicode="")
        self.back.events([self.key(pygame.K_ESCAPE)], time.monotonic())
        self.assertEqual(self.back.events([ev], time.monotonic()), [ev])
        self.back.panel = (100, 100)
        self.assertEqual(self.back.events([ev], time.monotonic()), [ev])
        self.assertIsNotNone(self.back.panel)

    def test_a_quick_click_down_and_up_between_two_looks(self):
        self.open_bar()
        at = self.spot(background.LEAVE)
        self.back.tell("left", *at)
        self.back.tell("up", *at)
        self.back.tick(time.monotonic())
        self.assertFalse(self.back.on)

    def test_keys_in_the_bar_that_esc_opened(self):
        self.on()
        self.app.mode = "home"
        with mock.patch.object(self.app, "on_action") as act:
            for k, focus in ((pygame.K_ESCAPE, None), (pygame.K_RIGHT, 0), (pygame.K_RIGHT, 1), (pygame.K_RIGHT, 0), (pygame.K_LEFT, 1)):
                self.assertEqual(self.back.events([self.key(k), pygame.event.Event(pygame.KEYUP, key=k, mod=0)], time.monotonic()), [])
                self.assertEqual(self.back.focus, focus)
            self.assertEqual(self.app.input.repeats(time.monotonic() + 2), [])
            self.back.events([self.key(pygame.K_RETURN)], time.monotonic())
        act.assert_not_called()
        self.assertFalse(self.app.running)                          # Close CartShelf

    def test_the_mouse_takes_the_marker_away_and_b_closes(self):
        self.on()
        self.app.mode = "home"
        for k in (pygame.K_ESCAPE, pygame.K_RIGHT):
            self.back.events([self.key(k)], time.monotonic())
        self.see()
        self.back.tell("move", *self.spot(background.CLOSE))
        self.back.tick(time.monotonic())
        self.assertIsNone(self.back.focus)
        self.back.events([self.key(pygame.K_ESCAPE)], time.monotonic())
        self.assertFalse(self.back.shown(time.monotonic()))

    def test_a_bar_the_mouse_opened_takes_no_keys(self):
        self.on()
        self.back.tell("move", 300, 2)
        self.back.tick(time.monotonic())
        self.assertEqual(len(self.back.events([self.key(pygame.K_RIGHT)], time.monotonic())), 1)

    def test_even_letters(self):
        from cartshelf.pc import background_look
        for size in (14, 21, 22, 28):
            s = background_look.even(size, "Put my windows back", (255, 255, 255))
            self.assertEqual(s.get_width(), background_look._wide(size, "Put my windows back"))
        for i in range(200):
            background_look.even(14, str(i), (1, 2, 3))
        self.assertLessEqual(len(background_look._even), 80)


class BarTime(Base):
    """Owner, 2026-11-23: the bar goes a little faster, 1.2 s after the mouse has left it."""
    def setUp(self):
        super().setUp()
        self.on()
        self.t = time.monotonic()
        self.back._heard("move", 300, 1, self.t)
        self.app.render()
        self.back.draw(self.app.canvas)
        self.assertTrue(self.back.hits)

    def left(self):
        return round(self.back.bar_until - self.t, 2)

    def test_resting_on_it_and_leaving_it(self):
        self.assertEqual(self.left(), 2.0)
        self.back._heard("move", 300, 700, self.t + .5)
        self.assertEqual(self.left(), 1.7)
        self.back._heard("move", 300, 720, self.t + 1.0)          # further away: not later
        self.assertEqual(self.left(), 1.7)
        self.back._heard("move", 300, 1, self.t + 1.2)            # back on it
        self.assertEqual(self.left(), 3.2)
        self.back._heard("away", 0, 0, self.t + 1.3)              # onto another window
        self.assertEqual((self.left(), self.back.mouse), (2.5, None))

    def test_a_bar_opened_by_a_key_stays(self):
        self.back.show_bar(self.t, 6.0)
        self.back.keys_on = True
        self.back._heard("away", 0, 0, self.t + .1)
        self.assertEqual(self.left(), 6.0)

    def test_leaving_is_only_heard_while_there_is_something_to_leave(self):
        self.back.raw = []
        self.back.tell("away", 0, 0)
        self.assertEqual([x[0] for x in self.back.raw], ["away"])
        self.back.raw, self.back.hits = [], []
        self.back.tell("away", 0, 0)
        self.assertEqual(self.back.raw, [])

    def test_big_enough_for_the_mouse_and_inside_the_bar(self):
        bar = next(r for r, n in self.back.hits if n == "bar")
        self.assertLess(bar.h, P(44) * .82)
        for r, n in self.back.hits:
            if n != "bar":
                self.assertGreaterEqual(r.h, P(25))
                self.assertTrue(bar.y <= r.y and r.bottom <= bar.bottom or bar.y < 0)


class OneAtATime(Base):
    """Owner, 2026-11-23: never two panels open at the same time."""
    THINGS = ("filter_pick", "switcher", "resume_prompt", "page", "kiosk_screen", "combo_entry", "studio", "desk_editor", "search", "entry", "menu")

    def setUp(self):
        super().setUp()
        self.on()
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.id == "gba"))
        self.app.fx.items.clear()
        if self.app.pointer is None:
            from cartshelf.pointer import Pointer as Mouse
            self.app.pointer = Mouse()

    def right(self, cart=False):
        self.back.hits = []
        with mock.patch("cartshelf.pointer.at", return_value=(None, "item", 1) if cart else None):
            self.back.tell("right", 300, 300)
            self.back.tick(time.monotonic())

    def open(self):
        """Everything that is open now."""
        out = [k for k in self.THINGS if getattr(self.app, k, None) is not None]
        out += ["panel"] if self.back.panel is not None else []
        return out + (["bar"] if time.monotonic() < self.back.bar_until else [])

    def put(self, thing):
        """`thing` opened as the user does (the pages: as they are)."""
        app = self.app
        app.menu = app.search = app.entry = app.studio = app.desk_editor = app.switcher = None
        self.back.panel, self.back.bar_until = None, 0.0
        if thing == "card":
            app.render()                                  # (a cart is clicked where it was drawn: pointer.stale)
            self.right(cart=True)
            self.assertTrue(app.menu.card)
        elif thing == "start":
            app.open_menu()
        elif thing == "search":
            app.open_search()
        elif thing == "desk":
            app.open_desk_editor()
        elif thing == "panel":
            self.right()
        elif thing == "bar":
            self.back._heard("move", 300, 1, time.monotonic())
        return self.open()

    def shown_after(self):
        self.back.draw(self.app.canvas)
        return self.open()

    ALL = ("card", "start", "search", "desk", "panel", "bar")

    def test_each_opens_alone(self):
        for thing in self.ALL:
            self.assertEqual(len(self.put(thing)), 1, thing)

    def test_a_right_click_while_one_is_open_only_closes_it_on_a_cart_and_beside_it(self):
        for focus, front in ((ME, []), (5, []), (ME, [9])):
            for thing in ("card", "start", "search", "desk", "panel"):
                for cart in (True, False):
                    self.desk.focus, self.desk.front, self.back._look = ME, [], (0.0, False)
                    self.put(thing)
                    self.desk.focus, self.desk.front, self.back._look = focus, front, (0.0, False)
                    self.right(cart)
                    self.assertEqual(self.open(), [], (thing, cart, focus, front))

    def test_every_pair(self):
        for first in self.ALL:
            for second in self.ALL:
                self.put(first)
                before = self.open()
                if second == "panel":
                    self.right()
                elif second == "card":
                    self.right(cart=True)
                elif second == "bar":
                    self.back._heard("move", 300, 1, time.monotonic())
                elif second == "start" and self.app.menu is None and self.back._open() is None:
                    self.app.open_menu()                                 # a pad's START
                elif second == "search" and self.back._open() is None:
                    self.app.open_search()
                elif second == "desk" and self.back._open() is None:
                    self.app.open_desk_editor()
                now = self.shown_after()
                self.assertLessEqual(len(now), 1, (first, second, before, now))

    def test_the_bar_does_not_come_over_an_open_page_but_the_top_edge_takes_the_panel_away(self):
        self.put("start")
        self.back._heard("move", 300, 1, time.monotonic())
        self.assertEqual(self.open(), ["menu"])
        self.put("panel")
        self.back._heard("move", 300, 1, time.monotonic())
        self.assertEqual(self.open(), ["bar"])
        self.right()                                                     # beside the bar
        self.assertEqual(self.open(), ["panel"])

    def test_on_a_cart_its_card_beside_it_the_panel(self):
        for cart, what in ((True, ["menu"]), (False, ["panel"])):
            self.app.menu = self.back.panel = None
            self.app.render()                             # (a cart is clicked where it was drawn: pointer.stale)
            self.right(cart)
            self.assertEqual(self.open(), what)

    def test_behind_windows_a_cart_has_no_card(self):
        self.desk.front, self.back._look = [9], (0.0, False)
        self.right(cart=True)
        self.assertEqual(self.open(), ["panel"])

    def test_closing_a_page_saves_and_starts_nothing(self):
        from cartshelf import pointer
        from cartshelf.keyboard import TextEntry
        done = []
        with mock.patch.object(TextEntry, "finish", lambda s, ok: done.append(ok)):
            self.app.entry = TextEntry.__new__(TextEntry)
            self.app.entry.done, self.app.entry.row, self.app.entry.col = False, 0, 0
            with mock.patch.object(TextEntry, "_clamp", lambda s: None), mock.patch.object(TextEntry, "rows", [["a"]], create=True), \
                    mock.patch.object(self.app, "_entry_closed"):
                self.right()
        self.app.entry = None
        self.assertEqual(done, [False])
        got = []
        for thing, press in pointer.CLOSES:
            setattr(self.app, thing, object())
            with mock.patch.object(self.app, "on_action", got.append):
                self.right()
            setattr(self.app, thing, None)
            self.assertEqual(got.pop(), press, thing)
        self.assertEqual({k for k, _ in pointer.CLOSES}, set(self.THINGS))

    def test_nothing_opens_over_a_scan_a_starting_game_or_a_controller_s_set_up(self):
        for thing in ("scanning", "loading", "wizard"):
            setattr(self.app, thing, {"game": None})
            with mock.patch.object(self.app, "on_action") as act:
                self.right()
            setattr(self.app, thing, None)
            act.assert_not_called()
            self.assertEqual(self.open(), [], thing)

    def test_esc_and_b_close_the_open_one(self):
        for a in ("b", "start"):
            self.put("panel")
            self.back._key(a, time.monotonic())
            self.assertEqual(self.open(), [])
        for thing in ("card", "start"):
            self.put(thing)
            self.app.on_action("b")
            self.assertEqual(self.open(), [], thing)

    def test_the_icon_s_menu_takes_the_others_away(self):
        self.put("panel")
        self.back._tray()
        self.assertEqual(self.open(), [])


class Pointer(Base):
    """The mouse over the background can be seen (owner's re-test, 2026-11-23: it couldn't, with windows in front)."""
    def setUp(self):
        super().setUp()
        from cartshelf.pointer import Pointer as Mouse
        self.app.pointer = self.mouse = self.app.pointer or Mouse()
        self.seen = []
        p = mock.patch.object(pygame.mouse, "set_visible", self.seen.append)
        p.start()
        self.addCleanup(p.stop)
        self.on()
        self.seen.clear()

    def idle(self):
        self.mouse.cursor, self.mouse.last_move = True, time.monotonic() - 60
        self.mouse.update(self.app, time.monotonic())

    def test_time_alone_never_hides_it_over_the_background(self):
        for focus, front in ((ME, []), (5, []), (ME, [9])):
            self.desk.focus, self.desk.front = focus, front
            self.idle()
            self.assertEqual(self.seen, [], (focus, front))
        self.back.leave()
        self.seen.clear()
        self.idle()
        self.assertEqual(self.seen, [False])                    # a normal window: as ever

    def test_a_pad_hides_it_only_while_it_acts(self):
        for acted, want in ((True, [False]), (False, [])):
            self.seen.clear()
            self.back.acted, self.mouse.cursor, self.mouse.last_device = acted, True, "keyboard"
            self.app.input.last_device = "pad"
            self.mouse.last_move = time.monotonic()
            self.idle()
            self.assertEqual(self.seen, want, acted)

    def test_it_is_back_when_the_background_cant_be_used_any_more(self):
        self.back.events([], time.monotonic())
        self.mouse.cursor = False                               # hidden by a pad
        self.desk.focus = 5
        self.back.events([], time.monotonic())
        self.assertEqual((self.seen, self.mouse.cursor), ([True], True))
        self.mouse.cursor = False                               # a rest without a step before it
        self.back.paused_at = None
        self.back.napping(time.monotonic())
        self.assertEqual(self.seen, [True, True])

    def test_the_arrow_is_asked_for_unless_it_can_be_used(self):
        self.assertEqual(self.desk.arrow, self.back.arrow)
        for focus, front, want in ((ME, [], False), (5, [], True), (ME, [9], True), (5, [9], True)):
            self.desk.focus, self.desk.front = focus, front
            self.back._look = (0.0, False)
            self.assertEqual(self.back.arrow(), want, (focus, front))
        self.desk.focus, self.desk.front = 5, []
        self.back.leave()
        self.assertFalse(self.back.arrow())


class OtherWindows(Base):
    def clicks(self, n, gap=0.1, step=0):
        for i in range(n):
            self.back.raw.append(("left", 300 + i * step, 300, 50.0 + i * gap))
        self.back.tick(time.monotonic())
        return [x[1] for x in self.desk.log if x[0] == "min"]

    def test_double_click_is_the_default(self):
        self.on()
        self.desk.front = [9, 8]
        self.assertEqual(self.clicks(1), [])
        self.assertIn("double click", self.back.line)
        self.back.click = None
        self.assertEqual(self.clicks(2), [9, 8])

    def test_two_far_or_slow_clicks_are_not_a_double_click(self):
        self.on()
        self.desk.front = [9]
        self.assertEqual(self.clicks(2, gap=0.9), [])
        self.back.click = None
        self.assertEqual(self.clicks(2, step=20), [])

    def test_one_and_nothing(self):
        self.on()
        self.desk.front = [9]
        self.back.saved.click = "nothing"
        self.assertEqual(self.clicks(4), [])
        self.back.saved.click = "one"
        self.assertEqual(self.clicks(1), [9])

    def test_put_back_the_frontmost_last_and_forgotten_after(self):
        self.on()
        self.desk.front = [9, 8]
        self.clicks(2)
        self.assertEqual(self.back.rows()[0], background.BACK)
        self.back.do(background.BACK)
        self.assertEqual([x[1] for x in self.desk.log if x[0] == "back"], [9, 8])
        self.assertNotIn(background.BACK, self.back.rows())

    def test_forgotten_when_one_is_opened_by_hand(self):
        self.on()
        self.desk.front = [9, 8]
        self.clicks(2)
        self.back._taken_at = 0
        self.desk.small.discard(8)
        self.assertNotIn(background.BACK, self.back.rows())

    def test_one_that_cannot_be_minimised_stays(self):
        self.on()
        self.desk.front, self.desk.locked = [9, 8], {9}
        self.assertEqual(self.clicks(2), [8])
        self.assertIn("can't", self.back.line)

    def test_no_windows_open_no_minimising(self):
        self.on()
        self.assertEqual(self.clicks(4), [])
        self.assertEqual(self.back.line, "")


class Displays(Base):
    def test_missing_at_the_start_is_a_normal_window_and_it_comes_back(self):
        self.back.saved.on, self.back.saved.display = True, "id-two"
        self.desk.mons = [ONE]
        self.back.begin()
        self.back.after_start()
        self.assertFalse(self.back.on)
        self.assertIn("not connected", self.app.toast[0])
        self.back.tick(100.0)
        self.desk.mons = [ONE, TWO]
        for t in (102.0, 104.0):
            self.back.tick(t)
        self.assertFalse(self.back.on)
        self.back.tick(106.0)
        self.assertTrue(self.back.on)
        self.assertEqual(self.back.area, TWO.work)

    def test_unplugged_is_never_another_display(self):
        self.back.saved.display = "id-two"
        self.on()
        self.desk.mons = [ONE]
        self.back.tell("layout", 0, 0)
        self.back.tick(time.monotonic())
        self.back.tick(time.monotonic() + 1)
        self.assertFalse(self.back.on)
        self.assertTrue(self.back.saved.on)
        self.assertEqual(self.back.saved.display, "id-two")
        self.assertIn(("show", None, False), self.desk.log)        # without taking the focus

    def test_flickering_or_moved_by_hand(self):
        self.back.saved.display = "id-two"
        self.on()
        self.desk.mons = [ONE]
        self.back._layout()
        for i in range(6):                                         # there and gone again: never 3 s
            self.desk.mons = [ONE, TWO] if i % 2 else [ONE]
            self.back.tick(100.0 + i * 2)
        self.assertFalse(self.back.on)
        self.desk.place_rect = (300, 300, 1100, 800)
        self.back.tick(200.0)
        self.assertIsNone(self.back.missing)
        self.assertFalse(self.back.saved.on)

    def test_windows_moving_the_window_when_displays_come_is_not_by_hand(self):
        self.app.cfg.background_display = None
        self.back.saved.display = "id-two"
        self.on()
        self.desk.mons = [ONE]
        self.back._layout()
        for t in (100.0, 104.0, 108.0):
            self.back.tick(t)
        self.desk.mons, self.desk.place_rect = [ONE._replace(rect=(0, 0, 1280, 720), work=(0, 0, 1280, 680))], (40, 40, 900, 600)
        for t in (110.0, 111.2, 114.5):
            self.back.tick(t)
        self.assertIsNotNone(self.back.missing)
        self.assertTrue(self.back.saved.on)
        self.desk.mons, self.desk.place_rect = [ONE, TWO], (700, 40, 1600, 600)
        for t in (116.0, 118.0, 120.0):
            self.back.tick(t)
        self.assertTrue(self.back.on)                               # its display is back
        self.assertEqual(self.back.area, TWO.work)

    def test_renumbered_and_moved_displays_are_still_the_same_one(self):
        self.back.saved.display = "id-two"
        self.on()
        self.desk.mons = [TWO._replace(number=1, work=(0, 0, 2560, 1400), rect=(0, 0, 2560, 1440)), ONE._replace(number=2)]
        self.back._layout()
        self.assertTrue(self.back.on)
        self.assertEqual(self.back.area, (0, 0, 2560, 1400))

    def test_two_with_the_same_id_are_unclear(self):
        self.assertIsNone(background.find([ONE, TWO._replace(id="id-one")], "id-one"))

    def test_f11_while_missing_switches_as_ever(self):
        self.back.saved.display = "id-two"
        self.on()
        self.desk.mons = [ONE]
        self.back._layout()
        self.app.toggle_fullscreen()
        self.assertIsNone(self.back.missing)
        self.assertEqual(self.app.cfg.display_mode, "fullscreen")


class Rereads(Base):
    """UI's read of the first version and the manager's points, 2026-11-23."""

    def test_f11_and_alt_enter_leave_while_it_rests_with_focus(self):
        for ev in (self.key(pygame.K_F11), pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=pygame.KMOD_LALT, unicode="")):
            self.on()
            self.desk.front = [5]
            self.back._look = (0.0, True)
            self.app.step()
            self.assertIsNotNone(self.back.paused_at)              # it rests
            pygame.event.clear()
            pygame.event.post(ev)
            self.app.step()
            self.assertFalse(self.back.on)
            self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")      # left once, not switched again
            self.desk.front = []

    def test_ctrl_f11_redraws_and_does_not_leave(self):
        self.on()
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=pygame.KMOD_LCTRL, unicode="")
        with mock.patch.object(self.app, "_wait", lambda: [ev]), mock.patch.object(self.app, "reopen_display") as again:
            self.app.step()
        again.assert_called_once()
        self.assertTrue(self.back.on)

    def test_f11_once_when_it_may_act(self):
        self.on()
        with mock.patch.object(self.app, "_wait", lambda: [self.key(pygame.K_F11)]):
            self.app.step()
        self.assertFalse(self.back.on)
        self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")

    def test_leaving_does_not_change_the_saved_window_kind(self):
        config.save_setting(self.app.cfg, "display_mode", "borderless")
        self.on()
        self.back.leave()
        self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")
        self.assertEqual(config.load_config(self.roms, self.data, True, False, 1, False).display_mode, "borderless")
        self.app.toggle_fullscreen()                               # F11 then: the kind they had
        self.assertEqual(display_mode.mode_of(self.app.cfg), "borderless")

    def test_a_crash_start_and_a_missing_display_are_windows_too(self):
        for live in (True, False):
            config.save_setting(self.app.cfg, "display_mode", "fullscreen")
            self.app.cfg.window_now = False
            self.back.saved.put(on=True, live=live, display="id-two")
            self.desk.mons = [ONE]
            b = background.Background(self.app, self.desk)
            b.begin()
            self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")
            self.assertEqual(self.app.cfg.display_mode, "fullscreen")

    def test_a_refused_hook_is_a_normal_window_with_a_message(self):
        opened = []
        real = display_mode.open_window
        self.app.cfg.display_mode = "fullscreen"
        with mock.patch.object(self.desk, "attach", return_value=False), \
                mock.patch.object(display_mode, "open_window", side_effect=lambda *a: (opened.append(a), real(*a))[1]):
            self.back.turn_on()
        self.assertEqual(opened, [])                               # refused before any other window: the normal one stays
        self.assertFalse(self.back.on or self.back.saved.on or self.back.saved.live)
        with mock.patch.object(self.desk, "attach", side_effect=[True, False]), \
                mock.patch.object(display_mode, "open_window", side_effect=lambda *a: (opened.append(a), real(*a))[1]):
            self.back.turn_on()                                    # refused for the new window
        self.assertEqual(len(opened), 2)
        self.assertEqual(len(opened[0]), 3)                        # the frameless one
        self.assertEqual((opened[1][0], len(opened[1])), ("windowed", 2))
        self.assertFalse(self.back.on or self.back.saved.on or self.back.saved.live)
        self.assertEqual(self.app.toast[0], background.REFUSED)
        self.assertFalse(self.app.cfg.fullscreen)
        self.assertIs(self.app.window, pygame.display.get_surface())      # not the closed frameless one

    def test_never_big_and_in_front(self):
        order = []
        real = self.app._open_display
        with mock.patch.object(self.desk, "attach", side_effect=lambda *a: order.append("hook") or True), \
                mock.patch.object(self.desk, "sink", side_effect=lambda h: order.append("sink")), \
                mock.patch.object(self.desk, "detach", side_effect=lambda: order.append("unhook")), \
                mock.patch.object(self.desk, "place", side_effect=lambda h, r: order.append("place")), \
                mock.patch.object(self.app, "_open_display", side_effect=lambda: (order.append("open"), real())):
            self.back.turn_on()
            self.assertEqual(order, ["hook", "sink", "open", "hook", "place"])
            order.clear()
            self.desk.mons = [ONE._replace(work=(0, 0, 1920, 1000))]
            self.back._layout()                                    # another work area: the hook stays on all the time
            self.assertEqual(order, ["hook", "sink", "open", "hook", "place"])

    def test_a_window_that_cannot_be_opened_is_a_normal_one(self):
        real = display_mode.open_window

        def fails(*a):
            if len(a) == 3:                                        # the frameless one
                raise pygame.error("no")
            return real(*a)
        with mock.patch.object(display_mode, "open_window", side_effect=fails):
            self.back.turn_on()
            self.assertFalse(self.back.on or self.back.saved.on or self.back.saved.live)
            self.assertIsNone(self.desk.hooked)
            self.assertEqual(self.app.toast[0], background.REFUSED)
            self.assertEqual(display_mode.mode_of(self.app.cfg), "windowed")
            self.app.step()                                        # it goes on
        self.on()                                                  # and on a display change
        self.desk.mons = [ONE._replace(work=(0, 0, 1920, 1000))]
        with mock.patch.object(display_mode, "open_window", side_effect=fails):
            self.back._layout()
        self.assertFalse(self.back.on or self.back.saved.on or self.back.saved.live)
        self.assertIsNone(self.desk.hooked)
        self.assertIn(("show", None, True), self.desk.log)

    def test_off_the_pause_is_the_old_one(self):
        self.app.nap.watch = SimpleNamespace(api=object(), paused=lambda now=None: True, look_now=lambda: None)
        pygame.event.clear()
        with mock.patch.object(self.back, "keys") as keys:
            self.assertIsNone(self.app.nap.step())
            pygame.event.post(self.key(pygame.K_RIGHT))
            with mock.patch.object(pause, "busy", side_effect=[False, True]):     # busy turns true during the wait: still swallowed
                self.assertIsNone(self.app.nap.step())
        keys.assert_not_called()

    def test_a_game_that_ends_while_it_rests(self):
        self.on()
        game = next(g for s in self.app.shelves for g in s.games)
        self.app.playing = SimpleNamespace(game=game, started=1000.0, ended=None, code=None, proc=None, seen=None, drawn=0.0)
        self.desk.focus = 5
        self.app.step()
        self.desk.log.clear()
        self.app.playing.code, self.app.playing.ended = 0, 1600.0
        with mock.patch.object(self.app, "render") as render, mock.patch.object(self.app, "_open_display") as again, \
                mock.patch.object(pygame.display, "set_mode") as set_mode:
            for _ in range(8):
                self.app.step()
            self.assertFalse(render.called or again.called or set_mode.called)
        self.assertEqual(self.desk.log, [])                        # nothing shown, no focus taken
        self.assertTrue(self.back.on)
        self.desk.focus = ME                                       # clicked, much later
        before = self.app.state.play_secs(game.key)
        self.app.step()
        self.assertIsNone(self.app.playing)
        self.assertEqual(self.app.state.play_secs(game.key) - before, 600)
        self.assertGreater(self.app.pad_quiet, time.monotonic())

    def test_in_no_backup_and_not_in_the_settings_file(self):
        self.on()
        self.assertTrue((Path(self.data) / background.NAME).is_file())
        self.assertNotIn(background.NAME, backup.FILES)
        saved = Path(self.data, "config.json")
        self.assertNotIn("background", saved.read_text(encoding="utf-8") if saved.is_file() else "")
        self.assertNotIn(background.NAME, (ROOT / "cartshelf/share_saves.py").read_text(encoding="utf-8"))

    def test_a_file_that_cannot_be_read_is_not_written_over(self):
        from cartshelf import safe_fs
        self.back.saved.put(display="id-two", info=False)
        p = Path(self.data) / background.NAME
        before = p.read_bytes()
        self.addCleanup(safe_fs.forget, p)
        real = Path.read_text

        def held(path, *a, **k):
            if path.name == background.NAME:
                raise PermissionError("held by another program")
            return real(path, *a, **k)
        with mock.patch.object(Path, "read_text", held), mock.patch("time.sleep"):
            got = background.Saved(Path(self.data))
        self.assertEqual((got.display, got.info), ("", True))       # not known: the defaults, for this run
        got.put(info=False, live=True)
        self.assertEqual(p.read_bytes(), before)                    # what is saved stays
        self.assertIn(background.NAME, safe_fs.NAMES)
        self.assertIn(background.NAME, safe_fs.NO_BACKUP)

    def test_a_damaged_file_is_the_defaults(self):
        p = Path(self.data) / background.NAME
        p.parent.mkdir(parents=True, exist_ok=True)
        for words in ("", "[1]", '{"on": "yes", "click": "boom", "info": 3}', "{"):
            p.write_text(words, encoding="utf-8")
            c = background.Saved(Path(self.data))
            self.assertEqual((c.on, c.live, c.display, c.click, c.info), (False, False, "", "double", True))


class Below(Base):
    """A window that got below ours: we go below it (manager, 2026-11-23)."""

    def sinks(self):
        return [x for x in self.desk.log if x[0] == "sink"]

    def test_as_soon_as_it_is_shown_also_at_rest_and_without_waking(self):
        self.on()
        self.desk.focus = 5
        self.app.step()
        pygame.event.clear()
        self.desk.log.clear()
        self.desk.low = [9]
        self.back.tell("shown", 0, 0)
        self.assertEqual(self.sinks(), [("sink", ME)])
        self.assertFalse(self.back.raw or pygame.event.get())
        self.back.tell("shown", 0, 0)                              # nothing below us: nothing done
        self.assertEqual(len(self.sinks()), 1)

    def test_and_at_every_look(self):
        self.on()
        self.desk.low = [9]
        self.back.sink_next = 0.0
        self.back.tick(time.monotonic())
        self.assertEqual(len(self.sinks()), 1)

    def fight(self, start, secs, every=0.1):
        before = len(self.sinks())
        for i in range(round(secs / every)):
            self.desk.low = [9]
            self.back.stay_below(start + i * every)
        return len(self.sinks()) - before

    def test_not_fought_with(self):
        self.on()
        with self.assertLogs("cartshelf", "INFO") as logs:
            n = self.fight(1000.0, 120)                            # ten times a second for two minutes
        self.assertEqual(n, background.SINKS + 3)                  # then once in 30 s
        self.assertEqual(sum("keeps going" in x for x in logs.output), 1)
        self.assertLessEqual(self.fight(1120.0, 600), 21)
        self.assertTrue(self.back.calm)
        self.assertEqual(self.fight(1720.0 + background.QUIET + 1, 0.5), 5)       # quiet for a minute: at once again
        self.assertFalse(self.back.calm)

    def test_one_now_and_then_is_no_fight(self):
        self.on()
        with self.assertNoLogs("cartshelf", "INFO"):
            self.assertEqual(self.fight(1000.0, 1200, 60.0), 20)
        self.assertFalse(self.back.calm)

    def test_off_nothing_is_moved(self):
        self.desk.low = [9]
        self.back.tell("shown", 0, 0)
        self.back.tick(time.monotonic())
        self.assertEqual(self.sinks(), [])


class Edges(Base):
    def test_the_walls_colour_only_while_it_is_on(self):
        self.app.canvas.fill((10, 60, 200))
        pygame.draw.rect(self.app.canvas, (120, 80, 40), (0, 500, 1280, 220))       # the desk
        self.on()
        self.app.window = pygame.Surface((1320, 720))
        self.app.canvas = pygame.Surface((1280, 720))
        self.app.cfg.width, self.app.cfg.height = 1280, 720           # a 16:9 canvas in a wider window (canvas B fits the area itself)
        self.app.canvas.fill((10, 60, 200), (0, 0, 1280, 500))
        with mock.patch.object(pygame.display, "flip"):
            self.app._present()
            self.assertEqual(tuple(self.app.window.get_at((5, 300)))[:3], (10, 60, 200))
            self.back.on = False
            self.app._present()
            self.assertEqual(tuple(self.app.window.get_at((5, 300)))[:3], (0, 0, 0))
        self.back.area = (0, 0, 1280, 900)                           # strips above and below: the top edge's
        self.assertEqual(self.back.edge(self.app.canvas), (10, 60, 200))

    def test_the_gpu_is_told(self):
        self.on()
        r = SimpleNamespace(draw_color=None)
        self.app._gpu = {"kind": "direct", "renderer": r, "shown": (0, 0, 1, 1)}
        self.app.canvas.fill((9, 8, 7))
        with mock.patch.object(display_mode, "gpu_shown", return_value=(0, 0, 1, 1)), mock.patch.object(pygame.display, "flip"):
            self.app._present()
        self.assertEqual(r.draw_color, (9, 8, 7, 255))


class OnTheTaskbar(Base):
    """The picture stands on the bottom edge: the strip above it is higher (owner, 2026-11-24)."""

    def strip(self):
        self.on()
        self.desk.focus, self.desk.front = 5, []
        self.app._shown = (0, 84, 2880, 1620)

    def move(self, y, when=None):
        when = time.monotonic() if when is None else when
        self.back._heard("move", 900, y, when)
        return when

    def test_the_bar_stays_while_the_mouse_crosses_the_strip(self):
        self.strip()
        t = self.move(0)
        for k, y in enumerate((5, 30, 60, 83)):
            self.move(y, t + 1.0 * (k + 1))
            self.assertTrue(self.back.shown(t + 1.0 * (k + 1) + background.LEFT_S), y)
        self.move(900, t + 5.0)
        self.assertFalse(self.back.shown(t + 5.0 + background.LEFT_S + .01))

    def test_the_strip_alone_doesn_t_bring_it(self):
        self.strip()
        for y in (5, 40, 83):
            self.assertFalse(self.back.shown(self.move(y)), y)

    def test_a_click_in_the_strip_is_what_it_was(self):
        self.strip()
        for choice, n in (("one", 1), ("double", 0)):
            self.desk.front = [9]
            self.back.saved.click = choice
            with mock.patch.object(self.back, "minimise") as low, mock.patch.object(self.back, "clear", return_value=False):
                self.back._left(900, 40, time.monotonic())
            self.assertEqual(low.call_count, n, choice)
            self.assertIsNone(self.back._hit(900, 40))

    def test_a_row_of_the_bar_is_hit_where_it_is_drawn(self):
        self.on()
        self.back.area = (0, 0, 2880, 1704)
        self.app.window = pygame.Surface((2880, 1704))
        from cartshelf import display_mode
        self.app._fit_canvas(display_mode.canvas_units("borderless", (2880, 1704), (852, 480)))   # canvas B: the area's shape
        self.app.canvas = pygame.Surface((self.app.cfg.width, self.app.cfg.height))
        self.app._after_canvas_change()
        self.back.show_bar(time.monotonic())
        self.app.render()
        self.back.bar_from = 0.0
        self.back.draw(self.app.canvas)
        self.app._present()
        x, y, w, h = self.app._shown
        self.assertEqual((y, y + h), (0, 1704))                      # canvas B: the whole area, no strip above
        (cw, ch) = self.app.canvas.get_size()
        rect = next(r for r, what in self.back.hits if what == background.LEAVE)
        self.assertEqual(self.back._hit(x + rect.centerx * w // cw, y + rect.centery * h // ch), background.LEAVE)


class Settings(Base):
    def labels(self):
        return [i.label for i in background.settings_menu(self.app).items]

    def test_rows(self):
        self.assertIn("Display", self.labels())
        self.desk.mons = [ONE]
        self.assertNotIn("Display", self.labels())
        self.assertIn("Desktop background", [i.label for i in menus.window_items(self.app)])    # (was "Background mode": owner's pick A, 2026-11-30)
        self.app.back = None
        self.assertNotIn("Desktop background", [i.label for i in menus.window_items(self.app)])

    def to_info(self):
        self.desk.focus = ME
        self.app.open_submenu(background.settings_menu(self.app))
        self.app.menu_action("a")                                  # the toggle

    def choose(self, label):
        self.app.menu.sel = [i.label for i in self.app.menu.items].index(label)
        self.app.menu_action("a")

    def test_the_page_first_only_its_three_rows_can_be_chosen(self):
        self.to_info()
        self.assertEqual(self.app.menu.title, "CartShelf as your background")
        self.assertEqual([i.label for i in self.app.menu.items], ["Turn it on", "Show how to leave each time", "Cancel"])   # (was "Never show
        self.assertEqual(self.app.menu.sel, 2)                                                                              # this info again")
        row = self.app.menu.items[1]
        row.load()
        self.assertIs(row.value, True)                              # On = shown, as on Desktop background (owner's pick A, 2026-11-30)
        self.assertIn("Display & Sound > Desktop background > Show how to leave each time", row.help)
        row.change(False)
        self.assertIs(self.back.saved.info, False)
        row.change(True)
        self.assertIs(self.back.saved.info, True)
        seen = set()
        for _ in range(6):
            seen.add(self.app.menu.items[self.app.menu.sel].kind)
            self.app.menu_action("down")
        self.assertNotIn("info", seen)
        self.app.menu.sel = 2
        with mock.patch("cartshelf.pc.background_look.lines") as lines:
            self.app.render()
        self.assertEqual(lines.call_args.args[1], background.LINES)
        self.app.render()
        self.app.menu_action("a")                                   # Cancel
        self.assertEqual(self.app.menu.title, "Desktop background")
        self.assertFalse(self.back.on or self.app.menu.items[0].value)

    def test_the_rows_are_drawn_below_the_lines_and_can_be_clicked_there(self):
        from cartshelf import pointer
        self.to_info()
        with mock.patch.object(pointer, "hit", wraps=pointer.hit) as hit:
            self.app.render()
        low = min(c.args[0][1] for c in hit.call_args_list if c.args[1] == "row")
        self.app.menu.low = 0
        with mock.patch.object(pointer, "hit", wraps=pointer.hit) as hit:
            self.app.render()
        self.assertGreater(low, min(c.args[0][1] for c in hit.call_args_list if c.args[1] == "row") + 60)

    def test_one_display_is_no_question(self):
        self.desk.mons = [ONE]
        self.to_info()
        self.choose("Turn it on")
        self.assertTrue(self.back.on)
        self.assertIsNone(self.app.menu)

    def test_two_displays_are_asked_for_and_remembered(self):
        self.to_info()
        self.choose("Turn it on")
        self.assertEqual(self.app.menu.title, "Which display?")
        self.assertFalse(self.back.on)
        self.assertEqual(self.app.menu.sel, 0)                      # the one CartShelf is on
        self.app.render()
        with mock.patch.object(self.back, "numbers") as numbers:
            self.choose("Show the numbers")
        numbers.assert_called_once()
        self.choose(TWO.name)
        self.assertTrue(self.back.on)
        self.assertEqual((self.back.area, self.back.saved.display), (TWO.work, "id-two"))
        self.back.leave()
        self.to_info()
        self.choose("Turn it on")
        self.assertEqual(self.app.menu.sel, 1)                      # remembered
        self.choose("Cancel")
        self.assertEqual(self.app.menu.title, "Desktop background")
        self.assertFalse(self.back.on)
        self.back.saved.put(info=False)                             # without the page: the question all the same
        self.app.menu_action("a")
        self.assertEqual(self.app.menu.title, "Which display?")

    def test_without_the_page(self):
        self.desk.mons = [ONE]
        self.back.saved.info = False
        self.to_info()
        self.assertTrue(self.back.on)
        self.assertIsNone(self.app.menu)

    def test_other_pages_begin_where_they_did(self):
        from cartshelf import menu_look
        m = menus.Menu("x", [menus.Item("a", action=lambda: None)]).load()
        with mock.patch.object(menu_look, "_row_hits") as hits:
            menu_look.draw_rows(self.app.canvas, m)
            plain = hits.call_args.args
            m.low = 10
            menu_look.draw_rows(self.app.canvas, m)
        self.assertGreater(hits.call_args.args[3], plain[3])


@unittest.skipUnless(sys.platform == "win32" and desk_win is not None, "Windows")
class Hook(unittest.TestCase):
    def test_every_order_becomes_the_bottom(self):
        for flags, after in ((0, 0), (desk_win.NOZORDER, 0), (desk_win.NOMOVE, -1)):
            p = desk_win._POS(after=after or None, flags=flags)
            desk_win.at_bottom(p)
            self.assertEqual(p.after, desk_win.BOTTOM)
            self.assertFalse(p.flags & desk_win.NOZORDER)
        p = desk_win._POS(after=1, flags=desk_win.NOMOVE)
        desk_win.at_bottom(p)
        self.assertEqual(p.flags, desk_win.NOMOVE)

    def desk_of(self, rect, frame, zoomed, monitor):
        d = desk_win.Desk()
        d.u = mock.Mock()
        d.u.IsWindowVisible.return_value, d.u.IsIconic.return_value, d.u.GetWindowLongPtrW.return_value = 1, 0, 0
        d.dwm = mock.Mock()
        d.dwm.DwmGetWindowAttribute.return_value = 1                # not cloaked
        d.rect, d.frame, d.zoomed = lambda h: rect, lambda h: frame, lambda h: zoomed
        d.monitor_rect, d._class = lambda h: monitor, lambda h: "Chrome_WidgetWin_1"
        return d

    def test_a_maximised_window_of_the_other_display(self):
        """The owner's numbers (2026-11-23)."""
        ours, two = (0, 0, 3840, 2088), (3840, 0, 7680, 2160)
        rect, frame = (3827, -13, 7693, 2101), (3840, 0, 7680, 2088)
        self.assertFalse(self.desk_of(rect, frame, True, two)._counts(9, ours))
        self.assertFalse(self.desk_of(rect, None, True, two)._counts(9, ours))          # Windows doesn't say what is drawn
        self.assertFalse(self.desk_of(rect, rect, True, two)._counts(9, ours))
        self.assertTrue(self.desk_of(rect, frame, True, two)._counts(9, (3840, 0, 7680, 2088)))
        on_ours = self.desk_of((-13, -13, 3853, 2101), (0, 0, 3840, 2088), True, (0, 0, 3840, 2160))
        self.assertTrue(on_ours._counts(9, ours))
        self.assertFalse(on_ours._counts(9, (3840, 0, 7680, 2088)))

    def test_a_window_across_both_counts_on_both(self):
        d = self.desk_of((3000, 100, 4600, 900), (3007, 100, 4593, 893), False, (0, 0, 3840, 2160))
        self.assertTrue(d._counts(9, (0, 0, 3840, 2088)))
        self.assertTrue(d._counts(9, (3840, 0, 7680, 2088)))
        beside = self.desk_of((3833, 100, 4600, 900), (3840, 100, 4593, 893), False, (3840, 0, 7680, 2160))     # snapped to the edge
        self.assertFalse(beside._counts(9, (0, 0, 3840, 2088)))

    def test_no_caption_strip_at_the_top(self):
        d, sent = desk_win.Desk(), []
        d.com = mock.Mock()
        d.com.DefSubclassProc.side_effect = lambda h, m, w_, l: sent.append((m, w_, l)) or 1
        d.tell = lambda *a: None
        self.assertEqual(d._message(5, 0x86, 1, 0, 1, 0), 1)        # not ours yet: as Windows does
        self.assertEqual(sent.pop(), (0x86, 1, 0))
        d.hooked = (5, 0)
        for active in (0, 1):
            d._message(5, 0x86, active, 0, 1, 0)
            self.assertEqual(sent.pop(), (0x86, active, -1))
        self.assertEqual(d._message(5, 0x85, 1, 0, 1, 0), 0)
        self.assertEqual(sent, [])

    def test_the_mouse_over_our_window(self):
        d, sent, set_to = desk_win.Desk(), [], []
        d.com, d.u = mock.Mock(), mock.Mock()
        d.com.DefSubclassProc.side_effect = lambda h, m, w_, l: sent.append((m, l)) or 7
        d.u.SetCursor.side_effect, d.u.LoadCursorW.side_effect = set_to.append, lambda _, n: n
        for hooked, arrow, lp, want, arrows in ((None, True, 1, 7, 0), ((5, 0), True, 1, 1, 1), ((5, 0), False, 1, 7, 0), ((5, 0), True, 2, 7, 0),
                                                ((5, 0), True, 0x02000001, 1, 1)):
            sent.clear()
            set_to.clear()
            d.hooked, d.arrow = hooked, lambda: arrow
            self.assertEqual(d._message(5, 0x20, 5, lp, 1, 0), want, (hooked, arrow, lp))
            self.assertEqual((set_to, len(sent)), ([32512] * arrows, 1 - arrows))
        told = []
        d.tell = lambda *a: told.append(a[0])
        d._message(5, 0x2A3, 0, 0, 1, 0)                                    # the mouse has left the window
        self.assertEqual(told, ["away"])
        d.hooked, d.arrow = (5, 0), mock.Mock(side_effect=OSError)
        self.assertEqual(d._message(5, 0x20, 5, 1, 1, 0), 7)                # never into Windows' own code

    def test_which_events_count(self):
        d, told = desk_win.Desk(), []
        d.tell = lambda *a: told.append(a[0])
        desktop = d.u.GetDesktopWindow()
        for event, hwnd, obj, child, want in ((0x8004, desktop, -4, 0, 1), (0x8004, 5, -4, 0, 0), (0x8003, desktop, 0, 0, 0),
                                              (0x8002, None, 0, 0, 0), (0x8002, desktop, -9, 0, 0), (0x8002, desktop, 0, 3, 0)):
            told.clear()
            d._shown(None, event, hwnd, obj, child, 0, 0)
            self.assertEqual(len(told), want, (hex(event), hwnd, obj, child))

    def test_the_icon_structure_is_what_windows_expects(self):
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(desk_win._ICON), 976)


class NothingElsewhere(unittest.TestCase):
    def test_only_the_pc_imports_it(self):
        for f in (ROOT / "cartshelf").glob("*.py"):
            s = f.read_text(encoding="utf-8")
            for line in s.splitlines():
                if "import background" in line and "background_" not in line and "pc" in line:
                    self.assertIn(f.name, ("app.py", "menus.py"))


if __name__ == "__main__":
    unittest.main()

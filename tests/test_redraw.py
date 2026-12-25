"""A frame that would show the same picture again is not drawn or pushed (redraw.py; owner-approved 2026-12-04). Every way the
picture can change has to bring a drawn frame: one test each (the list in redraw.py's notes), the safety probe, the settle frames,
the frame log's column and the switch that draws every frame."""
import logging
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

from cartshelf import frame_times, redraw  # noqa: E402


class Base(unittest.TestCase):
    PROBES = (100.0, 100.0)            # no probe unless a test wants one

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for sid, ext in (("gba", "gba"), ("psx", "cue")):
            (d / "roms" / sid).mkdir(parents=True)
            for i in range(5):
                (d / "roms" / sid / f"Game {i}.{ext}").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)
        self.app.cfg.animations = False           # everything where it goes at once: a still screen in a few frames
        for name, v in zip(("PROBE_MIN", "PROBE_MAX"), self.PROBES):
            p = mock.patch.object(redraw, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.renders = self.presents = 0
        real_render, real_present = self.app.render, self.app.present

        def render():
            self.renders += 1
            real_render()

        def present():
            self.presents += 1
            real_present()
        self.app.render, self.app.present = render, present
        self.events = []
        self.app._wait = lambda: self.events      # (put in once: a new attribute each frame would be a change of state)

    def tearDown(self):
        frame_times.stop(write=False)
        self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def step(self, events=()):
        self.events = list(events)
        self.app.step()
        return self.app._redraw_why

    def rest(self, most=400):
        """Frames until three in a row aren't drawn; the reasons on the way."""
        seen, run = [], 0
        for _ in range(most):
            why = self.step()
            seen.append(why)
            run = run + 1 if why == "skip" else 0
            if run == 3:
                return seen
        self.fail(f"never came to rest: {seen[-12:]}")

    def counted(self, n):
        r, p = self.renders, self.presents
        whys = [self.step() for _ in range(n)]
        return self.renders - r, self.presents - p, whys

    def on_shelf(self, sid="psx"):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
        self.app.shelf_label = None                       # (its name shown for LABEL_TOTAL s of real time otherwise)


class StillTests(Base):
    def test_a_still_screen_is_neither_drawn_nor_pushed(self):
        self.rest()
        drawn, pushed, whys = self.counted(30)
        self.assertEqual((drawn, pushed), (0, 0), whys)
        self.assertEqual(set(whys), {"skip"})

    def test_a_still_shelf_and_an_open_menu_too(self):
        self.on_shelf()
        self.rest()
        self.assertEqual(self.counted(10)[:2], (0, 0))
        self.app.open_menu()
        self.assertTrue(self.step().startswith("state:"))
        self.rest()
        self.assertEqual(self.counted(10)[:2], (0, 0))

    def test_the_heat_guard_the_cpu_clocks_and_the_input_wait_keep_no_still_screen_awake(self):
        """Their clocks and samples change while a handheld rests (on the device only); each change drew the still picture again
        and started the safety probe over at its shortest gap: about half of a resting menu's wakes were drawn (2026-12-22)."""
        from cartshelf import cpu_boost, heat_guard, rest
        app, folder = self.app, Path(self.tmp.name) / "input"
        folder.mkdir()
        app.heat = heat_guard.Guard(True, read_soc=lambda: 60.0, read_battery=lambda: 35.0, sleep=lambda: None, suspending=lambda: False)
        app.cpu_boost = cpu_boost.Boost(False)
        app._input_wait = rest.InputWait(folder=str(folder))
        self.rest()
        for n in range(1, 6):
            app.heat.next_look, app.heat.last = n, (60.0 + n, 35.0)
            app.cpu_boost._sampled, app.cpu_boost.others = n, 0.1 * n
            app.cpu_boost.samples.append((n, n, n))
            app._input_wait.last = n
            self.assertEqual(self.counted(3)[:2], (0, 0))

    def test_a_change_during_the_settle_frames_is_drawn_too(self):
        self.rest()
        self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
        self.step()
        self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
        self.assertEqual(self.step(), "settle")
        while self.app.redraw.settle:
            self.assertEqual(self.step(), "settle")
        self.assertEqual(self.app.redraw.ref, redraw.values(self.app))    # the reference is the new state
        self.assertEqual(self.step(), "skip")

    def test_settle_frames_after_a_reason(self):
        self.rest()
        self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
        whys = [self.step() for _ in range(5)]
        self.assertTrue(whys[0].startswith("state:"), whys)
        self.assertEqual(whys[1:5], ["settle"] * redraw.SETTLE + ["skip"] * (4 - redraw.SETTLE))

    def test_the_start_up_frames_are_all_drawn(self):
        whys = [self.step() for _ in range(5)]
        self.assertTrue(all(w != "skip" for w in whys), whys)

    def test_every_frame_when_switched_off(self):
        with mock.patch.dict(os.environ, {"CARTSHELF_REDRAW": "all"}):
            from cartshelf.app import App
            app = App(self.cfg, headless=True)
        try:
            app._wait = lambda: []
            for _ in range(30):
                app.step()
                self.assertEqual(app._redraw_why, redraw.OFF)
        finally:
            app.renderer.art.stop(5)


class InputTests(Base):
    def test_a_press(self):
        self.rest()
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0)
        self.assertEqual(self.step([ev]), "input")
        self.assertEqual(self.presents, self.renders)

    def test_any_event_a_mouse_move_a_window_event(self):
        for ev in (pygame.event.Event(pygame.MOUSEMOTION, pos=(5, 5), rel=(1, 1), buttons=(0, 0, 0)),
                   pygame.event.Event(pygame.WINDOWEXPOSED), pygame.event.Event(pygame.USEREVENT)):
            self.rest()
            self.assertEqual(self.step([ev]), "input", ev)

    def test_a_sticks_drift_alone_is_not_a_press(self):
        self.rest()
        ev = pygame.event.Event(pygame.JOYAXISMOTION, joy=0, instance_id=0, axis=0, value=0.01)
        self.assertEqual(self.step([ev]), "skip")

    def test_an_action_without_an_event(self):
        """(A held key's repeat: an action with no event this frame.)"""
        self.rest()
        self.assertEqual(self.app.redraw.plan(self.app, [], True), "input")


class ClockTests(Base):
    def test_back_from_sleep_the_wall_clock_jumped(self):
        """The monotonic clock stops in a suspend; the wall clock doesn't."""
        self.rest()
        real = time.time
        with mock.patch.object(redraw.time, "time", lambda: real() + 600):
            self.assertEqual(self.step(), "gap")

    def test_a_game_or_a_held_loop_the_monotonic_clock_jumped(self):
        self.rest()
        real = time.monotonic
        with mock.patch.object(redraw.time, "monotonic", lambda: real() + 30):
            self.assertEqual(self.step(), "gap")

    def test_the_clock_changes_minute(self):
        self.rest()
        with mock.patch.object(type(self.app.renderer), "clock_text", return_value="23:59"):
            self.assertEqual(self.step(), "state:clock")

    def test_the_battery_changes(self):
        self.rest()
        level = self.app.renderer.battery()
        with mock.patch.object(type(self.app.renderer), "battery", return_value=(level or 50) - 1):
            self.assertEqual(self.step(), "state:battery")             # read even while no frame is drawn
        self.rest()
        self.app.renderer._battery = (time.monotonic(), (7, True))     # the renderer's own 30 s reading
        self.assertTrue(self.step().startswith("state:"))

    def test_the_night_light_changes(self):
        self.rest()
        with mock.patch.object(type(self.app), "warmth_tint", return_value=(255, 200, 150)):
            self.assertEqual(self.step(), "state:warmth")


class StateTests(Base):
    def test_a_setting(self):
        self.rest()
        self.app.cfg.clock_24h = not self.app.cfg.clock_24h
        self.assertIn("cfg.clock_24h", self.step())

    def test_the_theme(self):
        self.rest()
        self.app.theme.bar_mode = "all" if self.app.theme.bar_mode != "all" else "off"
        self.assertIn("theme.bar_mode", self.step())

    def test_the_choice_moves_without_a_press(self):
        """(A remote launch, a search result, the library reloaded: the App's own values.)"""
        self.rest()
        self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
        self.assertEqual(self.step(), "state:app.home_i")

    def test_a_menu_value_and_a_page_redrawn(self):
        self.app.open_menu()
        self.rest()
        self.app.menu.sel = (self.app.menu.sel + 1) % max(1, len(self.app.menu.items))
        self.assertIn("menu.sel", self.step())
        self.app.menu = None
        self.rest()
        self.app.page = {"draw": lambda c: c.fill((1, 2, 3)), "version": 0}
        self.assertTrue(self.step().startswith("state:"))
        self.rest()
        self.app.page["version"] += 1                    # (trash_pages' hold to confirm: the page itself asks)
        self.assertTrue(self.step().startswith("state:app.page"))

    def test_the_screensaver_dims_then_rests(self):
        self.app.cfg.screensaver_style = "dim"               # the plain dim (the handheld's spotlight: below)
        self.rest()
        self.app.saver.state = "dim"
        self.assertEqual(self.step(), "state:saver")
        self.rest()                                          # a dim / black screen is still: not drawn again
        self.app.saver.state = "show"
        self.assertEqual(self.step(), "slide show")          # the slide show moves

    def test_the_spotlight_closes_then_rests(self):
        """The handheld's idle look (owner 2026-12-18): drawn while it closes, then a still picture, not drawn again."""
        self.rest()
        self.app.saver.started = self.app.saver.since = self.app.saver.clock()
        self.app.saver.state = "dim"
        self.assertEqual(self.step(), "lamp")
        self.app.lamp.start -= 1                             # (closed)
        self.rest()
        self.assertIsNotNone(self.app.lamp.still)
        self.assertEqual(self.step(), "skip")

    def test_the_ssh_and_sd_status(self):
        self.rest()
        self.app.remote = SimpleNamespace(latest={"ssh": 1, "busy": False})
        self.assertEqual(self.step(), "state:status")

    def test_a_new_screen_size(self):
        self.rest()
        self.app.canvas = pygame.Surface(self.app.canvas.get_size())
        self.assertTrue(self.step().startswith("state:"))

    def test_a_picture_shown_outside_the_frame(self):
        """(Diagnostics, the hand-off after a game, a PC pause: they show their own picture.)"""
        self.rest()
        self.app.present()
        self.assertEqual(self.step(), "forced:shown outside the frame")
        self.assertEqual(self.step(), "settle")


class LiveTests(Base):
    def live(self, why, setup, frames=6, during=None):
        self.rest()
        with during or mock.patch.object(redraw, "SETTLE", redraw.SETTLE):
            setup()
            whys = [self.step() for _ in range(frames)]
        self.assertEqual(whys, [why] * frames)

    def test_a_toast(self):
        self.live("moving", lambda: self.app.notify("Hello", 30))

    def test_the_level_card(self):
        self.app.level_popup = ("brightness", 40, time.monotonic())
        with mock.patch("cartshelf.osd.alpha", return_value=0.0):
            self.rest()
        with mock.patch("cartshelf.osd.alpha", return_value=0.5):
            self.assertEqual(self.step(), "level card")

    def test_the_level_card_gliding(self):
        self.live("level card", lambda: None, during=mock.patch.object(type(self.app.renderer), "level_moving",
                                                                       return_value=True))

    def test_a_video_snap(self):
        with mock.patch.object(type(self.app), "_update_video", lambda app, now: None):
            self.live("video", lambda: setattr(self.app, "video", SimpleNamespace(wants_frames=True)))
        self.app.video = None

    def test_after_a_game_the_held_picture(self):
        def held():
            self.app._held = SimpleNamespace(fade_at=None)
        with mock.patch.object(type(self.app), "_render_frame", lambda app: None):
            self.live("after a game", held)
        self.app._held = None

    def test_the_search_caret(self):
        """Android's finger search draws a blinking caret: every frame."""
        with mock.patch.object(type(self.app), "_render_live", lambda app: None), \
                mock.patch.object(redraw, "_touch_search", lambda app: True):
            self.live("search caret", lambda: setattr(self.app, "search", SimpleNamespace()))
        self.app.search = None

    def test_the_keyboard_rests_with_a_steady_caret(self):
        """The on-screen keyboard (Wi-Fi password, names) rests like any page: a steady caret, drawn again only at a press
        (SP 5 2026-12-18: a blinking caret kept it at 52-58 % of a core)."""
        from cartshelf import keyboard
        self.app.entry = keyboard.TextEntry("Name", "", lambda v: None, False)
        try:
            self.rest()
            drawn, pushed, whys = self.counted(30)
            self.assertEqual((drawn, pushed), (0, 0), whys)
        finally:
            self.app.entry = None

    def test_no_probe_before_the_screen_was_kept(self):
        """A probe compares with the kept picture (rest() keeps it at the first frame not drawn): none before, or every
        probe after a drawn frame would count as a change and draw at full rate."""
        self.rest()
        r = redraw.Redraw()
        r.forced, r.ref, r.shown, r.next_probe = None, redraw.values(self.app), None, 0.0
        r.last = (time.monotonic(), time.time())
        self.assertIsNone(r.plan(self.app, (), False))

    def test_search_over_a_games_shelf_stops_the_cart_bob(self):
        """L1 on a games shelf: the search covers the shelf, so its cart doesn't bob under it (SP 5 2026-12-18: 65 %)."""
        self.on_shelf("gba")
        self.app.last_press = time.monotonic()
        self.app.cfg.animations = True
        try:
            self.assertTrue(self.app.idle_motion)
            self.app.open_search()
            self.assertFalse(self.app.idle_motion)
        finally:
            self.app.search = None
            self.app.cfg.animations = False

    def test_the_pad_search_rests_and_typing_is_drawn(self):
        """The L1 search (search.draw) has a still caret: it rests like any page, and a typed letter is drawn
        (2026-12-18: SP 5 measured it at 59 % of a core when every frame was drawn)."""
        self.app.open_search()
        try:
            self.rest()
            drawn, pushed, whys = self.counted(20)
            self.assertEqual((drawn, pushed), (0, 0), whys)
            self.app.search.type_text("m")
            self.assertTrue(self.step().startswith("state:"))
            self.rest()
            self.assertEqual(self.counted(10)[:2], (0, 0))
        finally:
            self.app.search = None

    def test_the_loading_screen(self):
        with mock.patch.object(type(self.app), "_render_live", lambda app: None):
            self.live("loading", lambda: setattr(self.app, "loading", {"game": None, "start": 0, "error": None}))
        self.app.loading = None

    def test_menu_held(self):
        self.live("menu held", lambda: setattr(self.app.menu_held, "since", time.monotonic()),
                  during=mock.patch.object(type(self.app.menu_held), "update", lambda held, app, now: None))
        self.app.menu_held.since = None

    def test_the_lamp(self):
        """The idle dim going out: drawn while it fades (lamp.moving: App.animating) and until its still picture is made;
        then that still picture is the screen and it rests."""
        with mock.patch("cartshelf.lamp.tick"), mock.patch.object(type(self.app), "_render_live", lambda app: None):
            self.live("lamp", lambda: setattr(self.app, "lamp", SimpleNamespace(still=None, woke=None)))
            self.app.lamp.still = pygame.Surface(self.app.canvas.get_size())
            self.app.lamp.clock = self.app.renderer.clock_text()        # (made with the minute on the bar: lamp.draw)
            with mock.patch("cartshelf.lamp._here", return_value=True):
                self.rest()
        self.app.lamp = None

    def test_the_compact_systems_page_bobs(self):
        self.app.cfg.animations = True
        self.rest()
        with mock.patch("cartshelf.compact_look.is_compact", return_value=True):
            self.assertEqual(self.app.redraw.plan(self.app, [], False), "compact bob")

    def test_the_selected_cart_bobs(self):
        self.on_shelf("gba")
        self.rest()
        self.app.cfg.animations = True
        with mock.patch.object(type(self.app), "animating", property(lambda app: False)):
            self.assertEqual(redraw.live(self.app, time.monotonic()), "cart bob")


class ArtTests(Base):
    def test_stand_ins_keep_frames_coming_until_the_art_is_there(self):
        self.rest()
        real = self.app._render_frame
        left = [3]

        def render():
            real()
            if left[0]:
                left[0] -= 1
                self.app.renderer.art.standins += 1          # a stand-in cart handed out this frame
        with mock.patch.object(self.app, "_render_frame", render):
            self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
            whys = [self.step() for _ in range(8)]
        self.assertTrue(whys[0].startswith("state:"))
        self.assertEqual(whys[1:3], ["art", "art"])
        self.assertIn("skip", whys[3:])


class ProbeTests(Base):
    PROBES = (0.02, 0.08)

    def test_a_probe_that_finds_the_same_picture_pushes_nothing(self):
        self.rest()
        end = time.monotonic() + 0.5
        drawn_p = []
        while time.monotonic() < end:
            r, p = self.renders, self.presents
            why = self.step()
            if why == "probe":
                drawn_p.append((self.renders - r, self.presents - p))
            time.sleep(0.005)
        self.assertGreaterEqual(len(drawn_p), 3)
        self.assertEqual(set(drawn_p), {(1, 0)})                    # drawn, compared, not pushed
        self.assertEqual(self.app.redraw.probe_wait, 0.08)          # doubled up to PROBE_MAX

    def test_a_change_nothing_caught_is_found_and_pushed(self):
        self.rest()
        colour = [(10, 10, 10)]
        real = self.app._render_frame

        def render():
            real()
            self.app.canvas.fill(colour[0], (0, 0, 8, 8))           # a corner nobody tells about
        with mock.patch.object(self.app, "_render_frame", render), self.assertLogs("cartshelf.redraw", "INFO") as logs:
            self.rest()
            colour[0] = (200, 10, 10)
            end = time.monotonic() + 0.5
            whys = []
            while time.monotonic() < end and "probe" not in whys:
                whys.append(self.step())
                time.sleep(0.005)
            p = self.presents
            self.assertEqual(whys[-1], "probe")
        self.assertEqual(self.app.canvas.get_at((2, 2))[:3], (200, 10, 10))
        self.assertIn("changed by itself", logs.output[0])
        self.assertEqual(self.step(), "awake")                     # full rate a while
        self.assertGreater(self.presents, p - 1)



class ProbeLogTests(Base):
    """A probe find's log line says what it can: the screen, the rows that changed, how long the screen had been still and what
    drew it last, and which left-out values (IGNORE / SKIP) changed meanwhile. Rate-limited per screen and source; capped per start."""
    PROBES = (0.02, 0.08)

    def setUp(self):
        super().setUp()
        self.lines = []
        handler = logging.Handler()
        handler.emit = lambda record: self.lines.append(record.getMessage())
        lg = logging.getLogger("cartshelf.redraw")
        old = lg.level
        lg.setLevel(logging.INFO)
        lg.addHandler(handler)
        self.addCleanup(lg.removeHandler, handler)
        self.addCleanup(lg.setLevel, old)
        for name, v in (("AWAKE_S", 0.05),):                            # (the full-rate second after a find, shorter)
            p = mock.patch.object(redraw, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.colour = [(10, 10, 10)]
        self.rect = pygame.Rect(0, 30, 8, 10)
        real = self.app._render_frame

        def render():
            real()
            self.app.canvas.fill(self.colour[0], self.rect)          # a corner nobody tells about
        p = mock.patch.object(self.app, "_render_frame", render)
        p.start()
        self.addCleanup(p.stop)

    def settle_art(self):
        """The carts made ready ahead are all there: none arrives while the screen is watched."""
        art, still, end = self.app.renderer.art, 0, time.monotonic() + 5.0
        while still < 30 and time.monotonic() < end:
            self.step()
            still = 0 if art.loader.pending() or art.loader.done or art.taken_last or art.drawn_last else still + 1
            time.sleep(0.002)

    def find(self, change=None):
        """Rest, make a change nothing watches (and `change()`), step until the probe pushes it; the lines logged meanwhile."""
        self.settle_art()
        self.rest()
        n = len(self.lines)
        self.colour[0] = (self.colour[0][0] + 37) % 256, 10, 10
        if change:
            change()
        end = time.monotonic() + 2.0
        while time.monotonic() < end:
            p = self.presents
            why = self.step()
            if why == "probe" and self.presents > p:
                return self.lines[n:]
            time.sleep(0.005)
        self.fail("the probe never found the change")

    def test_the_line_names_the_screen_the_rows_and_the_rest(self):
        got = self.find()
        self.assertEqual(len(got), 1, got)
        line = got[0]
        self.assertIn("changed by itself: systems, rows 30-39,", line)
        self.assertIn("s after it came to rest (last drawn for: ", line)
        self.assertIn("none (a source this module doesn't see)", line)
        self.assertNotIn("unknown", line)

    def test_it_names_a_left_out_value_that_changed(self):
        """(A value IGNORE leaves out that changed while the screen was still, and that drawing doesn't write.)"""
        r = self.app.renderer
        r._probe_test = 0
        ignore = {**redraw.IGNORE, "renderer": redraw.IGNORE["renderer"] | {"_probe_test"}}
        with mock.patch.object(redraw, "IGNORE", ignore):
            got = self.find(lambda: setattr(r, "_probe_test", 1))
        self.assertIn("left out: renderer._probe_test", got[0])

    def test_and_a_value_of_a_skipped_object(self):
        sounds = self.app.sounds
        got = self.find(lambda: setattr(sounds, "_probe_test", 1))
        self.assertIn("app.sounds._probe_test", got[0])

    def test_a_big_table_changed_in_place_is_named(self):
        names = {f"/roms/gba/Game {i}.gba": f"Game {i}" for i in range(redraw.SMALL + 20)}
        self.app.state.names = names                 # (not walked each frame: an in-place change is the probe's to find)
        got = self.find(lambda: names.__setitem__("/roms/gba/Game 3.gba", "Changed"))
        self.assertIn("app.state.names", got[0])

    def test_clocks_and_counters_are_never_named(self):
        old = (["app.t", "app.theme_x", "app._renders", "app.perf.frames", "renderer.prefetch_ms", "app.toast"], [1, 1, 1, 1, 1, 1])
        new = (old[0], [2, 2, 2, 2, 2, 1])
        self.assertEqual(redraw._suspects(old, new), ["app.theme_x"])          # ("app.t" isn't a prefix of the others)
        self.assertEqual(redraw._suspects(None, new), [])

    def test_the_changed_rows(self):
        a = bytes(30 * 4)
        b = bytearray(a)
        b[2 * 30 + 5] = 1                       # row 2 (30 bytes a row)
        b[3 * 30] = 1                           # row 3
        self.assertEqual(redraw._rows(a, bytes(b), 30), (2, 3))
        self.assertIsNone(redraw._rows(a, a, 30))
        self.assertIsNone(redraw._rows(a, None, 30))

    def test_the_same_find_again_soon_is_counted_not_logged(self):
        self.assertEqual(len(self.find()), 1)
        self.assertEqual(self.find(), [])                                    # same screen, same source, within LOG_EVERY_S
        self.assertEqual(self.app.redraw.unlogged, 1)
        with mock.patch.object(redraw, "LOG_EVERY_S", 0.0):
            got = self.find()
        self.assertEqual(len(got), 1)
        self.assertIn("1 more find(s) since the last line", got[0])
        self.assertEqual(self.app.redraw.unlogged, 0)

    def test_another_screen_gets_its_own_line(self):
        self.assertEqual(len(self.find()), 1)
        self.on_shelf("psx")
        got = self.find()
        self.assertEqual(len(got), 1)
        self.assertIn("shelf:psx", got[0])

    def test_at_most_log_max_lines_a_start(self):
        with mock.patch.object(redraw, "LOG_MAX", 2), mock.patch.object(redraw, "LOG_EVERY_S", 0.0):
            first, second, third = self.find(), self.find(), self.find()
        self.assertEqual((len(first), len(second), len(third)), (1, 1, 0))
        self.assertIn("no more of these lines until the next start", second[0])
        self.assertEqual(self.app.redraw.unlogged, 1)

    def test_everything_is_read_once_per_rest_not_every_frame(self):
        real = redraw.snapshot
        wide = []

        def counted(app, wide_=False, **kw):
            if kw.get("wide", wide_):
                wide.append(1)
            return real(app, **kw) if kw else real(app, wide_)
        with mock.patch.object(redraw, "snapshot", counted):
            self.rest()
            for _ in range(20):
                self.step()
        self.assertEqual(len(wide), 1)

    def test_a_find_is_still_pushed_when_the_line_fails(self):
        with mock.patch.object(redraw, "_screen", side_effect=RuntimeError("x")):
            got = self.find()
        self.assertEqual(len(got), 1)
        self.assertIn("(RuntimeError)", got[0])
        self.assertEqual(self.step(), "awake")


class BoundTests(unittest.TestCase):
    def test_nothing_missed_stays_on_the_screen_longer_than_a_second(self):
        """The owner's rule: never a stale screen. A source nobody listed is caught by the probe within PROBE_MAX."""
        self.assertLessEqual(redraw.PROBE_MAX, 1.0)
        self.assertLessEqual(redraw.GAP_S, 0.5)
        self.assertGreaterEqual(redraw.SETTLE, 1)


class CostTests(Base):
    """What the check itself costs (SP re-run 2026-12-05: reading everything after every drawn frame cost 6-10 ms there): read
    only when a next frame compares, a per-game table not walked, each object read once."""

    def test_frames_drawn_for_a_reason_read_nothing_the_settle_end_reads_once(self):
        self.rest()
        reads = []
        real = redraw.values

        def frames(n):
            whys, counts = [], []
            for _ in range(n):
                k = len(reads)
                whys.append(self.step())
                counts.append(len(reads) - k)
            return whys, counts
        with mock.patch.object(redraw, "values", lambda app: reads.append(1) or real(app)):
            with mock.patch.object(type(self.app), "idle_motion", new_callable=mock.PropertyMock, return_value=True):
                whys, counts = frames(10)
            self.assertEqual(set(whys), {"cart bob"})
            self.assertEqual(counts, [0] * 10)                        # 10 drawn frames: nothing read
            whys, counts = frames(redraw.SETTLE + 2)
        self.assertEqual(whys, ["settle"] * redraw.SETTLE + ["skip", "skip"])
        self.assertEqual(counts, [0] * (redraw.SETTLE - 1) + [1, 1, 1])   # the last settle frame's reference, each skip's compare

    def test_a_big_table_isnt_walked_but_a_new_entry_counts(self):
        class Table(dict):
            def items(self):
                raise AssertionError("walked")
        names = Table((f"/roms/gba/Game {i}.gba", f"Game {i}") for i in range(redraw.SMALL + 500))
        self.app.state.names = names
        self.rest()
        names["/roms/gba/New.gba"] = "New"
        self.assertEqual(self.step(), "state:app.state.names")

    def test_a_picture_cache_filling_up_is_no_change(self):
        cache = {i: pygame.Surface((2, 2)) for i in range(redraw.SMALL + 5)}
        self.app.renderer._cost_test_cache = cache
        self.rest()
        cache["more"] = pygame.Surface((2, 2))
        self.assertEqual(self.step(), "skip")

    def test_a_small_dicts_plain_values_still_count(self):
        self.app.renderer._cost_test = {"a": 1, "b": 2}
        self.rest()
        self.app.renderer._cost_test["a"] = 5
        self.assertEqual(self.step(), "state:renderer._cost_test")

    def test_the_remote_launchs_poll_is_no_change(self):
        self.app.remote_dir = Path(self.tmp.name)
        self.app.REMOTE_EVERY = 0.0
        self.rest()
        self.assertEqual([self.step() for _ in range(5)], ["skip"] * 5)

    def test_each_object_is_read_once(self):
        names = redraw.snapshot(self.app)[0]
        self.assertFalse([n for n in names if n.startswith("app.renderer.")])
        self.assertIs(self.app.cfg, self.app.renderer.cfg)
        self.assertEqual(sum(n.startswith(("app.cfg.", "renderer.cfg.")) for n in names), len(vars(self.app.cfg)))
        self.assertEqual(redraw.values(self.app), redraw.snapshot(self.app)[1])

    def test_the_probes_picture_sees_one_pixel(self):
        a = redraw._picture(self.app.canvas)
        self.app.canvas.set_at((3, 4), (1, 2, 3))
        b = redraw._picture(self.app.canvas)
        self.assertNotEqual(a, b)
        self.assertEqual(b, redraw._picture(self.app.canvas))


class OtherThreadTests(Base):
    """A background thread gives an object a new field, or fills a dict, while the main loop walks it (a handheld, 20 s after the
    start: "dictionary changed size during iteration", 2026-12-25)."""

    class Meddler:
        """A value that, looked at, does what the other thread did in that moment."""

        def __init__(self, act):
            self.act = act

        @property
        def __class__(self):
            self.act()
            return type(self)

    def adds(self, d):
        n = iter(range(10 ** 6))
        return self.Meddler(lambda: d.__setitem__(f"late{next(n)}", 1))

    def test_a_new_field_while_the_fields_are_read(self):
        for holder in (self.app, self.app.renderer, self.app.renderer.art):
            fields = vars(holder)
            old = dict(fields)
            fields["meddler"] = self.adds(fields)
            fields["after"] = 1                    # (something still to read when the field appears)
            try:
                before = len(fields)
                redraw.values(self.app)
                redraw.snapshot(self.app)
                redraw.snapshot(self.app, wide=True)
                self.assertGreater(len(fields), before)      # (it did happen in the middle)
            finally:
                for k in set(fields) - set(old):
                    del fields[k]

    def test_a_dict_filled_while_it_is_read(self):
        d = {}
        d["meddler"], d["after"] = self.adds(d), 1
        self.assertEqual(redraw._val(d), (id(d), (("after", 1),)))
        self.assertGreater(len(d), 2)

    def test_a_table_filled_just_as_it_is_read(self):
        class Table(dict):
            def values(self):
                it = iter(dict.values(self))
                self[len(self)] = 1
                return it
        d = Table({i: i for i in range(redraw.SMALL + 1)})
        self.assertEqual(redraw._val(d), (id(d), len(d)))

    def test_the_background_threads_fields_are_there_from_the_start(self):
        from cartshelf.scraper import ScrapeJob
        self.assertIn("_breathe", vars(self.app.renderer.art))
        self.assertIn("_prep_thread", vars(self.app.renderer.art))
        self.assertIn("_medias", vars(ScrapeJob([], Path(self.tmp.name) / "labels", self.app.accounts)))


class FrameLogTests(Base):
    def test_the_frame_log_says_why_or_skip(self):
        self.rest()
        csv_path = Path(self.tmp.name) / "f.csv"
        frame_times.start(csv_path)
        for _ in range(5):
            self.step()
        self.app.home_i = (self.app.home_i + 1) % len(self.app.shelves)
        for _ in range(4):
            self.step()
        frame_times.stop()
        import csv
        with open(csv_path, newline="", encoding="utf-8") as f:
            whys = [r["redraw"] for r in csv.DictReader(f)]
        self.assertEqual(whys[:5], ["skip"] * 5)
        self.assertTrue(whys[5].startswith("state:app.home_i"))
        self.assertEqual(whys[6:8], ["settle", "settle"])


if __name__ == "__main__":
    unittest.main()

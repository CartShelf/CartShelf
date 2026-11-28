"""The pause in the PC's main loop (pc/pause.py Nap + App.step, owner 2026-11-23), headless: a fake watch says when."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import config, menus  # noqa: E402
from cartshelf.pc import pause  # noqa: E402


class FakeWatch:
    api = object()

    def __init__(self):
        self.state, self.after = False, None

    def look_now(self):
        if self.after is not None:
            self.state = self.after

    def paused(self, now=None):
        return self.state


class NapTests(unittest.TestCase):
    def setUp(self):
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name, "roms")
        (roms / "gba").mkdir(parents=True)
        for n in ("A", "B", "C"):
            (roms / "gba" / f"{n}.gba").write_bytes(b"")
        with mock.patch("cartshelf.pc.sources", return_value=[]), \
                mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            self.app = App(config.load_config(str(roms), str(Path(tmp.name, "data")), True, True, 1, False), headless=True)
        self.addCleanup(pygame.quit)
        self.assertEqual(self.app.build, "pc")
        self.assertIsNone(self.app.nap)                    # headless runs and tests are never paused
        self.watch = FakeWatch()
        self.app.nap = pause.Nap(self.app, self.watch)
        pygame.event.clear()
        for name in ("update", "render", "present"):
            p = mock.patch.object(self.app, name, wraps=getattr(self.app, name))
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        p = mock.patch.object(pause, "WAKE", 0.02)
        p.start()
        self.addCleanup(p.stop)

    def steps(self, n=1):
        for _ in range(n):
            self.app.step()

    def pad(self, kind, **k):
        return pygame.event.Event(kind, **{"instance_id": 1, **k})

    def said(self, *steps, every=0.0):
        """How often Windows is told, of these (seconds, events)."""
        told, use = [], pause.PadUse()
        with mock.patch.object(pause, "in_use", lambda: told.append(now)):
            for now, events in steps:
                use.look(events, now)
        return told

    def test_a_press_a_direction_a_push_is_use(self):
        stick = lambda v, axis=0: self.pad(pygame.JOYAXISMOTION, axis=axis, value=v)
        for events in ([self.pad(pygame.JOYBUTTONDOWN, button=0)], [self.pad(pygame.CONTROLLERBUTTONDOWN, button=0)], [self.pad(pygame.JOYHATMOTION, hat=0, value=(0, 1))],
                       [stick(0.0), stick(0.9)], [stick(0.0), stick(-0.7)]):
            self.assertEqual(self.said((5.0, events)), [5.0], events)
        for events in ([], [self.pad(pygame.JOYBUTTONUP, button=0)], [self.pad(pygame.JOYHATMOTION, hat=0, value=(0, 0))], [stick(0.0), stick(0.3), stick(-0.5)], [stick(-1.0, 4)],
                       [stick(-1.0, 4), stick(-0.98, 4)], [self.pad(pygame.JOYDEVICEADDED, device_index=0)], [self.pad(pygame.JOYDEVICEREMOVED)],
                       [pygame.event.Event(pygame.MOUSEMOTION, pos=(1, 1), rel=(1, 1), buttons=(0, 0, 0))], [pygame.event.Event(pygame.KEYDOWN, key=1, mod=0, unicode="")]):
            self.assertEqual(self.said((5.0, events)), [], events)

    def test_at_most_every_half_minute(self):
        press = [self.pad(pygame.JOYBUTTONDOWN, button=0)]
        self.assertEqual(self.said(*((t, press) for t in (0, 1, 29.9, 30, 31, 59, 60.5, 600))), [0, 30, 60.5, 600])

    def test_a_drifting_or_leant_on_stick_lets_windows_rest(self):
        stick = lambda v: [self.pad(pygame.JOYAXISMOTION, axis=1, value=v)]
        night = [(0, stick(0.0)), (1, stick(0.95))] + [(2 + 40 * k, stick(0.9 + 0.05 * (k % 2))) for k in range(700)]
        self.assertEqual(self.said(*night), [1])
        wobble = [(0, stick(0.0)), (1, stick(0.62))] + [(2 + 40 * k, stick(0.58 + 0.04 * (k % 2))) for k in range(700)]        # on the edge, never let go
        self.assertEqual(self.said(*wobble), [1])
        self.assertEqual(self.said((0, stick(0.0)), (1, stick(0.9)), (40, stick(0.1)), (80, stick(0.9))), [1, 80])            # let go, pushed again
        two = lambda v, pad: [self.pad(pygame.JOYAXISMOTION, axis=1, value=v, instance_id=pad)]
        self.assertEqual(self.said((0, two(0, 1) + two(0, 2)), (1, two(0.9, 1)), (40, two(0.9, 2))), [1, 40])                  # each its own

    def test_seen_while_it_rests_and_while_it_runs(self):
        told = []
        with mock.patch.object(pause, "in_use", lambda: told.append(1)):
            pygame.event.post(self.pad(pygame.JOYBUTTONDOWN, button=0, joy=0))
            self.steps(1)
            self.assertEqual(len(told), 1)
            self.app.nap.pads.said = None
            self.watch.state = True
            self.steps(1)
            pygame.event.post(self.pad(pygame.JOYBUTTONDOWN, button=0, joy=0))            # behind a game
            self.steps(1)
            self.assertEqual(len(told), 2)
            self.steps(3)
            self.assertEqual(len(told), 2)

    def test_what_windows_is_told(self):
        import ctypes
        said = []
        with mock.patch.object(ctypes, "WinDLL", lambda n: mock.Mock(SetThreadExecutionState=lambda v: said.append((n, v.value))), create=True):
            pause.in_use()
        self.assertEqual(said, [("kernel32", 0x3)])                                       # a moment: no ES_CONTINUOUS
        with mock.patch.object(ctypes, "WinDLL", side_effect=OSError, create=True):
            pause.in_use()

    def test_the_hold_of_sdl_s_start_is_given_up_at_every_opening(self):
        from cartshelf import display_mode
        with mock.patch.object(pygame.display, "set_allow_screensaver") as told, mock.patch("cartshelf.app.on_device", lambda: False), \
                mock.patch.object(display_mode, "open_gpu", return_value=None), mock.patch.object(display_mode, "open_window", return_value=self.app.window):
            for _ in range(2):
                self.app._open_display()
            self.assertEqual(told.call_args_list, [mock.call(True)] * 2)
            told.reset_mock()
            self.app.cfg.profile = "rg34xx-sp"
            self.app._open_display()
            told.assert_not_called()
        with mock.patch.object(pygame.display, "set_allow_screensaver", side_effect=pygame.error):
            pause.let_go()

    def test_nothing_holds(self):
        """Over the whole of CartShelf for the PC: nobody asks Windows for more than a moment."""
        root = Path(pause.__file__).resolve().parent.parent
        for f in root.rglob("*.py"):
            if "android" not in f.parts:
                text = f.read_text(encoding="utf-8")
                self.assertNotIn("set_allow_screensaver(False", text, f.name)
                self.assertNotIn("0x80000000 |", text if "SetThreadExecutionState" in text else "", f.name)
                self.assertEqual("SetThreadExecutionState" in text, f.name == "pause.py", f.name)

    def test_running_as_always_then_nothing_at_all(self):
        self.steps(2)
        self.assertEqual(self.render.call_count, 2)
        self.watch.state = True
        with mock.patch.object(self.app, "stop_video") as stop, \
                mock.patch.object(self.app.renderer, "prefetch") as prefetch, \
                mock.patch.object(self.app.sounds, "play") as play:
            self.steps(5)
        stop.assert_called_once()
        self.assertEqual((self.render.call_count, self.update.call_count, self.present.call_count), (2, 2, 2))
        prefetch.assert_not_called()
        play.assert_not_called()
        self.assertTrue(self.app.renderer.art.paused)

    def test_it_waits_instead_of_spinning(self):
        self.watch.state = True
        with mock.patch.object(pause, "WAKE", 0.15):
            self.steps()
            t = time.monotonic()
            self.steps(2)
        self.assertGreater(time.monotonic() - t, 0.2)

    def test_the_press_that_brings_it_back_counts_once(self):
        self.watch.state = True
        self.steps(2)
        self.watch.after = False
        got = []
        with mock.patch.object(self.app, "on_action", side_effect=got.append):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0))
            self.steps()
        self.assertEqual(got, ["right"])
        self.assertEqual(self.render.call_count, 1)         # drawn in that same step
        self.assertFalse(self.app.renderer.art.paused)

    def test_input_while_still_paused_does_nothing(self):
        self.watch.state = True
        self.steps()
        with mock.patch.object(self.app, "on_action") as act:
            for ev in (pygame.event.Event(pygame.JOYBUTTONDOWN, button=0, joy=0, instance_id=0),
                       pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="", scancode=0)):
                pygame.event.post(ev)
            self.steps(3)
            self.watch.state = False
            self.steps(2)                                   # nor later
        act.assert_not_called()

    def test_quit_and_pads_work_while_paused(self):
        self.watch.state = True
        self.steps()
        with mock.patch.object(self.app.input, "open_joysticks") as pads:
            pygame.event.post(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0))
            self.steps(2)
        pads.assert_called_once()
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        self.steps(2)
        self.assertFalse(self.app.running)

    def test_exposed_shows_the_same_picture_again(self):
        self.steps()
        self.watch.state = True
        self.steps()
        pygame.event.post(pygame.event.Event(pygame.WINDOWEXPOSED))
        self.steps(2)
        self.assertEqual((self.render.call_count, self.present.call_count), (1, 2))

    def test_clocks_stand_still(self):
        self.steps()
        self.app.notify("hello", 3)
        until, idle = self.app.toast[1], self.app.saver.last_input
        self.watch.state = True
        self.steps()
        self.app.nap.since -= 3600                          # an hour away
        self.watch.state = False
        with mock.patch.object(self.app.perf, "skip") as skip:
            before = self.app.t
            self.steps()
        self.assertAlmostEqual(self.app.toast[1] - until, 3600, delta=2)
        self.assertAlmostEqual(self.app.saver.last_input - idle, 3600, delta=2)
        self.assertLess(self.app.t - before, 0.11)
        skip.assert_called_once()
        self.assertIsNone(self.app.nap.since)

    def hold(self, name):
        """Steps with `name` held (as Input sees it), then goes away; the release is lost; then back."""
        act = {"select": "select", "r": "r", "start": "start"}[name]
        with mock.patch.object(self.app.input, "is_down", side_effect=lambda a: a == act):
            self.app.on_action(act)
            self.steps()
        self.watch.state = True
        self.steps(2)
        self.watch.state = False

    def test_held_buttons_never_fire_a_tap_on_the_way_back(self):
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.id == "gba"))
        for _ in range(40):
            self.app.update(0.1, time.monotonic())
        for name in ("select", "r", "start"):
            self.hold(name)
            with mock.patch.object(self.app, "toggle_favorite") as fav, mock.patch.object(self.app, "cycle_sort") as sort,                     mock.patch.object(self.app, "open_menu") as menu, mock.patch.object(self.app, "open_switcher") as sw,                     mock.patch.object(self.app, "random_game") as rnd, mock.patch.object(self.app, "open_filter_pick") as pick:
                self.steps(4)
            for m in (fav, sort, menu, sw, rnd, pick):
                m.assert_not_called()
            self.assertIsNone(self.app._select_at)
            self.assertIsNone(self.app._r_at)
            self.assertFalse(self.app.start_hold.down)

    def test_the_hold_test_really_holds(self):
        """The same holds WITHOUT a pause do fire (so the test above can fail)."""
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.id == "gba"))
        for _ in range(40):
            self.app.update(0.1, time.monotonic())
        for name, does in (("select", "toggle_favorite"), ("r", "cycle_sort"), ("start", "open_menu")):
            with mock.patch.object(self.app.input, "is_down", side_effect=lambda a, n=name: a == n):
                self.app.on_action(name)
                self.steps()
            with mock.patch.object(self.app, does) as fired, mock.patch.object(self.app.input, "is_down", return_value=False):
                self.steps(2)
            fired.assert_called_once()

    def test_a_press_in_progress_is_forgotten(self):
        p = self.app.pointer
        for source in ("touch", "mouse"):
            p.down = {"pos": (5, 5), "t": time.monotonic() - 99, "source": source, "button": 1, "moved": False,
                      "hit": None, "steps": 0, "trail": [], "last": (5, 5)}
            p.hover, p.hover_armed = ("item", 1, 0.0), True
            self.watch.state = True
            with mock.patch.object(self.app, "on_action") as act:
                self.steps(2)
                self.watch.state = False
                self.steps(3)
            act.assert_not_called()
            self.assertIsNone(p.down)
            self.assertFalse(p.hover_armed)

    def test_a_dimmed_screensaver_does_not_go_black_on_return(self):
        from cartshelf import screensaver
        s = self.app.saver
        s.blank_s = 60
        s._go(screensaver.DIM)
        s.slideshow = None
        self.watch.state = True
        self.steps()
        since, started = s.since, s.started
        self.app.nap.since -= 3600
        self.watch.state = False
        self.steps()
        self.assertEqual(s.state, screensaver.DIM)
        self.assertAlmostEqual(s.since - since, 3600, delta=2)
        self.assertAlmostEqual(s.started - started, 3600, delta=2)

    def test_motion_and_pads_cause_no_look(self):
        E = pygame.event.Event
        for ev in (E(pygame.MOUSEMOTION, pos=(1, 1), rel=(0, 0), buttons=(0, 0, 0)), E(pygame.JOYAXISMOTION, axis=0, value=0.5),
                   E(pygame.JOYBUTTONDOWN, button=0), E(pygame.AUDIODEVICEADDED)):
            self.assertFalse(pause.looks(pygame, ev), ev)
        for ev in (E(pygame.WINDOWFOCUSGAINED), E(pygame.WINDOWRESTORED), E(pygame.WINDOWEXPOSED),
                   E(pygame.KEYDOWN, key=1), E(pygame.MOUSEBUTTONDOWN, button=1, pos=(1, 1))):
            self.assertTrue(pause.looks(pygame, ev), ev)

    def test_an_app_without_one_still_steps(self):
        del self.app.nap
        self.steps()
        self.assertEqual(self.render.call_count, 1)

    def test_diagnostics_and_selftest_run_headless(self):
        for name in ("diagnostics.py", "selftest.py"):
            text = Path(menus.__file__).with_name(name).read_text(encoding="utf-8")
            self.assertEqual(text.count("= App("), text.count("= App(cfg, headless=True)"), name)

    def test_the_watchdog_never_sees_a_pause(self):
        self.steps()
        self.watch.state = True
        with mock.patch.object(self.app.perf, "begin") as begin, mock.patch.object(self.app.perf, "frame") as frame:
            self.steps(3)
        begin.assert_not_called()
        frame.assert_not_called()

    def test_never_in_the_middle_of_something(self):
        self.watch.state = True
        game = self.app.library["gba"][0]
        for name, value in (("pending", (game, 1e9)), ("game_running", True), ("_bg", {"finished": False}),
                            ("loading", {"game": game, "start": 0, "error": None, "wait": False})):
            with mock.patch.object(self.app, name, value, create=True):
                self.assertTrue(pause.busy(self.app), name)
                self.assertEqual(self.app.nap.step(), [], name)
        self.assertFalse(pause.busy(self.app))
        self.assertIsNone(self.app.nap.step())

    def test_a_launch_begun_wakes_it(self):
        self.watch.state = True
        self.steps()
        self.assertIsNotNone(self.app.nap.since)
        with mock.patch.object(self.app, "game_running", True, create=True):
            self.assertEqual(self.app.nap.step(), [])
        self.assertIsNone(self.app.nap.since)
        self.assertFalse(self.app.renderer.art.paused)


class SettingTests(unittest.TestCase):
    def test_default_and_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config.load_config(tmp, tmp, True, True, 1, False)
            self.assertEqual(cfg.pause_when, "hidden")
            config.save_setting(cfg, "pause_when", "unfocused")
            self.assertEqual(config.load_config(tmp, tmp, True, True, 1, False).pause_when, "unfocused")

    def test_only_the_pc_build_makes_one(self):
        text = Path(menus.__file__).with_name("app.py").read_text(encoding="utf-8")
        self.assertEqual(text.count("pause.start(self)"), 1)
        self.assertIn('if build == "pc" and not headless:\n            from .pc import pause\n', text)
        with mock.patch.object(pause.sys, "platform", "linux"):
            self.assertIsNone(pause.start(mock.Mock()))


if __name__ == "__main__":
    unittest.main()

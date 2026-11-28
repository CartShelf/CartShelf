"""PC: when the GPU needs a new renderer (pc/gpu_watch.py, owner's frozen window 2026-11-23), with a made-up Windows and clock."""
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import config, display_mode, menus  # noqa: E402
from cartshelf.pc import gpu_watch  # noqa: E402


class FakePc:
    def __init__(self):
        self.t, self.down, self.off = 1000.0, False, False
        self.now = {"displays": (1, 2880, 1800), "slept": 0.0, "mains": 1, "locked": False}

    def clock(self):
        return self.t

    def state(self):
        return dict(self.now)

    def held(self):
        return self.down

    def away(self):
        return self.off


class Watching(unittest.TestCase):
    def setUp(self):
        self.s = FakePc()
        self.w = self.new()

    def new(self, history=None, changes=None):
        return gpu_watch.GpuWatch(7, history, changes, self.s.clock, self.s)

    def run_s(self, secs, show=0.005, error=""):
        for _ in range(round(secs / 0.2)):
            self.s.t += 0.2
            self.w.poll()
            self.w.flipped(show, error)
            why = self.w.due()
            if why[0]:
                return why
        return ("", False)

    def test_a_healthy_window_full_screen_or_not_is_never_touched(self):
        self.assertEqual(self.run_s(3600), ("", False))

    def test_stalls_alone_are_only_logged(self):
        with self.assertLogs("cartshelf", "INFO"):
            self.assertEqual(self.run_s(30, show=1.1)[0], "")
        self.assertEqual(self.run_s(60)[0], "")

    def test_a_stall_with_a_display_event_before_or_after(self):
        for first in ("stall", "event"):
            for gap, want in ((8.0, True), (14.0, False)):
                self.w = self.new()
                self.run_s(30)
                for what in (("stall", "event") if first == "stall" else ("event", "stall")):
                    if what == "stall":
                        self.w.flipped(0.9, "")
                    else:
                        self.w.event(pygame.event.Event(pygame.RENDER_TARGETS_RESET))
                    got = self.run_s(gap)
                self.assertEqual("stalled" in got[0], want, (first, gap))
                self.assertFalse(got[1])

    def test_targets_reset_mains_or_another_display_alone_do_nothing(self):
        self.w.event(pygame.event.Event(pygame.RENDER_TARGETS_RESET))        # (also after any resize)
        self.w.event(pygame.event.Event(pygame.WINDOWDISPLAYCHANGED, display_index=1))
        self.s.now["mains"] = 0
        self.assertEqual(self.run_s(60)[0], "")

    def test_a_life_of_slow_first_flips_and_resets_after_each_opening(self):
        changes, n = [], 0

        def opened():
            w = self.new(changes=changes)
            w.event(pygame.event.Event(pygame.RENDER_TARGETS_RESET))
            w.event(pygame.event.Event(pygame.WINDOWDISPLAYCHANGED, display_index=0))
            w.flipped(0.45, "")
            return w
        self.w = opened()
        for i in range(3):
            if i == 1:
                self.s.now["displays"] = (2, 1, 1)
            for _ in range(100):
                if self.run_s(6)[0]:
                    n += 1
                    changes.append(self.s.t)
                    self.w = opened()
        self.assertEqual(n, 1)                                      # only the real change

    def test_the_stall_rule_at_most_once_a_minute(self):
        changes = [self.s.t]
        self.w = self.new(changes=changes)
        n = 0
        for _ in range(60):                                         # an hour's worth of bad luck in ten minutes
            self.run_s(10)
            self.w.event(pygame.event.Event(pygame.RENDER_TARGETS_RESET))
            self.w.flipped(0.9, "")
            if self.run_s(2)[0]:
                n += 1
                changes.append(self.s.t)
                self.w = self.new(changes=changes)
        self.assertLessEqual(n, 12)
        self.assertGreater(n, 5)

    def test_not_while_minimised_or_behind_a_full_screen_game(self):
        for loss in (False, True):
            self.w = self.new()
            self.run_s(60)
            self.s.off = True
            self.s.now["displays"] = (self.s.t, 1, 1)
            if loss:
                self.w.lost = "test"
            self.assertEqual(self.run_s(600)[0], "")
            self.s.off = False
            got = self.run_s(5)
            self.assertNotEqual(got[0], "")
            self.assertEqual(got[1], loss)

    def test_the_device_reset_event(self):
        self.w.event(pygame.event.Event(pygame.RENDER_DEVICE_RESET))
        self.assertTrue(self.w.due()[1])

    def test_the_renderers_words(self):
        self.assertEqual(self.run_s(0.6, error="Present(): DEVICEREMOVED")[0], "")
        why, lost = self.run_s(3, error="Present(): DEVICEREMOVED")
        self.assertIn("Present()", why)
        self.assertTrue(lost)
        self.w = self.new()
        self.assertEqual(self.run_s(5, error="Couldn't open the file")[0], "")

    def test_once_a_second_after_the_last_change(self):
        changes = []
        self.w = self.new(changes=changes)
        self.run_s(60)
        for n in (2, 1, 2):                                         # coming and going for a while
            self.s.now["displays"] = (n, 2560, 1440)
            self.assertEqual(self.run_s(1.0)[0], "")
        why, lost = self.run_s(5)
        self.assertIn("displays changed", why)
        self.assertFalse(lost)                                      # no step towards the CPU way
        changes.append(self.s.t)
        self.w = self.new(changes=changes)
        self.assertEqual(self.run_s(300)[0], "")                    # once

    def test_not_while_the_window_is_dragged(self):
        self.run_s(60)
        self.s.now["displays"], self.s.down = (1, 2880, 1800, "another adapter"), True
        self.assertEqual(self.run_s(10)[0], "")
        self.s.down = False
        self.assertIn("displays changed", self.run_s(1)[0])

    def test_after_a_sleep(self):
        self.run_s(60)
        self.s.now["slept"] += 3600
        self.assertIn("slept", self.run_s(5)[0])

    def test_after_the_lock_screen_not_behind_it(self):
        self.run_s(60)
        self.s.now["locked"] = True
        self.s.now["displays"] = (2, 1, 1)
        self.assertEqual(self.run_s(60)[0], "")
        self.s.now["locked"] = False
        self.assertIn("locked", self.run_s(5)[0])

    def test_changes_have_their_own_pace(self):
        self.w = self.new(changes=[self.s.t])
        self.s.now["displays"] = (2, 1, 1)
        self.assertEqual(self.run_s(8)[0], "")
        self.assertIn("displays", self.run_s(5)[0])

    def test_losses_not_again_at_once_and_the_third_time_is_the_cpu(self):
        hist = []
        for n, cpu in ((0, False), (1, False), (2, True)):
            self.w = self.new(history=hist)
            self.assertTrue(self.run_s(100, error="Reset(): INVALIDCALL")[1], n)
            self.assertEqual(self.w.give_up(), cpu)
            if hist:
                self.assertGreaterEqual(self.s.t - hist[-1], gpu_watch.AGAIN)
            hist.append(self.s.t)
        self.s.t += gpu_watch.TEN + 1
        self.assertFalse(self.w.give_up())


class Windows(unittest.TestCase):
    def test_an_error_is_not_a_change(self):
        pc = gpu_watch.Pc(None)
        before = pc.state()
        if pc.u is not None:
            with mock.patch.object(pc.u, "GetSystemMetrics", side_effect=OSError):
                self.assertEqual(pc.state(), before)
        self.assertEqual(set(before), {"displays", "slept", "mains", "locked"})


    def test_only_its_own_full_screen_waits_behind_another_window(self):
        import ctypes
        for full, want in ((True, True), (False, False)):
            pc = gpu_watch.Pc(None, full)
            if pc.u is None:
                self.skipTest("Windows")
            pc.hwnd, pc.u, shape = 7, mock.Mock(), (0, 0, 3840, 2160)
            pc.u.IsIconic.return_value, pc.u.GetForegroundWindow.return_value = 0, 5

            def rect(h, p):
                r = ctypes.cast(p, ctypes.POINTER(ctypes.wintypes.RECT)).contents
                r.left, r.top, r.right, r.bottom = shape

            def info(h, p):
                from cartshelf.pc import desk_win
                r = ctypes.cast(p, ctypes.POINTER(desk_win._MON)).contents.rect
                r.left, r.top, r.right, r.bottom = shape
            pc.u.GetWindowRect.side_effect, pc.u.GetMonitorInfoW.side_effect = rect, info
            self.assertEqual(pc.away(), want)
            pc.u.GetForegroundWindow.return_value = 7
            self.assertFalse(pc.away())
            pc.u.IsIconic.return_value = 1
            self.assertTrue(pc.away())

    def test_the_app_says_which_it_is(self):
        self.assertEqual(gpu_watch.GpuWatch(None).pc.full, False)
        self.assertEqual(gpu_watch.GpuWatch(None, full=True).pc.full, True)


class Reopening(unittest.TestCase):
    def setUp(self):
        from cartshelf.app import App
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name, "roms")
        (roms / "gba").mkdir(parents=True)
        (roms / "gba/A.gba").write_bytes(b"")
        with mock.patch("cartshelf.pc.sources", return_value=[]), mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "pc"}):
            self.app = App(config.load_config(str(roms), str(Path(tmp.name, "data")), True, True, 1, False), headless=True)
        self.addCleanup(pygame.quit)
        p = mock.patch.object(display_mode, "_displays", return_value=[(0, 0, 3840, 2160)])        # never the PC's own: a small one takes a window's size away
        p.start()
        self.addCleanup(p.stop)
        self.assertIsNone(self.app.gpu_watch)                       # no GPU here: nothing watched
        self.w = self.app.gpu_watch = gpu_watch.GpuWatch(7, self.app._gpu_history, self.app._gpu_changes, pc=FakePc())

    def test_it_goes_on(self):
        shelf = self.app.shelf
        self.w.lost = "test"
        self.app.step()
        self.assertIsNot(self.app.gpu_watch, self.w)
        self.assertIs(self.app.window, pygame.display.get_surface())
        self.assertIs(self.app.shelf, shelf)
        self.assertEqual((len(self.app._gpu_history), self.app._gpu_off), (1, False))
        self.app.step()
        self.assertTrue(self.app.running)

    def test_the_same_window_its_place_its_size_and_no_input_lost(self):
        pygame.event.clear()
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode=""))
        self.app.input.down.add("left")                             # held
        sizes = []
        real = display_mode.open_window
        with mock.patch.object(display_mode, "place", return_value=((300, 200), (1600, 900))), mock.patch.object(display_mode, "put") as put, \
                mock.patch.object(display_mode, "open_window", side_effect=lambda mode, size, *a: (sizes.append(size), real(mode, size, *a))[1]), \
                mock.patch.object(pygame.display, "quit") as quit_:
            self.app.reopen_display("test")
        quit_.assert_not_called()
        self.assertEqual(sizes, [(1600, 900)])
        put.assert_called_once_with(((300, 200), (1600, 900)))
        self.assertIn("left", self.app.input.down)
        self.assertIn(pygame.KEYDOWN, [e.type for e in pygame.event.get()])
        self.assertIsNone(self.app._keep_window)

    def test_the_gpu_way_is_told_where_the_window_stays(self):
        with mock.patch.object(display_mode, "place", return_value=((300, 200), (1600, 900))), mock.patch.object(display_mode, "put"), \
                mock.patch.object(display_mode, "open_gpu", return_value=None) as gpu:
            self.app.reopen_display("test")
            self.assertEqual((gpu.call_args.args[1], gpu.call_args.kwargs), ((1600, 900), {"keep": (300, 200)}))
            self.app._open_display()
            self.assertEqual(gpu.call_args.kwargs, {})

    def test_a_window_that_no_longer_fits_is_opened_as_at_a_start(self):
        big, off, fine = ((100, 100), (3072, 1728)), ((4000, 100), (1600, 900)), ((-400, -30), (1600, 900))      # half off the left: as the user put it
        with mock.patch.object(display_mode, "_displays", return_value=[(0, 0, 2880, 1800)]):
            self.assertEqual([display_mode.fits(x) for x in (big, off, fine)], [False, False, True])
            for where, kept in ((big, False), (off, False), (fine, True)):
                sizes = []
                real = display_mode.open_window
                with mock.patch.object(display_mode, "place", return_value=where), mock.patch.object(display_mode, "put") as put, \
                        mock.patch.object(display_mode, "open_window", side_effect=lambda m, s, *a, **k: (sizes.append(s), real(m, s, *a, **k))[1]):
                    self.app.reopen_display("test")
                self.assertEqual(sizes[0] == where[1] and put.called, kept, where)

    def test_f11_and_the_window_row_stay_on_the_display_it_is_on(self):
        got = []
        real = display_mode.open_window
        there = (1, (3840, 0, 3840, 2160))
        with mock.patch.object(display_mode, "on_display", return_value=there), \
                mock.patch.object(display_mode, "open_window", side_effect=lambda m, s, *a, **k: (got.append((m, k)), real("windowed", s))[1]):
            for mode in ("fullscreen", "borderless", "windowed"):
                self.app.set_display_mode(mode)
            self.app._open_display()
        self.assertEqual(got, [(m, {"on": there}) for m in ("fullscreen", "borderless", "windowed")] + [("windowed", {})])
        self.assertIsNone(self.app._keep_on)

    def test_full_screen_stays_on_its_display(self):
        for mode, want in (("fullscreen", [{"on": (1, (3840, 0, 3840, 2160))}]), ("borderless", [{"on": (1, (3840, 0, 3840, 2160))}]), ("windowed", [{}])):
            self.app.cfg.display_mode, got = mode, []
            real = display_mode.open_window
            with mock.patch.object(display_mode, "on_display", return_value=(1, (3840, 0, 3840, 2160))), \
                    mock.patch.object(display_mode, "open_window", side_effect=lambda m, s, *a, **k: (got.append(k), real("windowed", s))[1]):
                self.app.reopen_display("test")
                self.assertEqual(got, want)
                self.app._open_display()
                self.assertEqual(got[-1], {})                       # only then
        with mock.patch.object(pygame.display, "set_mode") as put, mock.patch.object(pygame.mouse, "set_visible"):
            display_mode.open_window("fullscreen", (1, 1), on=(1, (3840, 0, 3840, 2160)))
            self.assertEqual(put.call_args.kwargs, {"display": 1})
            display_mode.open_window("borderless", (1, 1), on=(1, (3840, 0, 1920, 1080)))
            self.assertEqual((put.call_args.args[0], os.environ["SDL_VIDEO_WINDOW_POS"]), ((1920, 1080), "3840,0"))
            display_mode.open_window("fullscreen", (1, 1))
            self.assertEqual(put.call_args.kwargs, {})

    def test_full_screen_stays_full_screen(self):
        self.app.cfg.display_mode = "fullscreen"
        modes = []
        real = display_mode.open_window
        with mock.patch.object(display_mode, "open_window", side_effect=lambda m, s, *a: (modes.append(m), real("windowed", s))[1]), \
                mock.patch.object(display_mode, "put") as put:
            self.app.reopen_display("test")
        self.assertEqual(modes, ["fullscreen"])
        put.assert_not_called()

    def test_a_change_is_no_step_towards_the_cpu(self):
        for _ in range(5):
            self.app.reopen_display("test")
        self.assertEqual((self.app._gpu_history, self.app._gpu_off), ([], False))

    def test_the_third_loss_the_cpu(self):
        now = self.w.clock()
        self.app._gpu_history[:] = [now - 200, now - 100]
        with mock.patch.object(display_mode, "open_gpu") as gpu:
            self.app.reopen_display("test", True)
        gpu.assert_not_called()
        self.assertTrue(self.app._gpu_off)
        self.assertIsNone(self.app.gpu_watch)

    def test_displays_that_are_away_for_long_never_end_it(self):
        real, n, waits, me, sleep = self.app._open_display, [], [], threading.get_ident(), time.sleep

        def fails():
            n.append(1)
            if len(n) < 40:
                raise pygame.error("no display")
            real()
        with mock.patch.object(self.app, "_open_display", fails), mock.patch(
                "cartshelf.app.time.sleep", side_effect=lambda s: waits.append(s) if threading.get_ident() == me else sleep(s)):
            self.app.reopen_display("test")                     # (time.sleep is everybody's: other tests' threads sleep on as ever)
        self.assertEqual(len(n), 40)
        self.assertEqual(waits, [1, 2, 4, 8, 16] + [30] * 34)   # one before each new try, to the last: never a busy loop
        self.assertTrue(self.app._gpu_off)
        self.app.step()
        self.assertTrue(self.app.running)

    def test_a_quit_is_not_lost(self):
        pygame.event.clear()
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        real, n = self.app._open_display, []

        def fails():
            n.append(1)
            if len(n) < 2:
                raise pygame.error("no display")
            real()
        with mock.patch.object(self.app, "_open_display", fails), mock.patch("cartshelf.app.time.sleep"):
            self.app.reopen_display("test")
        self.app.step()
        self.assertFalse(self.app.running)

    def test_the_background_mode_keeps_its_place_and_hook(self):
        from tests import test_pc_background as bg
        from cartshelf.pc import background
        with mock.patch.object(background.Background, "_hwnd", staticmethod(lambda: 77)):
            desk = bg.FakeDesk()
            self.app.back = background.Background(self.app, desk)
            desk.focus = 77
            self.app.back.turn_on()
            self.app.gpu_watch = self.w
            desk.log.clear()
            real, flags = display_mode.open_window, []
            with mock.patch.object(display_mode, "put") as put, mock.patch.object(desk, "show_at") as shown, \
                    mock.patch.object(display_mode, "open_window", side_effect=lambda m, s, *a: (flags.append(a), real(m, s, *a))[1]):
                self.app.reopen_display("test")
            put.assert_not_called()
            shown.assert_not_called()
            self.assertEqual(flags, [(bg.ONE.work, False)])             # not hidden meanwhile
            self.assertEqual(desk.hooked, 77)                           # the hook never came off
            self.assertEqual([x for x in desk.log if x[0] in ("place", "show")], [("place", bg.ONE.work)])
            self.assertTrue(self.app.back.on)
            self.assertGreater(self.app.back.recheck, 0)                # a change of the displays is looked for
            self.app.back.on, self.app.back.missing = False, {"rect": (1, 2, 3, 4), "since": None}
            self.app.reopen_display("test")
            self.assertIsNone(self.app.back.missing["rect"])            # not "moved by hand"

    def test_by_hand_ctrl_f11_and_the_row(self):
        with mock.patch.object(self.app, "reopen_display") as again, mock.patch.object(self.app, "toggle_fullscreen") as full:
            for mod, n, f in ((pygame.KMOD_LCTRL, 1, 0), (0, 1, 1)):
                ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=mod, unicode="")
                with mock.patch.object(self.app, "_wait", lambda: [ev]):
                    self.app.step()
                self.assertEqual((again.call_count, full.call_count), (n, f))
            next(i for i in menus.redraw_items(self.app) if i.label == "Redraw the window").action()   # System > Checks (2026-11-25)
            self.assertEqual(again.call_count, 2)
        self.app.gpu_watch = None                                   # the CPU way, too
        self.app.reopen_display("asked for")
        self.app.step()

    def test_full_is_told_to_the_watch(self):
        plan = {"kind": "direct", "shown": (0, 0, 1280, 720), "renderer": mock.Mock()}
        for mode, area, want in (("fullscreen", None, True), ("borderless", None, True), ("windowed", None, False), ("fullscreen", (0, 0, 1920, 1080), False)):
            self.app.cfg.display_mode = mode
            self.app.back = mock.Mock(on=area is not None, area=area) if area else None
            with mock.patch.object(display_mode, "open_gpu", return_value=(self.app.window, plan)), mock.patch.object(gpu_watch, "GpuWatch") as made:
                self.app._open_display()
            self.assertEqual(made.call_args.kwargs, {"full": want}, (mode, area))
        self.app.back, self.app._gpu = None, None

    def test_one_flip_a_frame(self):
        with mock.patch.object(self.app, "_present") as show:
            self.app.present()
            self.app.gpu_watch = None
            self.app.present()
        self.assertEqual(show.call_count, 2)

    def test_only_the_pc_imports_it(self):
        root = Path(gpu_watch.__file__).resolve().parent.parent
        for f in list(root.glob("*.py")) + list((root / "android").glob("*.py")):
            if f.name != "app.py":
                self.assertNotIn("import gpu_watch", f.read_text(encoding="utf-8"), f.name)


if __name__ == "__main__":
    unittest.main()

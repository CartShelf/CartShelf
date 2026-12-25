"""Rest mode (rest.py, 2026-12-10): a still handheld screen nobody touches wakes REST_FPS times a second, the cart stops bobbing,
video snaps stop, the prefetch stops, the safety probe looks less often; a press ends it at once. The still-screen wait sleeps
between looks instead of pygame.event.wait's 1 ms polling."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import redraw, rest  # noqa: E402


class RestMode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "roms" / "gba").mkdir(parents=True)
        for i in range(5):
            (d / "roms" / "gba" / f"Game {i}.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)
        self.app.cfg.animations = True
        self.events = []
        self.app._wait = lambda: self.events

    def tearDown(self):
        self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, n=6):
        for _ in range(n):
            self.app.step()

    def open_shelf(self):
        app = self.app
        app.enter_shelf(next(i for i, s in enumerate(app.shelves) if s.games))
        app.fx.items.clear() if hasattr(app.fx, "items") else None
        self.frames(30)

    def test_handheld_only(self):
        self.assertTrue(rest.applies(self.app))
        self.app.build = "pc"
        self.assertFalse(rest.applies(self.app))
        self.app.last_press = time.monotonic() - 1000
        self.assertFalse(rest.resting(self.app))

    def test_rests_after_rest_s_and_a_press_wakes(self):
        app = self.app
        self.open_shelf()
        if app.fx.active(app.t) or app.animating:
            self.skipTest("an effect still runs")
        app.shelf_label = None                               # (the shelf name's fade: 30 frames a second)
        self.assertFalse(app.at_rest)
        self.assertTrue(app.idle_motion)                     # the bob runs: 15 frames a second
        self.assertEqual(app._frame_rate()[0], app.BOB_FPS)
        app.last_press = time.monotonic() - rest.REST_S - 1
        self.frames(3)
        self.assertTrue(app.at_rest)
        self.assertFalse(app.idle_motion)                    # the cart settles
        self.assertEqual(rest.bob_t(app), 0.0)
        self.assertEqual(app._frame_rate()[0], rest.REST_FPS)
        # a press: awake on that same frame
        self.events = [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0, unicode="", scancode=0)]
        app.step()
        self.events = []
        self.assertFalse(app.at_rest)
        self.assertLess(rest.idle_s(app), 1.0)

    def test_stick_drift_does_not_wake(self):
        app = self.app
        app.last_press = time.monotonic() - rest.REST_S - 1
        self.events = [pygame.event.Event(pygame.JOYAXISMOTION, joy=0, instance_id=0, axis=0, value=0.01)]
        self.frames(2)
        self.assertTrue(app.at_rest)

    def test_fading_or_moving_keeps_its_rate(self):
        app = self.app
        app.last_press = time.monotonic() - rest.REST_S - 1
        self.frames(2)
        app.notify("hello", 3)                               # a toast animates: full rate
        self.assertGreater(app._frame_rate()[0], rest.REST_FPS)

    def test_prefetch_stops_after_prefetch_s(self):
        app = self.app
        self.open_shelf()
        with mock.patch.object(app.renderer, "prefetch") as pre:
            app.last_press = time.monotonic() - rest.PREFETCH_S - 1
            self.frames(3)
            pre.assert_not_called()
            app.last_press = time.monotonic()
            self.frames(3)
            self.assertTrue(pre.called)

    def test_no_video_while_resting(self):
        app = self.app
        self.open_shelf()
        app.at_rest = True
        self.assertIsNone(app._video_wanted(time.monotonic() + 100))

    def test_resting_reads_the_whole_state_only_every_read_s(self):
        """SP 2 r3: every resting wake cost 43 ms at 480 MHz, most of it redraw's whole state read. Now only the cheap extras
        each wake, the whole read every rest.READ_S; a change still draws within READ_S. _foreign_at / _battery never draw."""
        app = self.app
        app.last_press = time.monotonic() - rest.REST_S - 1
        app.cfg.animations = False                               # (a still screen in a few frames)
        self.frames(40)                                          # past the start-up frames: at rest, settled
        app.redraw.forced = None
        self.frames(4)
        self.assertTrue(app.at_rest)
        reads = []
        real = redraw.values
        with mock.patch.object(redraw, "values", lambda a: reads.append(1) or real(a)), \
                mock.patch.object(redraw, "PROBE_MIN", 100.0), mock.patch.object(rest, "PROBE_MAX", 100.0):
            app.redraw.next_probe = time.monotonic() + 100
            app.redraw.read_due = time.monotonic() + 100
            self.frames(5)
            self.assertEqual(reads, [])                          # not read whole: nothing drawn
            self.assertEqual(app._redraw_why, "skip")
            app._foreign_at += 5.0                               # rest.py's clock moves: no redraw
            app.renderer._battery = (time.monotonic(), app.renderer._battery[1])
            app.redraw.read_due = 0.0
            self.frames(1)
            self.assertEqual(reads, [1])
            self.assertEqual(app._redraw_why, "skip")
            app.toast_like_change = 1                            # a real change: drawn at the next whole read
            app.redraw.read_due = 0.0
            self.frames(1)
            self.assertTrue(app._redraw_why.startswith("state:"), app._redraw_why)

    def test_gap_and_probe_while_resting(self):
        app = self.app
        r = redraw.Redraw()
        r.forced = None
        r.last = (100.0, 1000.0)
        app.at_rest = True
        self.assertNotEqual(r.plan(app, [], False, now=100.6, wall=1000.6), "gap")   # 0.6 s apart: normal at rest
        r.last = (100.0, 1000.0)
        app.at_rest = False
        self.assertEqual(r.plan(app, [], False, now=100.6, wall=1000.6), "gap")
        r.probe_wait = rest.PROBE_MAX * 0.8
        app.at_rest = True
        r.drawn_frame(app, "probe", False, 0, now=200.0)
        self.assertEqual(r.probe_wait, rest.PROBE_MAX)
        app.at_rest = False
        r.probe_wait = 4.0
        r.drawn_frame(app, "probe", False, 0, now=200.0)
        self.assertEqual(r.probe_wait, redraw.PROBE_MAX)


class Wait(unittest.TestCase):
    def setUp(self):
        pygame.display.init()

    def tearDown(self):
        pygame.quit()

    def test_returns_on_a_queued_event(self):
        pygame.event.clear()
        pygame.event.post(pygame.event.Event(pygame.USEREVENT))
        t0 = time.monotonic()
        rest.wait_for_event(2.0)
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertTrue(pygame.event.get())          # left queued for the caller

    def test_a_look_leaves_a_posted_event_whole(self):
        """pygame 2.5.2's peek() without kinds took the reference of a posted event's dictionary with every look: freed while
        still queued, then a busy thread's own dictionary broke (exit 139 while closing after the stop signal, 2026-12-24)."""
        pygame.event.clear()
        event = pygame.event.Event(pygame.QUIT, {"mark": [1]})
        held = [event.dict] * 20                     # (spare references: with the fault nothing here is really freed)
        before = sys.getrefcount(event.dict)
        pygame.event.post(event)
        for _ in range(3):
            rest.wait_for_event(1.0)
        got = pygame.event.get()
        self.assertEqual([e.type for e in got], [pygame.QUIT])
        del got
        self.assertEqual(sys.getrefcount(event.dict), before)
        self.assertEqual(len(held), 20)

    def test_every_kind_that_can_come_ends_the_wait(self):
        kinds = rest._event_kinds()
        for name in ("QUIT", "KEYDOWN", "KEYUP", "JOYBUTTONDOWN", "JOYBUTTONUP", "JOYHATMOTION", "JOYAXISMOTION", "JOYDEVICEADDED",
                     "JOYDEVICEREMOVED", "MOUSEMOTION", "MOUSEBUTTONDOWN", "MOUSEWHEEL", "FINGERDOWN", "DROPFILE", "TEXTINPUT",
                     "WINDOWEXPOSED", "WINDOWFOCUSGAINED", "WINDOWFOCUSLOST", "ACTIVEEVENT", "VIDEORESIZE", "VIDEOEXPOSE",
                     "APP_WILLENTERBACKGROUND", "APP_DIDENTERFOREGROUND", "USEREVENT"):
            self.assertIn(getattr(pygame, name), kinds, name)

    def test_no_look_without_kinds_anywhere(self):
        import ast
        root = Path(rest.__file__).resolve().parent
        bare = [f"{p.relative_to(root)}:{n.lineno}" for p in root.rglob("*.py")
                for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "peek" and not n.args
                and not n.keywords and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "event"]
        self.assertEqual(bare, [])

    def test_sleeps_between_looks(self):
        pygame.event.clear()
        looks = []
        real = pygame.event.peek
        with mock.patch.object(pygame.event, "peek", lambda *a, **k: looks.append(1) or real(*a, **k)):
            rest.wait_for_event(0.2, poll=0.02)
        self.assertLess(len(looks), 20)              # pygame.event.wait would look ~200 times

    def test_wake_ends_the_wait_and_is_dropped(self):
        pygame.event.clear()
        rest.wake()
        t0 = time.monotonic()
        rest.wait_for_event(2.0)
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertEqual(rest.drop_wakes(pygame.event.get()), [])


class ControllerGone(unittest.TestCase):
    """The news that a controller went away which pygame doesn't have open: get() failed and CartShelf ended (a handheld, 2026-12-24)."""

    def setUp(self):
        pygame.init()
        pygame.event.clear()
        self.addCleanup(pygame.quit)

    def sdl_says_gone(self, number=0):
        """What SDL itself puts in the queue (an event posted through pygame never takes the way that fails)."""
        import ctypes
        try:
            lib = next(ln.split()[-1] for ln in Path("/proc/self/maps").read_text().splitlines() if "libSDL2-2" in ln)
        except (OSError, StopIteration):
            self.skipTest("SDL's library isn't found here")
        raw = (ctypes.c_uint8 * 56)()
        ctypes.c_uint32.from_buffer(raw, 0).value = pygame.JOYDEVICEREMOVED
        ctypes.c_int32.from_buffer(raw, 8).value = number
        self.assertEqual(ctypes.CDLL(lib).SDL_PushEvent(raw), 1)

    def test_it_is_told_and_nothing_else_is_lost(self):
        pygame.event.post(pygame.event.Event(pygame.JOYBUTTONDOWN, button=1, instance_id=5))
        self.sdl_says_gone(0)
        self.sdl_says_gone(3)
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        kinds = [e.type for e in rest.take_events()]
        self.assertEqual(kinds[-2:], [pygame.JOYBUTTONDOWN, pygame.QUIT])
        self.assertEqual(set(kinds[:-2]), {pygame.JOYDEVICEREMOVED})      # (one for all with 2.5.2, a later pygame tells each)
        self.assertEqual(rest.take_events(), [])

    def test_an_ordinary_one_comes_once_with_its_number(self):
        pygame.event.post(pygame.event.Event(pygame.JOYDEVICEREMOVED, instance_id=7))
        self.assertEqual([(e.type, e.instance_id) for e in rest.take_events()], [(pygame.JOYDEVICEREMOVED, 7)])

    def test_the_main_loop_and_the_pc_s_pause_take_events_this_way(self):
        import ast
        root = Path(rest.__file__).resolve().parent
        for name in ("app.py", "pc/pause.py"):
            bare = [n.lineno for n in ast.walk(ast.parse((root / name).read_text(encoding="utf-8")))
                    if isinstance(n, ast.Call) and ast.unparse(n.func) == "pygame.event.get" and not n.args]
            self.assertEqual(bare, [], name)


class Foreign(unittest.TestCase):
    """A game CartShelf didn't start (an SSH test run): found in a fake /proc; CartShelf's own children and ancestors are not."""

    def make(self, procs):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        for pid, ppid, argv in procs:
            d = root / str(pid)
            d.mkdir()
            (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
            (d / "stat").write_text(f"{pid} (x y) S {ppid} 1 1 0")
        return str(root)

    def test_a_port_started_by_ssh(self):
        proc = self.make([(1, 0, ["init"]), (50, 1, ["bash", "/userdata/roms/ports/CartShelf.sh"]),
                          (100, 50, ["python3", "main.py"]),
                          (101, 100, ["ffmpeg", "-i", "/userdata/roms/ports/videos/Game.mp4"]),
                          (200, 1, ["dropbear"]), (201, 200, ["bash", "/userdata/roms/ports/Game.sh"])])
        self.assertIn("Game.sh", rest.foreign_game(proc, me=100))

    def test_only_ours(self):
        proc = self.make([(1, 0, ["init"]), (50, 1, ["bash", "/userdata/roms/ports/CartShelf.sh"]),
                          (100, 50, ["python3", "main.py"]),
                          (101, 100, ["ffmpeg", "-i", "/userdata/roms/ports/videos/Game.mp4"])])
        self.assertIsNone(rest.foreign_game(proc, me=100))

    def test_our_helper_from_any_cartshelf_folder(self):
        """SP 5 2026-12-22: the built-in update moved the app from roms/ports to system/cartshelf; the Wi-Fi helper started at power-on
        ran on from the old folder and counted as a game at every start."""
        old = "/userdata/roms/ports/cartshelf/app/device/knulli/"
        procs = [(1, 0, ["init"]), (100, 1, ["python3", "main.py"]),
                 (300, 1, ["/bin/bash", old + "wifi-wake.sh", "run", "/userdata/system/cartshelf"]),
                 (301, 1, ["/bin/sh", old + "charger-pause.sh", "watch", "/userdata/system/cartshelf"]),
                 (302, 1, ["/bin/bash", "/userdata/roms/ports/cartshelfport/app/device/knulli/wifi-wake.sh", "run", "/x"])]
        proc = self.make(procs)
        for own in ("/userdata/system/cartshelf/app/", "/userdata/roms/ports/cartshelf/app/"):    # after the update, and before it
            seen: dict = {}
            self.assertIsNone(rest.foreign_game(proc, me=100, own=own, seen=seen))
            self.assertIn("300", seen)                                     # (not read again at every look)

    def test_a_game_that_looks_a_little_like_a_helper(self):
        for args in (["bash", "/userdata/roms/ports/Game.sh"], ["bash", "/userdata/roms/ports/game/device/knulli/game.sh"],
                     ["bash", "/userdata/roms/ports/Game.sh", "/userdata/roms/ports/cartshelf/app/device/knulli/wifi-wake.sh"],
                     ["/userdata/roms/ports/game/wifi-wake.sh"], ["bash", "/userdata/roms/ports/wifi-wake.sh"]):
            proc = self.make([(1, 0, ["init"]), (100, 1, ["python3", "main.py"]), (200, 1, args)])
            self.assertIsNotNone(rest.foreign_game(proc, me=100, own="/userdata/system/cartshelf/app/"), args)

    def test_is_game(self):
        """SP 1 2026-12-10: a test's key helper named a game path as an argument and counted as a game."""
        yes = (["bash", "/userdata/roms/ports/Game.sh"], ["/userdata/roms/ports/Game/game.aarch64", "-x"],
               ["python3.12", "/usr/bin/emulatorlauncher", "-system", "gba", "-rom", "/userdata/roms/gba/A.gba"],
               ["/usr/bin/emulatorlauncher", "-rom", "/userdata/roms/gba/A.gba"])
        no = (["python3", "-I", "-S", "/userdata/system/cartshelf-operator/seq.py", "/userdata/roms/ports/Game.sh"],
              ["ffmpeg", "-stream_loop", "-1", "-i", "/userdata/roms/ports/videos/Game.mp4"],
              ["cp", "/userdata/roms/gba/A.gba", "/tmp/"], [""], [])
        for args in yes:
            self.assertTrue(rest.is_game(args), args)
        for args in no:
            self.assertFalse(rest.is_game(args), args)

    def test_seen_reads_only_new_processes(self):
        """r5 (SP 3 perf.log 2026-12-10: the whole walk was 58-79 ms): a process found not to be a game isn't read again; one
        started since is; a gone one is dropped."""
        proc = self.make([(1, 0, ["init"]), (50, 1, ["bash", "/userdata/roms/ports/CartShelf.sh"]),
                          (100, 50, ["python3", "main.py"]),
                          (101, 100, ["ffmpeg", "-i", "/userdata/roms/ports/videos/Game.mp4"]), (200, 1, ["dropbear"])])
        seen: dict = {}
        self.assertIsNone(rest.foreign_game(proc, me=100, seen=seen))
        self.assertEqual(set(seen), {"1", "101", "200"})          # (the video snap's ffmpeg only names a game path: no game)
        root = Path(proc)
        (root / "200" / "cmdline").write_bytes(b"bash\0/userdata/roms/ports/Game.sh\0")   # (the same pid: a full look finds it)
        self.assertIsNone(rest.foreign_game(proc, me=100, seen=seen))
        d = root / "201"
        d.mkdir()
        (d / "cmdline").write_bytes(b"bash\0/userdata/roms/ports/Game.sh\0")
        (d / "stat").write_text("201 (x y) S 200 1 1 0")
        self.assertIn("Game.sh", rest.foreign_game(proc, me=100, seen=seen))
        import shutil
        shutil.rmtree(root / "1")
        rest.foreign_game(proc, me=100, seen=seen)
        self.assertNotIn("1", seen)
        self.assertIn("Game.sh", rest.foreign_game(proc, me=100, seen={}))

    def test_it_rests_and_the_video_stops(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "roms" / "gba").mkdir(parents=True)
        (d / "roms" / "gba" / "A.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True), headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(app.renderer.art.stop, 5)
        app._headless = False
        stopped = []
        app.stop_video = lambda: stopped.append(1)
        def settle(app):                       # the look runs on the watch's thread: wait for its answer, then a frame reads it
            looks = app._foreign_watch.looks if app._foreign_watch else 0
            app._foreign_at = 0.0
            app.update(0.016, time.monotonic())
            end = time.monotonic() + 5
            while app._foreign_watch.looks <= looks and time.monotonic() < end:
                time.sleep(0.005)
            app.update(0.016, time.monotonic())
        with mock.patch("cartshelf.app.on_device", return_value=True), \
                mock.patch.object(rest, "foreign_game", return_value="bash /userdata/roms/ports/Game.sh"):
            settle(app)
        self.addCleanup(app._foreign_watch.stop)
        self.assertTrue(app.at_rest)
        self.assertTrue(stopped)
        with mock.patch("cartshelf.app.on_device", return_value=True), \
                mock.patch.object(rest, "foreign_game", return_value=None):
            settle(app)
        self.assertFalse(app.at_rest)

    def test_a_slow_look_never_holds_the_frame(self):
        """SP 4 2026-12-19: a look stalled behind start-up I/O (1093 ms frame, update 530 ms in foreign_game). The frame only asks;
        the look runs on the watch's thread, and its answer shows on a later frame."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "roms" / "gba").mkdir(parents=True)
        (d / "roms" / "gba" / "A.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True), headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(app.renderer.art.stop, 5)
        app._headless = False
        app.stop_video = lambda: None
        import threading
        go = threading.Event()
        threads = []

        def slow(seen=None):
            threads.append(threading.current_thread())
            go.wait(5)                                         # a /proc read stuck behind the card
            return "bash /userdata/roms/ports/Game.sh"
        with mock.patch("cartshelf.app.on_device", return_value=True), mock.patch.object(rest, "foreign_game", side_effect=slow):
            t0 = time.monotonic()
            app.update(0.016, time.monotonic())
            self.addCleanup(app._foreign_watch.stop)
            self.addCleanup(go.set)
            self.assertLess(time.monotonic() - t0, 0.5)          # (the look is still stuck: the frame went on)
            self.assertIsNone(app.foreign_game)
            go.set()
            end = time.monotonic() + 5
            while app._foreign_watch.looks < 1 and time.monotonic() < end:
                time.sleep(0.005)
            app.update(0.016, time.monotonic())                 # (no new ask yet: only the answer is read)
        self.assertIn("Game.sh", app.foreign_game)
        self.assertTrue(app.at_rest)
        with mock.patch("cartshelf.app.on_device") as asked:      # (a look at the SD card in every frame: SP 6 2026-12-22)
            app.update(0.016, time.monotonic())
        asked.assert_not_called()
        self.assertTrue(threads and threads[0] is not threading.main_thread())

    def test_the_sweep_after_a_find_is_off_the_main_thread(self):
        """SP 4 2026-12-19 (round 2): with an outside game running, video.sweep's /proc walk on the main thread made a 723 ms frame
        (update 673 ms). It runs on the watch's thread after each look that finds a game; the frame only stops its own Player."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        (d / "roms" / "gba").mkdir(parents=True)
        (d / "roms" / "gba" / "A.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        from cartshelf import video
        app = App(load_config(str(d / "roms"), str(d / "data"), dry_run=True, windowed=True), headless=True)
        self.addCleanup(pygame.quit)
        self.addCleanup(app.renderer.art.stop, 5)
        app._headless = False
        stopped = []
        app.stop_video = lambda: stopped.append(1)
        import threading
        swept = []
        with mock.patch("cartshelf.app.on_device", return_value=True), \
                mock.patch.object(rest, "foreign_game", return_value="bash /userdata/roms/ports/Game.sh"), \
                mock.patch.object(video, "sweep", side_effect=lambda *a, **k: swept.append(threading.current_thread()) or 0):
            for _ in range(3):                                  # three asks, each answered
                looks = app._foreign_watch.looks if app._foreign_watch else 0
                app._foreign_at = 0.0
                app.update(0.016, time.monotonic())
                self.addCleanup(app._foreign_watch.stop)
                end = time.monotonic() + 5
                while (app._foreign_watch.looks <= looks or len(swept) <= looks) and time.monotonic() < end:
                    time.sleep(0.005)
            app.update(0.016, time.monotonic())
        self.assertTrue(app.at_rest)
        self.assertTrue(stopped)
        self.assertGreaterEqual(len(swept), 3)
        self.assertTrue(all(t is not threading.main_thread() for t in swept), swept)

    def test_start_up_sweep_is_on_a_thread_and_only_orphans(self):
        """The start-up sweep of an earlier CartShelf's leftover ffmpeg: on its own thread, and me=-1 so only orphans (parent 1)
        end: a video snap this CartShelf starts meanwhile is never killed."""
        from cartshelf import video
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        sig = list(video.SIGNATURE)
        for pid, ppid in ((300, 1), (301, os.getpid())):
            p = root / str(pid)
            p.mkdir()
            (p / "cmdline").write_bytes(b"\0".join(a.encode() for a in ["ffmpeg"] + sig) + b"\0")
            (p / "stat").write_text(f"{pid} (ffmpeg) S {ppid} 1 1 0")
        killed = []
        self.assertEqual(video.sweep(str(root), me=-1, kill=lambda pid, sig: killed.append(pid)), 1)
        self.assertEqual(killed, [300])
        src = Path(rest.__file__).with_name("app.py").read_text(encoding="utf-8")
        self.assertIn('threading.Thread(target=video.sweep, kwargs={"me": -1}', src)


class ForeignWatchTest(unittest.TestCase):
    """rest.ForeignWatch (2026-12-19): the foreign-game look on its own thread."""

    def test_full_look_every_full_seconds(self):
        clock = [0.0]
        tables = []

        def look(seen):
            tables.append(dict(seen))
            seen["7"] = False
            return None
        w = rest.ForeignWatch(full=60.0, clock=lambda: clock[0], look=look)
        self.assertTrue(w.look_once())
        clock[0] = 5.0
        w.look_once()
        clock[0] = 61.0
        w.look_once()
        self.assertEqual(tables, [{}, {"7": False}, {}])        # (the seen table emptied for the full look)
        self.assertEqual(w.looks, 3)

    def test_hold_drops_a_look_that_saw_our_own_game(self):
        """A look running when CartShelf starts its own game would see the emulator (emulatorlauncher's child, not ours) as a game
        started outside CartShelf; after the game, CartShelf would rest on a stale answer. hold() drops it."""
        import threading
        inside, go = threading.Event(), threading.Event()

        def look(seen):
            inside.set()
            go.wait(5)
            return "/usr/bin/retroarch -L core /userdata/roms/gba/A.gba"
        w = rest.ForeignWatch(look=look)
        self.addCleanup(w.stop)
        self.addCleanup(go.set)
        w.request()
        self.assertTrue(inside.wait(5))
        w.hold()                                               # App.launch: our game starts now
        go.set()
        end = time.monotonic() + 1
        while time.monotonic() < end and w.found is None:
            time.sleep(0.01)
        self.assertIsNone(w.found)
        self.assertEqual(w.looks, 0)

    def test_hold_drops_an_ask_not_yet_taken(self):
        w = rest.ForeignWatch(look=lambda seen: "x")
        w._asked.set()                                         # asked, the thread not started yet
        w.hold()
        self.assertFalse(w._asked.is_set())

    def test_a_raising_look_keeps_the_last_answer(self):
        answers = iter(["bash /userdata/roms/ports/Game.sh"])

        def look(seen):
            try:
                return next(answers)
            except StopIteration:
                raise OSError("proc gone") from None
        w = rest.ForeignWatch(look=look)
        self.assertTrue(w.look_once())
        with self.assertLogs("cartshelf.rest", "WARNING"):
            self.assertFalse(w.look_once())
        self.assertIn("Game.sh", w.found)

    def test_when_found_runs_only_after_a_find(self):
        answers = iter([None, "bash /userdata/roms/ports/Game.sh"])
        calls = []
        w = rest.ForeignWatch(look=lambda seen: next(answers), when_found=lambda: calls.append(1))
        w.look_once()
        self.assertEqual(calls, [])
        w.look_once()
        self.assertEqual(calls, [1])

    def test_a_raising_when_found_keeps_the_answer(self):
        def boom():
            raise OSError("x")
        w = rest.ForeignWatch(look=lambda seen: "g", when_found=boom)
        with self.assertLogs("cartshelf.rest", "WARNING"):
            self.assertTrue(w.look_once())
        self.assertEqual(w.found, "g")

    def test_stop_ends_the_thread(self):
        w = rest.ForeignWatch(look=lambda seen: None)
        w.request()
        w.stop()
        w._thread.join(2)
        self.assertFalse(w._thread.is_alive())
        w.request()                                            # (after stop: nothing starts again)
        self.assertEqual(w._thread.is_alive(), False)


class VideoStopAll(unittest.TestCase):
    """Games first (SP 2, 2026-12-10): no preview ffmpeg beside a game, one still starting too; leftovers swept."""

    def tearDown(self):
        from cartshelf import video
        video.reopen()
        video._LIVE.clear()

    def test_a_player_still_starting_never_runs(self):
        from cartshelf import video
        started = []
        with mock.patch.object(video.subprocess, "Popen", side_effect=lambda *a, **k: started.append(1) or mock.MagicMock()), \
                mock.patch.object(video.threading, "Thread") as th:
            p = video.Player("k", "x.mp4", 0.0, cmd=["ffmpeg"])
            self.assertIn(p, video._LIVE)
            video.stop_all()                                  # the launch: before ffmpeg exists
            run = th.call_args.kwargs["target"]
            with mock.patch.object(video, "_reap") as reap:
                run()                                         # Popen returns now: killed at once
                reap.assert_called_once()
        self.assertIsNone(p.proc)
        self.assertNotIn(p, video._LIVE)
        with mock.patch.object(video.threading, "Thread") as th2:
            q = video.Player("k", "x.mp4", 0.0, cmd=["ffmpeg"])   # during the game: none starts
            th2.assert_not_called()
        self.assertFalse(q.playing)
        video.reopen()
        with mock.patch.object(video.threading, "Thread") as th3:
            video.Player("k", "x.mp4", 0.0, cmd=["ffmpeg"])
            th3.assert_called_once()

    def test_a_running_one_is_killed(self):
        from cartshelf import video
        with mock.patch.object(video.threading, "Thread"):
            p = video.Player("k", "x.mp4", 0.0, cmd=["ffmpeg"])
        proc = mock.MagicMock()
        p.proc = proc
        with mock.patch.object(video, "sweep", return_value=0), mock.patch.object(video.threading, "Thread"):
            self.assertEqual(video.stop_all(), 1)
        proc.kill.assert_called()

    def test_sweep_kills_only_our_leftovers(self):
        from cartshelf import video
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ours = ["/usr/bin/ffmpeg", "-re", "-stream_loop", "-1", "-i", "a.mp4", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        for pid, ppid, argv in ((1, 0, ["init"]), (100, 1, ["python3", "main.py"]), (101, 100, ours), (102, 1, ours),
                                (103, 55, ours), (104, 100, ["/usr/bin/ffmpeg", "-i", "x", "y.png"])):
            d = root / str(pid)
            d.mkdir()
            (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
            (d / "stat").write_text(f"{pid} (x) S {ppid} 1 1")
        killed = []
        self.assertEqual(video.sweep(str(root), me=100, kill=lambda pid, sig: killed.append(pid)), 2)
        self.assertEqual(sorted(killed), [101, 102])      # not another program's ffmpeg, not a different command



class WakeIsAFlag(unittest.TestCase):
    """SP 2 2026-12-11: wake() from the level-card thread must not call pygame (it posted an event and CartShelf segfaulted)."""

    def test_wake_ends_the_wait_without_pygame_events(self):
        import threading as _th
        import pygame as _pg
        from cartshelf import rest as _rest
        _pg.display.init()
        try:
            _pg.event.clear()
            t = _th.Thread(target=_rest.wake)
            t.start(); t.join()
            self.assertEqual(_pg.event.get(), [])
            start = __import__("time").monotonic()
            _rest.wait_for_event(2.0, 0.01)
            self.assertLess(__import__("time").monotonic() - start, 0.5)
            self.assertFalse(_rest._WOKEN.is_set())
        finally:
            _pg.display.quit()

if __name__ == "__main__":
    unittest.main()


class R5(RestMode):
    """r5 (SP 1/2/3 captures 2026-12-10): the SSH / SD status's new dict every second drew nothing; the sound device is let go
    while resting and back for the press that ends it."""

    def test_a_new_status_dict_with_the_same_values_is_no_change(self):
        from cartshelf import redraw

        class Remote:
            latest = {"ssh": 0, "busy": False, "why": ""}
        self.app.remote = Remote()
        before = redraw.extras(self.app)
        Remote.latest = {"ssh": 0, "busy": False, "why": ""}
        self.assertEqual(before, redraw.extras(self.app))
        Remote.latest = {"ssh": 1, "busy": False, "why": ""}
        self.assertNotEqual(before, redraw.extras(self.app))

    def test_sound_device_let_go_at_rest(self):
        app = self.app
        calls = []
        app.sounds.ok = True
        app.sounds.suspend = lambda *a: (calls.append("suspend"), setattr(app.sounds, "ok", False))
        app.sounds.resume = lambda: (calls.append("resume"), setattr(app.sounds, "ok", True))
        with mock.patch.object(rest, "applies", return_value=True):
            app._rest_sound(True)
            app._rest_sound(True)
            self.assertEqual(calls, ["suspend"])
            self.events = [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0, unicode="", scancode=0)]
            app.at_rest = True
            app.step()
            self.events = []
        self.assertEqual(calls, ["suspend", "resume"])
        self.assertFalse(app._sound_rested)

    def test_sound_device_stays_closed_beside_an_outside_game(self):
        """SP 5 2026-12-22: with "a game outside CartShelf" every press opened the sound device and update() closed it again in the
        same frame: 252 ms of a 318-361 ms frame. One close when the game is found, one open once it has ended."""
        app = self.app
        calls = []
        app.sounds.ok = True
        app.sounds.suspend = lambda *a: (calls.append("suspend"), setattr(app.sounds, "ok", False))
        app.sounds.resume = lambda: (calls.append("resume"), setattr(app.sounds, "ok", True))
        press = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0, unicode="", scancode=0)
        with mock.patch.object(rest, "applies", return_value=True), mock.patch.object(app, "_look_for_foreign"), \
                mock.patch("cartshelf.app._mixer_open", return_value=False):
            app.foreign_game = "bash /userdata/roms/ports/Game.sh"
            for _ in range(4):
                self.events = [press]
                app.step()
                self.events = []
                app.step()
            self.assertEqual(calls, ["suspend"])
            app.foreign_game = None                                        # the game has ended, a press a moment ago: awake
            app.step()
            self.assertEqual(calls, ["suspend", "resume"])
            self.assertFalse(app.at_rest)

    def test_not_on_the_pc(self):
        app = self.app
        app.sounds.ok = True
        calls = []
        app.sounds.suspend = lambda *a: calls.append("suspend")
        with mock.patch.object(rest, "applies", return_value=False):
            app._rest_sound(True)
        self.assertEqual(calls, [])

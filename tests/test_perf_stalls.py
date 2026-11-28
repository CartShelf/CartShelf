"""SP performance follow-up (manager, 2026-11-22; SP perf.log had 1.4-9.3 s frames with nothing drawn and the
diagnostics' press bench measured nothing): perf.log names where a stalled frame was (watchdog), splits slow frames
into update / draw / show + gc, start-up is sampled, the press bench always lands, and start-up freezes the GC."""
import gc
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import diagnostics, perf  # noqa: E402
from cartshelf.perf import Perf, StackSampler, Watchdog, stats  # noqa: E402


class FakeClock:
    """A clock the test moves: the watchdog's stall test never depends on how busy the machine is."""
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def stuck_in_here(dog):
    """The main thread "stalls" here: the watchdog looks from another thread while this one waits in this
    function (joined, so no timing is involved)."""
    looker = threading.Thread(target=dog.look)
    looker.start()
    looker.join(10)


class WatchdogTests(unittest.TestCase):
    def test_a_stalled_frame_names_where_the_main_thread_was(self):
        clock = FakeClock()
        dog = Watchdog(threading.get_ident(), stall=0.5, clock=clock)
        dog.begin(clock())
        clock.t += 0.6
        stuck_in_here(dog)
        stack = dog.end()
        self.assertTrue(stack)
        self.assertTrue(any("stuck_in_here" in line for line in stack), stack)
        self.assertIsNone(dog.end())                             # handed out once

    def test_a_quick_frame_saves_nothing(self):
        clock = FakeClock()
        dog = Watchdog(threading.get_ident(), stall=0.5, clock=clock)
        dog.begin(clock())
        clock.t += 0.1
        stuck_in_here(dog)
        self.assertIsNone(dog.end())
        clock.t += 5
        dog.look()                                               # between frames: nothing to look at
        self.assertIsNone(dog.stack)

    def test_the_watchdog_thread_starts_and_stops(self):
        dog = Watchdog(threading.get_ident(), every=0.01).start()
        dog.stop()
        dog.thread.join(5)
        self.assertFalse(dog.thread.is_alive())

    def test_perf_log_gets_the_split_gc_and_stack(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "perf.log"
            p = Perf(path)
            p.watch()
            p.watchdog.stop()                                    # looked at by hand below, not by its thread
            clock = FakeClock()
            p.watchdog.clock = clock
            try:
                p.begin(clock())
                p.mark("update")
                gc.collect()
                clock.t += 0.6
                stuck_in_here(p.watchdog)
                p.mark("draw")
                p.mark("show")
                p.frame(clock.t - 0.7, clock.t, False, lambda: "Systems page, still")   # a 700 ms frame
                p.begin(clock())                                 # a 600 ms frame no Python line was seen in
                p.frame(clock.t, clock.t + 0.6, False, lambda: "Systems page, menu")
                p.flush()
            finally:
                gc.callbacks.remove(p._gc_cb)
            text = path.read_text(encoding="utf-8")
            self.assertRegex(text, r"slow 700 ms: Systems page, still, update \d+ / draw \d+ / show \d+ ms, gc \d+ ms")
            self.assertIn("      at test_perf_stalls.py:", text)
            self.assertIn("stuck_in_here", text)
            self.assertIn("slow 600 ms: Systems page, menu", text)
            self.assertIn("(no Python line seen", text)
            from importlib import util
            spec = util.spec_from_file_location("perf_summary", ROOT / "tools" / "dev" / "perf_summary.py")
            mod = util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            slow = [l for l in text.splitlines() if l.lstrip().startswith("slow ")]
            self.assertTrue(slow and all(mod.SLOW.match(l) for l in slow))   # perf_summary still reads them

    def test_a_frame_lost_in_showing_is_a_screen_stall(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "perf.log"
            p = Perf(path)
            p.begin(10.0)
            p.marks = [("update", 10.001), ("draw", 10.013), ("show", 12.334)]     # like the SP's 10:59 frame
            p.frame(10.0, 12.335, False, lambda: "Systems page, still")
            p.begin(20.0)
            p.marks = [("update", 20.2), ("draw", 20.4), ("show", 20.41)]           # slow, but not the screen
            p.frame(20.0, 20.41, False, lambda: "Systems page, still")
            p.flush()
            text = path.read_text(encoding="utf-8")
            self.assertIn("slow 2335 ms: screen stall, Systems page, still", text)
            self.assertIn("slow 410 ms: Systems page, still", text)

    def test_a_skipped_frame_drops_its_stack(self):
        p = Perf(None)
        p.watch()
        try:
            p.watchdog.stack = ["x"]
            p.skip()
            self.assertIsNone(p.watchdog.stack)
        finally:
            p.watchdog.stop()
            gc.callbacks.remove(p._gc_cb)

    def test_sampler_finds_the_busy_function(self):
        s = StackSampler(every=0.005).start()
        give_up = time.perf_counter() + 30                       # a busy machine: keep going until sampled
        while s.samples < 20 and time.perf_counter() < give_up:
            stats(list(range(3000)))
        top = s.stop()
        self.assertTrue(top)
        self.assertIn("perf.py stats", [name for name, _ in top])
        self.assertTrue(all(0 < share <= 1 for _, share in top))


class DiagnosticsBenchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes", "C.nes"]), ("snes", ["D.sfc", "E.sfc"]), ("gba", ["F.gba"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                               profile="rg34xx-sp")
        pygame.init()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_timings_never_divide_by_zero(self):
        self.assertIn("too quick", diagnostics.timings([0.0, 0.0]))
        self.assertEqual(diagnostics.timings([]), "no samples")

    def test_presses_land_even_from_the_last_console(self):
        app = diagnostics.startup(self.cfg, pygame)
        self.assertIsNotNone(app)
        app.mode = "home"
        app.home_i = len(app.shelves) - 1                        # where the SP's run was left
        lines = []
        real = diagnostics.check

        def spy(status, name, detail=""):
            lines.append((status, name, detail))
            return real(status, name, detail)
        diagnostics.check = spy
        diagnostics.BENCH_SCALE = 0.1
        try:
            diagnostics.bench_real_use(app, pygame)
        finally:
            diagnostics.check = real
            diagnostics.BENCH_SCALE = 1.0
        press = [l for l in lines if l[1].endswith("press to screen")]
        self.assertTrue(press)
        for status, name, detail in press:
            self.assertNotIn("no press registered", detail, name)
            self.assertNotRegex(detail, r"\(0 presses\)")
        self.assertFalse([l for l in lines if l[0] == "FAIL" and "real use" in l[1]], lines)


class PageBenchTests(unittest.TestCase):
    def test_every_new_page_and_the_all_games_shelf_are_timed(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            roms = Path(tmp.name) / "roms"
            for sid, names in (("nes", ["A.nes", "B.nes"]), ("gba", ["C.gba"])):
                (roms / sid).mkdir(parents=True)
                for n in names:
                    (roms / sid / n).write_bytes(b"x")
            from cartshelf.config import load_config
            cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True,
                              profile="rg34xx-sp")
            pygame.init()
            app = diagnostics.startup(cfg, pygame)
            lines = []
            real = diagnostics.check
            diagnostics.check = lambda status, name, detail="": lines.append((status, name, detail)) or real(status, name, detail)
            diagnostics.BENCH_SCALE = 0.1
            try:
                diagnostics.bench_pages(app, pygame)
            finally:
                diagnostics.check = real
                diagnostics.BENCH_SCALE = 1.0
            names = [n for _, n, _ in lines]
            for want in ("This game > Info", "Resume prompt", "Play stats", "Backup & restore (list)",
                         "Accounts > RetroAchievements", "All Games shelf (3 games)"):
                self.assertTrue(any(n.startswith(want) for n in names), (want, names))
            self.assertFalse([l for l in lines if "could not" in l[1] or "opening the new pages" in l[1]], lines)
            self.assertEqual(list((Path(tmp.name) / "data").glob("backups/*.zip")), [])   # no backup was made
            self.assertIsNone(app.page)
            self.assertIsNone(app.resume_prompt)
        finally:
            pygame.quit()
            tmp.cleanup()


class LayerBenchTests(unittest.TestCase):
    def test_systems_page_layers_are_timed_and_formats_checked(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            roms = Path(tmp.name) / "roms"
            for sid in ("nes", "gba", "snes"):
                (roms / sid).mkdir(parents=True)
                (roms / sid / f"A.{sid}").write_bytes(b"x")
            from cartshelf.config import load_config
            cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile="rg34xx-sp")
            pygame.init()
            app = diagnostics.startup(cfg, pygame)
            real = app.canvas
            lines = []
            check = diagnostics.check
            diagnostics.check = lambda s, n, d="": lines.append((s, n, d)) or check(s, n, d)
            diagnostics.BENCH_SCALE = 0.2
            try:
                diagnostics.bench_layers(app, pygame)
            finally:
                diagnostics.check = check
                diagnostics.BENCH_SCALE = 1.0
            self.assertIs(app.canvas, real)                                   # put back
            self.assertTrue(any(n == "Systems page: pictures in the screen's format" for _, n, _ in lines), lines)
            self.assertFalse([l for l in lines if l[0] == "FAIL"], lines)
        finally:
            pygame.quit()
            tmp.cleanup()


class ThreadCpuTests(unittest.TestCase):
    def test_reads_proc_on_linux_and_nothing_elsewhere(self):
        import threading
        stat = "123 (python3) S " + " ".join(["0"] * 10) + " 250 50 0 0"
        listing = {"/proc/42/task": ["123", "124"]}
        reads = {"/proc/42/task/123/stat": stat, "/proc/42/task/124/stat": stat.replace("123 (python3)", "124 (levels)")}
        with mock.patch.object(diagnostics.os, "getpid", return_value=42),                 mock.patch.object(diagnostics.os, "listdir", side_effect=lambda p: listing[p]),                 mock.patch.object(diagnostics.Path, "read_text", lambda self: reads[str(self).replace("\\", "/")]),                 mock.patch.object(diagnostics.os, "sysconf", create=True, return_value=100),                 mock.patch.object(threading, "enumerate", return_value=[mock.Mock(native_id=124, name="x")]):
            got = diagnostics.thread_cpu()
        self.assertEqual(got[123], ("python3", 3.0))                      # utime 250 + stime 50 ticks
        self.assertEqual(got[124][1], 3.0)
        with mock.patch.object(diagnostics.os, "listdir", side_effect=OSError):
            self.assertEqual(diagnostics.thread_cpu(), {})


class ProcessCpuTests(unittest.TestCase):
    def test_reads_every_process_and_nothing_off_linux(self):
        stat = "7 (pipewire) S " + " ".join(["0"] * 10) + " 120 30 0 0"
        with mock.patch.object(diagnostics.os, "listdir", return_value=["7", "self", "net"]),                 mock.patch.object(diagnostics.Path, "read_text", lambda self: stat),                 mock.patch.object(diagnostics.os, "sysconf", create=True, return_value=100):
            self.assertEqual(diagnostics.process_cpu(), {7: ("pipewire", 1.5)})
        with mock.patch.object(diagnostics.os, "listdir", side_effect=OSError):
            self.assertEqual(diagnostics.process_cpu(), {})


class GcFreezeTests(unittest.TestCase):
    def test_the_app_freezes_what_start_up_made(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            roms = Path(tmp) / "roms"
            (roms / "nes").mkdir(parents=True)
            (roms / "nes" / "A.nes").write_bytes(b"x")
            gc.unfreeze()
            try:
                app = App(load_config(str(roms), str(Path(tmp) / "data"), dry_run=True, windowed=True,
                                      profile="desktop-dev"), headless=False)
                self.assertGreater(gc.get_freeze_count(), 0)
                if app.perf.watchdog is not None:
                    app.perf.watchdog.stop()
                    gc.callbacks.remove(app.perf._gc_cb)
            finally:
                gc.unfreeze()
                pygame.quit()


if __name__ == "__main__":
    unittest.main()

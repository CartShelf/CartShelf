"""Power off / Restart safe for the SD card (owner, 2026-12-05: "Yes, check + harden"): CartShelf's own background
writers end (2 s in all) before the sync and the command; a shutdown that didn't happen lets the pictures load again.
Made-up games and threads only; no command really runs."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import power_safe  # noqa: E402


def thread(name, secs):
    gate = threading.Event()
    t = threading.Thread(target=gate.wait, args=(secs,), name=name, daemon=True)
    t.start()
    return t, gate


class StopWriters(unittest.TestCase):
    def fake_app(self, **kw):
        calls = []
        art = SimpleNamespace(stop=lambda t: calls.append(("art.stop", round(t, 1))) or True)
        storage = SimpleNamespace(stop=lambda: calls.append(("storage.stop",)),
                                  join=lambda t: calls.append(("storage.join",)))
        app = SimpleNamespace(renderer=SimpleNamespace(art=art), _storage=storage, perf=SimpleNamespace(
            flush=lambda: calls.append(("perf",))), _warmth_save=None, sounds=None, **kw)
        return app, calls

    def test_asks_everything_then_waits_within_the_budget(self):
        app, calls = self.fake_app()
        with mock.patch("cartshelf.ra_badges.cancel_all", side_effect=lambda: calls.append(("badges",))):
            self.assertEqual(power_safe.stop_writers(app, total=2.0), [])
        names = [c[0] for c in calls]
        self.assertLess(names.index("storage.stop"), names.index("art.stop"))    # all asked first, then the waits
        self.assertLess(names.index("badges"), names.index("art.stop"))
        self.assertIn("perf", names)
        self.assertLessEqual(dict((c[0], c[1]) for c in calls if len(c) > 1)["art.stop"], 2.0)

    def test_a_job_that_ends_is_waited_for_a_stuck_one_is_named(self):
        app, _ = self.fake_app()
        quick, _g = thread("rescan", 0.15)
        stuck, gate = thread("device-job", 30)
        self.addCleanup(gate.set)
        began = time.monotonic()
        still = power_safe.stop_writers(app, total=0.6)
        took = time.monotonic() - began
        self.assertFalse(quick.is_alive())                       # waited for: its file is whole
        self.assertEqual(still, ["device-job"])
        self.assertLess(took, 1.5)                               # the power off never waits longer than its budget (+ slack)

    def test_threads_that_dont_write_are_not_waited_for(self):
        app, _ = self.fake_app()
        other, gate = thread("perf-sampler", 30)
        self.addCleanup(gate.set)
        began = time.monotonic()
        self.assertEqual(power_safe.stop_writers(app, total=1.0), [])
        self.assertLess(time.monotonic() - began, 0.5)

    def test_pictures_still_busy_and_a_failing_writer(self):
        app, _ = self.fake_app()
        app.renderer.art.stop = lambda t: False
        app._storage.stop = mock.Mock(side_effect=OSError("made-up"))    # never stops the power off
        self.assertEqual(power_safe.stop_writers(app, total=0.2), ["pictures"])


class FlushCard(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_sync_then_fsync_of_our_own_file(self):
        f = self.dir / "state.json"
        f.write_text("{}", encoding="utf-8")
        order = []
        with mock.patch("os.fsync", side_effect=lambda fd: order.append("fsync")):
            self.assertTrue(power_safe.flush_card(f, call=lambda c: order.append(c[0])))
        self.assertEqual(order, ["sync", "fsync"])
        self.assertEqual(f.read_text(encoding="utf-8"), "{}")      # read-only: the file is never changed

    def test_no_file_yet_its_folder_or_a_logged_miss(self):
        calls = []
        with mock.patch("os.fsync", side_effect=lambda fd: calls.append(fd)):
            ok = power_safe.flush_card(self.dir / "state.json", call=lambda c: None)
        self.assertEqual(ok, bool(calls))       # Linux opens the folder (fsyncdir); Windows can't open one: logged, False
        with self.assertLogs("cartshelf.power_safe", "WARNING"):
            self.assertFalse(power_safe.flush_card(self.dir / "gone" / "state.json", call=lambda c: None))

    def test_a_failing_fsync_never_stops_the_power_off(self):
        f = self.dir / "state.json"
        f.write_text("{}", encoding="utf-8")
        with mock.patch("os.fsync", side_effect=OSError("made-up")), self.assertLogs("cartshelf.power_safe", "WARNING"):
            self.assertFalse(power_safe.flush_card(f, call=lambda c: None))


class ThroughTheApp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "Made Up Quest.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=False, windowed=True)
        self.app = App(self.cfg, headless=True)
        self.flag = str(Path(self.tmp.name) / "shutdown.please")

    def tearDown(self):
        self.app.renderer.art.stop(1.0)
        pygame.quit()
        self.tmp.cleanup()

    def test_writers_end_then_state_then_sync_fsync_then_the_command(self):
        order = []
        self.cfg.data_dir.mkdir(parents=True, exist_ok=True)
        (self.cfg.data_dir / "state.json").write_text("{}", encoding="utf-8")     # (made up: save is faked below)
        with mock.patch.object(power_safe, "stop_writers", side_effect=lambda app: order.append("stop") or []), \
                mock.patch.object(self.app.state, "save", side_effect=lambda: order.append("state")), \
                mock.patch("os.fsync", side_effect=lambda fd: order.append("fsync")), \
                mock.patch("subprocess.call", side_effect=lambda c: order.append(c[0]) or 0):
            self.app._system(["made-up-off"], ["made-up-backup"], self.flag, "Powering off")
        self.assertEqual(order, ["stop", "state", "sync", "fsync", "made-up-off"])
        self.assertFalse(self.app.running)

    def test_a_failed_shutdown_keeps_the_message_and_the_pictures_load_again(self):
        art = self.app.renderer.art
        with mock.patch("subprocess.call", side_effect=lambda c: 0 if c[0] == "sync" else 1):
            self.app._system(["made-up-off"], ["made-up-backup"], self.flag, "Powering off")
        self.assertTrue(self.app.running)
        self.assertTrue(self.app.toast[0].startswith("Powering off didn't work"))
        self.assertFalse(Path(self.flag).exists())
        self.assertFalse(art._stop.is_set())
        self.assertFalse(art.loader.closed)                     # labels are asked for again

    def test_a_dry_run_stops_nothing(self):
        self.cfg.dry_run = True
        with mock.patch.object(power_safe, "stop_writers") as stop, \
                mock.patch("subprocess.call", side_effect=AssertionError("ran a command")):
            self.app._system(["made-up-off"], ["made-up-backup"], self.flag, "Powering off")
        stop.assert_not_called()

    def test_art_reopen_after_stop(self):
        art = self.app.renderer.art
        self.assertTrue(art.stop(1.0))
        self.assertTrue(art.loader.closed)
        art.reopen()
        self.assertFalse(art.loader.closed)
        self.assertFalse(art._stop.is_set())


if __name__ == "__main__":
    unittest.main()

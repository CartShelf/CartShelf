"""Play time without sleep (owner, 2026-11-23), the launch that is waited for (the handheld)."""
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

from cartshelf import awake, launcher  # noqa: E402
from cartshelf.state import MAX_PLAY_S  # noqa: E402


class Clock(unittest.TestCase):
    def test_it_runs_and_never_goes_back(self):
        a = awake.now()
        time.sleep(0.05)
        self.assertTrue(0.02 < awake.since(a) < 5)
        self.assertEqual(awake.since(awake.now() + 1e6), 0.0)          # a start from another boot

    def test_without_windows_call(self):
        with mock.patch.object(awake.sys, "platform", "linux"), mock.patch.object(awake.time, "monotonic", return_value=7.0):
            self.assertEqual(awake.now(), 7.0)

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_windows_call_that_fails(self):
        import ctypes
        with mock.patch.object(ctypes, "WinDLL") as dll, mock.patch.object(awake.time, "monotonic", return_value=7.0):
            dll.return_value.QueryUnbiasedInterruptTime.return_value = 0
            self.assertEqual(awake.now(), 7.0)


class Waited(unittest.TestCase):
    """App.launch on the handheld: launcher.run comes back when the game has ended."""

    def play(self, wall: float, up: float, ok=True):
        """A game of `wall` seconds by the wall clock, `up` of them awake; what is counted."""
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        roms = Path(tmp.name, "roms")
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "A.gba").write_bytes(b"x")
        app = App(load_config(str(roms), str(Path(tmp.name, "data")), dry_run=True, profile="rg34xx-sp"), headless=True)
        app.enter_shelf(0)
        game, clock, wall_clock = app.game, [500.0], [1.7e9]

        def run(cmd):
            clock[0] += up
            wall_clock[0] += wall
            return ok, "" if ok else "Emulator exited with code 1"
        app.cfg.dry_run = False
        with mock.patch.object(launcher, "plan", return_value=["emulator"]), mock.patch.object(launcher, "run", run), \
                mock.patch.object(awake, "now", lambda: clock[0]), mock.patch("cartshelf.app.time.time", lambda: wall_clock[0]), \
                mock.patch.object(app, "_open_display"), mock.patch.object(app, "present"), mock.patch.object(app, "loading_frame"), \
                mock.patch.object(pygame.display, "quit"), mock.patch.object(app.renderer, "warm_up"), mock.patch.object(app, "_fetch_awards"):
            app.launch(game)
        self.app = app
        return app.state.play_secs(game.key)

    def test_the_lid_closed_in_a_game(self):
        self.assertEqual(self.play(9 * 3600, 1800), 1800)
        self.assertEqual(self.app.last_game[1] - self.app.last_game[0], 9 * 3600)      # (the wall clock stays, for remote commands)

    def test_never_asleep(self):
        self.assertEqual(self.play(600, 600), 600)

    def test_the_clock_was_set_meanwhile(self):
        self.assertEqual(self.play(-3600, 600), 600)                    # (an SP without a network: its time jumps)
        self.assertEqual(self.play(5e8, 600), 600)

    def test_nonsense_counts_nothing_and_the_cap_stays(self):
        self.assertEqual(self.play(600, -50), 0)
        self.assertEqual(self.play(10, 5e6), MAX_PLAY_S)
        self.assertEqual(self.play(600, 2), 0)                          # it didn't start
        self.assertEqual(self.play(600, 600, ok=False), 0)


if __name__ == "__main__":
    unittest.main()

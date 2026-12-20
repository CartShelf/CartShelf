"""P1 + P3 A, C (manager 2026-12-05): a cold start that shows a screen warms like the start after a game. Only the first frame's pieces are
built during the start-up (Renderer.warm_up `later`); the rest runs one piece per still frame (App._warm_tick), never while the
start-up logo moves. The SP's cold boots spent 3.9-4.1 s in "Pictures" against 0.6-0.9 s after a game.
Headless starts (tests, previews, the self-test, the SP guard's renders) still build everything at once."""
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

from cartshelf import art, bars, ui  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class ColdStart(unittest.TestCase):
    def setUp(self):
        self.addCleanup(pygame.quit)

    def make(self, headless=False):
        """A fresh start on a PC (no device), two consoles' sample ROMs, its own data folder."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        for sid, name in (("gb", "A.gb"), ("gba", "B.gba"), ("snes", "C.sfc")):
            (roms / sid).mkdir(parents=True)
            (roms / sid / name).write_bytes(b"x")
        from cartshelf import app as app_mod
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True)
        with mock.patch.object(app_mod, "on_device", return_value=False):
            a = app_mod.App(cfg, headless=headless)
        self.addCleanup(lambda: a.renderer.art.stop(10.0))
        return a

    def still(self, app, until=lambda: True, most=600):
        """Frames with no press until `until()`."""
        with mock.patch("cartshelf.time_chip.running", return_value=False):
            for i in range(most):
                app.saver.last_input = app.saver.clock() - 10            # no press lately
                app.update(1 / 60, time.monotonic() + i)
                app.render()
                if until():
                    return
        self.fail("never got there")

    def test_a_cold_start_leaves_the_rest_for_still_frames(self):
        app = self.make()
        self.assertIsNone(app._after)                                     # (not the start after a game)
        self.assertTrue(app._warm_later)

    def test_a_headless_start_still_warms_everything_at_once(self):
        app = self.make(headless=True)
        self.assertEqual(app._warm_later, [])

    def test_one_piece_a_still_frame_never_during_the_logo_or_a_press(self):
        app = self.make()
        app.render()                                                      # the first frame
        n = len(app._warm_later)
        self.assertGreater(n, 1)
        moving = mock.Mock()
        moving.running.return_value = True
        app.opening = moving                                              # the start-up logo still moving: nothing
        with mock.patch("cartshelf.time_chip.running", return_value=False):
            for _ in range(5):
                app.saver.last_input = app.saver.clock() - 10
                app.update(1 / 60, 0)
        self.assertEqual(len(app._warm_later), n)
        app.opening = None
        with mock.patch("cartshelf.time_chip.running", return_value=False):
            app.saver.last_input = app.saver.clock()                      # a press just now: nothing
            app.update(1 / 60, 0)
        self.assertEqual(len(app._warm_later), n)
        self.still(app, lambda: len(app._warm_later) < n)
        self.assertEqual(len(app._warm_later), n - 1)                     # one piece, not more
        self.still(app, lambda: not app._warm_later)

    def test_no_piece_before_the_first_frame(self):
        """P3 C: a cold start holds no picture (after a game handoff.Hold does), and on the SP the saver's quiet time has long passed
        by the first update (it is made before "Pictures"): the first update ran a piece before the first frame."""
        app = self.make()
        n = len(app._warm_later)
        with mock.patch("cartshelf.time_chip.running", return_value=False):
            app.saver.last_input = app.saver.clock() - 10                 # (as on the SP: seconds of start-up since the saver)
            app.update(1 / 60, 0)
            self.assertEqual(len(app._warm_later), n)                     # the first frame first
            app.render()
            app.saver.last_input = app.saver.clock() - 10
            app.update(1 / 60, 0)
        self.assertEqual(len(app._warm_later), n - 1)                     # then one piece a still frame, as before

    def test_the_art_preparation_waits_as_after_a_game(self):
        """P3 A: at once it was most of the SP cold boot's 1.3 s "prep" step."""
        from cartshelf import handoff
        before = time.monotonic()
        app = self.make()
        self.assertIsNone(getattr(app.renderer.art, "_prep_thread", None))   # not during the start-up
        self.assertIsNotNone(app._prep_at)
        self.assertGreaterEqual(app._prep_at, before + handoff.PREP_AFTER)
        app.render()
        app._prep_at = time.monotonic() - 1                               # (its time has come)
        app.update(1 / 60, 0)
        self.assertIsNone(app._prep_at)
        self.assertIsNotNone(app.renderer.art._prep_thread)                # now it starts
        self.assertEqual([g.key for g in app.renderer.art._prep_games], [g.key for g in app._prep_order()])

    def test_a_headless_start_prepares_nothing(self):
        app = self.make(headless=True)
        self.assertIsNone(app._prep_at)
        self.assertIsNone(getattr(app.renderer.art, "_prep_thread", None))

    def work(self, full: bool) -> tuple:
        """(what the start-up warmed, what was warmed once every piece ran, the picture then): each piece of work as a word."""
        from cartshelf import consoles, desk_look, loading_look
        done = set()

        def spy(owner, name, word):
            real = getattr(owner, name)

            def call(*a, **k):
                done.update(word(*a, **k))
                return real(*a, **k)
            return mock.patch.object(owner, name, call)
        full_warm = ui.Renderer.warm_up
        patches = [spy(ui.Renderer, "background", lambda r, shelf: [("background", getattr(shelf, "id", None))]),
                   spy(ui.Renderer, "plank", lambda r, *a, **k: [("plank",)]),
                   spy(ui.Renderer, "warm_menu", lambda r, a: [("menu",)]),
                   spy(bars, "warm_up", lambda r, theme, w, ids: [("bar", s) for s in ids]),
                   spy(consoles.ConsoleCache, "aspect", lambda c, sid: [("aspect", sid)]),
                   spy(desk_look, "warm", lambda placements=(), every=True: [("stickers",)] if every else []),
                   spy(loading_look, "warm", lambda a: [("loading",)]),
                   # (still frames: the same work in pieces, idle frames on SP 4 2026-12-19)
                   spy(ui, "menus_main", lambda a: [("menu",)]),
                   spy(desk_look, "_warm_sticker", lambda name: [("stickers",)]),
                   spy(loading_look, "_logo_pieces", lambda *a: [("loading",)]),
                   mock.patch.object(art.ArtCache, "start_prep", lambda self, *a, **k: None),   # (no art thread: the same picture each run)
                   # (the next shelf's head start on still frames isn't the warm-up: more warm-up pieces = more still frames for it)
                   mock.patch.object(ui.Renderer, "prefetch", lambda self, app: None)]
        if full:
            patches.append(mock.patch.object(ui.Renderer, "warm_up", lambda r, a, later=None: full_warm(r, a)))
        for p in patches:
            p.start()
        try:
            app = self.make()
            first = set(done)
            app.opening = None                                            # (the logo's motion: real seconds)
            self.still(app, lambda: not app._warm_later)
            app.t = 10.0
            app.render()
            picture = pygame.image.tobytes(app.canvas, "RGB")
        finally:
            for p in reversed(patches):
                p.stop()
        return first, done, picture

    def test_the_same_work_and_picture_in_the_end_as_a_full_warm_up(self):
        full_first, full_all, full_picture = self.work(True)
        first, every, picture = self.work(False)
        self.assertIn(("menu",), full_first)                              # (before P1: the menu's pieces during the start-up)
        self.assertEqual(every, full_all)                                 # the same pieces, only later
        self.assertLess(first, every)
        self.assertIn(("menu",), every - first)                           # now they wait for still frames
        self.assertLess(len(first), len(full_first))
        self.assertTrue(picture == full_picture, "the picture differs from a full warm-up's")


if __name__ == "__main__":
    unittest.main()

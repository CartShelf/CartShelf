"""The way back from a game, lighter (owner 2026-12-02, "exiting a game and returning to cartshelf still feels slow"; picked A + C):
- A: after a game only the first frame's pieces are warmed (this shelf's background, plank, this console's bar, the placed stickers);
  the rest is warmed one piece per still frame (Renderer.warm_up `later`, App._warm_tick). The picture is the same either way.
- C: a handed-over game's RetroAchievements refresh starts once the shelf is live and still, not on a thread beside the start-up.
A normal start, and the Stay-open way's frame, warm as before apart from what `later` leaves for still frames."""
import os
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf import bars, time_chip, ui  # noqa: E402
import test_handoff as th  # noqa: E402 - (the module, not its class: its tests would run here twice)

ON = th.ON
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class AfterGame(unittest.TestCase):
    setUp = th.Launches.setUp
    make, at, launch, back = th.Launches.make, th.Launches.at, th.Launches.launch, th.Launches.back

    def still(self, app, until=lambda: True, most=600):
        """Frames with no press until `until()` (the shelf settles first: a still frame is one with nothing moving)."""
        with mock.patch("cartshelf.time_chip.running", return_value=False):   # (the "+N min" chip: real seconds, a motion till then)
            for i in range(most):
                app.saver.last_input = app.saver.clock() - 10            # no press lately
                app.update(1 / 60, time.monotonic() + i)                  # (a toast counts as motion until its time is up)
                app.render()
                if until():
                    return
        self.fail("never got there")

    def test_only_the_first_frames_pieces_then_the_rest_on_still_frames(self):
        app, key = self.back()
        self.assertTrue(app._warm_later)                                  # left for later
        with mock.patch.object(app, "_fetch_awards") as fetch:
            self.still(app, lambda: not app._awards_due)                  # the shelf settled: the refresh first
            fetch.assert_called_once()
            n = len(app._warm_later)
            self.assertGreater(n, 0)
            with mock.patch("cartshelf.time_chip.running", return_value=False):
                app.saver.last_input = app.saver.clock()                  # a press just now: nothing is run
                app.update(1 / 60, time.monotonic() + 1000)
            self.assertEqual(len(app._warm_later), n)
            self.still(app, lambda: len(app._warm_later) == n - 1)        # then one piece a still frame
            self.still(app, lambda: not app._warm_later)

    def warmed(self, full: bool) -> tuple:
        """(what the start after the game warmed, what was warmed once every piece ran): each piece of work as a word."""
        from cartshelf import consoles, desk_look, loading_look, sticker_place
        done, on, make = set(), [False], self.make

        def watched(env, profile="rg34xx-sp"):
            on[0] = "CARTSHELF_AFTER_GAME" in env                         # the start after the game only
            return make(env, profile)
        self.make = watched

        def spy(owner, name, word):
            real = getattr(owner, name)

            def call(*a, **k):
                if on[0]:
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
                   spy(sticker_place, "warm", lambda: [("seals",)])]
        if full:
            patches.append(mock.patch.object(ui.Renderer, "warm_up", lambda r, a, later=None: full_warm(r, a)))
        for p in patches:
            p.start()
        try:
            app, _ = self.back()
            first = set(done)
            with mock.patch.object(app, "_fetch_awards"):
                self.still(app, lambda: not app._warm_later)
        finally:
            for p in reversed(patches):
                p.stop()
        return first, done

    def test_the_same_work_in_the_end_as_a_full_warm_up(self):
        full_first, full_all = self.warmed(True)
        first, every = self.warmed(False)
        self.assertEqual(full_first, full_all)                            # (the old way: all of it at start)
        self.assertEqual(every, full_all)                                 # the same pieces, only later: the same pictures
        self.assertLess(first, every)
        self.assertEqual(every - first, {("background", None), ("menu",), ("stickers",), ("loading",), ("bar", "snes"),
                                         ("aspect", "gba"), ("aspect", "snes"),
                                         # (shelves without a system too: their drawings were made in the first Systems-page frame,
                                         # 190-230 ms on SP 4, 2026-12-19)
                                         ("aspect", "recents"), ("aspect", "all"), ("aspect", "add")})   # what waits for still frames

    def test_only_this_consoles_bar_is_made_first(self):
        made, on = [], [False]
        real, make = bars.bar_layers, self.make

        def watched(env, profile="rg34xx-sp"):
            on[0] = "CARTSHELF_AFTER_GAME" in env                         # the start after the game only
            return make(env, profile)
        self.make = watched
        with mock.patch.object(bars, "bar_layers", lambda theme, sid, *a, **k: (on[0] and made.append(sid), real(theme, sid, *a, **k))[1]):
            app, _ = self.back()
            self.assertEqual({s for s in made if s is not None}, {"gba"})   # the shelf the user was on
            made.clear()
            with mock.patch.object(app, "_fetch_awards"):
                self.still(app, lambda: not app._warm_later)
        self.assertIn("snes", made)                                       # the other console: later

    def test_the_achievements_wait_for_a_still_live_shelf(self):
        with mock.patch("cartshelf.ra_menus.after_game") as fetch, mock.patch.object(ui.Renderer, "warm_up"):
            app, _ = self.back()
            app._headless = False                                         # (_fetch_awards does nothing headless)
            fetch.assert_not_called()                                     # not during the start-up
            self.assertTrue(app._awards_due)
            app._held = object()                                          # the picture still up: not yet
            app.update(1 / 60, 0)
            fetch.assert_not_called()
            app._held = None
            self.still(app, lambda: fetch.called)                          # the shelf still: now
            for _ in range(5):
                app.update(1 / 60, 0)
            fetch.assert_called_once_with(app)                            # once

    def test_a_failed_game_asks_for_no_awards(self):
        app, _ = self.back(code=1)
        self.assertFalse(app._awards_due)

    def test_a_normal_start_warms_everything_at_once(self):
        app = self.make(ON)
        self.assertEqual(app._warm_later, [])
        self.assertFalse(app._awards_due)

    def test_a_piece_that_fails_never_stops_cartshelf(self):
        app, _ = self.back()
        app._warm_later[:] = [mock.Mock(side_effect=RuntimeError("x")), mock.Mock()]
        app._awards_due = False
        with mock.patch("cartshelf.app.log") as log:
            self.still(app, lambda: not app._warm_later)
        log.exception.assert_called_once()


if __name__ == "__main__":
    unittest.main()

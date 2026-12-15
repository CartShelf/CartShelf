"""The way back from a game with CartShelf open ("Stay open"), on the handheld (owner 2026-12-03, picked 1a + 1b; SP perf.log after Victory
Heat Rally: eject frames of 469 and 462 ms, the RetroAchievements refresh beside them):
- 1a: the memory trim before the game let go of the cart pictures, so the eject's frames are drawn once, unseen, behind the reopened screen
  before the eject begins (App._eject_ahead, handoff.rehearse). Nothing of it stays.
- 1b: the RetroAchievements refresh waits for a still shelf, as after a handed-over game.
The PC and the desktop run are as before."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402

from cartshelf import anim, handoff, launcher, time_chip  # noqa: E402,F401
import test_game_memory as tg  # noqa: E402 - (the module, not its class: its tests would run here twice)


class StayOpenReturn(unittest.TestCase):
    make = tg.Launch.make

    def play(self, app, ok=True, during=None):
        """A Stay-open launch of the selected game; (the canvas right after it, what rehearse drew)."""
        drew = []
        real = handoff.rehearse

        def watched(a, eject):
            drew.append((eject, real(a, eject)))
            return drew[-1][1]

        def game(cmd):
            if during:
                during()
            return (True, "") if ok else (False, "Emulator exited with code 1")
        with mock.patch.dict(os.environ, {"CARTSHELF_HANDOFF": "0"}), \
                mock.patch.object(launcher, "plan", return_value=["emulatorlauncher", "-rom", "x"]), \
                mock.patch.object(launcher, "run", game), mock.patch.object(handoff, "rehearse", watched):
            app.launch(app.game)
        return pygame.image.tobytes(app.canvas, "RGB"), drew

    def ready(self, profile="rg34xx-sp"):
        app = self.make(profile)
        app.cfg.animations = True
        return app

    def test_the_eject_is_drawn_ahead_unseen(self):
        app = self.ready()
        key, t = app.game.key, app.t
        canvas, drew = self.play(app)
        secs = anim.EJECT[anim.kind_of(app.game.system.media)]
        self.assertEqual(drew, [((key, secs), len(handoff.REHEARSE))])          # every point drawn
        self.assertFalse(any(canvas))                                            # the reopened screen as it was (black)
        self.assertIsNone(app.fx.get("eject", app.t, key))                       # nothing of it stays (update() adds the real one)
        self.assertEqual(app.t, t)

    def test_not_after_a_failed_game_or_with_animations_off(self):
        app = self.ready()
        self.assertEqual(self.play(app, ok=False)[1], [])
        app = self.ready()
        app.cfg.animations = False
        self.assertEqual(self.play(app)[1], [])

    def test_the_awards_wait_for_a_still_shelf(self):
        app = self.ready()
        app._headless = False                                                    # (_fetch_awards does nothing headless)
        with mock.patch("cartshelf.ra_menus.after_game") as fetch, mock.patch.object(app, "present"):
            self.play(app)
            fetch.assert_not_called()                                            # not beside the eject
            self.assertTrue(app._awards_due)
            app.loading = None
            with mock.patch("cartshelf.time_chip.running", return_value=False):
                for i in range(600):
                    app.saver.last_input = app.saver.clock() - 10
                    app.update(1 / 60, 1000.0 + i)
                    if fetch.called:
                        break
            fetch.assert_called_once_with(app)                                   # once the eject is over

    def test_the_desktop_run_as_before(self):
        app = self.ready("desktop-dev")
        with mock.patch.object(app, "_fetch_awards") as fetch:
            drew = self.play(app)[1]
        self.assertEqual(drew, [])
        fetch.assert_called_once()
        self.assertFalse(app._awards_due)


if __name__ == "__main__":
    unittest.main()

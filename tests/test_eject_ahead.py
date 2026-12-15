"""The eject after a handed-over game, drawn once behind the picture before it goes (owner 2026-12-02, picked D: on the SP the eject's
first two frames took 0.35-0.5 s each; handoff.rehearse). The picture stays one frame longer; nothing of the rehearsal stays."""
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

from cartshelf import anim, handoff, slot_show  # noqa: E402
import test_handoff as th  # noqa: E402 - (the module, not its class: its tests would run here twice)


class EjectAhead(unittest.TestCase):
    setUp = th.Launches.setUp
    make, at, launch, back = th.Launches.make, th.Launches.at, th.Launches.launch, th.Launches.back

    def held(self):
        """Back after a game, its picture up and the eject waiting for it (as on the handheld; tests are headless)."""
        app, key = self.back()
        app.cfg.animations = True
        app.fx.items.clear()
        pic = pygame.Surface(app.canvas.get_size())
        pic.fill((200, 30, 90))
        secs = anim.EJECT[anim.kind_of(app.game.system.media)]
        app._held = handoff.Hold(pic, time.monotonic(), eject=(key, secs))
        return app, key, secs, pic

    def tick(self, app, now):
        handoff.over(app, 0, now=now)

    def test_drawn_ahead_once_then_the_real_eject(self):
        app, key, secs, pic = self.held()
        seen = []
        with mock.patch.object(app, "_render_live", lambda: seen.append((app.t, app.fx.get("eject", app.t, key)))):
            t = app.t
            self.tick(app, 1.0)                                          # 1 ready frame: the picture stays
            self.assertEqual(seen, [])
            self.tick(app, 1.02)                                         # 2: ready -> drawn ahead, behind the picture
        self.assertEqual(len(seen), len(handoff.REHEARSE))
        fx = seen[0][1]
        self.assertIsNotNone(fx)
        self.assertEqual([round((at - fx.start) / secs, 3) for at, _ in seen], list(handoff.REHEARSE))   # through the eject
        self.assertEqual(app.t, t)                                        # the clock put back
        self.assertIsNone(app.fx.get("eject", app.t, key))                # no eject left behind
        self.assertIsNone(app._held.fade_at)                              # still the picture...
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), pygame.image.tobytes(pic, "RGB"))   # ...on the screen
        self.assertTrue(app._held.rehearsed)
        with mock.patch.object(app, "_render_live", side_effect=AssertionError("drawn ahead twice")):
            self.tick(app, 1.04)                                         # 3: the picture goes, the real eject starts
        self.assertIsNotNone(app._held.fade_at)
        real = app.fx.get("eject", app.t, key)
        self.assertAlmostEqual(real.start, app.t - slot_show.SEATED * secs)   # from its start, as before

    def test_the_real_drawing_works_and_leaves_the_picture(self):
        app, key, secs, pic = self.held()
        self.assertEqual(handoff.rehearse(app, (key, secs)), len(handoff.REHEARSE))
        self.assertIsNone(app.fx.get("eject", app.t, key))
        self.tick(app, 1.0)
        self.tick(app, 1.02)
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), pygame.image.tobytes(pic, "RGB"))
        for i in range(30):                                               # the eject runs on its own after
            app.update(1 / 60, time.monotonic())
            app.render()

    def test_not_when_it_timed_out_animations_are_off_or_another_game(self):
        app, key, secs, pic = self.held()
        with mock.patch.object(handoff, "rehearse") as ahead:
            app._held.first = 0.0
            self.tick(app, handoff.HOLD_MAX + 1)                         # a cart whose art never came: no more waiting
        ahead.assert_not_called()
        self.assertIsNotNone(app._held.fade_at)
        app.cfg.animations = False
        self.assertEqual(handoff.rehearse(app, (key, secs)), 0)
        app.cfg.animations = True
        self.assertEqual(handoff.rehearse(app, ("gba:other.gba", secs)), 0)

    def test_a_failure_never_stops_the_way_back(self):
        app, key, secs, pic = self.held()
        t = app.t
        with mock.patch.object(app, "_render_live", side_effect=RuntimeError("x")), mock.patch.object(handoff, "log") as log:
            self.tick(app, 1.0)
            self.tick(app, 1.02)
        log.exception.assert_called_once()
        self.assertEqual(app.t, t)
        self.assertIsNone(app.fx.get("eject", app.t, key))
        self.tick(app, 1.04)
        self.assertIsNotNone(app._held.fade_at)                           # it goes on as before


if __name__ == "__main__":
    unittest.main()

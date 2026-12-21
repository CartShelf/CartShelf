"""RetroAchievements UI wired in (hook note ra-ui-hooks-2026-11-22.md; owner: progress on its own line under the
system name, the round seal on the cart): Accounts > RetroAchievements on both builds, the status card on its page,
the line + lift under the title, the seal on carts, and the job started / cancelled by the app."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, menus, ra_look, ra_menus, ra_progress  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class RaHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba"):
            (roms / "gba" / n).write_bytes(b"x")
        self.roms, self.tmpdir = roms, Path(self.tmp.name)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def make(self, profile="rg34xx-sp"):
        app = App(load_config(str(self.roms), str(self.tmpdir / f"data-{profile}"), dry_run=True, windowed=True,
                              profile=profile), headless=True)
        app.cfg.animations = False
        return app

    def test_accounts_has_the_ra_page_on_both_builds(self):
        for profile in ("rg34xx-sp", "pc"):
            app = self.make(profile)
            row = next(i for i in menus.accounts(app).items if i.label == "RetroAchievements")
            page = row.action()
            self.assertTrue(getattr(page, "ra_page", False), profile)
            self.assertLessEqual(len(page.items), 7)
            app.menu = page.load()
            with mock.patch.object(ra_menus, "draw_extra", wraps=ra_menus.draw_extra) as extra:
                app.render()
            extra.assert_called()
            pygame.quit()

    def test_achievements_join_the_line_under_the_title_and_the_seal_goes_on_the_cart(self):
        """Owner's tidy-up 1A: system + count · play time · achievements on one line; no separate RA line."""
        app = self.make()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        game = app.game
        app.state.plays[game.key] = {"n": 3, "secs": 2 * 3600}
        seen = []
        from cartshelf import ui
        real = ui.ellipsize
        lift = app.renderer._lift
        with mock.patch.object(ui, "ellipsize", lambda t, f, w: seen.append(t) or real(t, f, w)),                 mock.patch.object(ra_look, "progress_line") as line:
            app.render()
            self.assertIn("2 h played", [t for t in seen if "/" in t][0])            # no achievements: as before
            seen.clear()
            with mock.patch.object(ra_progress, "progress_for", return_value=(12, 40, "none")):
                app.render()
            self.assertIn("2 h   ·   12/40 achievements", [t for t in seen if "/ " in t][0])
            seen.clear()
            with mock.patch.object(ra_progress, "progress_for", return_value=(40, 40, "mastered")),                     mock.patch.object(ra_look, "award_mark", wraps=ra_look.award_mark) as mark:
                app.render()
            self.assertIn("Mastered", [t for t in seen if "/ " in t][0])
            self.assertTrue(mark.called)                                              # the seal on the cart
        line.assert_not_called()                                                      # no separate line
        self.assertEqual(app.renderer._lift, lift)                                    # nothing lifted

    def test_no_progress_draws_no_seal(self):
        app = self.make()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        with mock.patch.object(ra_look, "award_mark") as mark:
            app.render()
        mark.assert_not_called()

    def test_the_job_starts_with_the_library_and_stops_for_a_game(self):
        app = self.make()
        with mock.patch.object(ra_menus, "start") as start:
            app._library_changed()                                   # headless (tests): never a job
            start.assert_not_called()
            app._headless = False
            with mock.patch.object(ra_menus, "ready", return_value=False):
                app._library_changed()                               # no Web API key: nothing hashed
            start.assert_not_called()
            with mock.patch.object(ra_menus, "ready", return_value=True):
                app._library_changed()
        start.assert_called_once_with(app)
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.cfg.dry_run = False
        with mock.patch.object(ra_menus, "cancel") as cancel, \
                mock.patch("cartshelf.app.launcher.run", return_value=(True, "")), \
                mock.patch("cartshelf.app.pygame.display.quit"), mock.patch.object(app, "_open_display"):
            app.launch(app.game)
        cancel.assert_called_once_with(app)


def art_px(n):
    from cartshelf.scale import px
    return px(n)


if __name__ == "__main__":
    unittest.main()


class ScreensaverHookTests(unittest.TestCase):
    """The screensaver (its own session's module) wired in: a press only wakes it, it caps the frame rate, it is drawn
    over the frame, things on screen keep it away, and Display & Sound sets it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "A.gba").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                                   profile="rg34xx-sp"), headless=True)
        self.clock = [1000.0]
        self.app.saver.clock = lambda: self.clock[0]
        self.app.saver.last_input = self.clock[0]

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_dims_after_idle_and_a_press_only_wakes(self):
        from cartshelf import screensaver
        app = self.app
        app.cfg.screensaver_style = "dim"                              # the plain dim (the spotlight: test_lamp)
        self.assertEqual(app.saver.mode, screensaver.DIM)            # the handheld dims
        self.clock[0] += app.saver.minutes * 60 + 1
        app.update(1 / 60, 0)
        self.assertTrue(app.saver.active)
        self.assertEqual(app.saver.fps_cap(), screensaver.FPS[screensaver.DIM])
        with mock.patch("cartshelf.screensaver_look.draw", return_value=True) as draw:
            app.render()
        draw.assert_called_once()
        home_i = app.home_i
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0, unicode="", scancode=0))
        app.step()
        self.assertFalse(app.saver.active)
        self.assertEqual(app.home_i, home_i)                           # that press did nothing else

    def test_busy_keeps_it_away(self):
        app = self.app
        app.scanning = mock.Mock(ready=lambda now: False)
        self.clock[0] += app.saver.minutes * 60 + 1
        app.update(1 / 60, 0)
        self.assertFalse(app.saver.active)
        app.scanning = None

    def test_display_and_sound_sets_it(self):
        page = menus.display_sound(self.app)
        row = next(i for i in page.items if i.label == "Idle after")
        row.load()
        row.change(10)
        self.assertEqual(self.app.saver.minutes, 10)
        self.assertEqual(self.app.cfg.screensaver_minutes, 10)
        look = next(i for i in page.items if i.label == "Idle look")
        look.load()
        self.assertEqual(look.get(), "spot")                           # on by default (owner 2026-12-18): never black
        self.assertEqual(self.app.saver.blank_s, 0)
        for value, style, blank in (("dark60", "dim", 60), ("dim", "dim", 0), ("spot", "lamp", 0)):
            look.set(value)
            self.assertEqual((self.app.cfg.screensaver_style, self.app.cfg.screensaver_blank_s, self.app.saver.blank_s), (style, blank, blank))
        self.assertLessEqual(len(page.items), 8)          # (the control row, 2026-12-21; 9 with Closing the lid: test_menu_layout)

"""Loading screen when a game starts (owner picked "B" on the desk wood, 2026-11-21; loading_look.py)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import launcher, loading_look  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class LoadingScreenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Anguna.gba").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True),
                       headless=True)
        self.app.cfg.dry_run = False
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))   # (All Games is first)
        self.game = self.app.game

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def launch(self, run_result=(True, ""), draw=None):
        order = []

        def fake_run(cmd):
            order.append("run")
            return run_result
        real_draw = loading_look.draw

        def spy(c, app, game, phase=0.0, error=None):
            order.append(("draw", game.title, phase, error))
            return (draw or real_draw)(c, app, game, phase, error)
        with mock.patch.object(launcher, "run", fake_run), \
                mock.patch.object(launcher, "plan", return_value=["emulatorlauncher"]), \
                mock.patch.object(loading_look, "draw", spy), \
                mock.patch.object(self.app, "_open_display"), mock.patch("pygame.display.quit"), \
                mock.patch("pygame.display.init"):
            self.app.launch(self.game)
        return order

    def test_drawn_once_before_the_emulator_starts(self):
        order = self.launch()
        self.assertEqual(order[0], ("draw", "Anguna", 0.0, None))
        self.assertEqual(order[1], "run")
        self.assertIsNone(self.app.loading)                  # it worked: back to the shelf

    def test_a_failed_start_shows_the_reason_until_a_button(self):
        self.launch((False, "The emulator didn't start (exit 251)"))
        self.assertEqual(self.app.loading["error"], "The emulator didn't start (exit 251)")
        self.app.render()
        self.app.on_action("right")                          # other buttons do nothing
        self.assertEqual(self.app.shelf.id, "gba")
        self.assertIsNotNone(self.app.loading)
        self.app.on_action("b")
        self.assertIsNone(self.app.loading)
        self.launch((False, "nope"))
        self.app.on_action("a")
        self.assertIsNone(self.app.loading)

    def test_the_ended_card_closes_by_itself(self):
        """Owner 2026-12-08: "it should close auto" (a remote run left DEADBOLT's card up for an hour)."""
        self.launch((False, "Emulator exited with code -15"))
        self.app.loading["start"] -= loading_look.ERROR_SHOW - 1.0
        self.app._loading_tick()
        self.assertIsNotNone(self.app.loading)               # still readable for a moment
        self.app.loading["start"] -= 2.0
        self.app._loading_tick()
        self.assertIsNone(self.app.loading)

    def test_a_new_game_clears_the_last_ended_card(self):
        self.launch((False, "Emulator exited with code -15"))
        self.assertIsNotNone(self.app.loading)
        self.launch()                                        # the next game (a remote launch too) starts and ends fine
        self.assertIsNone(self.app.loading)

    def test_a_drawing_failure_never_stops_the_game(self):
        order = self.launch(draw=mock.Mock(side_effect=RuntimeError("boom")))
        self.assertIn("run", order)

    def test_pc_store_game_animates_until_its_window_takes_over(self):
        self.app.cfg.dry_run = False
        t = [100.0]
        with mock.patch.object(launcher, "plan", return_value=[launcher.OPEN_URI, "steam://run/1"]), \
                mock.patch.object(launcher, "open_uri", return_value=(True, "")), \
                mock.patch("time.monotonic", lambda: t[0]):
            self.app.launch(self.game)
            self.assertTrue(self.app.loading["wait"])
            with mock.patch("pygame.key.get_focused", return_value=True):
                t[0] += 0.5
                self.app.update(0.016, t[0])
                self.assertIsNotNone(self.app.loading)       # still ours: keeps animating
                self.app.render()
                t[0] += 5
                self.app.update(0.016, t[0])
                self.assertIsNotNone(self.app.loading)
            with mock.patch("pygame.key.get_focused", return_value=False):
                t[0] += 0.1
                self.app.update(0.016, t[0])                 # the game's window has the focus
                self.assertIsNone(self.app.loading)
            self.app.launch(self.game)
            with mock.patch("pygame.key.get_focused", return_value=True):
                t[0] += loading_look.LINGER + 1
                self.app.update(0.016, t[0])                 # never came: step back anyway
                self.assertIsNone(self.app.loading)
            self.app.launch(self.game)
            self.app.on_action("b")                          # or the user steps back
            self.assertIsNone(self.app.loading)

    def test_pc_store_game_that_cant_open_shows_why(self):
        with mock.patch.object(launcher, "plan", return_value=[launcher.OPEN_URI, "steam://run/1"]), \
                mock.patch.object(launcher, "open_uri", return_value=(False, "Steam isn't installed")):
            self.app.launch(self.game)
        self.assertEqual(self.app.loading["error"], "Steam isn't installed")
        self.assertFalse(self.app.loading["wait"])

    def test_one_fixed_desk_and_cases_move(self):
        """Owner 2026-11-26: the loading screen is CartShelf's own look, not customisable, never the theme."""
        from cartshelf import scene
        c = pygame.Surface((720, 480))
        seen = set()
        for style, scene_ in (("walnut", "shelf"), ("dark", "shelf"), ("walnut", "wall")):
            self.app.cfg.backdrop, self.app.theme.scene = style, scene_
            self.app.renderer.reset_theme()
            loading_look.draw(c, self.app, self.game, 0.0)
            seen.add(pygame.image.tobytes(c.subsurface((0, 400, 720, 80)), "RGB"))
        self.app.theme.scene = "shelf"
        self.app.renderer.reset_theme()
        self.assertEqual(len(seen), 1)
        self.assertEqual(scene.look(), ("desk", "wood"))
        a = c.copy()
        loading_look.draw(c, self.app, self.game, 0.5)
        self.assertNotEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(c, "RGB"))
        loading_look.draw(c, self.app, self.game, 0.0, error="x " * 200)     # long errors wrap, never crash

    def test_remote_ping_says_loading(self):
        from cartshelf import remote_cmd
        self.app.loading = {"game": self.game, "start": 0.0, "error": None, "wait": True}
        self.assertEqual(remote_cmd.screen(self.app), "loading")
        self.app.loading["error"] = "x"
        self.assertEqual(remote_cmd.screen(self.app), "launch-error")


if __name__ == "__main__":
    unittest.main()

"""Memory handed to the game (owner, 2026-11-29, option #1: CartShelf stays): before a game everything that can be drawn again goes,
the freed heap goes back to the system (malloc_trim), and the screen after the game is the same, pixel for pixel."""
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

from cartshelf import art, game_memory, launcher, rom_setup, room, wall_scene  # noqa: E402


class Launch(unittest.TestCase):
    def make(self, profile):
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, names in (("gba", ("Amber.gba", "Moss.gba", "Comet.gba")), ("snes", ("Harbor.sfc",))):
            (base / "roms" / sid).mkdir(parents=True)
            for n in names:
                (base / "roms" / sid / n).write_bytes(b"x")
        for p in (mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch("time.strftime", lambda f, *a: "12:34")):
            p.start()
            self.addCleanup(p.stop)
        app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=False, windowed=True, scale=1, profile=profile), headless=True)
        self.addCleanup(lambda: self.assertTrue(app.renderer.art.stop(10.0)))
        self.addCleanup(pygame.quit)
        app.cfg.animations = False
        app.theme.scene, app.theme.wall_shelf = "wall", "sliding"
        app.renderer.reset_theme()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        until = time.monotonic() + 20
        for _ in range(23):                        # always as many frames, each once the labels asked for are made (else a stand-in cart)
            while app.renderer.art.loader.pending() and time.monotonic() < until:
                time.sleep(0.002)
            app.update(1 / 60, 0)
            app.render()
        return app

    def play(self, app, during=None):
        def game(cmd):
            if during:
                during()
            return True, ""
        with mock.patch.object(launcher, "plan", return_value=["emulatorlauncher", "-rom", "x"]), mock.patch.object(launcher, "run", game):
            app.launch(app.game)
        app.loading = None
        app.toast = None
        for _ in range(3):
            app.update(1 / 60, 0)
            app.render()
        return pygame.image.tobytes(app.canvas, "RGB")

    def test_the_screen_after_the_game_is_the_same(self):
        for profile in ("rg34xx-sp", "desktop-dev"):
            with self.subTest(profile=profile):
                freed = self.play(self.make(profile))
                with mock.patch.object(game_memory, "free", lambda app, handheld: (app.renderer.art.clear(), app.renderer._warmed.clear())):
                    before = self.play(self.make(profile))      # as before this change: only the drawn carts went
                self.assertEqual(freed, before)

    def test_on_the_handheld_the_redrawable_pictures_are_gone_during_the_game(self):
        app = self.make("rg34xx-sp")
        self.assertTrue(game_memory.handheld(app.cfg))
        self.assertTrue(room._shadows and art._templates)
        seen = {}

        def during():
            seen.update(shadows=len(room._shadows), kept=len(wall_scene._kept), templates=len(art._templates),
                        standins=len(art._standins), base=len(app.renderer.art.base), labels=len(app.renderer.art.loader.done),
                        bg=len(app.renderer._bg))
        self.play(app, during)
        self.assertEqual(set(seen.values()), {0}, seen)
        self.assertTrue(room._shadows)                             # drawn again after the game

    def test_the_turned_carts_go_but_for_the_last_ones(self):
        from cartshelf import tilt3d
        self.addCleanup(tilt3d.clear)
        for profile, left in (("rg34xx-sp", tilt3d.LAST), ("desktop-dev", 40)):
            app = self.make(profile)
            tilt3d.clear()
            for n in range(40):
                key = (f"gba:{n}", 100, 0, n)
                tilt3d._cache[key] = pygame.Surface((8, 8))
                tilt3d._angles.setdefault(key[:2], []).append(key)
            kept = []
            self.play(app, lambda: kept.extend(tilt3d._cache))
            self.assertEqual(len(kept), left, profile)
            self.assertIn(("gba:39", 100, 0, 39), kept)

    def test_the_pc_keeps_the_wall_as_before(self):
        app = self.make("desktop-dev")
        self.assertFalse(game_memory.handheld(app.cfg))
        seen = {}
        self.play(app, lambda: seen.update(shadows=len(room._shadows), base=len(app.renderer.art.base)))
        self.assertGreater(seen["shadows"], 0)
        self.assertEqual(seen["base"], 0)

    def test_it_runs_after_the_loading_picture_and_the_screen_closed(self):
        src = Path(__file__).resolve().parent.parent.joinpath("cartshelf", "app.py").read_text(encoding="utf-8")
        at = src.index("game_memory.free(")
        self.assertLess(src.index("pygame.display.quit()", src.index("def launch(")), at)
        self.assertLess(at, src.index("launcher.run(cmd)", at))


class Pieces(unittest.TestCase):
    def test_trim_only_with_glibc(self):
        with mock.patch.object(sys, "platform", "win32"):
            self.assertFalse(game_memory.trim())
        libc = mock.Mock()
        libc.malloc_trim.return_value = 1
        with mock.patch.object(sys, "platform", "linux"), mock.patch("ctypes.CDLL", return_value=libc) as cdll:
            self.assertTrue(game_memory.trim())
        cdll.assert_called_once_with("libc.so.6")
        libc.malloc_trim.assert_called_once_with(0)
        with mock.patch.object(sys, "platform", "linux"), mock.patch("ctypes.CDLL", side_effect=OSError("bionic")):
            self.assertFalse(game_memory.trim())

    def test_rss_from_proc(self):
        with mock.patch("builtins.open", mock.mock_open(read_data="Name: python3\nVmRSS:\t  146432 kB\n")):
            self.assertAlmostEqual(game_memory.rss_mb(), 143.0)
        with mock.patch("builtins.open", side_effect=OSError):
            self.assertIsNone(game_memory.rss_mb())


if __name__ == "__main__":
    unittest.main()

"""CartShelf's one Animations setting (owner 2026-12-02: "I just want one global setting to turn them all off"): with it Off, after a
press the screen is at once what it will be, and stays still. The carousels don't glide, a new shelf doesn't slide in, the shelf's
name doesn't fade (it shows, then goes when the fade would have ended), and the real shelf on the wall / desk doesn't slide (it
acts as Stationary). With it On the same presses do move (so the test can tell)."""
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

from cartshelf import rom_setup, wall_scene  # noqa: E402
from cartshelf.anim import LABEL_TOTAL  # noqa: E402

GAMES = {"gba": ["Alpha.gba", "Beta.gba", "Gamma.gba", "Delta.gba"], "gb": ["One.gb", "Two.gb"], "snes": ["S1.sfc", "S2.sfc"]}


class Still(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((720, 480))

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def app(self, animations: bool, scene: str = ""):
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        for sid, names in GAMES.items():
            (tmp / "roms" / sid).mkdir(parents=True)
            for n in names:
                (tmp / "roms" / sid / n).write_bytes(b"x")
        with mock.patch.object(rom_setup, "candidates", lambda: []):
            app = App(load_config(str(tmp / "roms"), str(tmp / "data"), dry_run=True, windowed=True, profile="rg34xx-sp"),
                      headless=True)
        self.addCleanup(app.renderer.art.stop, 5.0)
        app.cfg.animations = animations
        if scene:
            app.theme.scene = scene
            app.theme.wall_shelf = app.theme.desk_shelf = "sliding"
            app.renderer.reset_theme()
        self.now = time.monotonic()
        self.canvas = pygame.Surface((720, 480))
        return app

    def step(self, app, dt=0.05):
        self.now += dt
        app.update(dt, self.now)

    def frames(self, app, press=None, n=6):
        for _ in range(50):                              # what came before has settled (the last shelf name has gone too: > 2.15 s),
            #                                              and the pictures it needs are loaded
            self.step(app)
            app.renderer.draw(self.canvas, app)
        app.renderer.art.wait_idle(5.0) if hasattr(app.renderer.art, "wait_idle") else time.sleep(0.3)
        for _ in range(3):
            self.step(app)
            app.renderer.draw(self.canvas, app)
        if press:
            app.on_action(press)
        out = []
        for _ in range(n):
            self.step(app)
            app.renderer.draw(self.canvas, app)
            out.append(pygame.image.tostring(self.canvas, "RGB"))
        return out

    def moved(self, shots) -> int:
        return sum(1 for a, b in zip(shots, shots[1:]) if a != b)

    def test_off_nothing_moves_after_a_press(self):
        for scene in ("", "wall", "desk"):
            app = self.app(False, scene)
            for press in ("right", "a", "right", "down", "left"):
                with self.subTest(scene=scene or "default", press=press):
                    self.assertEqual(self.moved(self.frames(app, press)), 0)

    def test_on_the_same_presses_move(self):
        app = self.app(True, "wall")
        self.assertGreater(self.moved(self.frames(app, "right")), 0)              # the systems glide
        self.frames(app, "a")
        self.assertGreater(self.moved(self.frames(app, "right")), 0)              # the games glide

    def test_the_real_shelf_acts_as_stationary_while_off(self):
        app = self.app(False, "wall")
        self.assertEqual(wall_scene.motion_of(app.renderer), "stationary")
        app.cfg.animations = True
        self.assertEqual(wall_scene.motion_of(app.renderer), "sliding")
        app.theme.wall_shelf = "off"
        app.cfg.animations = False
        self.assertEqual(wall_scene.motion_of(app.renderer), "off")             # the user's own choices stay theirs

    def test_the_shelf_name_shows_then_goes_without_fading(self):
        app = self.app(False)
        app.cfg.shelf_name = "fade"
        self.frames(app, "a", n=1)
        shelf = app.shelf
        lab = app.shelf_label
        self.assertIsNotNone(lab)
        for age, want in ((0.01, 1.0), (LABEL_TOTAL / 2, 1.0), (LABEL_TOTAL - 0.01, 1.0), (LABEL_TOTAL + 0.01, 0.0)):
            app.t = lab[1] + age
            self.assertEqual(app.renderer._name_alpha(app, shelf), want, age)


if __name__ == "__main__":
    unittest.main()

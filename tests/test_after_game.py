"""After a game (2026-11-21): the owner saw black round the carts after exiting Sonic Mania.
The screen is closed and reopened around every game; pictures converted for the old screen
must be rebuilt, and a screen that comes back in another format is drawn off-screen."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class AfterGameTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=False, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def play(self):
        from cartshelf import launcher
        real = launcher.run
        launcher.run = lambda cmd: (True, "")      # the "game": returns at once
        try:
            self.app.mode = "home"
            self.app.enter_shelf(0)
            self.app.launch(self.app.game)
        finally:
            launcher.run = real

    def test_pictures_made_for_the_old_screen_are_rebuilt(self):
        from cartshelf import bars, shelf_fx
        app, r = self.app, self.app.renderer
        app.render()
        desk = r.background(None)
        consoles = r.consoles
        bars.bar_layers(app.theme, "gba")
        shelf_fx.shadow(80, 60)
        old_bars = dict(bars._console_bars)
        self.play()
        self.assertIsNot(r.background(None), desk)       # a new desk for the new screen
        self.assertIsNot(r.consoles, consoles)
        for key, layers in bars._console_bars.items():    # bars rebuilt, not reused
            self.assertIsNot(layers, old_bars.get(key))
        app.render()                                      # and it draws

    def test_a_screen_back_in_another_format_is_drawn_off_screen(self):
        app = self.app
        self.assertIs(app.canvas, app.window)            # same size: drawn straight on the screen
        app._screen_fmt = (16, (0xF800, 0x7E0, 0x1F, 0))  # pretend the first screen was 16-bit
        app._open_display()
        self.assertIsNot(app.canvas, app.window)
        app.render()
        app.present()                                     # copied to the screen each frame


if __name__ == "__main__":
    unittest.main()

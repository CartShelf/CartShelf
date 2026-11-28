"""Start-up logo (2026-11-21, owner: flat icon of game cases on a shelf, one leaning, plus a
smaller DS section). Drawn in code by cartshelf/logo.py and shown by App.splash."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class LogoTests(unittest.TestCase):
    def setUp(self):
        import pygame
        pygame.init()

    def tearDown(self):
        import pygame
        pygame.quit()

    def test_logo_is_see_through_with_tall_cases_a_leaning_one_and_short_ds_cases(self):
        from cartshelf import logo
        s = logo.draw()
        self.assertEqual(s.get_size(), logo.SIZE)
        self.assertEqual(s.get_at((0, 0)).a, 0)                       # see-through around it
        top = lambda x: next((y for y in range(s.get_height()) if s.get_at((x, y)).a > 128), None)
        tall_top = top(20 + logo.TALL_W // 2)
        self.assertEqual(tall_top, logo.BASE - logo.TALL[0][1])       # first case stands on the shelf
        ds_x = s.get_width() - 40                                     # inside the DS section
        self.assertEqual(top(ds_x), logo.BASE - logo.SMALL_H)         # DS cases are shorter
        # the leaning case: its left edge drifts right going up
        lean_x = 20 + 32 * len(logo.TALL)
        row = lambda y: next(x for x in range(lean_x, lean_x + 60) if s.get_at((x, y)).a > 128)
        self.assertGreater(row(logo.BASE - 100), row(logo.BASE - 10) + 15)
        self.assertEqual(logo.draw(2).get_size(), (logo.SIZE[0] * 2, logo.SIZE[1] * 2))

    def test_start_up_screen_shows_the_logo(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "roms").mkdir()
            cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1)
            cfg.fullscreen = False
            app = App(cfg, headless=True)
            app.splash()
            from cartshelf import logo
            # the shelf line under the cases is drawn in the logo's cream colour
            w, h = app.canvas.get_size()
            mid = app.canvas.get_at((w // 2, h // 2 - logo.SIZE[1] - 4 + logo.BASE + 9))[:3]
            for got, want in zip(mid, logo.CREAM):
                self.assertAlmostEqual(got, want, delta=8)


if __name__ == "__main__":
    unittest.main()

"""Screensaver drawing: dim / blank / slideshow on a dummy display."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import screensaver as ss, screensaver_look as look  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class LookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.paths = []
        for i, (w, h, col) in enumerate([(300, 400, (200, 40, 40)), (500, 200, (40, 200, 40)), (64, 64, (40, 40, 200))]):
            s = pygame.Surface((w, h))
            s.fill(col)
            p = Path(cls.tmp.name) / f"{i}.png"
            pygame.image.save(s, str(p))
            cls.paths.append(p)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def canvas(self, size=(852, 480)):
        c = pygame.Surface(size)
        c.fill((200, 200, 200))
        return c

    def saver(self, mode, art, minutes=1):
        clk = Clock()
        s = ss.Saver(mode, minutes, 60, clk, art=art, rng=random.Random(4))
        return s, clk

    def go(self, s, clk, seconds=61):
        clk.t += seconds
        s.update()

    def test_off_draws_nothing(self):
        s, _ = self.saver(ss.DIM, ())
        c = self.canvas()
        self.assertFalse(look.draw(c, s))
        self.assertEqual(c.get_at((5, 5))[:3], (200, 200, 200))

    def test_dim_darkens_but_keeps_picture(self):
        s, clk = self.saver(ss.DIM, ())
        self.go(s, clk)
        c = self.canvas((720, 480))
        self.assertTrue(look.draw(c, s))
        v = c.get_at((100, 100))[0]
        self.assertTrue(0 < v < 80, v)

    def test_blank_is_black(self):
        s, clk = self.saver(ss.DIM, ())
        self.go(s, clk)
        self.go(s, clk, 61)
        self.assertEqual(s.state, ss.BLANK)
        c = self.canvas()
        look.draw(c, s)
        self.assertEqual(c.get_at((400, 200))[:3], (0, 0, 0))

    def test_show_draws_art_over_backdrop(self):
        art = [ss.Art(p, p.stem, "GBA") for p in self.paths[:2]]
        s, clk = self.saver(ss.SHOW, art)
        self.go(s, clk)
        clk.t += 5                      # past the fade in from black
        c = self.canvas()
        cache = look.Cache()
        self.assertTrue(look.draw(c, s, cache))
        centre = c.get_at((426, 240))[:3]
        self.assertNotEqual(centre, (200, 200, 200))
        self.assertGreater(max(centre), 100)
        edge = c.get_at((2, 240))[:3]   # blurred backdrop, darkened
        self.assertLess(max(edge), 140)

    def test_start_fades_in_from_black(self):
        art = [ss.Art(self.paths[0], "t", "s")]
        s, clk = self.saver(ss.SHOW, art)
        self.go(s, clk)
        c = self.canvas()
        look.draw(c, s, look.Cache())
        self.assertEqual(c.get_at((426, 240))[:3], (0, 0, 0))

    def test_crossfade_and_pan_run_without_error_at_both_sizes(self):
        art = [ss.Art(p, p.stem, "GBA") for p in self.paths]
        s, clk = self.saver(ss.SHOW, art)
        self.go(s, clk)
        cache = look.Cache()
        for size in ((852, 480), (1280, 720)):
            for t in (0.5, 4, 11.0, 11.9, 12.5, 30, 100):
                clk.t = s.started + t
                c = self.canvas(size)
                self.assertTrue(look.draw(c, s, cache))
        self.assertLessEqual(len(cache.items), 3)

    def test_bad_file_is_dropped_and_show_survives(self):
        bad = Path(self.tmp.name) / "bad.png"
        bad.write_bytes(b"not a picture")
        art = [ss.Art(bad, "bad", ""), ss.Art(self.paths[0], "ok", "")]
        s, clk = self.saver(ss.SHOW, art)
        self.go(s, clk)
        clk.t += 5
        cache = look.Cache()
        for _ in range(6):
            look.draw(self.canvas(), s, cache)
        self.assertTrue(all(sl.art.path != bad for sl in s.slideshow.slides[:3]))

    def test_all_bad_falls_back_to_dim(self):
        bad = Path(self.tmp.name) / "bad2.png"
        bad.write_bytes(b"x")
        s, clk = self.saver(ss.SHOW, [ss.Art(bad, "bad", "")])
        self.go(s, clk)
        cache = look.Cache()
        look.draw(self.canvas(), s, cache)
        c = self.canvas()
        self.assertTrue(look.draw(c, s, cache))
        self.assertLess(c.get_at((10, 10))[0], 80)

    def test_caption_corner_moves(self):
        sl = ss.Slideshow([ss.Art(self.paths[0], "T", "S"), ss.Art(self.paths[1], "U", "S")], random.Random(1))
        corners = {sl.slide(i).corner for i in range(12)}
        self.assertGreater(len(corners), 1)


if __name__ == "__main__":
    unittest.main()

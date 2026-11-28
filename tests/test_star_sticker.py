"""#5: the favourite's star sticker and its peel (star_sticker.py)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import motion, star_sticker, sticker_place  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    SID, EXT = "gba", "gba"
    SIZE = (720, 480)
    MOVES = ("star",)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / self.SID).mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo"):
            (base / "roms" / self.SID / f"{n}.{self.EXT}").write_bytes(b"x")
        self.clock = 1000.0
        for name, value in (("MOVES", {"lite": self.MOVES, "pc": (), "android": ()}), ("now", lambda: self.clock)):
            p = mock.patch.object(motion, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        self.app.cfg.motion = "full"
        if self.SIZE != (720, 480):
            self.app.canvas = pygame.Surface(self.SIZE)
            self.app.cfg.width, self.app.cfg.height = self.SIZE
            self.app.renderer = type(self.app.renderer)(self.app.cfg, self.app.theme)
        self.app.enter_shelf([s.id for s in self.app.shelves].index(self.SID))
        self.app.t += 10
        self.choose(1)
        self.keys = [g.key for g in self.app.shelf.games]
        for _ in range(4):
            self.frame()

    def choose(self, i):
        self.app.state.positions[self.SID] = i
        self.app.cam = float(i)

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def still(self):
        m, self.app.star_peel = self.app.star_peel, None
        c = self.frame()
        self.app.star_peel = m
        return c

    def fav(self, on=True):
        if self.app.state.is_favorite(self.app.game.key) != on:
            self.app.toggle_favorite()
        self.app.fx.clear()


class StarTests(Base):
    def test_a_favourite_wears_it_also_beside_the_chosen_one(self):
        with mock.patch.object(star_sticker, "_blit", wraps=star_sticker._blit) as blit:
            self.frame()
            self.assertFalse(blit.called)
            self.fav()
            self.frame()
            self.assertEqual(blit.call_count, 1)
            size = blit.call_args[0][1].get_width()
            self.choose(0)
            self.frame()
            blit.reset_mock()
            self.frame()
            self.assertEqual(blit.call_count, 1)
            self.assertLess(blit.call_args[0][1].get_width(), size)

    def test_peeled_off_then_exactly_the_bare_cart(self):
        for lv, secs in (("full", 0.38), ("calm", 0.2)):
            self.app.cfg.motion = lv
            self.fav()
            with_star = self.frame()
            self.fav(False)
            self.assertFalse(self.app.state.is_favorite(self.app.game.key))      # at once
            m = self.app.star_peel
            self.assertEqual((m.level, m.seconds), (lv, secs))
            self.assertTrue(self.app.animating)
            seen = []
            for _ in range(6):
                seen.append(self.frame())
                self.clock += secs / 6.5
            self.assertEqual(len(set(seen)), 6)
            self.clock += 0.1
            bare = self.frame()
            self.assertIsNone(self.app.star_peel)
            self.assertEqual(bare, self.still())
            self.assertNotEqual(bare, with_star)
            self.assertFalse(star_sticker.running(self.app))

    def test_the_first_frame_still_has_the_whole_star(self):
        self.fav()
        self.fav(False)
        with mock.patch.object(star_sticker, "_blit", wraps=star_sticker._blit) as blit:
            self.frame()
        first = blit.call_args[0][1]
        size = first.get_height()
        self.assertEqual(pygame.image.tobytes(first.subsurface((0, 0, size, size)), "RGBA"), pygame.image.tobytes(star_sticker.picture(size), "RGBA"))

    def test_a_press_a_move_and_leaving_end_it(self):
        for act in (lambda: self.app.on_action("x"), lambda: self.choose(2), lambda: setattr(self.app, "mode", "home")):
            self.app.mode = "shelf"
            self.choose(1)
            self.fav()
            self.fav(False)
            self.frame()
            self.assertIsNotNone(self.app.star_peel)
            act()
            self.frame()
            self.assertFalse(star_sticker.running(self.app))
            self.assertIsNone(self.app.star_peel)

    def test_adding_keeps_the_hop_and_off_is_gone_at_once(self):
        self.app.toggle_favorite()
        self.assertIsNotNone(self.app.fx.get("hop", self.app.t))
        self.assertIsNone(self.app.star_peel)
        self.app.cfg.animations = False
        self.app.toggle_favorite()
        self.assertIsNone(self.app.star_peel)

    def test_taken_off_on_the_favorites_shelf(self):
        self.fav()
        i = next(i for i, s in enumerate(self.app.shelves) if s.id == "favorites")
        self.app.mode = "home"
        self.app.enter_shelf(i)
        self.app.t += 10
        self.frame()
        self.app.on_action("select")
        self.frame()                                                      # its shelf is gone with it

    def test_where_it_sits(self):
        self.fav()
        game = self.app.game
        fx, fy, fr = sticker_place.on_cart(self.app, game, False)
        self.assertLess(fx, 0.3)
        c = pygame.Surface((400, 300))
        star_sticker.draw(c, self.app, game, pygame.Rect(50, 40, 200, 160))
        box = pygame.mask.from_threshold(c, (0, 0, 0), (1, 1, 1, 255))
        box.invert()
        r = box.get_bounding_rects()[0]
        self.assertAlmostEqual(r.centerx, 50 + fx * 200, delta=3)
        self.assertAlmostEqual(r.centery, 40 + fy * 160, delta=3)
        self.assertLessEqual(r.w, round(2 * fr * 160) + 1)

    def test_pictures_are_made_once(self):
        self.fav()
        self.fav(False)
        for _ in range(2):
            self.clock = 1000.0
            self.app.star_peel = star_sticker.Peel(0.38, self.clock, key=self.app.game.key, level="full")
            for k in range(30):
                self.frame()
                self.clock += 0.0125
            n = len(star_sticker._cache)
        self.app.star_peel = star_sticker.Peel(0.38, self.clock, key=self.app.game.key, level="full")
        for k in range(30):
            self.frame()
            self.clock += 0.0125
        self.assertEqual(len(star_sticker._cache), n)


class DiscTests(StarTests):
    SID, EXT = "psx", "cue"


class UprightTests(StarTests):
    SIZE = (480, 900)


class OffTests(Base):
    MOVES = ()

    def test_a_build_without_it_draws_nothing(self):
        before = self.frame()
        self.app.state.favorites.append(self.app.game.key)
        with mock.patch.object(star_sticker, "_blit", side_effect=AssertionError):
            self.frame()
        self.app.state.favorites.clear()
        self.assertEqual(self.frame(), before)
        self.app.toggle_favorite()
        self.app.toggle_favorite()
        self.assertIsNone(self.app.star_peel)


if __name__ == "__main__":
    unittest.main()

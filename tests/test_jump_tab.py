"""#11: L2 / R2 follow the shelf's sort, and the tab (jump_tab.py)."""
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

from cartshelf import jump_tab, motion  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

NAMES = ["Alpha", "Apex", "Bravo", "Cargo", "Comet", "Delta", "9 Lives"]
YEARS = {"Alpha": 1998, "Apex": 1999, "Bravo": 1998, "Cargo": None, "Comet": 1999, "Delta": 2001, "9 Lives": None}


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("tab",)
    SIZE = (720, 480)
    SID, EXT = "gba", "gba"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, ext in ((self.SID, self.EXT), ("nes", "nes")):
            (base / "roms" / sid).mkdir(parents=True)
            for n in NAMES:
                (base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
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
        for g in (g for lib in self.app.library.values() for g in lib):
            g.year = YEARS[g.title]
        self.sort("az")
        for _ in range(4):
            self.frame()

    def sort(self, name, shelf=None):
        sid = shelf or self.SID
        self.app.cfg.shelf_sorts = {sid: name}
        self.app.build_shelves()
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
        self.app.t += 10
        self.at(0)

    def at(self, i):
        self.app.state.positions[self.app.shelf.id] = i
        self.app.cam = float(i)

    def titles(self):
        return [g.title for g in self.app.shelf.games]

    def walk(self, a, n):
        got = []
        for _ in range(n):
            self.app.on_action(a)
            got.append(self.app.game.title)
        return got

    def frame(self):
        self.app.toast = None
        self.app.cam = float(self.app.index)
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)


class JumpTests(Base):
    def test_a_to_z_as_before(self):
        self.assertEqual(self.titles(), ["9 Lives", "Alpha", "Apex", "Bravo", "Cargo", "Comet", "Delta"])
        self.assertEqual(self.walk("r2", 6), ["Alpha", "Bravo", "Cargo", "Delta", "9 Lives", "Alpha"])
        self.at(5)
        self.assertEqual(self.walk("l2", 4), ["Cargo", "Bravo", "Alpha", "9 Lives"])
        self.assertEqual(self.walk("l2", 1), ["Delta"])                     # round the ends

    def test_by_year(self):
        self.sort("year")
        self.assertEqual(self.titles()[:2], ["Alpha", "Bravo"])
        self.assertEqual(self.walk("r2", 4), ["Apex", "Delta", "9 Lives", "Alpha"])
        self.assertEqual(self.walk("l2", 2), ["9 Lives", "Delta"])
        self.assertEqual(self.app.jump_tab.label, ("text", "2001"))
        self.walk("r2", 1)
        self.assertEqual(self.app.jump_tab.label, ("text", "No year"))

    def test_favourites_first(self):
        for n in ("Delta", "Cargo"):
            self.app.state.favorites.append(next(g.key for g in self.app.library[self.SID] if g.title == n))
        self.sort("favorites")
        self.assertEqual(self.titles()[:3], ["Cargo", "Delta", "9 Lives"])
        self.assertEqual(self.walk("r2", 2), ["9 Lives", "Alpha"])
        self.assertEqual(self.walk("l2", 2), ["9 Lives", "Cargo"])
        self.assertEqual(self.app.jump_tab.label, ("star", ""))

    def test_by_cart_shape(self):
        self.sort("shape", "all")
        media = [g.system.media for g in self.app.shelf.games]
        first = media.index(next(m for m in media if m != media[0]))
        self.app.on_action("r2")
        self.assertEqual(self.app.index, first)
        self.assertEqual(self.app.jump_tab.label, ("shape", media[first]))
        self.app.on_action("l2")
        self.assertEqual(self.app.index, 0)

    def test_the_other_sorts_jump_by_letter_without_a_tab(self):
        for name in ("played", "most", "added"):
            self.sort(name)
            letters = [t[0] for t in self.titles()]
            want = next((j for j in range(1, len(letters)) if letters[j] != letters[0]), 0)
            self.app.on_action("r2")
            self.assertEqual(self.app.index, want, name)
            self.assertIsNone(self.app.jump_tab, name)

    def test_one_game_and_one_group(self):
        self.app.shelf.games = self.app.shelf.games[1:3]                    # Alpha, Apex: one letter
        self.at(1)
        self.app.on_action("r2")
        self.assertEqual((self.app.index, self.app.jump_tab), (0, None))
        self.app.shelf.games = self.app.shelf.games[:1]
        self.app.on_action("l2")
        self.app.on_action("r2")
        self.assertIsNone(self.app.jump_tab)


class TabTests(Base):
    def test_up_stays_goes_and_the_shelf_is_still_again(self):
        self.app.on_action("r2")
        self.assertEqual(self.app.jump_tab.label, ("text", "A"))
        self.assertTrue(self.app.animating)
        for _ in range(4):
            m, self.app.jump_tab = self.app.jump_tab, None
            bare = self.frame()
            self.app.jump_tab = m
        seen = []
        for _ in range(7):
            seen.append(self.frame())
            self.clock += 0.09
        self.assertEqual(seen[2], seen[3])                                  # it stands still meanwhile
        self.assertNotIn(bare, seen[1:6])
        self.clock += 0.1
        self.assertEqual(self.frame(), bare)
        self.assertIsNone(self.app.jump_tab)
        self.assertFalse(jump_tab.running(self.app))

    def test_again_it_stays_up_and_the_time_starts_again(self):
        self.app.on_action("r2")
        self.frame()
        self.clock += 0.4
        self.frame()
        self.app.on_action("r2")
        self.assertEqual(self.app.jump_tab.label, ("text", "B"))
        self.assertEqual(jump_tab.rise(self.clock - self.app.jump_tab.start), 1.0)
        self.clock += 0.2
        self.frame()
        self.assertIsNotNone(self.app.jump_tab)
        self.clock += 0.3
        self.frame()
        self.assertIsNone(self.app.jump_tab)

    def test_any_other_press_or_game_ends_it(self):
        for act in (lambda: self.app.on_action("right"), lambda: self.app.on_action("x"), lambda: self.at(5),
                    lambda: setattr(self.app, "mode", "home")):
            self.sort("az")
            self.app.on_action("r2")
            self.frame()
            self.assertIsNotNone(self.app.jump_tab)
            act()
            self.assertFalse(jump_tab.running(self.app))

    def test_off_and_calm(self):
        self.app.cfg.motion = "calm"
        self.app.on_action("r2")
        self.assertIsNotNone(self.app.jump_tab)
        self.app.cfg.animations = False
        self.app.on_action("r2")
        self.assertIsNone(self.app.jump_tab)

    def test_it_is_behind_the_cart_and_above_it(self):
        self.app.on_action("r2")
        self.frame()
        self.clock += 0.3
        self.frame()
        c = self.app.canvas
        xs = [x for x in range(c.get_width()) if c.get_at((x, c.get_height() // 2))[:3] == jump_tab.YELLOW]
        ys = [y for y in range(c.get_height()) if c.get_at((c.get_width() // 2 - 24, y))[:3] == jump_tab.YELLOW]
        self.assertEqual(xs, [])
        self.assertTrue(ys)
        self.assertLessEqual(max(ys) - min(ys), jump_tab.TALL + jump_tab.BEHIND)

    def test_rise(self):
        self.assertAlmostEqual(jump_tab.rise(0.0), 0.0)
        self.assertGreater(max(jump_tab.rise(k / 100) for k in range(15)), 1.0)
        self.assertLess(max(jump_tab.rise(k / 100) for k in range(15)), 1.15)
        self.assertEqual([jump_tab.rise(a) for a in (0.15, 0.3, 0.45)], [1.0] * 3)
        self.assertAlmostEqual(jump_tab.rise(0.6), 0.0)

    def test_pictures(self):
        for label in (("text", "L"), ("text", "No year"), ("text", "1998"), ("text", ""), ("star", ""), ("shape", "nes"), ("shape", "disc"),
                      ("shape", "port")):
            p = jump_tab.picture(label)
            self.assertIs(jump_tab.picture(label), p)
            self.assertEqual(p.get_height(), jump_tab.TALL + jump_tab.BEHIND)
        s = jump_tab.silhouette("gba", 40)
        self.assertEqual(s.get_at((s.get_width() // 2, 22)).a, 0)           # the label is cut out
        self.assertGreater(s.get_at((s.get_width() // 2, 4)).a, 200)


class UprightTests(TabTests):
    SIZE = (480, 900)

    def test_it_is_behind_the_cart_and_above_it(self):
        self.app.on_action("r2")
        self.frame()
        self.clock += 0.3
        self.frame()
        c = self.app.canvas
        self.assertTrue([y for y in range(c.get_height()) if c.get_at((c.get_width() // 2 - 24, y))[:3] == jump_tab.YELLOW])


class DiscTests(TabTests):
    SID, EXT = "psx", "cue"


class OffTests(Base):
    MOVES = ()

    def test_the_jump_still_follows_the_sort(self):
        self.sort("year")
        self.assertEqual(self.walk("r2", 1), ["Apex"])
        self.assertIsNone(self.app.jump_tab)


if __name__ == "__main__":
    unittest.main()

"""#10: the carts hop to a new sort's places (sort_shuffle.py)."""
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

from cartshelf import motion, sort_shuffle, sorting  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

NAMES = ["Alpha", "Bravo", "Cargo", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet"]


def sort_before(name):
    return next(s for s in sorting.NAMES if sorting.next_sort(s, False) == name)


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    SID, EXT = "gba", "gba"
    SIZE = (720, 480)
    MOVES = ("sort",)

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
        self.app.enter_shelf([s.id for s in self.app.shelves].index(self.SID))
        self.app.t += 10
        key = {n: next(g.key for g in self.app.shelf.games if g.title == n) for n in NAMES}
        self.app.state.favorites.extend(key[n] for n in ("Echo", "Cargo"))      # A-Z -> ... -> Favourites first
        self.app.cfg.shelf_sorts = {self.SID: "played"}
        self.app.build_shelves()
        self.app.state.positions[self.SID] = [g.title for g in self.app.shelf.games].index("Delta")
        self.app.cam = float(self.app.index)
        for _ in range(4):
            self.frame()

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def still(self):
        m, self.app.shuffle = self.app.shuffle, None
        c = self.frame()
        self.app.shuffle = m
        return c

    def rest(self):
        self.still()
        return self.app.renderer.shelf_places[1]

    def sort(self):
        """From A-Z to Favourites first: Delta's neighbours change."""
        self.app.cfg.shelf_sorts = {self.SID: sort_before("favorites")}
        key = self.app.game.key
        self.app.build_shelves()
        self.app.state.positions[self.SID] = [g.key for g in self.app.shelf.games].index(key)
        self.app.cam = float(self.app.index)
        self.app.shuffle = None
        self.frame()
        self.app.cycle_sort()
        self.assertIsNotNone(self.app.shuffle)
        return self.app.shuffle


class ShelfTests(Base):
    def test_from_the_old_places_to_exactly_the_new_shelf(self):
        for lv, secs in (("full", 0.36), ("calm", 0.12)):
            self.app.cfg.motion = lv
            self.frame()
            m = self.sort()
            self.assertEqual((m.level, m.seconds, m.sel), (lv, secs, self.app.game.key))
            self.assertTrue(self.app.animating)
            first = self.frame()
            seen = {first}
            for _ in range(4):
                self.clock += secs / 5
                seen.add(self.frame())
            self.assertEqual(len(seen), 5)
            self.clock += secs / 4
            done = self.frame()
            self.assertIsNone(self.app.shuffle)
            self.assertEqual(done, self.still())
            self.assertFalse(self.app.animating)

    def test_the_others_stay_dim_and_the_first_frame_is_the_old_shelf(self):
        before = self.rest()
        self.sort()
        from cartshelf import shelf_fx
        drawn = []
        with mock.patch.object(shelf_fx, "_draw_item", lambda r, c, g, kind, st, floor: drawn.append((g.key, st))):
            self.frame()
        for key, st in drawn:                # (the upright look draws its own)
            self.assertEqual(st["dim"], key != self.app.game.key)
            if key in before:
                self.assertAlmostEqual(st["h"], before[key][2], places=3)
                self.assertEqual(st["angle"], 0.0)

    def test_the_chosen_game_stays_and_title_changes_at_once(self):
        title = self.app.game.title
        self.sort()
        self.assertEqual(self.app.game.title, title)
        self.assertTrue(self.app.toast[0].startswith("Sort: "))

    def test_any_press_and_leaving_end_it(self):
        self.sort()
        self.frame()
        self.app.on_action("x")
        self.assertIsNone(self.app.shuffle)
        self.sort()
        self.app.mode = "home"
        self.frame()
        self.app.mode = "shelf"
        self.assertIsNone(sort_shuffle.moving(self.app))

    def test_again_meanwhile_starts_from_the_last_orders_places(self):
        self.sort()
        self.frame()
        self.clock += 0.1
        self.frame()
        rest = {k: v[:3] for k, v in self.app.renderer.shelf_places[1].items()}
        for k, (x, lift, h) in rest.items():             # resting places, not where the hop has got to
            self.assertEqual((x, lift, h), {k: v[:3] for k, v in self.rest().items()}[k])
        old = list(self.app.shelf.games)
        again = sort_shuffle.start(self.app, old[::-1], self.app.game.key)
        self.assertEqual(again.places, rest)

    def test_not_for_a_filter_the_same_order_or_off(self):
        self.assertIsNone(sort_shuffle.start(self.app, list(self.app.shelf.games), self.app.game.key))
        games = list(self.app.shelf.games)
        self.assertIsNone(sort_shuffle.start(self.app, games[::-1], "another"))
        self.app.cfg.animations = False
        self.assertIsNone(sort_shuffle.start(self.app, games[::-1], self.app.game.key))

    def test_an_empty_shelf_search_and_a_lone_game(self):
        self.app.shelf.games = self.app.shelf.games[:1]
        self.app.state.positions[self.SID] = 0
        self.frame()
        self.app.cycle_sort()
        self.frame()


class DiscTests(ShelfTests):
    SID, EXT = "psx", "cue"


class UprightTests(ShelfTests):
    SIZE = (480, 900)


class OffTests(Base):
    MOVES = ()

    def test_nothing_is_noted_or_moved(self):
        self.assertFalse(hasattr(self.app.renderer, "shelf_places"))
        for _ in range(7):
            self.app.cycle_sort()
            self.assertIsNone(self.app.shuffle)


class PlanTests(unittest.TestCase):
    def make(self, t, lite=False):
        places = {"a": (-200, 0, 60), "sel": (0, 16, 100), "b": (200, 0, 60), "c": (340, 0, 60)}
        m = sort_shuffle.Shuffle(0.36, 0.0, start=0.0, sel="sel", places=places, tall=100.0, lite=lite,
                                 before={"a": -1, "sel": 0, "b": 1, "c": 2, "new": 5}, after={"a": 2, "sel": 0, "b": -4, "c": 1, "new": -1})
        targets = {"new": (-200, 0, 60), "sel": (0, 16, 100), "c": (200, 0, 60), "a": (340, 0, 80)}
        with mock.patch.object(motion, "now", lambda: t):
            return {k: v for k, v in sort_shuffle.plan(m, targets, 500)}, [k for k, _ in sort_shuffle.plan(m, targets, 500)]

    def test_ends(self):
        at, _ = self.make(0.0)
        self.assertEqual((at["a"]["x"], at["c"]["x"], at["new"]["x"], at["b"]["x"]), (-200, 340, 500, 200))
        at, _ = self.make(0.36)
        self.assertEqual((at["a"]["x"], at["c"]["x"], at["new"]["x"]), (340, 200, -200))
        self.assertEqual(at["b"]["x"], -500)                         # out on its side of the new order
        self.assertEqual(at["a"]["h"], 80)
        for v in at.values():
            self.assertAlmostEqual(v["lift"], 16 if v.get("chosen") else 0, places=3)

    def test_over_the_middle_in_front_and_higher(self):
        at, order = self.make(0.18)
        self.assertTrue(at["a"]["front"])
        self.assertFalse(at["c"]["front"])
        self.assertGreater(order.index("a"), order.index("sel"))
        self.assertLess(order.index("c"), order.index("sel"))
        self.assertGreater(at["a"]["lift"], 2 * at["c"]["lift"])
        self.assertGreater(at["c"]["lift"], 0)
        self.assertGreater(at["sel"]["lift"], 16)
        self.assertEqual(at["sel"]["x"], 0)

    def test_one_after_another_and_the_sps_sizes_swap(self):
        at, _ = self.make(0.06)
        went = {"b": abs(at["b"]["x"] - 200) / 700, "new": abs(at["new"]["x"] - 500) / 700, "c": abs(at["c"]["x"] - 340) / 140,
                "a": abs(at["a"]["x"] + 200) / 540}
        self.assertEqual(sorted(went, key=went.get, reverse=True), ["b", "new", "c", "a"])     # left to right, each later
        self.assertEqual(len(set(went.values())), 4)
        self.assertTrue(60 < self.make(0.2)[0]["a"]["h"] < 80)
        self.assertIn(self.make(0.2, lite=True)[0]["a"]["h"], (60, 80))


if __name__ == "__main__":
    unittest.main()

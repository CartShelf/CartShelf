"""#15: into the bin (bin_drop.py)."""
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

from cartshelf import bin_drop, motion, romdelete, trash_pages  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("bin",)
    SIZE = (720, 480)
    BUILD = "pc"
    NAMES = ("Alpha", "Bravo", "Cargo", "Delta")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "nes").mkdir(parents=True)
        (base / "roms" / "nes" / "Other.nes").write_bytes(b"x")
        for n in self.NAMES:
            (base / "roms" / "gba" / f"{n}.gba").write_bytes(b"x")
        self.clock = 1000.0
        for target, name, value in ((motion, "MOVES", {"lite": self.MOVES, "pc": self.MOVES, "android": ()}),
                                    (motion, "now", lambda: self.clock), (motion, "build", lambda cfg: self.BUILD)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        a.cfg.motion = "full"
        if self.SIZE != (720, 480):
            a.canvas = pygame.Surface(self.SIZE)
            a.cfg.width, a.cfg.height = self.SIZE
            a.renderer = type(a.renderer)(a.cfg, a.theme)
        a.enter_shelf([s.id for s in a.shelves].index("gba"))
        a.t += 10
        a.fx.clear()
        for g in a.all_games():
            a.renderer.art._base(g)
        a.renderer.art.scaled.clear()
        self.choose(1)

    def choose(self, i):
        self.app.state.positions["gba"] = i
        self.app.cam = float(i)
        self.shelf = self.settled()

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def settled(self):
        same, last = 0, None
        for _ in range(200):
            got = self.frame()
            same = same + 1 if got == last else 0
            last = got
            if same == 12:
                break
            time.sleep(0.004)
        return last

    def move(self):
        """What the confirm page does, the file work aside (nothing is moved)."""
        m, game = None, self.app.game
        plan = mock.Mock(files=[], left=[], size=1)
        with mock.patch.object(romdelete, "recycle"), mock.patch.object(romdelete, "to_trash"), \
                mock.patch.object(trash_pages, "show") as show:
            trash_pages._confirm_move(self.app, game, plan)
            page = show.call_args[0][1]
            page.do()
        return game

    def film(self, n=10):
        m, seen = self.app.bin_drop, []
        for _ in range(n):
            seen.append(self.frame())
            self.assertIs(self.app.bin_drop, m)
            self.clock += m.seconds / n
        self.clock += 0.01
        return seen

    def places(self):
        with mock.patch.object(bin_drop, "shift", wraps=bin_drop.shift) as s:
            self.frame()
        return {c.args[1]: bin_drop.shift(self.app, c.args[1]) for c in s.call_args_list}


class AheadTests(Base):
    """Its pictures are made while the button is held: one a frame, and the same ones."""
    BUILD = "lite"

    def setUp(self):
        super().setUp()
        for d in (bin_drop._cache, bin_drop._ready, bin_drop._made):
            d.clear()
            self.addCleanup(d.clear)

    def test_everything_is_there_when_it_starts(self):
        game = self.app.game
        n = 0
        while "sizes" not in bin_drop._ready:
            before = (len(bin_drop._made), len(bin_drop._ready))
            bin_drop.ahead(self.app, game)
            self.assertEqual(sum((len(bin_drop._made), len(bin_drop._ready))) - sum(before), 1)
            n += 1
            self.assertLess(n, 20)
        kept = set(bin_drop._cache)
        self.move()
        m = self.app.bin_drop
        self.assertEqual(len(m.sizes), 3)
        self.assertIs(m.sizes[0], m.cart)
        self.assertEqual([pixels(x) for x in m.sizes], [pixels(x) for x in bin_drop._sizes(m.cart)])
        self.film()
        self.assertEqual(set(bin_drop._cache), kept)

    def test_another_game_doesnt_get_them(self):
        while "sizes" not in bin_drop._ready:
            bin_drop.ahead(self.app, self.app.game)
        self.choose(2)
        self.move()
        self.assertIsNone(self.app.bin_drop.sizes)
        self.film()

    def test_the_page_asks_for_it_while_held_only(self):
        page = trash_pages.Confirm("t", "r", lambda: "x", "b")
        page.ahead = mock.Mock()
        self.app.input.is_down = lambda a: True
        page.sel = 1
        page.update(self.app, 10.0)
        self.assertFalse(page.ahead.called)
        page.since = 10.0
        page.update(self.app, 10.01)
        self.assertEqual(page.ahead.call_count, 1)
        self.app.cfg.motion = "calm"
        bin_drop.ahead(self.app, self.app.game)
        self.assertEqual((len(bin_drop._made), len(bin_drop._ready)), (0, 0))


class BinTests(Base):
    def test_it_plays_and_ends_as_the_shelf_without_the_game(self):
        self.move()
        self.assertEqual(self.app.game.title, "Cargo")
        self.assertTrue(self.app.animating)
        seen = self.film()
        self.assertEqual(len(set(seen)), 10)
        last = self.frame()
        self.assertIsNone(self.app.bin_drop)
        self.assertEqual(last, self.settled())

    def test_the_games_after_it_close_the_gap(self):
        self.move()
        self.frame()
        self.assertEqual([self.places()[i] for i in (0, 1, 2)], [0.0, 1.0, 1.0])
        self.clock += 0.70 * 0.78
        at = self.places()
        self.assertEqual(at[0], 0.0)
        self.assertAlmostEqual(at[1], 0.5, delta=0.1)
        self.clock += 0.70 * 0.18
        self.assertAlmostEqual(self.places()[1], 0.0, delta=0.01)

    def test_the_last_of_a_row_is_followed_by_the_one_before(self):
        self.choose(3)
        self.move()
        self.assertEqual(self.app.game.title, "Cargo")
        self.frame()
        self.assertEqual((self.app.bin_drop.side, self.places()[2], self.places()[1]), (-1, -1.0, -1.0))
        self.film()

    def test_the_cart_is_in_the_middle_at_first(self):
        self.move()
        a = self.frame()
        w, h = self.SIZE
        x, y = (round(v) for v in self.app.bin_drop.at)
        self.assertEqual(x, w // 2)
        half = min(w, h) // 12
        # (the middle sample sits below the stand-in label's title text: a glyph can land a pixel apart at the drop's own size)
        for dx, dy in ((-half, 0), (0, half), (half, 0)):
            i = ((y + dy) * w + x + dx) * 3
            got, want = a[i:i + 3], self.shelf[i:i + 3]
            self.assertLess(max(abs(p - q) for p, q in zip(got, want)), 60)

    def test_the_bin_is_at_the_bottom_in_front(self):
        self.move()
        self.frame()
        self.clock += 0.70 * 0.60
        self.frame()
        w, h = self.SIZE
        at = bin_drop._bin_at(self.app.canvas, 0.6)
        x = at[0] + bin_drop.can().get_width() // 8
        got = self.app.canvas.get_at((x + 2, at[1] + 10))[:3]
        self.assertLess(max(abs(a - b) for a, b in zip(got, bin_drop.STEEL)), 8)
        self.assertLess(at[1], h)

    def test_calm_fades(self):
        self.app.cfg.motion = "calm"
        self.move()
        self.assertEqual(self.app.bin_drop.seconds, 0.20)
        with mock.patch.object(bin_drop, "_paint", side_effect=AssertionError):
            seen = self.film(5)
        self.assertEqual(len(set(seen)), 5)

    def test_off(self):
        self.app.cfg.animations = False
        self.move()
        self.assertIsNone(self.app.bin_drop)

    def test_any_press_ends_it(self):
        self.move()
        self.frame()
        self.app.on_action("right")
        self.assertIsNone(self.app.bin_drop)

    def test_a_page_over_it_ends_it(self):
        self.move()
        self.frame()
        self.app.menu = mock.Mock()
        self.assertFalse(bin_drop.running(self.app))
        self.app.menu = None

    def test_a_refused_move_plays_nothing(self):
        plan = mock.Mock(files=[], left=[], size=1)
        with mock.patch.object(romdelete, "recycle", side_effect=romdelete.Refused("no")), \
                mock.patch.object(romdelete, "to_trash", side_effect=romdelete.Refused("no")), \
                mock.patch.object(trash_pages, "show") as show:
            trash_pages._confirm_move(self.app, self.app.game, plan)
            with self.assertRaises(romdelete.Refused):
                show.call_args[0][1].do()
        self.assertIsNone(self.app.bin_drop)
        self.assertEqual(len(self.app.shelf.games), 4)

    def test_it_comes_after_the_file_work(self):
        order = []
        with mock.patch.object(romdelete, "recycle", side_effect=lambda p: order.append("files")), \
                mock.patch.object(romdelete, "to_trash", side_effect=lambda *a: order.append("files")), \
                mock.patch.object(bin_drop, "before", side_effect=lambda *a: order.append("bin")), \
                mock.patch.object(trash_pages, "show") as show:
            trash_pages._confirm_move(self.app, self.app.game, mock.Mock(files=[], left=[], size=1))
            show.call_args[0][1].do()
        self.assertEqual(order, ["files", "bin"])

    def test_a_game_that_isnt_in_view(self):
        self.assertIsNone(bin_drop.before(self.app, self.app.shelf.games[0]))
        self.app.mode = "home"
        self.assertIsNone(bin_drop.before(self.app, self.app.library["gba"][0]))


class WideTests(BinTests):
    SIZE = (852, 480)


class UprightTests(BinTests):
    SIZE = (480, 900)


class SpTests(BinTests):
    BUILD = "lite"

    def test_three_sizes_and_no_turning(self):
        self.move()
        with mock.patch("pygame.transform.rotozoom", wraps=pygame.transform.rotozoom) as turn:
            self.film(12)
        cart = self.app.bin_drop.cart if self.app.bin_drop else None
        self.assertFalse([c for c in turn.call_args_list if c.args[0] is cart])


class OnlyGameTests(Base):
    NAMES = ("Alpha",)

    def test_the_bin_alone_over_the_systems_page(self):
        self.move()
        self.assertEqual(self.app.mode, "home")
        m = self.app.bin_drop
        self.assertEqual((m.shelf, m.cart), ("", None))
        seen = self.film()
        self.assertGreaterEqual(len(set(seen)), 4)
        self.frame()
        self.assertIsNone(self.app.bin_drop)

    def choose(self, i):
        self.app.state.positions["gba"] = 0
        self.app.cam = 0.0
        self.shelf = self.settled()


class OffTests(Base):
    MOVES = ()

    def test_none(self):
        self.move()
        self.assertIsNone(self.app.bin_drop)
        self.assertEqual(bin_drop.shift(self.app, 0), 0.0)


if __name__ == "__main__":
    unittest.main()

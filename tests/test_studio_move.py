"""#22: off the shelf, onto the desk (studio_move.py)."""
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

from cartshelf import motion, pointer, studio_move  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("desk",)
    SIZE = (720, 480)
    SID, EXT = "gba", "gba"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / self.SID).mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo", "Delta"):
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
        self.app.state.positions[self.SID] = 1
        self.app.cam = 1.0
        for g in self.app.shelf.games:
            self.app.renderer.art._base(g)
        self.app.renderer.art.scaled.clear()
        self.shelf = self.settled()

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def settled(self):
        """The shelf once its labels are there (the Cart Editor's game is drawn anew after it closes)."""
        same, last = 0, None
        for _ in range(200):
            got = self.frame()
            same = same + 1 if got == last else 0
            last = got
            if same == 12:
                break
            time.sleep(0.005)
        return last

    def still(self):
        m, self.app.studio_move = self.app.studio_move, None
        got = self.frame()
        self.app.studio_move = m
        return got

    def film(self, n=6):
        m, seen = self.app.studio_move, []
        for _ in range(n):
            seen.append(self.frame())
            self.assertIs(self.app.studio_move, m)
            self.clock += m.seconds / n
        self.clock += 0.01
        return seen


class MoveTests(Base):
    def test_there_and_back(self):
        for level, secs in (("full", 0.30), ("calm", 0.15)):
            self.app.cfg.motion = level
            self.app.on_action("y")
            self.assertEqual(self.app.studio_move.seconds, secs)
            self.assertTrue(self.app.animating)
            seen = self.film()
            self.assertEqual(len(set(seen)), 6)
            editor = self.frame()
            self.assertIsNone(self.app.studio_move)
            self.assertEqual(editor, self.still())
            self.app.on_action("b")
            self.assertIsNone(self.app.studio)
            seen = self.film()
            self.assertEqual(len(set(seen)), 6)
            last = self.settled()
            self.assertIsNone(self.app.studio_move)
            self.assertEqual(last, self.shelf)

    def test_calm_starts_as_the_shelf_and_the_back_as_the_editor(self):
        self.app.cfg.motion = "calm"
        self.app.on_action("y")
        self.assertEqual(self.frame(), self.shelf)
        editor = self.still()
        self.clock += 1
        self.frame()
        self.app.on_action("b")
        self.assertEqual(self.frame(), editor)

    def test_a_press_ends_it_and_works(self):
        self.app.on_action("y")
        self.frame()
        self.app.on_action("right")
        self.assertIsNone(self.app.studio_move)
        self.assertEqual(self.app.studio.sel, 1)
        self.app.on_action("b")
        self.frame()
        self.app.on_action("right")
        self.assertIsNone(self.app.studio_move)
        self.assertEqual(self.app.index, 2)

    def test_back_at_once_while_it_opens(self):
        self.app.on_action("y")
        self.frame()
        self.app.on_action("b")
        self.assertIsNone(self.app.studio)
        self.assertEqual(self.app.studio_move.way, -1)
        self.film()
        self.assertEqual(self.settled(), self.shelf)

    def test_other_ways_in_and_out_have_none(self):
        self.app.open_studio()
        self.assertIsNone(self.app.studio_move)
        self.app.close_studio()
        self.app.on_action("y")
        self.app.studio.page = "shape"
        self.assertFalse(studio_move.running(self.app))
        self.app.close_studio()
        self.app.on_action("y")
        self.app.close_studio()                                      # a remote launch
        self.assertFalse(studio_move.running(self.app))

    def test_the_neighbours_step_aside_and_the_cart_travels(self):
        self.app.on_action("y")
        self.frame()
        with mock.patch.object(studio_move, "item", wraps=studio_move.item) as item:
            at = []
            for _ in range(3):
                item.reset_mock()
                self.frame()
                at.append({c.args[2].title: c.args[3]["x"] for c in item.call_args_list})
                self.clock += 0.1
        self.assertGreater(at[0]["Alpha"], at[1]["Alpha"])
        self.assertLess(at[1]["Cargo"], at[2]["Cargo"])
        self.assertEqual(at[0]["Bravo"], at[2]["Bravo"])

    def test_off(self):
        self.app.cfg.animations = False
        self.app.on_action("y")
        self.assertIsNone(self.app.studio_move)
        self.app.on_action("b")
        self.assertIsNone(self.app.studio_move)

    def test_a_tap_meanwhile_is_the_editors(self):
        with mock.patch.object(pointer, "ACTIVE", [True]):
            self.addCleanup(pointer._hits.clear)
            self.addCleanup(pointer._shown.clear)
            self.app.on_action("y")
            for _ in range(3):
                self.frame()
                self.clock += 0.02
            kinds = {k for _, k, _ in pointer._hits}
            self.assertNotIn("item", kinds)
            self.assertIn("pick", kinds)

    def test_the_editors_changes_are_on_the_way_back(self):
        self.app.on_action("y")
        self.clock += 1
        self.frame()
        self.app.theme.cart_games[self.app.game.key] = {"colour": "#c8352e"}
        self.app.renderer.art.forget(self.app.game.key)
        want = pixels(self.app.renderer.art._base(self.app.game))
        self.app.on_action("b")
        self.assertEqual(pixels(self.app.studio_move.cart), want)


class WideTests(MoveTests):
    SIZE = (852, 480)


class DiscTests(MoveTests):
    SID, EXT = "psx", "cue"


class UprightTests(Base):
    SIZE = (480, 900)

    def test_it_crossfades(self):
        self.app.on_action("y")
        self.assertEqual(self.frame(), self.shelf)
        self.assertIsNone(self.app.studio_move.desk)
        self.assertEqual(len(set(self.film())), 6)


class OffTests(Base):
    MOVES = ()

    def test_none(self):
        self.app.on_action("y")
        self.assertIsNone(self.app.studio_move)
        self.app.on_action("b")
        self.assertIsNone(self.app.studio_move)
        self.assertEqual(self.frame(), self.shelf)


if __name__ == "__main__":
    unittest.main()

"""#19: A opens an empty system's shelf (empty_shelf.py), off until the owner has seen the real render (empty_shelf.ON)."""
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

from cartshelf import empty_shelf, motion, pointer  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

BUTTONS = ("left", "right", "a", "x", "y", "select", "r", "l2", "r2")


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    ON = ("lite", "pc", "android")
    PROFILE = ""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for sid in ("nes", "snes"):
            (self.base / "roms" / sid).mkdir(parents=True)
            (self.base / "roms" / sid / f"Cart.{'sfc' if sid == 'snes' else sid}").write_bytes(b"x")
        for obj, name, value in ((empty_shelf, "ON", self.ON), (motion, "MOVES", {"lite": (), "pc": ("empty",), "android": ()}),
                                 (motion, "now", lambda: self.clock)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.clock = 1000.0
        kw = {"profile": self.PROFILE} if self.PROFILE else {}
        cfg = load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, scale=1, **kw)
        cfg.show_empty_systems = True
        self.app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)

    def open(self, sid="gba"):
        self.app.mode = "home"
        self.app.home_i = [s.id for s in self.app.shelves].index(sid)
        self.app.on_action("a")
        return self.app.shelf

    def frame(self):
        self.app.renderer.draw(self.app.canvas, self.app)
        return self.app.canvas.copy()


class SpTests(Base):
    def test_a_opens_it_and_back(self):
        self.assertEqual(self.open().id, "gba")
        self.assertEqual(self.app.mode, "shelf")
        self.assertIsNone(self.app.toast)
        self.frame()
        self.app.on_action("b")
        self.assertEqual((self.app.mode, self.app.shelf.id), ("home", "gba"))

    def test_every_button_is_safe_and_the_picture_is_still(self):
        self.open()
        self.app.t += 5                                  # the shelf's name has faded
        first = pixels(self.frame())
        for a in BUTTONS:
            self.app.on_action(a)
            self.assertEqual((self.app.mode, self.app.menu, self.app.studio, self.app.pending), ("shelf", None, None, None), a)
            self.app.update(1 / 60, 0)
            self.frame()
        self.app.toast = None
        self.assertIsNone(self.app.empty_move)           # the SP: no motion
        self.assertEqual(pixels(self.frame()), first)

    def test_the_sp_has_nothing_to_press(self):
        self.open()
        self.assertFalse(empty_shelf.can_add(self.app))
        self.assertNotIn(empty_shelf.ADD, empty_shelf.hints(self.app))
        self.assertIsNone(self.app.menu)

    def test_start_search_and_up_down(self):
        self.open()
        self.app.open_menu()
        self.assertNotIn("This game", [i.label for i in self.app.menu.items])
        self.frame()
        self.app.menu = None
        self.app.on_action("up")                         # to a shelf with games; empty ones are skipped
        self.assertTrue(self.app.shelf.games)
        self.open()
        self.app.on_action("l")
        self.assertIsNotNone(self.app.search)

    def test_only_with_show_empty_systems_and_nothing_at_all(self):
        self.app.cfg.show_empty_systems = False
        i = [s.id for s in self.app.shelves].index("gba")
        self.app.enter_shelf(i)
        self.assertEqual((self.app.mode, self.app.toast[0]), ("home", "No games here yet"))
        self.app.cfg.show_empty_systems = True
        shelf = self.app.shelves[i]
        self.app.library["gba"] = [object()]             # games, but all of them hidden
        self.assertFalse(empty_shelf.shows(self.app, shelf))
        self.app.library["gba"] = []
        self.assertTrue(empty_shelf.shows(self.app, shelf))

    def test_a_game_arrives(self):
        self.open()
        (self.base / "roms" / "gba").mkdir()
        (self.base / "roms" / "gba" / "New.gba").write_bytes(b"x")
        self.app.rescan()
        self.frame()
        self.assertEqual((self.app.mode, self.app.shelf.id, self.app.game.title), ("shelf", "gba", "New"))

    def test_every_system_draws_with_bars_and_sizes(self):
        for bar in ("off", "all", "carts"):
            self.app.theme.bar_mode = bar
            for s in [s for s in self.app.shelves if not s.games]:
                self.open(s.id)
                self.frame()
                self.assertEqual(self.app.shelf.id, s.id)
        self.app.cfg.games_zoom = "huge"
        self.open()
        self.frame()

    def test_outlines_stand_on_the_plank_inside_the_screen(self):
        c = pygame.Surface((720, 480))
        for s in self.app.shelves:
            if s.system is not None and not s.games:
                rect = empty_shelf.outlines(c, s.system.media, 360, 329, 220, 432)
                self.assertEqual(rect.bottom, 329)
                self.assertLessEqual(rect.w, 433)
                self.assertLessEqual(empty_shelf.outlines(c, s.system.media, 360, 329, 220, 100).w, 101)


class OffTests(Base):
    ON = ()

    def test_off_it_is_as_before(self):
        self.open()
        self.assertEqual((self.app.mode, self.app.toast[0]), ("home", "No games here yet"))


class HiddenByDefaultTests(unittest.TestCase):
    """Owner, 2026-11-23: empty systems stay hidden by default; the plus page only where they are shown."""

    def test_a_first_start_shows_none_on_every_build(self):
        from cartshelf import first_run
        for profile in ("rg34xx-sp", "pc"):
            with tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / "roms" / "nes").mkdir(parents=True)
                (Path(tmp) / "roms" / "nes" / "A.nes").write_bytes(b"x")
                (Path(tmp) / "roms" / "gba").mkdir()
                cfg = load_config(str(Path(tmp) / "roms"), str(Path(tmp) / "data"), dry_run=True, windowed=True, profile=profile)
                first_run.apply(cfg)                     # what a new install gets
                self.assertFalse(cfg.show_empty_systems, profile)
                app = App(cfg, headless=True)
                try:
                    self.assertNotIn("gba", [s.id for s in app.shelves], profile)
                    for s in app.shelves:
                        self.assertFalse(empty_shelf.shows(app, s), (profile, s.id))
                finally:
                    pygame.quit()


class RealSwitchTests(unittest.TestCase):
    def test_on_everywhere_still_on_the_sp(self):
        self.assertEqual(empty_shelf.ON, ("lite", "pc", "android"))
        self.assertNotIn("empty", motion.MOVES["lite"])


class PcTests(Base):
    PROFILE = "pc"

    def setUp(self):
        super().setUp()
        self.app.cfg.motion = "full"

    def test_the_plus_draws_itself_once(self):
        self.open()
        self.app.t += 5
        self.assertTrue(self.app._small_motion)
        seen = [pixels(self.frame())]
        for _ in range(3):
            self.clock += 0.12
            seen.append(pixels(self.frame()))
        self.assertEqual(len(set(seen)), 4)
        self.clock += 0.1
        done = pixels(self.frame())
        self.assertIsNone(self.app.empty_move)
        self.assertFalse(self.app._small_motion)
        self.clock += 5
        self.assertEqual(pixels(self.frame()), done)
        self.app.on_action("b")
        self.open()
        self.assertIsNotNone(self.app.empty_move)        # opened again: again
        self.app.cfg.motion = "calm"
        self.open()
        self.assertEqual(self.app.empty_move.seconds, empty_shelf.CALM)
        self.app.cfg.animations = False
        self.open()
        self.assertIsNone(self.app.empty_move)

    def test_across_first_then_down(self):
        rect = pygame.Rect(0, 0, 100, 100)
        m = motion.Timed(empty_shelf.SECONDS, self.clock, start=self.clock - 0.16)
        c = pygame.Surface((100, 100))
        empty_shelf.plus(c, rect, m, "full")
        self.assertEqual(c.get_at((40, 50))[:3], empty_shelf.CREAM)
        self.assertEqual(c.get_at((50, 40))[:3], (0, 0, 0))

    def test_pressing_opens_the_rom_folder_page_not_in_a_kiosk(self):
        self.open()
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        self.frame()
        self.assertIn("a", [a for _, kind, a in pointer._hits if kind == "action"])
        with mock.patch("cartshelf.rom_setup.search", return_value=[]):
            self.app.on_action("a")
        self.assertEqual(self.app.menu.title, "ROM folder")
        self.app.on_action("b")
        self.assertEqual((self.app.menu, self.app.mode, self.app.shelf.id), (None, "shelf", "gba"))
        self.app.kiosk.enabled = True
        self.assertNotIn(empty_shelf.ADD, empty_shelf.hints(self.app))
        self.app.on_action("a")
        self.assertIsNone(self.app.menu)

    def test_store_shelves_and_own_folders_keep_the_message(self):
        for s in self.app.shelves:
            if s.system is None or not s.system.extensions:
                self.assertFalse(empty_shelf.shows(self.app, s), s.id)


if __name__ == "__main__":
    unittest.main()

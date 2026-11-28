"""#17: the time just played pops in and the total counts up (time_chip.py)."""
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

from cartshelf import motion, time_chip  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    SIZE = (720, 480)
    MOVES = ("time",)
    BAR = "off"
    HINTS = True

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo"):
            (base / "roms" / "gba" / f"{n}.gba").write_bytes(b"x")
        self.clock = 1000.0
        for name, value in (("MOVES", {"lite": self.MOVES, "pc": (), "android": ()}), ("now", lambda: self.clock)):
            p = mock.patch.object(motion, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        self.app.cfg.motion = "full"
        self.app.cfg.show_hints = self.HINTS
        self.app.theme.bar_mode = self.BAR
        if self.SIZE != (720, 480):
            self.app.canvas = pygame.Surface(self.SIZE)
            self.app.cfg.width, self.app.cfg.height = self.SIZE
            self.app.renderer = type(self.app.renderer)(self.app.cfg, self.app.theme)
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gba"))
        self.app.t += 10
        self.app.state.positions["gba"] = 1
        self.app.cam = 1.0
        self.key = self.app.game.key
        self.app.state.plays[self.key] = {"n": 3, "secs": 3 * 3600 + 12 * 60}
        for _ in range(4):
            self.frame()

    def played(self, secs=23 * 60):
        before = self.app.state.play_secs(self.key)
        self.app.state.played(self.key, secs)
        time_chip.begin(self.app, self.key, before)
        return self.app.time_chip

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def still(self):
        m, self.app.time_chip = self.app.time_chip, None
        c = self.frame()
        self.app.time_chip = m
        return c

    def total(self):
        return time_chip.total(self.app, self.key)


class ChipTests(Base):
    def test_counts_up_and_ends_as_the_still_shelf(self):
        m = self.played()
        self.frame()
        self.assertTrue(self.app.animating)
        seen = []
        for _ in range(24):
            seen.append(self.total())
            self.frame()
            self.clock += 0.04
        self.assertEqual(seen, sorted(seen))
        self.assertEqual((seen[0], seen[-1]), (m.before, m.after))
        self.assertGreater(len(set(seen)), 4)
        self.assertLessEqual(len(set(seen)), time_chip.STEPS + 1)
        self.assertNotEqual(self.frame(), self.still())                 # the chip stays
        self.clock = 1000.0 + 2.15
        fading = self.frame()
        self.clock = 1000.0 + 2.31
        done = self.frame()
        self.assertNotEqual(fading, done)
        self.assertIsNone(self.app.time_chip)
        self.assertEqual(done, self.still())
        self.assertFalse(self.app.animating)

    def test_it_waits_until_the_cart_is_out_and_the_old_total_stays(self):
        m = self.played()
        self.app.fx.add("eject", self.app.t, 1.0, key=self.key)
        for _ in range(3):
            self.frame()
            self.clock += 0.4
        self.assertIsNone(m.start)
        self.assertEqual(self.total(), m.before)
        self.assertFalse(time_chip.shown(self.app))
        self.app.t += 2
        self.frame()
        self.assertEqual(m.start, self.clock)

    def test_it_waits_for_the_cart_that_still_has_to_come_out(self):
        m = self.played()
        self.app.exit_key = self.key                                    # Android (exit_show.py)
        self.frame()
        self.assertIsNone(m.start)
        self.app.exit_key = None
        self.frame()
        self.assertIsNotNone(m.start)

    def test_a_press_or_moving_on_ends_it(self):
        m = self.played()
        self.frame()
        self.app.on_action("x")
        self.assertIsNone(self.app.time_chip)
        self.assertEqual(self.total(), m.after)
        self.played()
        self.frame()
        self.app.state.positions["gba"] = 2
        self.frame()
        self.assertIsNone(self.app.time_chip)

    def test_calm_has_the_total_at_once(self):
        self.app.cfg.motion = "calm"
        m = self.played()
        self.assertEqual(self.total(), m.after)
        a = self.frame()
        self.clock += 0.1
        b = self.frame()
        self.clock += 1
        self.assertEqual(len({a, b, self.frame()}), 3)
        self.assertEqual(self.total(), m.after)

    def test_short_sessions_off_and_first_play(self):
        self.assertIsNone(self.played(59))
        self.app.cfg.animations = False
        self.assertIsNone(self.played())
        self.app.cfg.animations = True
        self.app.state.plays.clear()
        m = self.played(5 * 60)
        self.assertEqual((m.before, m.after), (0, 300))
        self.frame()
        self.clock += 1
        self.frame()

    def test_words(self):
        self.assertEqual([time_chip.words(s) for s in (60, 23 * 60 + 59, 3600, 3900, 7200)],
                         ["+1 min", "+23 min", "+1 h", "+1 h 5 min", "+2 h"])

    def test_a_real_launch_starts_it(self):
        game = self.app.game
        self.app.cfg.dry_run = False
        wall = [5000.0]

        def play(cmd):
            wall[0] += 600
            return True, ""
        with mock.patch("cartshelf.app.launcher.run", side_effect=play), \
                mock.patch("cartshelf.awake.now", lambda: wall[0]), \
                mock.patch("cartshelf.app.pygame.display.quit"), mock.patch.object(self.app, "_open_display"):
            self.app.launch(game)
        self.assertEqual(self.app.time_chip.after - self.app.time_chip.before, 600)


class BarTests(ChipTests):
    BAR = "all"


class BarNoHintsTests(ChipTests):
    BAR, HINTS = "all", False


class UprightTests(ChipTests):
    SIZE = (480, 900)


class WhereTests(Base):
    def test_the_dots_step_aside(self):
        with mock.patch.object(self.app.renderer, "_dots") as dots:
            self.frame()
            self.assertTrue(dots.called)
            dots.reset_mock()
            self.played()
            self.frame()
            self.frame()
            self.assertFalse(dots.called)


class BarWhereTests(Base):
    BAR = "all"

    def test_the_hints_above_the_bar_step_aside(self):
        with mock.patch.object(self.app.renderer, "_bar_hints") as hints:
            self.frame()
            self.assertTrue(hints.called)
            hints.reset_mock()
            self.played()
            self.frame()
            self.frame()
            self.assertFalse(hints.called)


class OffTests(Base):
    MOVES = ()

    def test_as_before(self):
        self.assertIsNone(self.played())
        self.assertEqual(self.total(), self.app.state.play_secs(self.key))


if __name__ == "__main__":
    unittest.main()

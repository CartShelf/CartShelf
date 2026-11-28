"""The bottom line's hints never reach the clock or the battery (owner's pick "B", 2026-11-23: shorter words where they would)."""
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

from cartshelf import ui  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class HintsFitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for sid in ("gba", "nes"):
            (Path(tmp.name) / "roms" / sid).mkdir(parents=True)
            (Path(tmp.name) / "roms" / sid / f"Cart.{sid}").write_bytes(b"x")
        self.app = App(load_config(str(Path(tmp.name) / "roms"), str(Path(tmp.name) / "data"), dry_run=True, windowed=True,
                                   scale=1), headless=True)
        self.addCleanup(pygame.quit)
        self.r = self.app.renderer
        self.r.charging = lambda: False
        self.level(100, "23:45")

    def level(self, level, clock):
        self.r.battery = lambda: level
        self.r.clock_text = lambda: clock

    def row(self, items=ui.SHELF_HINTS, mid=None):
        c = pygame.Surface((self.r.w, 480))
        boxes = self.r._hints(c, items, mid)
        return c, boxes[0][0].left, boxes[-1][0].right

    def test_clear_of_both_at_every_clock_and_level(self):
        for clock in ("0:01", "23:45", "1:11 AM", "12:45 PM"):
            for level in (4, 64, 100):
                self.level(level, clock)
                _, left, right = self.row()
                c = pygame.Surface((720, 480))
                c.fill((1, 2, 3))
                self.r._status_bottom(c)
                lit = [x for x in range(720) if any(c.get_at((x, y))[:3] != (1, 2, 3) for y in range(440, 480))]
                self.assertGreater(left, max(x for x in lit if x < 300) + 2, (clock, level))
                self.assertLess(right, min(x for x in lit if x > 400) - 2, (clock, level))

    def test_it_doesnt_change_with_the_minutes_or_the_charge(self):
        first = self.row()[1:]
        for level, clock in ((4, "23:45"), (64, "0:01"), (100, "11:11")):
            self.level(level, clock)
            self.assertEqual(self.row()[1:], first)

    def test_where_it_fits_it_is_as_it_was(self):
        _, _, right = self.row(mid=300)                       # above the console bar: no clock there
        _, _, right2 = self.row()
        self.assertGreater(right, right2 + 10)
        self.level(None, "23:45")                                # no battery: the clock alone isn't reached
        _, _, right3 = self.row()
        self.assertEqual(right3, right)
        self.level(100, "23:45")
        self.r.w = 852                                           # the PC's 16:9
        c = self.row()[0]
        with mock.patch.dict(ui.SHORT_HINTS, clear=True):
            self.assertEqual(pygame.image.tobytes(c, "RGB"), pygame.image.tobytes(self.row()[0], "RGB"))

    def test_the_other_rows_are_left_alone(self):
        for items in (ui.HOME_HINTS, ui.SEARCH_HINTS):
            c, left, right = self.row(items)
            with mock.patch.dict(ui.SHORT_HINTS, clear=True):
                again = self.row(items)
            self.assertEqual(pygame.image.tobytes(c, "RGB"), pygame.image.tobytes(again[0], "RGB"))

    def test_the_systems_rows_fit_whoever_pressed_last(self):
        """Random is in them (owner's pick A, 2026-11-25)."""
        from cartshelf import hint_keys
        was = hint_keys.DEVICE[0]
        self.addCleanup(hint_keys.DEVICE.__setitem__, 0, was)
        for w in (720, 852):
            self.r.w = w
            for device in ("pad", "keyboard"):
                hint_keys.DEVICE[0] = device
                for clock in ("0:01", "23:45", "12:45 PM"):
                    self.level(100, clock)
                    for items in (ui.HOME_HINTS, ui.HOME_COLOUR_HINTS):
                        boxes = self.r._hints(pygame.Surface((w, 480)), items)
                        left, right = self.r._status_edges()
                        self.assertGreater(boxes[0][0].left, left, (w, device, clock))
                        self.assertLess(boxes[-1][0].right, right, (w, device, clock))
                        for (a, _), (b, _) in zip(boxes, boxes[1:]):
                            self.assertLess(a.right, b.left)

    def test_random_stands_where_the_shelf_has_it(self):
        self.assertEqual([k for k, _ in ui.HOME_HINTS], ["A", "SELECT", "L", "R", "START"])
        self.assertEqual([k for k, _ in ui.HOME_COLOUR_HINTS], ["A", "Y", "SELECT", "L", "R", "START"])
        self.assertIn(("SELECT", "Hold: Random"), ui.HOME_HINTS)

    def test_a_tvs_remote_has_no_select(self):
        from cartshelf import hint_keys
        for name, value in (("DEVICE", ["remote"]), ("TV", [True])):
            p = mock.patch.object(hint_keys, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.assertNotIn("SELECT", [k for _, k in self.r._hints(pygame.Surface((720, 480)), ui.HOME_HINTS)])

    def test_every_hint_is_still_a_button(self):
        boxes = self.r._hints(pygame.Surface((720, 480)), ui.SHELF_HINTS)
        self.assertEqual([k for _, k in boxes], [k for k, _ in ui.SHELF_HINTS])
        for (a, _), (b, _) in zip(boxes, boxes[1:]):
            self.assertLess(a.right, b.left)
        self.assertTrue(set(ui.SHORT_HINTS) <= {label for _, label in ui.SHELF_HINTS})


if __name__ == "__main__":
    unittest.main()

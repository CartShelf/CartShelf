"""Quick switcher wired in (switcher.py / switcher_look.py by their own session; owner: hold START 0.5 s, look B,
6 games): a tap of START still opens the menu (on release), a hold opens the switcher; A plays the game as from
Recently Played; B / START close it; kiosk unlock still works through a held START."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, switcher, switcher_look  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

DT = 1 / 60


class SwitcherHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("gba", ["C.gba"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True,
                                   profile="rg34xx-sp"), headless=True)
        self.app.cfg.animations = False
        self.app.state.recents[:] = ["gba:C.gba", "nes:B.nes"]
        self.app.build_shelves()
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("nes"))

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, seconds):
        for _ in range(max(1, round(seconds / DT))):
            self.app.update(DT, 0)

    def start(self, hold):
        self.app.input.down.add("start")
        self.app.on_action("start")
        self.frames(hold)
        self.app.input.down.discard("start")
        self.frames(DT)

    def test_a_tap_opens_the_menu_on_release(self):
        self.app.input.down.add("start")
        self.app.on_action("start")
        self.assertIsNone(self.app.menu)                                 # not on the press
        self.app.input.down.discard("start")
        self.frames(DT)
        self.assertIsNotNone(self.app.menu)
        self.assertIsNone(self.app.switcher)

    def test_a_hold_opens_the_switcher_and_a_plays_from_recents(self):
        with mock.patch.object(switcher_look, "draw_hold_ring") as ring:
            self.app.input.down.add("start")
            self.app.on_action("start")
            self.frames(0.3)
            self.app.render()
            ring.assert_called()
        self.frames(0.3)
        self.app.input.down.discard("start")
        self.frames(DT)
        self.assertIsNone(self.app.menu)
        sw = self.app.switcher
        self.assertIsNotNone(sw)
        self.assertEqual([e.game.key for e in sw.entries], ["gba:C.gba", "nes:B.nes"])
        with mock.patch.object(switcher_look, "draw") as draw:
            self.app.render()
        draw.assert_called_once()
        with mock.patch.object(self.app, "start_launch") as launch:
            self.app.on_action("a")
        self.assertIsNone(self.app.switcher)
        self.assertEqual(self.app.shelf.id, "recents")
        self.assertEqual(self.app.game.key, "gba:C.gba")
        launch.assert_called_once_with(self.app.game)

    def test_b_or_start_closes_it(self):
        self.app.open_switcher()
        self.app.on_action("b")
        self.assertIsNone(self.app.switcher)
        self.app.open_switcher()
        self.app.on_action("start")
        self.assertIsNone(self.app.switcher)
        self.assertIsNone(self.app.menu)

    def test_no_recent_games_says_so(self):
        self.app.state.recents[:] = []
        self.app.open_switcher()
        self.assertIsNone(self.app.switcher)
        self.assertEqual(self.app.toast[0], "No games played yet")

    def test_kiosk_unlock_through_a_held_start(self):
        self.app.kiosk.set_enabled(True)
        self.app.input.down.update({"y", "l2", "r2", "start"})
        self.app.on_action("start")
        self.app.input.down.clear()
        self.frames(DT)
        self.assertFalse(self.app.kiosk.locked)                           # the full menu opened
        self.assertIn("Look", [i.label for i in self.app.menu.items])

    def test_menus_keep_start_on_press(self):
        self.app.on_action("start")                                       # no button down: at once, as before
        self.assertIsNotNone(self.app.menu)
        self.app.input.down.add("start")
        self.app.on_action("start")                                       # inside the menu: closes it on the press
        self.app.input.down.discard("start")
        self.assertIsNone(self.app.menu)


if __name__ == "__main__":
    unittest.main()

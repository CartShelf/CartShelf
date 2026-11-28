"""Item 9 (owner, 2026-11-22): games a scan finds that the library had never seen go on a "New Games" shelf (after
Favorites / Recently Played, skipped by Up / Down) with a note, and stay there until played; the first scan only
remembers every game; an on/off switch in Games & Library > Shelves."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import key_migrate, menus, newgames  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.state import State  # noqa: E402


class NewGamesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("gba", ["C.gba"])):
            (self.roms / sid).mkdir(parents=True)
            for n in names:
                (self.roms / sid / n).write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        self.app = self.make()

    def make(self):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                  headless=True)
        app.cfg.animations = False
        return app

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def ids(self):
        return [s.id for s in self.app.shelves]

    def add_game(self, sid, name):
        (self.roms / sid / name).write_bytes(b"x")
        self.app.rescan()

    def test_the_first_scan_only_remembers(self):
        self.assertNotIn("new", self.ids())
        self.assertEqual(self.app.state.new_games, [])
        self.assertEqual(newgames.load(self.data), {"nes:A.nes", "nes:B.nes", "gba:C.gba"})

    def test_a_new_file_goes_on_new_games_with_a_note_until_played(self):
        self.app.state.favorites.append("nes:A.nes")
        self.add_game("gba", "D.gba")
        self.assertEqual(self.app.toast[0], "1 new game: on the New Games shelf")
        self.assertEqual(self.ids()[:3], ["favorites", "new", "all"])
        shelf = next(s for s in self.app.shelves if s.id == "new")
        self.assertEqual([g.key for g in shelf.games], ["gba:D.gba"])
        self.assertEqual(State.load(self.data / "state.json").new_games, ["gba:D.gba"])     # saved
        self.app.rescan()
        self.assertEqual(self.app.state.new_games, ["gba:D.gba"])                         # still new: no expiry
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("new"))
        self.app.launch(self.app.game)                                                    # played (dry run)
        self.assertNotIn("new", self.ids())                                               # empty: hidden

    def test_up_down_skip_it(self):
        self.add_game("nes", "E.nes")
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("nes"))
        seen = []
        for d in ("up", "down", "down", "up"):
            self.app.shelf_action(d)
            seen.append(self.app.shelf.id)
        self.assertNotIn("new", seen)

    def test_the_switch_hides_it_and_the_note_says_less(self):
        lib = menus.library_page(self.app)
        shelves = next(i for i in lib.items if i.label == "Shelves").action()
        self.assertLessEqual(len(shelves.items), 7)
        switch = next(i for i in shelves.items if i.label == "New Games shelf")
        switch.change(False)
        self.add_game("gba", "F.gba")
        self.assertNotIn("new", self.ids())
        self.assertEqual(self.app.toast[0], "1 new game")
        self.assertFalse(self.make().cfg.new_games_shelf)

    def test_a_converted_game_is_not_new(self):
        (self.roms / "gba" / "C.gba").unlink()
        (self.roms / "gba" / "C.zip").write_bytes(b"x")
        self.app.rescan()
        self.assertNotIn("gba:C.zip", self.app.state.new_games)                         # migrated, not new
        self.assertIn("gba:C.zip", newgames.load(self.data))

    def test_hidden_new_games_stay_off_the_shelf(self):
        self.add_game("gba", "G.gba")
        self.app.state.set_hidden("gba:G.gba", True)
        self.app.build_shelves()
        self.assertNotIn("new", self.ids())


if __name__ == "__main__":
    unittest.main()

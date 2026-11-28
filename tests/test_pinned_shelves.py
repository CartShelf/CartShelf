"""Favorites and Recently Played (owner, 2026-11-22): Up / Down on a shelf never lands on them (or on the Search
shelf), in either direction, round the ends too; on the Systems page they sit first, whatever the sort order."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import sorting  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class PinnedShelfTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("snes", ["C.sfc"]), ("gba", ["D.gba", "E.gba", "F.gba"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True),
                       headless=True)
        app = self.app
        app.cfg.animations = False
        nes = app.library["nes"][0]
        app.state.favorites.append(nes.key)
        app.state.recents.insert(0, app.library["gba"][0].key)
        app.build_shelves()

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def ids(self):
        return [s.id for s in self.app.shelves]

    def test_pinned_first_in_every_sort_order(self):
        for order in ("default", "az", "games", "year", "recent"):
            self.app.cfg.systems_sort = order
            self.app.build_shelves()
            self.assertEqual(self.ids()[:3], ["favorites", "recents", "all"], order)   # + All Games (2026-11-22)
            self.assertCountEqual(self.ids()[3:-1], ["nes", "snes", "gba"])
            self.assertEqual(self.ids()[-1], "add")       # the "+" bay (2026-11-23)
        self.app.state.favorites.clear()
        self.app.build_shelves()
        self.assertNotIn("favorites", self.ids())                      # only with games, as before

    def test_up_down_never_lands_on_favorites_or_recents_round_the_ends(self):
        app = self.app
        systems = [i for i, s in enumerate(app.shelves) if s.id not in sorting.PINNED]
        for d in (1, -1):
            app.mode = "home"
            app.enter_shelf(systems[0])
            visited = []
            for _ in range(len(app.shelves) * 2):
                app.switch_shelf(d)
                visited.append(app.shelf.id)
            self.assertFalse(set(visited) & set(sorting.PINNED), (d, visited))
            self.assertEqual(set(visited), {"nes", "snes", "gba"})       # every system, round the ends

    def test_from_favorites_up_down_go_to_the_nearest_system(self):
        app = self.app
        for d, expect in ((1, app.shelves[3].id), (-1, app.shelves[-2].id)):   # [2] is All Games, [-1] the "+" bay
            app.mode = "home"
            app.enter_shelf(self.ids().index("favorites"))
            app.shelf_action("down" if d == 1 else "up")
            self.assertEqual(app.shelf.id, expect, d)

    def test_search_still_works_and_up_down_never_lands_on_its_shelf(self):
        app = self.app
        app.open_search()
        app.search.type_text("e")
        app.search_action("start")                                    # the matches on the Search shelf
        self.assertEqual(app.shelf.id, "search")
        app.shelf_action("down")                                      # as before: B goes back from it
        self.assertEqual(app.shelf.id, "search")
        app.shelf_action("b")
        app.mode = "home"
        app.enter_shelf(self.ids().index("nes"))
        for _ in range(8):
            app.shelf_action("up")
            self.assertNotIn(app.shelf.id, sorting.PINNED)

    def test_letter_jumps_still_work_on_a_system(self):
        app = self.app
        app.mode = "home"
        app.enter_shelf(self.ids().index("gba"))
        app.set_index(0)
        app.next_letter()
        self.assertEqual(app.shelf.games[app.index].title[:1], "E")


if __name__ == "__main__":
    unittest.main()

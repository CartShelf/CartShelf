"""Items 5a + 10 (owner, 2026-11-22): play status + stars (This game > About this game; on the Info card only) and
shelf filters (hold R1 -> "Show on this shelf"; a tap still sorts; shelves only; a gold chip says so; nothing
matched = the whole shelf and it says so)."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import temp_dirs  # noqa: E402

import pygame  # noqa: E402

from cartshelf import filter_look, filters, info_page, key_migrate, menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.state import State  # noqa: E402

DT = 1 / 60


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = temp_dirs.own(self)       # (removed after tearDown, tried again while a writer finishes: WinError 145, 2026-12-05)
        roms = self.tmp / "roms"
        (roms / "nes").mkdir(parents=True)
        for n in ("A.nes", "B.nes", "C.nes", "D.nes"):
            (roms / "nes" / n).write_bytes(b"x")
        self.data = self.tmp / "data"
        self.roms = roms
        self._apps = []                     # every App made here: their picture threads end before the folder goes
        self.app = self.make()
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("nes"))

    def make(self):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                  headless=True)
        app.cfg.animations = False
        self._apps.append(app)
        return app

    def tearDown(self):
        menus.KIOSK[0] = None
        for app in self._apps:              # (full suite 2026-11-30: a label thread still wrote data/cache while it was removed)
            app.renderer.art.stop(10.0)
        pygame.quit()

    def frames(self, s):
        for _ in range(max(1, round(s / DT))):
            self.app.update(DT, 0)

    def keys(self):
        return [g.key for g in self.app.shelf.games]

    def set_filter(self, name):
        self.app.open_filter_pick()
        names = [n for n, _ in filters.FILTERS]
        while filters.FILTERS[self.app.filter_pick["sel"]][0] != name:
            self.app.on_action("down")
        self.app.on_action("a")

    def test_status_and_stars_saved_shown_on_the_info_card_and_migrated(self):
        game = self.app.game
        self.assertIn("Info", [i.label for i in menus.this_game(self.app, game).items])         # the card at once (fewest clicks, 2026-11-28)
        card = dict(info_page.edit_items(self.app, game))                                   # Status and Stars change on the card
        self.assertEqual(list(card), ["name", "status", "stars", "file"])
        card["status"].change("beaten")
        card["stars"].change(4)
        again = State.load(self.data / "state.json")
        self.assertEqual((again.status[game.key], again.stars[game.key]), ("beaten", 4))
        with mock.patch.object(info_page, "build", wraps=info_page.build) as build:
            self.app.open_info(game)
        self.assertEqual((build.call_args[1]["status"], build.call_args[1]["stars"]), ("Beaten", 4))
        self.app.page = None
        card["status"].change("")
        self.assertNotIn(game.key, self.app.state.status)
        self.app.state.status["nes:Z.zip"] = "playing"
        (self.roms / "nes" / "Z.nes").write_bytes(b"x")
        self.app.rescan()
        self.assertEqual(self.app.state.status.get("nes:Z.nes"), "playing")      # .zip -> .nes: moved along

    def test_every_filter(self):
        st = self.app.state
        st.favorites.append("nes:A.nes")
        st.plays["nes:B.nes"] = {"n": 1, "secs": 60}
        st.status.update({"nes:C.nes": "playing", "nes:D.nes": "dropped"})
        st.stars["nes:D.nes"] = 5
        want = {"fav": ["nes:A.nes"], "unplayed": ["nes:A.nes", "nes:C.nes", "nes:D.nes"], "playing": ["nes:C.nes"],
                "dropped": ["nes:D.nes"], "stars4": ["nes:D.nes"], "all": ["nes:A.nes", "nes:B.nes", "nes:C.nes",
                                                                           "nes:D.nes"]}
        for name, keys in want.items():
            self.set_filter(name)
            self.assertEqual(self.keys(), keys, name)
        self.assertEqual(self.make().cfg.shelf_filters, {})                     # "all" removes it from config

    def test_a_tap_sorts_a_hold_opens_the_picker(self):
        with mock.patch.object(self.app, "cycle_sort") as sort:
            self.app.input.down.add("r")
            self.app.on_action("r")
            self.app.input.down.discard("r")
            self.frames(DT)
        sort.assert_called_once()
        self.assertIsNone(self.app.filter_pick)
        self.app.input.down.add("r")
        self.app.on_action("r")
        self.frames(filters.HOLD_S + 0.1)
        self.app.input.down.discard("r")
        self.frames(DT)
        self.assertIsNotNone(self.app.filter_pick)
        with mock.patch.object(filter_look, "draw_picker") as picker:
            self.app.render()
        picker.assert_called_once()
        self.app.on_action("b")
        self.assertIsNone(self.app.filter_pick)

    def test_the_chip_and_nothing_matched(self):
        self.app.state.status["nes:B.nes"] = "playing"
        self.set_filter("playing")
        self.assertEqual(filters.chip_text(self.app.shelf), "Showing: Playing  ·  1 of 4")
        with mock.patch.object(filter_look, "draw_chip") as chip:
            self.app.render()
        chip.assert_called_once()
        self.set_filter("beaten")                                               # none beaten: the whole shelf
        self.assertEqual(len(self.app.shelf.games), 4)
        self.assertEqual(filters.chip_text(self.app.shelf), "No Beaten games: showing all")

    def test_shelves_only_and_search_ignores_it(self):
        self.app.state.favorites.append("nes:A.nes")
        self.set_filter("fav")
        self.assertEqual(self.keys(), ["nes:A.nes"])
        self.app.mode = "home"
        self.app.open_filter_pick()
        self.assertIsNone(self.app.filter_pick)                                 # no filter on the Systems page
        self.app.open_search()
        self.assertEqual(len(self.app.search.games), 4)                         # search: every game


if __name__ == "__main__":
    unittest.main()

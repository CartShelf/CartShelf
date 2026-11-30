"""Item 4 (owner, 2026-11-22): Random game (hold SELECT ~0.6 s, a tap stays Favourite; and START > Games & Library >
Random game) spinning onto its pick, and Hide this game / Hidden games (our own state.json, never gamelist.xml)."""
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import key_migrate, menus, pick  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.state import State  # noqa: E402

DT = 1 / 60


class PickTests(unittest.TestCase):
    def test_never_hidden_never_the_current_one(self):
        games = [mock.Mock(key=k) for k in "abcd"]
        rng = random.Random(4)
        for _ in range(200):
            g = pick.choose(games, current_key="a", hidden=["b"], rng=rng)
            self.assertIn(g.key, "cd")
        self.assertEqual(pick.choose(games[:1], current_key="a").key, "a")         # the only one
        self.assertIsNone(pick.choose(games[:1], hidden=["a"]))
        self.assertIsNone(pick.choose([]))

    def test_the_spin_ends_on_the_pick_and_slows_down(self):
        for n, start, target in ((10, 2, 7), (3, 0, 2), (40, 5, 4), (2, 0, 1), (5, 3, 3)):
            path = pick.spin_path(n, start, target)
            self.assertEqual(path[-1], target, (n, start, target))
            self.assertTrue(all(0 <= p < n for p in path))
            self.assertLessEqual(len(path), pick.MAX_STEPS)
            waits = pick.delays(len(path))
            self.assertAlmostEqual(sum(waits), pick.SPIN_S, places=6)
            self.assertEqual(waits, sorted(waits))                                  # slower at the end


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes", "C.nes", "D.nes"]), ("snes", ["E.sfc", "F.sfc"]),
                           ("gba", ["G.gba"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app = self.make()
        self.clock = 0.0

    def make(self):
        return App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile="rg34xx-sp"),
                   headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, seconds):
        for _ in range(max(1, round(seconds / DT))):
            self.clock += DT
            self.app.update(DT, self.clock)

    def ids(self):
        return [s.id for s in self.app.shelves]

    def on(self, sid):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index(sid))
        self.frames(1.0)

    def press_select(self, hold):
        self.app.input.down.add("select")
        self.app.on_action("select")
        self.frames(hold)
        self.app.input.down.discard("select")
        self.frames(DT)

    # -- SELECT: tap and hold ---------------------------------------------------------------------

    def test_a_tap_of_select_is_still_favourite(self):
        self.on("nes")
        game = self.app.game
        self.press_select(0.2)
        self.assertTrue(self.app.state.is_favorite(game.key))
        self.assertIsNone(self.app._spin)

    def test_holding_select_spins_onto_a_random_game_on_this_shelf(self):
        self.on("nes")
        before = self.app.game
        with mock.patch.object(pick.random, "choice", lambda pool: pool[-1]):
            self.press_select(pick.HOLD_S + 0.1)
        self.assertFalse(self.app.state.is_favorite(before.key))                   # no Favourite for a hold
        self.assertIsNotNone(self.app._spin)
        target = self.app._spin["path"][-1]
        seen = set()
        for _ in range(200):
            self.frames(DT)
            seen.add(self.app.index)
            if self.app._spin is None:
                break
        self.assertIsNone(self.app._spin)
        self.assertEqual(self.app.index, target)
        self.assertNotEqual(self.app.game.key, before.key)
        self.assertGreater(len(seen), 1)                                            # it moved through others
        self.assertEqual(self.app.toast[0], "Random pick")
        self.assertEqual(self.app.shelf.id, "nes")                                  # nothing started

    def test_holding_select_on_the_systems_page_opens_a_shelf_on_a_pick(self):
        self.app.mode = "home"
        self.app.home_i = 0
        self.press_select(pick.HOLD_S + 0.1)
        self.assertEqual(self.app.mode, "shelf")
        self.assertIn(self.app.shelf.id, ("nes", "snes", "gba"))
        for _ in range(200):
            self.frames(DT)
        self.assertIsNone(self.app._spin)

    def test_the_menu_row_and_a_press_during_the_spin(self):
        self.on("nes")
        page = menus.library_page(self.app)
        self.assertEqual(page.items[0].label, "Random game")
        self.assertLessEqual(len(page.items), 7)
        page.items[0].action()
        self.assertIsNotNone(self.app._spin)
        target = self.app._spin["path"][-1]
        self.app.on_action("left")                                                  # lands at once, then moves
        self.assertIsNone(self.app._spin)
        self.assertEqual(self.app.index, (target - 1) % len(self.app.shelf.games) if target else 0)

    def test_animations_off_lands_at_once(self):
        self.app.cfg.animations = False
        self.on("nes")
        self.app.random_game()
        self.assertIsNone(self.app._spin)
        self.assertEqual(self.app.toast[0], "Random pick")

    # -- hide ---------------------------------------------------------------------------------------

    def test_hide_takes_it_off_every_shelf_and_the_list_brings_it_back(self):
        game = self.app.library["snes"][0]
        self.app.state.favorites.append(game.key)
        self.app.state.recents.insert(0, game.key)
        self.app.build_shelves()
        self.on("snes")
        page = menus.this_game(self.app, self.app.game)
        self.assertEqual(page.items[-1].label, "Hide this game")
        self.assertLessEqual(len(page.items), 7)
        hidden_game = self.app.game
        page.items[-1].action()
        everywhere = [g.key for s in self.app.shelves for g in s.games]
        self.assertNotIn(hidden_game.key, everywhere)                                # systems, favourites, all...
        self.assertTrue(State.load(self.data / "state.json").is_hidden(hidden_game.key))   # saved
        self.app.open_search()
        self.assertNotIn(hidden_game.key, [g.key for g in self.app.search.games])
        self.app.search = None
        for _ in range(50):
            g = pick.choose([g for s in self.app.shelves if s.system for g in s.games])
            self.assertNotEqual(g.key, hidden_game.key)
        lib = menus.library_page(self.app)
        shelves = next(i for i in lib.items if i.label == "Shelves").action()
        row = next(i for i in shelves.items if i.label.startswith("Hidden games"))
        self.assertEqual(row.label, "Hidden games and systems (1)")
        listing = row.action()
        row = listing.items[0]
        self.assertEqual((row.label, row.right), (hidden_game.title, "Bring back"))
        row.action()                                                                  # A brings it back (owner's pick A, 2026-11-30)
        self.assertIn(hidden_game.key, [g.key for s in self.app.shelves for g in s.games])
        self.assertIn(hidden_game.key, self.app.state.favorites)                     # its data stayed

    def test_hidden_list_pages_and_migration(self):
        keys = [g.key for g in self.app.all_games()]
        for k in keys:
            self.app.state.set_hidden(k, True)
        page = menus.hidden_page(self.app)
        self.assertLessEqual(len(page.items), 7)
        self.assertEqual(page.items[-1].label, "More")
        self.assertEqual(len(page.items[-1].action().items), len(keys) - menus.HIDDEN_ROWS)
        self.app.state.hidden[:] = ["nes:A.zip"]
        self.assertEqual(key_migrate.migrate(self.app), {"nes:A.zip": "nes:A.nes"})
        self.assertEqual(self.app.state.hidden, ["nes:A.nes"])

    def test_nothing_hidden_nothing_changes(self):
        self.assertEqual(self.app.state.hidden, [])
        page = menus.hidden_page(self.app)
        self.assertEqual((page.items, page.paragraph), ([], ("Nothing is hidden.",)))


if __name__ == "__main__":
    unittest.main()

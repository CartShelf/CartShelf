"""Item 3 (owner, 2026-11-22): play count + time per game in state.json, the time shown under a played game's title
("6 h 40 min played", time only), a "Most played" sort, and an All Games shelf after Favorites / Recently Played
(on by default, skipped by Up / Down)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import key_migrate, menus, sorting  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.state import MAX_PLAY_S, State, played_text  # noqa: E402


class StatsTests(unittest.TestCase):
    def test_count_time_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = State(path=Path(tmp) / "state.json")
            st.started("nes:A.nes", when=1000)
            st.started("nes:A.nes", when=2000)
            st.played("nes:A.nes", 3)                      # under MIN_PLAY_S: no time
            st.played("nes:A.nes", 600)
            st.played("nes:A.nes", MAX_PLAY_S * 3)          # capped
            st.save()
            again = State.load(Path(tmp) / "state.json")
            self.assertEqual(again.plays["nes:A.nes"], {"n": 2, "last": 2000, "secs": 600 + MAX_PLAY_S})
            self.assertEqual(again.play_secs("nes:A.nes"), 600 + MAX_PLAY_S)
            self.assertEqual(again.play_secs("nes:B.nes"), 0)

    def test_an_old_state_file_has_no_plays(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text(json.dumps({"favorites": ["x"]}), encoding="utf-8")
            self.assertEqual(State.load(path).plays, {})

    def test_time_only_wording(self):
        self.assertEqual(played_text(0), "")
        self.assertEqual(played_text(59), "")
        self.assertEqual(played_text(25 * 60), "25 min played")
        self.assertEqual(played_text(2 * 3600), "2 h played")
        self.assertEqual(played_text(6 * 3600 + 40 * 60 + 12), "6 h 40 min played")

    def test_most_played_order(self):
        g = lambda key, title: mock.Mock(key=key, title=title)  # noqa: E731
        games = [g("a", "Alpha"), g("b", "Bravo"), g("c", "Charlie"), g("d", "Delta")]
        plays = {"c": {"n": 1, "secs": 900}, "b": {"n": 9, "secs": 900}, "d": {"n": 2}}
        order = [x.key for x in sorting.sort_games(games, "most", plays=plays)]
        self.assertEqual(order, ["b", "c", "d", "a"])     # most time, then most starts, then A-Z
        self.assertEqual(sorting.SORTS.index("most"), sorting.SORTS.index("played") + 1)
        self.assertEqual(sorting.NAMES["most"], "Most played")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("nes", ["A.nes", "B.nes"]), ("snes", ["C.sfc"]), ("gba", ["D.gba"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"
        self.app = self.make()

    def make(self, profile="rg34xx-sp"):
        app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile),
                  headless=True)
        app.cfg.animations = False
        return app

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def ids(self):
        return [s.id for s in self.app.shelves]

    def test_all_games_after_favorites_and_recents_and_up_down_skip_it(self):
        self.app.state.favorites.append(self.app.library["nes"][0].key)
        self.app.state.recents.insert(0, self.app.library["gba"][0].key)
        self.app.build_shelves()
        self.assertEqual(self.ids()[:3], ["favorites", "recents", "all"])
        every = next(s for s in self.app.shelves if s.id == "all")
        self.assertEqual(len(every.games), 4)
        self.assertEqual([g.title for g in every.games], sorted(g.title for g in every.games))   # A-Z
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("nes"))
        seen = []
        for d in ("up", "down", "down", "up", "up"):
            self.app.shelf_action(d)
            seen.append(self.app.shelf.id)
        self.assertNotIn("all", seen)
        self.app.mode = "home"
        self.app.home_i = self.ids().index("all")
        self.app.render()                                            # its picture on the Systems page

    def test_the_setting_hides_it(self):
        self.assertIn("all", self.ids())
        page = menus.library_page(self.app)
        self.assertLessEqual(len(page.items), 7)
        shelves = next(i for i in page.items if i.label == "Shelves").action()
        item = next(i for i in shelves.items if i.label == "All Games shelf")
        self.assertIn("Systems without games", [i.label for i in shelves.items])
        item.load()
        self.assertTrue(item.value)
        item.change(False)
        self.assertNotIn("all", self.ids())
        self.assertFalse(self.make().cfg.all_games_shelf)            # saved

    def test_a_launch_counts_and_a_returned_game_adds_its_time(self):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("snes"))
        game = self.app.game
        self.app.cfg.dry_run = False
        clock = [1000.0]

        def play(cmd):                       # the game runs for 1 h 25 min
            clock[0] += 3600 + 25 * 60
            return True, ""
        with mock.patch("cartshelf.app.launcher.run", side_effect=play), \
                mock.patch("cartshelf.awake.now", lambda: clock[0]), \
                mock.patch("cartshelf.app.pygame.display.quit"), mock.patch.object(self.app, "_open_display"):
            self.app.launch(game)
        entry = State.load(self.data / "state.json").plays[game.key]
        self.assertEqual((entry["n"], entry["secs"]), (1, 3600 + 25 * 60))

    def test_a_link_launch_counts_but_adds_no_time(self):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("nes"))
        game = self.app.game
        self.app.cfg.dry_run = False
        with mock.patch("cartshelf.app.launcher.plan", return_value=["__open_uri__", "steam://run/1"]), \
                mock.patch("cartshelf.app.launcher.is_uri", return_value=True), \
                mock.patch("cartshelf.app.launcher.open_uri", return_value=(True, "")):
            self.app.launch(game)
        self.assertEqual(self.app.state.plays[game.key]["n"], 1)
        self.assertEqual(self.app.state.play_secs(game.key), 0)

    def test_the_title_line_shows_the_time_only_once_played(self):
        self.app.mode = "home"
        self.app.enter_shelf(self.ids().index("nes"))
        game = self.app.game
        seen = []
        from cartshelf import ui
        real = ui.ellipsize
        with mock.patch.object(ui, "ellipsize", lambda s, f, w: seen.append(s) or real(s, f, w)):
            self.app.render()
            self.assertFalse([s for s in seen if "played" in s])     # never played: as before
            self.app.state.plays[game.key] = {"n": 12, "secs": 6 * 3600 + 40 * 60}
            seen.clear()
            self.app.render()
        line = next(s for s in seen if "played" in s)
        self.assertIn("6 h 40 min played", line)
        self.assertNotIn("12", line)                                  # time only, no count

    def test_key_migration_moves_play_stats(self):
        old, new = "nes:A.zip", self.app.library["nes"][0].key
        self.assertEqual(new, "nes:A.nes")
        self.app.state.plays[old] = {"n": 3, "secs": 120}
        moved = key_migrate.migrate(self.app)
        self.assertEqual(moved, {old: new})
        self.assertEqual(self.app.state.plays[new], {"n": 3, "secs": 120})
        self.assertNotIn(old, self.app.state.plays)

    def test_most_played_on_a_shelf(self):
        nes = self.app.library["nes"]
        self.app.state.plays[nes[1].key] = {"n": 1, "secs": 999}
        self.app.cfg.shelf_sorts["nes"] = "most"
        self.app.build_shelves()
        shelf = next(s for s in self.app.shelves if s.id == "nes")
        self.assertEqual(shelf.games[0].key, nes[1].key)


if __name__ == "__main__":
    unittest.main()

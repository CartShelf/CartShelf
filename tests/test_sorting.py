"""Sorting a shelf (owner, 2026-11-21: R1 cycles the sort, each shelf keeps its own)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import sorting  # noqa: E402


def g(title, year=None, path=None):
    return SimpleNamespace(title=title, key="nes:" + title, year=year, path=path or Path("/nowhere/" + title))


class SortGamesTests(unittest.TestCase):
    GAMES = [g("Contra", 1988), g("bomberman"), g("Air Fortress", 1987), g("Duck Tales", 1989)]

    def titles(self, name, **kw):
        return [x.title for x in sorting.sort_games(self.GAMES, name, **kw)]

    def test_az_ignores_case(self):
        self.assertEqual(self.titles("az"), ["Air Fortress", "bomberman", "Contra", "Duck Tales"])

    def test_recently_played_then_az(self):
        self.assertEqual(self.titles("played", recents=["nes:Duck Tales", "nes:Contra"]),
                         ["Duck Tales", "Contra", "Air Fortress", "bomberman"])

    def test_favourites_first(self):
        self.assertEqual(self.titles("favorites", favorites=["nes:Contra"]),
                         ["Contra", "Air Fortress", "bomberman", "Duck Tales"])

    def test_year_unknown_at_the_back(self):
        self.assertEqual(self.titles("year"), ["Air Fortress", "Contra", "Duck Tales", "bomberman"])

    def test_newest_added_by_file_date_missing_files_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp) / "old.nes", Path(tmp) / "new.nes"
            old.write_bytes(b"x")
            new.write_bytes(b"x")
            os.utime(old, (time.time() - 1000, time.time() - 1000))
            games = [g("Old", path=old), g("Gone"), g("New", path=new)]
            self.assertEqual([x.title for x in sorting.sort_games(games, "added")], ["New", "Old", "Gone"])
            os.utime(old, (time.time() + 1000, time.time() + 1000))      # the date decides, not the name
            self.assertEqual([x.title for x in sorting.sort_games(games, "added")], ["Old", "New", "Gone"])

    def test_cycle_order(self):
        seen = ["az"]
        for _ in range(6):
            seen.append(sorting.next_sort(seen[-1]))
        self.assertEqual(seen, ["az", "played", "most", "favorites", "added", "year", "az"])


class ShelfSortTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid in ("gb", "nes"):
            (roms / sid).mkdir(parents=True)
            for n in ("Alpha", "Bravo", "Charlie"):
                (roms / sid / f"{n}.zip").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(self.data), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)
        self.app.state.recents = ["gb:Charlie.zip"]
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gb"))

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_r1_cycles_saves_per_shelf_and_keeps_the_selected_game(self):
        app = self.app
        app.set_index(1)                                    # Bravo
        app.on_action("r")                                  # Recently played
        self.assertEqual([x.title for x in app.shelf.games], ["Charlie", "Alpha", "Bravo"])
        self.assertEqual(app.game.title, "Bravo")
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["shelf_sorts"], {"gb": "played"})
        app.on_action("down")                               # next system keeps A-Z
        nes = [s for s in app.shelves if s.id == "nes"][0]
        self.assertEqual([x.title for x in nes.games], ["Alpha", "Bravo", "Charlie"])
        app.render()                                        # hints draw

    def test_l1_still_searches(self):
        self.app.on_action("l")
        self.assertIsNotNone(self.app.search)

    def test_sort_survives_a_rebuild(self):
        app = self.app
        app.on_action("r")
        app.build_shelves()
        self.assertEqual(app.shelf.games[0].title, "Charlie")


class CartShapeSortTests(unittest.TestCase):
    """"Cart shape" (owner, 2026-11-22): groups a mixed shelf by shape (the Cart Editor's order), A-Z in each group;
    in R1's cycle only on shelves with more than one shape, so console shelves keep today's cycle."""
    def test_cycle_only_when_mixed(self):
        self.assertEqual(sorting.next_sort("year"), "az")
        self.assertEqual(sorting.next_sort("year", mixed=True), "shape")
        self.assertEqual(sorting.next_sort("shape", mixed=True), "az")
        self.assertEqual(sorting.next_sort("shape", mixed=False), "az")     # saved earlier, shelf not mixed now
        self.assertEqual(sorting.NAMES["shape"], "Cart shape")

    def test_groups_in_the_editors_order_then_az(self):
        from cartshelf import shapes
        order = [m for m, _ in shapes.choices()]
        def on(title, media):
            return SimpleNamespace(title=title, key=title, system=SimpleNamespace(media=media))
        games = [on("Zelda", "disc"), on("Bravo", "gb"), on("alpha", "disc"), on("Mario", "gb"), on("Odd", "weird")]
        got = [(x.system.media, x.title) for x in sorting.sort_games(games, "shape")]
        first, second = sorted(("gb", "disc"), key=order.index)
        az = {"gb": ["Bravo", "Mario"], "disc": ["alpha", "Zelda"]}
        self.assertEqual(got, [(first, t) for t in az[first]] + [(second, t) for t in az[second]] + [("weird", "Odd")])
        self.assertTrue(sorting.mixed(games))
        self.assertFalse(sorting.mixed(games[1:2] + games[3:4]))

    def test_r1_offers_it_on_all_games_not_on_a_console_shelf(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        for sid in ("gb", "nes"):
            (roms / sid).mkdir(parents=True)
            for n in ("Alpha", "Bravo"):
                (roms / sid / f"{n}.zip").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        cfg.all_games_shelf = True
        app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)
        app.mode = "home"
        app.enter_shelf([x.id for x in app.shelves].index("gb"))
        seen = []
        for _ in range(7):
            app.on_action("r")
            seen.append(app.sort_of("gb"))
        self.assertNotIn("shape", seen)                                     # one shape: today's cycle
        app.mode = "home"
        app.enter_shelf([x.id for x in app.shelves].index("all"))
        for _ in range(6):
            app.on_action("r")
        self.assertEqual(app.sort_of("all"), "shape")                      # after Release year
        media = [x.system.media for x in app.shelf.games]
        self.assertEqual(len(media), 4)
        self.assertEqual(media[:2], [media[0]] * 2)                        # grouped
        self.assertNotEqual(media[0], media[2])
        app.build_shelves()                                                # remembered for this shelf
        self.assertEqual(app.sort_of("all"), "shape")
        app.render()


class ReleaseYearTests(unittest.TestCase):
    def test_year_read_from_gamelist(self):
        from cartshelf.library import scan
        with tempfile.TemporaryDirectory() as tmp:
            nes = Path(tmp) / "roms" / "nes"
            nes.mkdir(parents=True)
            for n in ("A", "B", "C"):
                (nes / f"{n}.nes").write_bytes(b"x")
            (nes / "gamelist.xml").write_text(
                "<gameList><game><path>./A.nes</path><releasedate>19870101T000000</releasedate></game>"
                "<game><path>./B.nes</path><releasedate>junk</releasedate></game></gameList>", encoding="utf-8")
            games = {x.title: x.year for x in scan(Path(tmp) / "roms", Path(tmp) / "labels")["nes"]}
            self.assertEqual(games, {"A": 1987, "B": None, "C": None})


class SystemsSortTests(unittest.TestCase):
    """The Systems page's order (owner, 2026-11-22): R1 cycles it, pinned shelves stay first."""

    def shelf(self, sid, n, title=None):
        return SimpleNamespace(id=sid, title=title or sid.upper(), games=[None] * n)

    def test_orders(self):
        shelves = [self.shelf("favorites", 2), self.shelf("recents", 3), self.shelf("nes", 5, "NES"),
                   self.shelf("snes", 9, "Super Nintendo"), self.shelf("gba", 1, "Game Boy Advance"),
                   self.shelf("ports", 4, "Ports")]
        ids = lambda name, **kw: [s.id for s in sorting.sort_shelves(shelves, name, **kw)]
        self.assertEqual(ids("default"), ["favorites", "recents", "nes", "snes", "gba", "ports"])
        self.assertEqual(ids("recent", recents=["gba:a.gba", "nes:b.nes", "gba:c.gba"]),
                         ["favorites", "recents", "gba", "nes", "snes", "ports"])
        self.assertEqual(ids("az"), ["favorites", "recents", "gba", "nes", "ports", "snes"])
        self.assertEqual(ids("games"), ["favorites", "recents", "snes", "nes", "ports", "gba"])
        self.assertEqual(ids("year"), ["favorites", "recents", "nes", "snes", "gba", "ports"])

    def test_cycle(self):
        seen = ["default"]
        for _ in range(5):
            seen.append(sorting.next_system_sort(seen[-1]))
        self.assertEqual(seen, ["default", "recent", "az", "games", "year", "default"])


class SystemsSortAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, n in (("nes", 1), ("snes", 3), ("gba", 2)):
            (roms / sid).mkdir(parents=True)
            for i in range(n):
                (roms / sid / f"G{i}.zip").write_bytes(b"x")
        self.data = Path(self.tmp.name) / "data"
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(self.data), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)
        self.app.mode = "home"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_r1_sorts_keeps_the_system_in_view_and_saves(self):
        app = self.app
        app.state.recents = ["gba:G0.zip"]
        app.build_shelves()
        app.home_i = [s.id for s in app.shelves].index("snes")
        app.home_cam = float(app.home_i)
        app.on_action("r")                                   # Recently used
        ids = [s.id for s in app.shelves if s.id not in ("favorites", "recents", "all")]
        self.assertEqual(ids[0], "gba")
        self.assertEqual(app.shelves[app.home_i].id, "snes")  # still looking at the same system
        self.assertEqual(app.home_cam, float(app.home_i))     # and no slide across the page
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["systems_sort"], "recent")
        self.assertEqual(app.toast[0], "Systems: Recently used")
        app.on_action("r")                                   # A-Z
        self.assertEqual([s.id for s in app.shelves if s.id not in ("favorites", "recents", "all", "add")],
                         ["gba", "nes", "snes"])             # Game Boy Advance, NES, Super Nintendo
        app.on_action("l")
        self.assertIsNotNone(app.search)                     # L1 still searches


if __name__ == "__main__":
    unittest.main()

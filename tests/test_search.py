"""Search across every system (owner, 2026-11-21: L1 / R1 opens it, matches live)."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import search  # noqa: E402


def game(title, sid="nes", key=None):
    return SimpleNamespace(title=title, key=key or f"{sid}:{title}",
                           system=SimpleNamespace(id=sid, name=sid.upper(), media="nes"))


GAMES = [game("Legend of Zelda, The"), game("Zelda II - The Adventure of Link"),
         game("Pokémon Red", "gb"), game("Super Mario Bros."), game("Mario Kart 64", "n64"),
         game("Dr. Mario", "gb")]


class FindTests(unittest.TestCase):
    def titles(self, q):
        return [g.title for g in search.find(GAMES, q)]

    def test_every_word_must_match_any_order(self):
        self.assertEqual(self.titles("zelda link"), ["Zelda II - The Adventure of Link"])
        self.assertEqual(self.titles("kart mario"), ["Mario Kart 64"])

    def test_best_first(self):
        # starts with > a word starts with > anywhere
        self.assertEqual(self.titles("mario"), ["Mario Kart 64", "Dr. Mario", "Super Mario Bros."])

    def test_accents_case_and_punctuation_are_ignored(self):
        self.assertEqual(self.titles("POKEMON"), ["Pokémon Red"])
        self.assertEqual(self.titles("dr mario"), ["Dr. Mario"])

    def test_empty_query_finds_nothing_and_duplicates_once(self):
        self.assertEqual(self.titles("  "), [])
        twice = GAMES + [GAMES[0]]
        self.assertEqual(len(search.find(twice, "legend")), 1)


class SearchScreenTests(unittest.TestCase):
    def test_typing_updates_live_and_ok_needs_matches(self):
        s = search.Search(GAMES)
        for ch in "zz":
            s.press_key(ch)
        self.assertEqual(s.results, [])
        self.assertIsNone(s.action("start"))           # nothing to show
        s.action("b")
        s.action("b")
        for ch in "zel":
            s.press_key(ch)
        self.assertEqual(len(s.results), 2)
        self.assertEqual(s.action("start"), "done")
        self.assertEqual(s.press_key("OK"), "done")

    def test_b_deletes_then_closes_and_select_closes(self):
        s = search.Search(GAMES, "ab")
        self.assertIsNone(s.action("b"))
        self.assertEqual(s.query, "a")
        s.action("b")
        self.assertEqual(s.action("b"), "close")
        self.assertEqual(search.Search(GAMES, "x").action("select"), "close")

    def test_dpad_wraps_and_a_types(self):
        s = search.Search(GAMES)
        s.row, s.col = 1, 0          # q
        s.action("left")             # wraps to p
        s.action("a")
        self.assertEqual(s.query, "p")
        s.action("y")                # space
        s.action("y")                # never two spaces
        self.assertEqual(s.query, "p ")

    def test_draws(self):
        pygame.display.init()
        pygame.font.init()
        from cartshelf import art
        art.reset_fonts()
        try:
            c = pygame.Surface((720, 480))
            s = search.Search(GAMES * 3, "a")
            search.draw(c, s)
            search.draw(c, search.Search(GAMES))
        finally:
            pygame.quit()


class SearchInAppTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("gb", ["Zelda Links Awakening", "Tetris"]), ("nes", ["Zelda II", "Contra"])):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / f"{n}.zip").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def type(self, words):
        for ch in words:
            self.app.search.press_key(ch)

    def test_l1_on_systems_page_searches_every_system_and_b_goes_back(self):
        # (R1 searched here too until 2026-11-22; now it sorts the Systems page: test_sorting)
        app = self.app
        app.mode = "home"
        app.home_i = [s.id for s in app.shelves].index("nes")
        app.on_action("l")
        self.assertIsNotNone(app.search)
        self.type("zelda")
        self.assertEqual({g.system.id for g in app.search.results}, {"gb", "nes"})
        app.render()                       # the search screen draws
        app.on_action("start")
        self.assertIsNone(app.search)
        self.assertEqual((app.mode, app.shelf.id), ("shelf", "search"))
        self.assertEqual(len(app.shelf.games), 2)
        app.render()
        app.on_action("down")              # no system switching from the matches
        self.assertEqual(app.shelf.id, "search")
        app.on_action("b")
        self.assertEqual(app.mode, "home")
        self.assertEqual(app.shelves[app.home_i].id, "nes")
        self.assertNotIn("search", [s.id for s in app.shelves])

    def test_l1_on_a_shelf_and_reopening_keeps_the_words(self):
        app = self.app
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gb"))
        app.on_action("l")
        self.type("contra")
        app.on_action("start")
        self.assertEqual(app.shelf.games[0].title, "Contra")
        app.on_action("r")                 # search again from the matches
        self.assertEqual(app.search.query, "contra")
        app.on_action("select")            # closed: still on the matches
        self.assertEqual(app.shelf.id, "search")
        app.on_action("b")
        self.assertEqual((app.mode, app.shelf.id), ("shelf", "gb"))
        app.on_action("down")              # Up / Down still switch systems
        self.assertEqual(app.shelf.id, "nes")

    def test_b_on_empty_search_closes(self):
        app = self.app
        app.mode = "home"
        app.on_action("l")
        app.on_action("b")
        self.assertIsNone(app.search)


if __name__ == "__main__":
    unittest.main()

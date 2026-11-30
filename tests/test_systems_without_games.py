"""Games & Library > Shelves > Systems without games (owner's pick A, 2026-11-30, from inner-menus-3-shelves-before-after.png): one row for
what were three (Add a system, Show empty systems, Demo games), Y = add one. The older settings map onto it and keep meaning the same; Hidden
keeps the user's added list, The ones I added brings it back."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import add_system, menus  # noqa: E402
from tests.test_add_system import Base  # noqa: E402


class Pc(Base):
    PROFILE = "pc"

    def row(self):
        page = next(i for i in menus.library_page(self.app).items if i.label == "Shelves").action()
        row = page.items[0]
        row.load()
        return page, row

    def test_one_row_for_three(self):
        page, row = self.row()
        labels = [i.label for i in page.items]
        self.assertEqual((labels[0], row.kind, row.alt_words), ("Systems without games", "choice", "Add one"))
        for old in ("Add a system", "Show empty systems", "Demo games"):
            self.assertNotIn(old, labels)
        self.assertEqual([k for k, _ in row.options], ["hidden", "added", "all", "demo"])
        self.assertEqual(row.value, "hidden")                                  # the default, as before: none shown

    def test_the_older_settings_read_as_before(self):
        cfg = self.app.cfg
        for show, added, demo, want in ((False, [], None, "hidden"), (False, ["gba"], None, "added"), (True, ["gba"], None, "all"),
                                        (True, [], True, "demo"), (False, [], True, "demo"), (False, [], False, "hidden")):
            cfg.show_empty_systems, cfg.shown_systems, cfg.demo_games, cfg.empty_systems = show, added, demo, ""
            self.assertEqual(add_system.mode(self.app), want, (show, added, demo))

    def test_each_choice_writes_what_it_stands_for(self):
        _, row = self.row()
        row.change("all")
        got = self.saved()
        self.assertEqual((got["empty_systems"], got["show_empty_systems"]), ("all", True))
        self.assertIn("gba", self.ids())                                       # an empty system, with 0 games
        row.change("demo")
        self.assertIs(self.saved()["demo_games"], True)
        row.change("hidden")
        got = self.saved()
        self.assertEqual((got["show_empty_systems"], got["demo_games"]), (False, False))
        self.assertNotIn("gba", self.ids())

    def test_hidden_keeps_the_added_ones_for_later(self):
        add_system.set_shown(self.app, "gba", True)
        _, row = self.row()
        self.assertEqual(row.value, "added")
        self.assertIn("gba", self.ids())
        row.change("hidden")
        self.assertNotIn("gba", self.ids())
        self.assertEqual(self.saved()["shown_systems"], ["gba"])               # kept
        row.change("added")
        self.assertIn("gba", self.ids())

    def test_adding_one_while_hidden_shows_the_added_ones(self):
        _, row = self.row()
        row.change("hidden")
        add_system.set_shown(self.app, "gba", True)
        self.assertEqual(add_system.mode(self.app), "added")
        self.assertIn("gba", self.ids())

    def test_y_adds_one(self):
        page, row = self.row()
        self.app.menu = page.load()
        self.app.menu_action("y")
        self.assertEqual(self.app.menu.title, add_system.TITLE)                # the Add a system list
        self.app.menu = page.load()
        page.items[0].change("all")
        self.app.menu_action("y")
        self.assertEqual(self.app.menu.title, "Shelves")
        self.assertIn("Every system shows already", self.app.toast[0])

    def test_it_draws(self):
        page, _ = self.row()
        self.app.menu = page.load()
        self.app.render()


class Handheld(Pc):
    PROFILE = "rg34xx-sp"

    def test_one_row_for_three(self):
        page, row = self.row()
        self.assertEqual(page.items[0].label, "Systems without games")
        self.assertEqual([k for k, _ in row.options], ["hidden", "added", "all"])     # no demo games here

    def test_the_older_settings_read_as_before(self):
        cfg = self.app.cfg
        cfg.demo_games, cfg.empty_systems = True, ""                          # (a PC's setting in a copied config: means nothing here)
        self.assertEqual(add_system.mode(self.app), "hidden")

    def test_each_choice_writes_what_it_stands_for(self):
        _, row = self.row()
        row.change("all")
        self.assertIn("gba", self.ids())
        row.change("demo")                                                    # not a choice here: nothing changes
        self.assertEqual(json.loads((self.base / "data" / "config.json").read_text())["empty_systems"], "all")


if __name__ == "__main__":
    unittest.main()

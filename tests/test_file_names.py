"""The ROM's file name under the title (owner, 2026-11-25, ROM hacks): per game on the Info card, per shelf in the shelf's own settings (2026-11-28)."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import compact_look, file_names, game_names, library_cache, menus, motion, rom_setup, ui  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.library import LinkGame  # noqa: E402

FILES = ("Alpha (Hard Mode v2).sfc", "Bravo.sfc", "Cargo [Hack by Someone - Long Edition v1.4b (Final)] (Alt 2).sfc")


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / "snes").mkdir(parents=True)
        for n in FILES:
            (self.base / "roms" / "snes" / n).write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.make()

    def make(self, config=None, state=None):
        data = self.base / "data"
        data.mkdir(exist_ok=True)
        if config is not None:
            (data / "config.json").write_text(json.dumps(config), encoding="utf-8")
        if state is not None:
            (data / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.a = App(load_config(str(self.base / "roms"), str(data), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.mode, self.a.menu = "home", None
        self.a.enter_shelf([s.id for s in self.a.shelves].index("snes"))
        return self.a

    def to(self, file):
        a = self.a
        a.state.positions[a.shelf.id] = next(i for i, g in enumerate(a.shelf.games) if g.path.name == file)
        return a.game

    def line(self):
        """The line under the title, as drawn."""
        got = []
        real = ui.ellipsize

        def seen(words, f, width):
            got.append(words)
            return real(words, f, width)
        self.a.t += 10
        with mock.patch.object(ui, "ellipsize", seen):
            self.a.render()
        drawn = [w for w in got if re.search(r"   \d+ / \d+", w)]
        self.assertTrue(drawn, got)
        return drawn[-1]

    def rows(self):
        from cartshelf import info_page
        got = {i.label: i for _, i in info_page.edit_items(self.a, self.a.game)}         # this game's: on its Info card
        got.update({i.label: i.load() or i for i in menus.file_names_row(self.a, self.a.shelf)})   # the shelf's: its own settings
        return got

    def saved(self, name):
        return json.loads((self.base / "data" / name).read_text(encoding="utf-8-sig"))


class Shelf(Base):
    def test_as_before(self):
        g = self.to(FILES[0])
        self.assertTrue(self.line().startswith(g.system.name + "   "))
        rows = self.rows()
        self.assertEqual(list(rows), ["Name", "Status", "Stars", "File name", f"File names on {g.system.name}"])   # the card's, then the shelf's
        self.assertEqual([rows["File name"].value, rows[f"File names on {g.system.name}"].value], ["", "off"])
        self.assertIn("Alpha (Hard Mode v2)", rows["File name"].help)

    def test_the_whole_shelf(self):
        g = self.to(FILES[0])
        self.rows()[f"File names on {g.system.name}"].change("on")
        self.assertEqual(self.saved("config.json")["file_names"], {"snes": "on"})
        self.assertTrue(self.line().startswith("Alpha (Hard Mode v2)   "))
        self.to("Bravo.sfc")
        self.assertTrue(self.line().startswith("Bravo   "))
        self.make()
        self.to(FILES[0])
        self.assertTrue(self.line().startswith("Alpha (Hard Mode v2)   "))
        self.rows()[f"File names on {g.system.name}"].change("off")
        self.assertEqual(self.saved("config.json")["file_names"], {})
        self.assertTrue(self.line().startswith(g.system.name))

    def test_one_game_and_its_own_choice_stays(self):
        g = self.to(FILES[0])
        self.rows()["File name"].change("on")
        self.assertEqual(self.saved("state.json")["file_names"], {g.key: True})
        self.assertTrue(self.line().startswith("Alpha (Hard Mode v2)   "))
        self.to("Bravo.sfc")
        self.assertTrue(self.line().startswith(g.system.name))
        b = self.a.game
        self.rows()["File name"].change("off")
        self.rows()[f"File names on {g.system.name}"].change("on")
        self.assertTrue(self.line().startswith(g.system.name))                     # its own choice wins
        self.rows()["File name"].change("")
        self.assertEqual(self.saved("state.json")["file_names"], {g.key: True})
        self.assertTrue(self.line().startswith("Bravo   "))
        self.make()
        self.to("Bravo.sfc")
        self.assertEqual(self.rows()["File name"].value, "")
        self.assertNotIn(b.key, self.a.state.file_names)

    def test_a_very_long_name_fits(self):
        self.to(FILES[2])
        self.rows()["File name"].change("on")
        self.assertTrue(self.line().startswith("Cargo [Hack by Someone"))
        self.a.render()

    def test_the_handheld_s_compact_shelf(self):
        g = self.to(FILES[0])
        self.assertTrue(compact_look._items(self.a.renderer, self.a)[5].startswith(g.system.name))
        self.rows()["File name"].change("on")
        self.assertTrue(compact_look._items(self.a.renderer, self.a)[5].startswith("Alpha (Hard Mode v2)   1 / 3"))

    def test_odd_values(self):
        for config, state in (({"file_names": ["snes"]}, {"file_names": ["x"]}), ({"file_names": "on"}, {"file_names": 5}),
                              ({"file_names": {"snes": 1}}, {"file_names": {"k": "yes"}}), ({"file_names": None}, {"file_names": None})):
            self.make(config, state)
            g = self.to(FILES[0])
            self.assertTrue(self.line().startswith(g.system.name), (config, state))
            rows = self.rows()
            self.assertEqual(rows["File name"].value, "")
            rows["File name"].change("on")
            rows[f"File names on {g.system.name}"].change("on")
            self.assertTrue(self.line().startswith("Alpha"))

    def test_only_same_names(self):
        """C2 (owner's mock): the file name only where two files have one title; a name of your own ends that."""
        (self.base / "roms" / "snes" / "Alpha.sfc").write_bytes(b"x")
        library_cache.path_for(self.base / "data").unlink(missing_ok=True)          # (fast start-up would show last time's games first)
        self.make()
        a, b = self.to("Alpha.sfc"), self.to(FILES[0])
        self.assertEqual(a.title, b.title)
        row = self.rows()[f"File names on {b.system.name}"]
        self.assertEqual([k for k, _ in row.options], ["off", "same", "on"])
        self.assertTrue(self.line().startswith(b.system.name))
        row.change("same")
        self.assertEqual(self.saved("config.json")["file_names"], {"snes": "same"})
        self.assertTrue(self.line().startswith("Alpha (Hard Mode v2)   "))
        self.to("Alpha.sfc")
        self.assertTrue(self.line().startswith("Alpha   "))
        self.to("Bravo.sfc")
        self.assertTrue(self.line().startswith(b.system.name))
        self.to("Alpha.sfc")
        game_names.put(self.a, self.a.game, "Alpha Classic")
        self.to(FILES[0])
        self.assertTrue(self.line().startswith(b.system.name))                        # not twins any more
        self.make()
        self.to(FILES[0])
        self.assertEqual((self.rows()[f"File names on {b.system.name}"].value, file_names.shown(self.a, self.a.game)), ("same", False))

    def test_not_for_games_that_are_no_file(self):
        steam = LinkGame(self.a.game.system, Path("C:/Games/X"), "X", None, "steam:70", uri="steam://rungameid/70")
        self.assertEqual(file_names.rows(self.a, steam), [])
        self.assertFalse(file_names.shown(self.a, steam))
        self.assertEqual(file_names.rows(self.a, None), [])

    def test_names(self):
        g = self.a.game
        for path, want in (("x/Alpha (Hard Mode v2).sfc", "Alpha (Hard Mode v2)"), ("x/A Game v1.2.zip", "A Game v1.2"),
                           ("x/A Folder Game", "A Folder Game"), ("x/Bravo. Return of Bravo", "Bravo. Return of Bravo"), ("x/Tab\there.sfc", "Tabhere")):
            with mock.patch.object(g, "path", Path(path)):
                self.assertEqual(file_names.name(g), want, path)


class Handheld(Shelf):
    profile = "rg34xx-sp"


if __name__ == "__main__":
    unittest.main()

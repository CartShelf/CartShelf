"""Your own name for a game (owner, 2026-11-25): This game > Info: Name on the card (2026-11-28). The file isn't renamed."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import game_names, library_cache, menus, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

FILES = ("Alpha (Hard Mode v2).sfc", "Bravo.sfc", "Cargo.sfc")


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

    def make(self, state=None):
        data = self.base / "data"
        data.mkdir(exist_ok=True)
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

    def row(self):
        from cartshelf import info_page
        items = info_page.edit_items(self.a, self.a.game)
        self.assertEqual([spot for spot, _ in items][:1] + [spot for spot, _ in items][-1:], ["name", "file"])
        return items[0][1]

    def titles(self):
        return [g.title for g in self.a.shelf.games]

    def saved(self):
        return json.loads((self.base / "data" / "state.json").read_text(encoding="utf-8-sig"))


class Names(Base):
    def test_rename_and_back(self):
        g = self.to("Bravo.sfc")
        row = self.row()
        self.assertEqual((row.kind, row.value), ("text", "Bravo"))
        row.set("  Zulu:\tHard   Mode ")
        self.assertEqual(self.a.game.title, "Zulu: Hard Mode")
        self.assertEqual(self.saved()["names"], {g.key: "Zulu: Hard Mode"})
        self.assertEqual(self.titles(), sorted(self.titles(), key=str.casefold))         # sorted by the new name
        self.assertTrue((self.base / "roms" / "snes" / "Bravo.sfc").is_file())          # the file stays as it was
        self.a.render()
        self.row().set("")
        self.assertEqual(self.a.game.title, "Bravo")
        self.assertEqual(self.saved()["names"], {})

    def test_its_own_name_again_is_no_name(self):
        g = self.to("Cargo.sfc")
        self.row().set("Cargo")
        self.assertNotIn(g.key, self.saved()["names"])

    def test_kept_after_a_restart_and_the_cache_keeps_the_file_s_own(self):
        g = self.to("Cargo.sfc")
        self.row().set("Delta")
        cache = library_cache.path_for(self.a.cfg.data_dir)
        library_cache.save(cache, self.a.library, self.a.cfg.roms_dir, self.a.cfg.labels_dir)
        self.assertIn('"Cargo"', cache.read_text(encoding="utf-8"))
        self.assertNotIn('"Delta"', cache.read_text(encoding="utf-8"))
        self.assertEqual(library_cache.signature(self.a.library)[g.key][1], "Cargo")      # a quiet rescan sees nothing new
        self.make()
        self.assertIn("Delta", self.titles())
        self.assertNotIn("Cargo", self.titles())

    def test_search_finds_the_new_name(self):
        self.to("Cargo.sfc")
        self.row().set("Delta Force Hack")
        found = [g.title for games in self.a.library.values() for g in games if "delta" in g.title.casefold()]
        self.assertEqual(found, ["Delta Force Hack"])

    def test_odd_values(self):
        key = next(g.key for g in self.a.shelf.games if g.path.name == "Bravo.sfc")
        for state in ({"names": ["x"]}, {"names": "x"}, {"names": {key: 5}}, {"names": {key: ""}}, {"names": {key: "\x00\x07"}}, {"names": None}):
            self.make(state)
            self.assertIn("Bravo", self.titles(), state)
            self.a.render()
        self.make({"names": {key: "x" * 500}})
        self.assertIn("x" * game_names.MAX, self.titles())

    def test_not_for_a_demo(self):
        self.assertIsNone(game_names.row(self.a, None))


class Handheld(Names):
    profile = "rg34xx-sp"


if __name__ == "__main__":
    unittest.main()

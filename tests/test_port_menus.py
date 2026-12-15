"""The ports' Achievements row and page (port_menus.py + ra_look's port mode, 2026-12-01). Made-up ports and files only."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import port_achievements as pa  # noqa: E402
from cartshelf import port_menus as pm  # noqa: E402
from cartshelf import port_readers as pr  # noqa: E402
from cartshelf import ra_look  # noqa: E402

T = 1700049600          # a made-up time (15 Nov 2023, midday UTC): never real data in tests


def game(roms, script, title="Game"):
    return SimpleNamespace(system=SimpleNamespace(id="ports"), path=Path(roms, "ports", script), title=title,
                           key="ports/" + script)


class Base(unittest.TestCase):
    def setUp(self):
        pr.clear()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms = Path(tmp.name, "roms")
        (self.roms / "ports").mkdir(parents=True)
        self.app = SimpleNamespace(cfg=SimpleNamespace(data_dir=Path(tmp.name, "data"), ra_view="list",
                                                       port_ach_sort="game"))

    def portmaster(self, folder, script, data=None):
        d = self.roms / "ports" / folder
        d.mkdir()
        (d / "port.json").write_text(json.dumps({"items": [script, folder + "/"], "attr": {"title": folder}}),
                                     encoding="utf-8")
        if data is not None:
            pa.save(d / pa.FILE, data)
        return d

    def imported(self):
        d = pa.empty("Made Up", 123)
        pa.set_list(d, [{"api": "a", "title": "Alpha", "desc": "First", "icon": "aaaaaaaaaaaa.jpg"},
                        {"api": "b", "title": "Beta", "desc": "Second"},
                        {"api": "c", "title": "Gamma", "desc": "Secret", "hidden": True}])
        pa.add_earned(d, {"a": T}, "steam")
        pa.set_rarity(d, {"a": 62.4, "b": 1.1}, "2026-12-01")
        return d


class RowTests(Base):
    def test_portmaster_port_with_an_import_is_display_only(self):
        self.portmaster("madeup", "Made Up.sh", self.imported())
        row = pm.game_row(self.app, game(self.roms, "Made Up.sh"))
        self.assertEqual(row.label, "Achievements   1 / 3 (from Steam)")
        self.assertIn("can't record new ones", row.help)

    def test_a_reader_port_shows_at_zero(self):
        (self.roms / "ports" / "diceydungeons").mkdir()
        row = pm.game_row(self.app, game(self.roms, "Dicey Dungeons.sh"))
        self.assertEqual(row.label, "Achievements   none yet")
        self.assertEqual(row.help, pm.HELP)

    def test_no_row_for_a_port_with_nothing_or_a_non_port(self):
        self.portmaster("plain", "Plain.sh")
        self.assertIsNone(pm.game_row(self.app, game(self.roms, "Plain.sh")))
        other = SimpleNamespace(system=SimpleNamespace(id="gba"), path=Path(self.roms, "gba", "x.gba"), title="x")
        self.assertIsNone(pm.game_row(self.app, other))

    def test_the_games_own_unlocks_are_recorded_when_the_row_is_read(self):
        d = self.roms / "ports" / "diceydungeons"
        p = d.joinpath(*pr.DICEY)
        p.parent.mkdir(parents=True)
        p.write_text('<data><achievement id="challenges" achieved="true"/></data>', encoding="utf-8")
        row = pm.game_row(self.app, game(self.roms, "Dicey Dungeons.sh"))
        self.assertEqual(row.label, "Achievements   1 / 1")
        self.assertEqual(pa.load(d / pa.FILE)["earned"]["challenges"]["where"], "sp")

    def test_after_game(self):
        self.assertEqual(pm.after_game(SimpleNamespace(system=SimpleNamespace(id="gba"), path="x.gba")), 0)
        d = self.roms / "ports" / "sonicmania"
        d.mkdir()
        import struct
        (d / "Achievements.bin").write_bytes(struct.pack("<256i", *([0] * 6 + [1] + [0] * 249)))
        self.assertEqual(pm.after_game(game(self.roms, "Sonic Mania.sh")), 1)
        self.assertEqual(pm.after_game(game(self.roms, "Sonic Mania.sh")), 0)


class PageTests(Base):
    def test_rows_in_port_mode(self):
        rows = {r["api"]: r for r in pm.page_rows(self.imported())}
        a, b, c = rows["a"], rows["b"], rows["c"]
        self.assertEqual((a["value"], a["earned"], a["badge"]), ("62.4%", pm._day(T) + " on Steam", "aaaaaaaaaaaa.jpg"))
        self.assertEqual(a["colour"], pa.rarity(62.4)[1])
        self.assertEqual(b["detail"], "Super rare: 1.1% of Steam players (1 Dec 2026)")
        self.assertEqual((c["value"], c["colour"], c["description"]), ("", pa.UNKNOWN, "Hidden until it's earned."))
        self.assertIn("not known", c["detail"])

    def test_y_cycles_game_locked_rarest_and_keeps_the_choice(self):
        self.portmaster("madeup", "Made Up.sh", self.imported())
        menu = pm.game_page(self.app, game(self.roms, "Made Up.sh", "Made Up"))
        self.assertEqual([a["api"] for a in menu.ra_rows], ["a", "b", "c"])
        self.assertEqual(menu.port_side, "1 from Steam  ·  0 on this SP")
        menu.sel = 1                                                     # Beta
        menu.items[0].alt()
        self.assertEqual(self.app.cfg.port_ach_sort, "locked")
        self.assertEqual(menu.ra_rows[menu.sel]["api"], "b")
        menu.items[0].alt()
        self.assertEqual([a["api"] for a in menu.ra_rows], ["b", "a", "c"])     # rarest first, unknown last
        menu.items[0].alt()
        self.assertEqual(self.app.cfg.port_ach_sort, "game")

    def test_empty_page_says_what_to_do(self):
        self.portmaster("madeup", "Made Up.sh", pa.empty())
        menu = pm.game_page(self.app, game(self.roms, "Made Up.sh"))
        self.assertIn("CartShelf Helper", menu.ra_note)

    def test_page_draws_in_list_and_grid_with_badges(self):
        d = self.portmaster("madeup", "Made Up.sh", self.imported())
        (d / pa.ICONS).mkdir()
        pic = pygame.Surface((64, 64), 0, 24)
        pic.fill((200, 40, 40))
        pygame.image.save(pic, str(d / pa.ICONS / "aaaaaaaaaaaa.jpg"))
        from cartshelf import art
        pygame.init()                       # fonts too: the test must not depend on another module having started them
        art.reset_fonts()
        pygame.display.set_mode((720, 480))
        c = pygame.Surface((720, 480))
        menu = pm.game_page(self.app, game(self.roms, "Made Up.sh", "Made Up"))
        for view in ("list", "grid"):
            self.app.cfg.ra_view = view
            pm.draw_game_page(c, menu)
        grey = pm.badge_loader(d)("aaaaaaaaaaaa.jpg", True, 48)
        r, g, b, _ = grey.get_at((24, 24))
        self.assertEqual((r, g, b, grey.get_size()), (r, r, r, (48, 48)))
        self.assertIsNone(pm.badge_loader(d)("../../etc.jpg", False, 48))
        self.assertIsNone(pm.badge_loader(d)("missing.jpg", False, 48))


class RaLookPortMode(unittest.TestCase):
    def test_rare_sort_and_values(self):
        rows = [{"api": "x", "pct": 9.0}, {"api": "y", "pct": None}, {"api": "z", "pct": 1.0}]
        self.assertEqual([a["api"] for a in ra_look.sorted_rows(rows, "rare")], ["z", "x", "y"])
        self.assertEqual(ra_look._value({"value": "1%", "points": 5}), "1%")
        self.assertEqual(ra_look._value({"points": 5}), "5")
        self.assertEqual(ra_look._colour({"colour": (1, 2, 3), "points": 50}), (1, 2, 3))
        self.assertEqual(ra_look._colour({"points": 50}), ra_look.band_colour(50))


if __name__ == "__main__":
    unittest.main()

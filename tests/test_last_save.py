"""last_save.py (2026-12-05): "Last saved: 2 days ago, slot 3" on the info card. MADE-UP save files only."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from cartshelf import info_page, last_save

NOW = 1_800_000_000.0


def put(path: Path, age_s: float, size: int = 64) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)
    os.utime(path, (NOW - age_s, NOW - age_s))
    return path


def game(roms: Path, system: str, name: str, uri=None):
    return SimpleNamespace(system=SimpleNamespace(id=system, name=system.upper(), color=(1, 2, 3)),
                           path=roms / system / name, title=name, key=f"{system}/{name}", year=None, uri=uri)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.saves = self.base / "saves"
        self.roms = self.base / "roms"


class RetroArchTests(Base):
    def test_newest_of_srm_states_and_auto(self):
        g = game(self.roms, "gba", "Made Up Quest.gba")
        put(self.saves / "gba" / "Made Up Quest.srm", 5 * 86400)
        put(self.saves / "gba" / "Made Up Quest.state3", 2 * 86400)
        put(self.saves / "gba" / "Made Up Quest.state.auto", 9 * 86400)
        found = last_save.retroarch(self.saves, g)
        self.assertEqual(found[1], "slot 3")
        self.assertEqual(last_save.words(found, NOW), "2 days ago, slot 3")

    def test_kinds_of_save_and_none(self):
        g = game(self.roms, "snes", "Pixel Knights.sfc")
        self.assertIsNone(last_save.retroarch(self.saves, g))
        self.assertEqual(last_save.words(None), "none yet")
        put(self.saves / "snes" / "Pixel Knights.state", 3600 * 3)
        self.assertEqual(last_save.words(last_save.retroarch(self.saves, g), NOW), "3 hours ago, slot 0")
        put(self.saves / "snes" / "Pixel Knights.state.auto", 60)
        self.assertEqual(last_save.words(last_save.retroarch(self.saves, g), NOW), "just now (auto save)")
        put(self.saves / "snes" / "Pixel Knights.srm", 10)
        self.assertEqual(last_save.words(last_save.retroarch(self.saves, g), NOW), "just now (in-game save)")

    def test_a_stub_file_is_not_a_save(self):
        g = game(self.roms, "gb", "Tiny.gb")
        put(self.saves / "gb" / "Tiny.srm", 60, size=4)
        self.assertIsNone(last_save.retroarch(self.saves, g))


class PortTests(Base):
    def test_known_port_save_and_settings_ignored(self):
        conf = self.roms / "ports" / "diceydungeons" / "conf" / "local" / "Terry Cavanagh Games" / "diceydungeons"
        put(conf / "diceysettings.json", 60)                          # a settings file: never a save
        self.assertIsNone(last_save.port(self.roms, "Dicey Dungeons.sh"))
        put(conf / "continuesave.json", 86400 * 4)
        self.assertEqual(last_save.words(last_save.port(self.roms, "Dicey Dungeons.sh"), NOW), "4 days ago")

    def test_unknown_port_or_link_game_has_no_row(self):
        cfg = SimpleNamespace(profile="rg34xx-sp", data_dir=self.base)
        self.assertIsNone(last_save.for_game(cfg, game(self.roms, "ports", "Someone Else.sh")))
        self.assertIsNone(last_save.for_game(cfg, game(self.roms, "steam", "x", uri="steam://rungameid/1")))


class PlaceTests(Base):
    def test_pc_without_a_saves_folder_shows_nothing_dev_run_with_one_does(self):
        cfg = SimpleNamespace(profile="pc", data_dir=self.base)
        g = game(self.roms, "gba", "Made Up Quest.gba")
        self.assertIsNone(last_save.for_game(cfg, g))
        (self.base / "saves" / "gba").mkdir(parents=True)
        self.assertEqual(last_save.for_game(cfg, g), "none yet")


class CardTests(Base):
    def test_the_card_row(self):
        st = SimpleNamespace(plays={}, is_favorite=lambda k: False, is_hidden=lambda k: False)
        g = game(self.roms, "gba", "Made Up Quest.gba")
        rows = dict(info_page.build(g, st, details=False, saved="2 days ago, slot 3")["rows"])
        self.assertEqual(rows["Last saved"], "2 days ago, slot 3")
        self.assertNotIn("Last saved", dict(info_page.build(g, st, details=False)["rows"]))


if __name__ == "__main__":
    unittest.main()

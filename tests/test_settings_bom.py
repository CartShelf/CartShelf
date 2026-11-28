"""A settings file changed by hand and saved with a mark before the text (a "BOM": Windows PowerShell, some editors) is read like any other (2026-11-24)."""
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import backup, config, desk, folders, key_migrate, rom_setup, safe_fs  # noqa: E402
from cartshelf.pc import crash_log, emulators  # noqa: E402
from cartshelf.state import State  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

BOM = b"\xef\xbb\xbf"


class Bom(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        for x in (safe_fs._lost, safe_fs._blocked, safe_fs._damaged, safe_fs._failing):
            x.clear()
            self.addCleanup(x.clear)
        safe_fs.SAYS.clear()
        self.addCleanup(safe_fs.SAYS.clear)

    def put(self, name, value):
        (self.data / name).write_bytes(BOM + json.dumps(value).encode("utf-8"))

    def whole(self):
        """Nothing was told, nothing kept aside."""
        self.assertEqual(list(safe_fs.SAYS), [])
        self.assertFalse((self.data / safe_fs.UNREADABLE).exists())

    def test_config(self):
        self.put("config.json", {"kiosk": False, "games_zoom": "largest", "roms_dir": str(self.data)})
        cfg = config.load_config(None, str(self.data), dry_run=True, windowed=True, profile="pc")
        self.assertEqual((cfg.games_zoom, cfg.roms_dir), ("largest", self.data))
        config.save_setting(cfg, "kiosk", True)                       # the rest is kept, the mark is gone
        raw = (self.data / "config.json").read_bytes()
        self.assertFalse(raw.startswith(BOM))
        self.assertEqual({k: json.loads(raw)[k] for k in ("kiosk", "games_zoom")}, {"kiosk": True, "games_zoom": "largest"})
        self.whole()

    def test_the_rom_question_is_not_asked_again(self):
        self.put("config.json", {"roms_dir": "D:/ROMs"})
        self.assertFalse(rom_setup.needed(SimpleNamespace(profile="pc", rom_setup="", data_dir=self.data)))

    def test_the_other_settings(self):
        self.put("state.json", {"favorites": ["nes:A"]})
        self.assertEqual(State.load(self.data / "state.json").favorites, ["nes:A"])
        self.put("theme.json", {"preset": "arcade", "bar_mode": "all"})
        self.assertEqual(Theme.load(self.data / "theme.json").bar_mode, "all")
        self.put("folders.json", {"folders": []})
        folders.load(self.data)
        self.put("desk.json", {"stickers": []})
        desk.load(desk.path_for(self.data))
        self.whole()

    def test_emulators(self):
        self.put("emulators.json", {"systems": {"nes": {"commands": [["Mine", "mine.exe %ROM%"]], "default": "Mine"}}, "games": {"nes:A": "Mine"}})
        table = emulators.load_user(self.data / "emulators.json")
        self.assertIn("nes", table.systems)
        self.assertEqual(key_migrate._emulator_games(SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data))), {"nes:A": "Mine"})

    def test_log_ins_never_stand_in_the_crash_log(self):
        self.put("accounts.json", {"ss_password": "hunter22hunter"})
        self.assertIn("hunter22hunter", crash_log._values(self.data))

    def test_a_backup_of_it_can_be_put_back(self):
        self.put("theme.json", {"preset": "arcade"})
        made = backup.make_backup(self.data, self.data / "out.zip")
        self.assertEqual(backup.plan_restore(made, self.data)["items"], [("theme.json", "same")])
        self.assertEqual(json.loads(zipfile.ZipFile(made).read("theme.json")), {"preset": "arcade"})

    def test_a_cart_folder_s_list(self):
        from cartshelf import art
        import pygame
        pygame.init()
        pygame.display.set_mode((8, 8))
        self.addCleanup(art.set_cart_dirs, list(art._cart_dirs))
        pygame.image.save(pygame.Surface((20, 30), pygame.SRCALPHA), str(self.data / "nes.png"))
        self.put("carts.json", {"nes": {"label": [0.1, 0.1, 0.8, 0.5]}})
        art.set_cart_dirs([self.data])
        self.assertIsNotNone(art.template("nes"))

    def test_really_damaged_is_as_ever(self):
        (self.data / "config.json").write_bytes(BOM + b"{\"kiosk\": ")
        with self.assertLogs("cartshelf.config", "ERROR"):
            cfg = config.load_config(None, str(self.data), dry_run=True, windowed=True, profile="pc")
        self.assertFalse(cfg.kiosk)
        self.assertTrue(safe_fs.damaged(self.data / "config.json"))
        config.save_setting(cfg, "kiosk", True)                       # the damaged one is kept aside first
        self.assertEqual([p.read_bytes() for p in safe_fs.copies(self.data / "config.json")], [BOM + b"{\"kiosk\": "])


if __name__ == "__main__":
    unittest.main()

"""START on a game > Emulator (owner, 2026-11-22): a per-game emulator / core in knulli.conf, the way
EmulationStation writes it (Dr. Mario 64 crashed on Knulli's default N64 core)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf.device import BatoceraConf  # noqa: E402

CONF = """# Knulli settings
global.ratio=auto
n64["Paper Mario (USA).z64"].emulator=mupen64plus
n64["Paper Mario (USA).z64"].core=glide64mk2
n64["Paper Mario (USA).z64"].frameskip=1
"""
CORES = {"n64": [("libretro", "parallel_n64"), ("libretro", "mupen64plus-next"), ("mupen64plus", "glide64mk2"),
                 ("mupen64plus", "rice")]}


class ConfKeyTests(unittest.TestCase):
    def test_keys_with_spaces_and_brackets_are_read_and_replaced_not_duplicated(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "knulli.conf"
            path.write_text(CONF, encoding="utf-8")
            conf = BatoceraConf(path)
            key = 'n64["Paper Mario (USA).z64"].core'
            self.assertEqual(conf.get(key), "glide64mk2")
            conf.set(key, "rice")
            text = path.read_text(encoding="utf-8")
            self.assertEqual(text.count(key), 1)
            self.assertIn(f"{key}=rice", text)
            self.assertIn("frameskip=1", text)                 # other lines untouched
            conf.set(key, "")
            self.assertNotIn(key, path.read_text(encoding="utf-8"))
            self.assertEqual(conf.get("global.ratio"), "auto")


class GameEmulatorMenuTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "n64").mkdir(parents=True)
        (roms / "n64" / "Dr. Mario 64 (USA).zip").write_bytes(b"x")
        (roms / "ports").mkdir()
        (roms / "ports" / "Game.sh").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        self.app = App(cfg, headless=True)
        self.app.device.conf.path.write_text(CONF, encoding="utf-8")
        self.app.device.cores = lambda: CORES

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def open_game(self, sid):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))

    def test_pick_an_emulator_for_one_game_then_back_to_default(self):
        from cartshelf import menus
        self.open_game("n64")
        labels = [i.label for i in menus.this_game(self.app, self.app.game).items]   # START > This game
        self.assertIn("Emulator", labels)
        menu = menus.game_emulator(self.app, self.app.game)
        item = menu.items[0]
        self.assertEqual(item.options[0], ("", "System default: parallel_n64 (libretro)"))
        self.assertEqual(item.get(), "")
        item.set("mupen64plus/glide64mk2")
        conf = self.app.device.conf
        self.assertEqual(conf.get('n64["Dr. Mario 64 (USA).zip"].emulator'), "mupen64plus")
        self.assertEqual(conf.get('n64["Dr. Mario 64 (USA).zip"].core'), "glide64mk2")
        self.assertEqual(item.get(), "mupen64plus/glide64mk2")
        self.assertEqual(conf.get('n64["Paper Mario (USA).z64"].core'), "glide64mk2")   # others kept
        item.set("")
        self.assertEqual(conf.get('n64["Dr. Mario 64 (USA).zip"].emulator'), "")
        self.assertNotIn("Dr. Mario", conf.path.read_text(encoding="utf-8"))

    def test_system_default_follows_a_per_system_choice(self):
        from cartshelf import menus
        self.app.device.conf.set("n64.emulator", "mupen64plus")
        self.app.device.conf.set("n64.core", "rice")
        self.open_game("n64")
        item = menus.game_emulator(self.app, self.app.game).items[0]
        self.assertEqual(item.options[0][1], "System default: rice (mupen64plus)")

    def test_ports_have_no_emulator_item(self):
        from cartshelf import menus
        self.open_game("ports")
        self.assertNotIn("Emulator", [i.label for i in menus.this_game(self.app, self.app.game).items])


if __name__ == "__main__":
    unittest.main()

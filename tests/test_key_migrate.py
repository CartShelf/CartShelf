"""Saved game keys follow a game whose file changed extension (key_migrate.py; manager / owner 2026-11-22:
the SP's PS1 .7z games become .chd). Only a gone file with exactly one same-name successor on its shelf moves."""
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

from cartshelf import folders, key_migrate  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

OLD, NEW = "psx:Crash Bandicoot (USA).7z", "psx:Crash Bandicoot (USA).chd"


class KeyMigrateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        self.data = Path(self.tmp.name) / "data"
        (self.roms / "psx").mkdir(parents=True)
        (self.roms / "nes").mkdir(parents=True)
        (self.roms / "nes" / "A.nes").write_bytes(b"x")
        self.psx = self.roms / "psx"
        (self.psx / "Crash Bandicoot (USA).7z").write_bytes(b"x")
        (self.psx / "Spyro (USA).7z").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def make(self, profile="rg34xx-sp"):
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile)
        app = App(cfg, headless=True)
        app.cfg.animations = False
        return app

    def save_everything(self, app, key=OLD):
        app.state.favorites[:] = [key, "nes:A.nes"]
        app.state.recents[:] = ["nes:A.nes", key]
        app.state.save()
        app.theme.cart_games[key] = {"colour": "#ff0000", "finish": "glitter"}
        app.theme.save()
        folders.new(self.data, "Couch", games=["nes:A.nes", key])
        conf = app.device.conf
        conf.set('psx["Crash Bandicoot (USA).7z"].core', "swanstation")
        conf.set('psx["Crash Bandicoot (USA).7z"].emulator', "libretro")
        conf.set('psx["Spyro (USA).7z"].core', "pcsx_rearmed")
        return conf

    def to_chd(self, name="Crash Bandicoot (USA)"):
        (self.psx / f"{name}.7z").unlink()
        (self.psx / f"{name}.chd").write_bytes(b"x")

    def test_a_7z_that_became_chd_takes_all_its_saved_data_along(self):
        app = self.make()
        conf = self.save_everything(app)
        self.to_chd()
        with self.assertLogs("cartshelf.key_migrate", "INFO") as logs:
            app.rescan()
        self.assertIn(f"{OLD} -> {NEW}", "\n".join(logs.output))
        again = self.make()                                   # read back from the files
        self.assertEqual(again.state.favorites, [NEW, "nes:A.nes"])
        self.assertEqual(again.state.recents, ["nes:A.nes", NEW])
        self.assertEqual(again.theme.cart_games, {NEW: {"colour": "#ff0000", "finish": "glitter"}})
        self.assertEqual(folders.load(self.data)["folders"][0]["games"], ["nes:A.nes", NEW])
        self.assertEqual(conf.get('psx["Crash Bandicoot (USA).chd"].core'), "swanstation")
        self.assertEqual(conf.get('psx["Crash Bandicoot (USA).chd"].emulator'), "libretro")
        self.assertEqual(conf.get('psx["Crash Bandicoot (USA).7z"].core'), "")
        self.assertEqual(conf.get('psx["Spyro (USA).7z"].core'), "pcsx_rearmed")     # its game is still there
        self.assertIn(NEW, [g.key for s in app.shelves if s.id == "favorites" for g in s.games])
        self.assertEqual(key_migrate.migrate(app), {})                               # done once: nothing left

    def test_a_quick_start_moves_them_when_the_quiet_scan_comes_in(self):
        app = self.make()
        self.save_everything(app)
        pygame.quit()
        self.to_chd()
        app = self.make()
        if app._quiet is None:
            self.skipTest("quick start is off in this profile")
        self.assertIn(OLD, app.state.favorites)                                     # the saved library: not yet
        import time
        for _ in range(200):
            if app._quiet["done"]:
                break
            time.sleep(0.02)
        app._finish_quiet_scan()
        for _ in range(20):            # the swap's other pieces, one per update
            if not app._quiet_steps:
                break
            app._finish_quiet_scan()
        self.assertEqual(app.state.favorites, [NEW, "nes:A.nes"])

    def test_a_game_on_the_new_key_keeps_its_own_look(self):
        app = self.make()
        self.save_everything(app)
        app.theme.cart_games[NEW] = {"colour": "#00ff00"}
        app.theme.save()
        self.to_chd()
        app.rescan()
        self.assertEqual(app.theme.cart_games[NEW], {"colour": "#00ff00"})
        self.assertIn(OLD, app.theme.cart_games)                                    # left, not lost
        self.assertEqual(app.state.favorites, [NEW, "nes:A.nes"])

    def test_two_games_with_that_name_mean_nothing_moves(self):
        app = self.make()
        self.save_everything(app)
        (self.psx / "Crash Bandicoot (USA).7z").unlink()
        (self.psx / "Crash Bandicoot (USA).chd").write_bytes(b"x")
        (self.psx / "Crash Bandicoot (USA).cue").write_bytes(b"x")
        before = {n: (self.data / n).read_bytes() for n in ("theme.json", "folders.json")}
        app.rescan()
        self.assertEqual(app.state.favorites[0], OLD)
        for n, raw in before.items():
            self.assertEqual((self.data / n).read_bytes(), raw, n)
        # (state.json does change: the two unmatched files are New Games, item 9; nothing moved)
        self.assertCountEqual(app.state.new_games, [NEW, "psx:Crash Bandicoot (USA).cue"])

    def test_a_missing_card_or_an_other_shelf_moves_nothing(self):
        app = self.make()
        self.save_everything(app)
        for p in self.psx.iterdir():
            p.unlink()
        (self.roms / "nes" / "Crash Bandicoot (USA).nes").write_bytes(b"x")         # same name, other shelf
        app.rescan()
        self.assertEqual(app.state.favorites[0], OLD)

    def test_plan_rules(self):
        (self.psx / "Crash Bandicoot (USA).7z").unlink()
        lib ={"psx": [mock.Mock(key=NEW, path=self.psx / "Crash Bandicoot (USA).chd")],
               "steam": [mock.Mock(key="steam:220", path=self.roms)]}
        self.assertEqual(key_migrate.plan([OLD, "steam:440", "psx:Gone.7z", "", NEW], lib), {OLD: NEW})
        (self.psx / "Crash Bandicoot (USA).7z").write_bytes(b"x")                    # old file still on the card
        self.assertEqual(key_migrate.plan([OLD], lib), {})
        self.assertIsNone(key_migrate.split("steam:220"))
        self.assertIsNone(key_migrate.split("psx:Dr. Mario 64 (USA)"))
        self.assertEqual(key_migrate.split("psx:sub/Name.7z"), ("psx:sub/Name", ".7z"))

    def test_pc_build_moves_its_own_emulator_choice(self):
        app = self.make("pc")
        app.state.favorites[:] = [OLD]
        (self.data / "emulators.json").write_text(json.dumps({"systems": {"psx": "x"}, "games": {OLD: "DuckStation"}}),
                                                  encoding="utf-8")
        self.to_chd()
        app.rescan()
        data = json.loads((self.data / "emulators.json").read_text(encoding="utf-8"))
        self.assertEqual(data, {"systems": {"psx": "x"}, "games": {NEW: "DuckStation"}})

    def test_a_broken_settings_file_never_stops_the_start(self):
        app = self.make()
        self.save_everything(app)
        self.to_chd()
        with mock.patch.object(app.state, "save", side_effect=RuntimeError("disk")):
            with self.assertLogs("cartshelf.key_migrate", "ERROR"):
                app.rescan()
        self.assertTrue(app.shelves)

    def test_the_self_test_leaves_the_real_files_alone(self):
        from cartshelf import selftest
        app = self.make()
        self.save_everything(app)
        self.to_chd()
        pygame.quit()
        before = {n: (self.data / n).read_bytes() for n in ("state.json", "theme.json", "folders.json")}
        with mock.patch.dict(os.environ, {"CARTSHELF_PROFILE": "rg34xx-sp"}):
            code = selftest.run(self.data, self.roms, profile="rg34xx-sp")
        self.assertEqual(code, 0, (self.data / selftest.REPORT).read_text(encoding="utf-8"))
        for n, raw in before.items():
            self.assertEqual((self.data / n).read_bytes(), raw, n)


if __name__ == "__main__":
    unittest.main()

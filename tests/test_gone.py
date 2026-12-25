"""Games whose file is gone leave the shelf by themselves (gone.py, 2026-12-24): the shown shelf is looked at, a started one says so, play
time is kept, and a games card that is missing for a moment never empties a shelf."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import gone, launcher, library, library_cache  # noqa: E402


class Base(unittest.TestCase):
    PORTS = 6

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms, self.data = base / "roms", base / "data"
        self.data.mkdir()
        (self.roms / "ports").mkdir(parents=True)
        (self.roms / "nes").mkdir()
        (self.roms / "ports" / "_info.txt").write_text("x")
        for i in range(self.PORTS):
            (self.roms / "ports" / f"Port {i}.sh").write_text("#!/bin/sh\n")
        for n in "AB":
            (self.roms / "nes" / f"{n}.nes").write_bytes(b"x")

    def tearDown(self):
        for t in threading.enumerate():
            if t.name in ("gone-look", "quiet-rescan"):
                t.join(10)
        pygame.quit()
        self.tmp.cleanup()

    def port(self, i):
        return self.roms / "ports" / f"Port {i}.sh"

    def scan(self):
        return library.scan(self.roms, self.data / "labels")


class Rules(Base):
    def find(self, games, lib=None):
        lib = lib or self.lib
        return [g.path.name for g in gone.find(games, [g.path for s in lib.values() for g in s], self.roms, wait=self.wait)]

    def setUp(self):
        super().setUp()
        self.lib = self.scan()
        self.waited = []
        self.wait = self.waited.append

    def test_only_the_missing_ones(self):
        self.assertEqual(self.find(self.lib["ports"]), [])
        self.assertEqual(self.waited, [])                         # nothing missing: no second look
        self.port(2).unlink()
        self.assertEqual(self.find(self.lib["ports"]), ["Port 2.sh"])
        self.assertEqual(self.waited, [gone.CONFIRM_S])

    def test_a_file_back_at_the_second_look_stays(self):
        self.port(2).rename(self.roms / "away")
        self.wait = lambda s: (self.roms / "away").rename(self.port(2))
        self.assertEqual(self.find(self.lib["ports"]), [])

    def test_a_missing_card_takes_nothing_off(self):
        games = self.lib["ports"]
        for what in ("the whole folder", "an empty mount point", "stub folders of the other card"):
            with self.subTest(what=what):
                away = self.roms.with_name("card")
                self.roms.rename(away)
                if what != "the whole folder":
                    self.roms.mkdir()
                if what.startswith("stub"):
                    for n in ("ports", "nes"):
                        (self.roms / n).mkdir()
                        (self.roms / n / "_info.txt").write_text("x")
                self.assertEqual(self.find(games), [])
                self.assertEqual(self.find(games[:1]), [])
                self.assertFalse(gone.really(games[0].path, [g.path for g in games], self.roms, started=True))
                shutil.rmtree(self.roms, ignore_errors=True)
                away.rename(self.roms)

    def test_a_read_error_says_nothing(self):
        self.port(2).unlink()
        with mock.patch.object(gone.os, "stat", side_effect=OSError(5, "Input/output error")):
            self.assertIsNone(gone.missing(self.port(2)))
            self.assertEqual(self.find(self.lib["ports"]), [])
        with mock.patch.object(gone.os, "listdir", side_effect=OSError(5, "Input/output error")):
            self.assertEqual(self.find(self.lib["ports"]), [])

    def test_most_of_a_shelf_at_once_looks_like_the_card(self):
        for i in range(4):
            self.port(i).unlink()
        with self.assertLogs("cartshelf.gone", "WARNING"):
            self.assertEqual(self.find(self.lib["ports"]), [])

    def test_the_only_game_of_a_system_needs_the_card_there(self):
        (self.roms / "gb").mkdir()
        (self.roms / "gb" / "_info.txt").write_text("x")
        (self.roms / "gb" / "One.gb").write_bytes(b"x")
        lib = self.scan()
        (self.roms / "gb" / "One.gb").unlink()
        self.assertEqual(self.find(lib["gb"], lib), ["One.gb"])
        (self.roms / "gb" / "_info.txt").unlink()                 # an empty folder may be a mount point: left to a scan
        self.assertEqual(self.find(lib["gb"], lib), [])

    def test_a_folder_is_listed_once_not_asked_file_by_file(self):
        with mock.patch.object(gone.os, "listdir", wraps=os.listdir) as listed, mock.patch.object(gone.os, "stat", wraps=os.stat) as asked:
            self.find(self.lib["ports"])
        self.assertEqual((listed.call_count, asked.call_count), (1, 0))

    def test_a_scan_without_the_card_keeps_the_library(self):
        self.assertTrue(gone.keep_old(self.lib, {}, self.roms))
        self.assertFalse(gone.keep_old({}, {}, self.roms))
        self.assertFalse(gone.keep_old(self.lib, {"nes": self.lib["nes"]}, self.roms))
        new = {"nes": self.lib["nes"]}
        with mock.patch.object(gone.os, "listdir", side_effect=OSError(5, "Input/output error")), self.assertLogs("cartshelf.gone", "WARNING"):
            self.assertFalse(gone.keep_old(self.lib, new, self.roms))
        self.assertEqual(len(new["ports"]), self.PORTS)           # one folder that can't be read: its games stay


class InApp(Base):
    def setUp(self):
        super().setUp()
        for n in ("CONFIRM_S", "CALM_S"):
            p = mock.patch.object(gone, n, 0.0)
            p.start()
            self.addCleanup(p.stop)
        self.app = self.make()
        i = next(i for i, s in enumerate(self.app.shelves) if s.id == "ports")
        self.app.enter_shelf(i)

    def make(self):
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(self.data), dry_run=False, windowed=True, scale=1)
        cfg.animations = False
        return App(cfg, headless=True)

    def titles(self, sid="ports"):
        return [g.title for s in self.app.shelves if s.id == sid for g in s.games]

    def run_for(self, until, limit=8.0):
        end = time.monotonic() + limit
        while time.monotonic() < end and not until():
            self.app.update(1 / 60, time.monotonic())
            time.sleep(0.005)
        return until()

    def saved(self):
        for t in threading.enumerate():
            if t.name == "quiet-rescan":
                t.join(10)
        lib = library_cache.load(library_cache.path_for(self.data), self.roms, self.app.cfg.labels_dir)
        return [g.title for g in lib["ports"]]

    def test_the_shown_shelf_notices(self):
        key = self.app.library["ports"][2].key
        self.app.state.started(key)
        self.app.state.played(key, 600)
        self.port(2).unlink()
        self.assertTrue(self.run_for(lambda: "Port 2" not in self.titles()))
        self.assertIn("No longer on the card: Port 2", self.app.toast[0])
        self.assertNotIn("Port 2", self.saved())                  # nor after a restart that starts from last time's list
        self.assertGreaterEqual(self.app.state.play_secs(key), 600)
        self.port(2).write_text("#!/bin/sh\n")                    # it comes back: with its play time
        self.app.rescan()
        self.assertIn("Port 2", self.titles())
        self.assertGreaterEqual(self.app.state.play_secs(key), 600)
        self.assertFalse(self.app.state.new_games)                # and it isn't a new game

    def test_again_after_a_game_not_all_the_time(self):
        self.assertTrue(self.run_for(lambda: self.app.gone.shelf == "ports" and not self.app.gone.busy))
        self.port(1).unlink()
        self.assertFalse(self.run_for(lambda: "Port 1" not in self.titles(), 0.4))
        self.app.gone.after_game()
        self.assertTrue(self.run_for(lambda: "Port 1" not in self.titles()))

    def test_nothing_changes_under_an_open_menu(self):
        from cartshelf import menus
        self.port(1).unlink()
        self.app.menu = menus.main_menu(self.app).load()
        self.assertFalse(self.run_for(lambda: "Port 1" not in self.titles(), 0.4))
        self.app.menu = None
        self.assertTrue(self.run_for(lambda: "Port 1" not in self.titles()))

    def test_starting_a_gone_game_says_so_and_starts_nothing(self):
        game = self.app.library["ports"][3]
        plays = json.dumps(self.app.state.plays)
        self.port(3).unlink()
        launcher.LAST_EXIT[0] = 0
        with mock.patch.object(launcher, "run") as run, mock.patch.object(launcher, "plan") as plan:
            self.app.launch(game)
        self.assertFalse(run.called or plan.called)
        self.assertEqual(self.app.toast[0], "This game is no longer on the card. It's off the shelf now, play time is kept.")
        self.assertNotIn("Port 3", self.titles())
        self.assertNotIn(game.key, self.app.state.recents)
        self.assertEqual(json.dumps(self.app.state.plays), plays)
        self.assertIsNone(launcher.LAST_EXIT[0])
        self.assertTrue(self.app.gone.just_left(game))
        self.assertFalse(self.app.gone.just_left(game))

    def test_starting_without_the_card_changes_nothing(self):
        before = self.titles()
        self.roms.rename(self.roms.with_name("card"))
        with mock.patch.object(launcher, "run") as run:
            self.app.launch(self.app.library["ports"][3])
        self.assertFalse(run.called)
        self.assertEqual(self.app.toast[0], "Can't find this game right now. Check the games card, then try again.")
        self.assertEqual(self.titles(), before)
        self.app.rescan()                                         # every way to read the library again: nothing is emptied
        self.app._start_quiet_scan()
        self.run_for(lambda: self.app._quiet is None)
        self.app.rescan_now()
        self.run_for(lambda: self.app.scanning is None)
        self.assertEqual(self.titles(), before)
        self.assertIn("shelves stay as they are", self.app.toast[0])
        self.assertEqual(len(self.saved()), self.PORTS)

    def test_the_last_game_of_a_shelf(self):
        for i in range(1, self.PORTS):
            self.port(i).unlink()
        self.app.rescan()
        self.port(0).unlink()
        self.app.launch(self.app.library["ports"][0])
        self.assertEqual(self.titles(), [])
        self.app.render()

    def test_a_link_or_a_game_not_in_the_library_is_left_to_the_launcher(self):
        g = self.app.library["ports"][0]
        for other in (library.LinkGame(g.system, Path("/none/x"), "X", None, g.key, uri="steam://1"),
                      library.Game(g.system, Path("/none/x"), "X", None, "own:x")):
            self.assertFalse(gone.at_start(self.app, other))


if __name__ == "__main__":
    unittest.main()

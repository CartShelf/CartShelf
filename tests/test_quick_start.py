"""Start from last time's library, rescan quietly in the background (owner, 2026-11-21)."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import library, library_cache  # noqa: E402


class QuickStartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        self.data = Path(self.tmp.name) / "data"
        (self.roms / "gb").mkdir(parents=True)
        for n in ("Bravo", "Delta"):
            (self.roms / "gb" / f"{n}.gb").write_bytes(b"x")
        (self.roms / "nes").mkdir()
        (self.roms / "nes" / "Echo.nes").write_bytes(b"x")
        self.cache = library_cache.path_for(self.data)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, quick=True):
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
        cfg.animations = False
        cfg.quick_start = quick
        return App(cfg, headless=True)

    def settle(self, app, seconds=5.0):
        end = time.monotonic() + seconds
        while (app._quiet is not None or app._quiet_steps) and time.monotonic() < end:
            app.update(1 / 60, time.monotonic())
            time.sleep(0.01)

    def test_cache_round_trip(self):
        labels = self.data / "labels"
        lib = library.scan(self.roms, labels)
        library_cache.save(self.cache, lib, self.roms, labels)
        back = library_cache.load(self.cache, self.roms, labels)
        self.assertEqual(library_cache.signature(back), library_cache.signature(lib))
        self.assertEqual(back["gb"][0].system.id, "gb")

    def test_bad_cache_falls_back_to_a_scan(self):
        labels = self.data / "labels"
        self.assertIsNone(library_cache.load(self.cache, self.roms, labels))      # missing
        self.cache.parent.mkdir(parents=True)
        self.cache.write_text("{not json", encoding="utf-8")
        self.assertIsNone(library_cache.load(self.cache, self.roms, labels))      # corrupt
        library_cache.save(self.cache, library.scan(self.roms, labels), self.roms, labels)
        data = json.loads(self.cache.read_text(encoding="utf-8"))
        data["version"] = 0
        self.cache.write_text(json.dumps(data), encoding="utf-8")
        self.assertIsNone(library_cache.load(self.cache, self.roms, labels))      # other version
        self.assertIsNone(library_cache.load(self.cache, self.roms / "x", labels))  # other folder
        self.cache.write_text(json.dumps({"version": 1, "fields": library_cache.FIELDS,
                                          "roms_dir": str(self.roms), "labels_dir": str(labels),
                                          "systems": {"gb": [{"path": 3}]}}), encoding="utf-8")
        self.assertIsNone(library_cache.load(self.cache, self.roms, labels))      # damaged
        app = self.app()                                                          # and the app scans
        self.assertEqual(len(app.library["gb"]), 2)

    def test_second_start_uses_the_saved_list_without_scanning(self):
        first = self.app()
        self.assertTrue(self.cache.is_file())
        pygame.quit()
        with mock.patch("cartshelf.app.scan", side_effect=AssertionError("scanned")) as s:
            from cartshelf.app import App
            from cartshelf.config import load_config
            cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True)
            with mock.patch.object(App, "_start_quiet_scan"):
                app = App(cfg, headless=True)
            self.assertFalse(s.called)
        self.assertEqual([g.title for g in app.library["gb"]], ["Bravo", "Delta"])
        self.assertIsNotNone(first)

    def test_background_rescan_adds_games_and_keeps_the_selection(self):
        self.app()                                   # makes the saved list
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")   # new game sorts BEFORE the selected one
        app = self.app()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gb"))
        app.set_index(1)                             # Delta
        app.cam = float(app.index)
        self.assertEqual(len(app.shelf.games), 2)    # the saved list
        self.settle(app)
        self.assertIsNone(app._quiet)
        self.assertEqual([g.title for g in app.shelf.games], ["Alpha", "Bravo", "Delta"])
        self.assertEqual(app.game.title, "Delta")    # same game selected
        self.assertEqual(app.cam, float(app.index))  # and no scrolling
        saved = library_cache.load(self.cache, self.roms, self.data / "labels")
        self.assertEqual(len(saved["gb"]), 3)        # the new list is saved for next time

    def test_waits_while_a_menu_is_open(self):
        self.app()
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")
        app = self.app()
        app.open_menu()
        end = time.monotonic() + 3
        while not app._quiet["done"] and time.monotonic() < end:
            time.sleep(0.01)
        app.update(1 / 60, time.monotonic())
        self.assertEqual(len(app.library["gb"]), 2)  # not yet: the menu is open
        app.menu = None
        self.settle(app)
        self.assertEqual(len(app.library["gb"]), 3)

    def test_setting_off_always_scans(self):
        self.app()
        pygame.quit()
        (self.roms / "gb" / "Alpha.gb").write_bytes(b"x")
        app = self.app(quick=False)
        self.assertEqual(len(app.library["gb"]), 3)
        self.assertIsNone(app._quiet)


if __name__ == "__main__":
    unittest.main()

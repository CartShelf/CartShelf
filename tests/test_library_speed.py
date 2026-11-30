"""The library scan lists each folder once instead of checking every possible picture
(owner, 2026-11-21: "speed up the library scan"; 1.66 s of start-up on the RG SP)."""
import collections
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import library, systems  # noqa: E402

# os calls a scan may make besides one look per system folder name: the old cap of 60 less the 26 folder names
# scanned when it was set (3e057e0)
FIXED_ALLOWANCE = 60 - 26


class ScanCallsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.roms, self.labels = base / "roms", base / "data" / "labels"
        nes = self.roms / "nes"
        (nes / "media" / "labels").mkdir(parents=True)
        (self.labels / "nes").mkdir(parents=True)
        (base / "data" / "altart" / "nes" / "Game 3").mkdir(parents=True)
        for i in range(60):
            (nes / f"Game {i}.nes").write_bytes(b"x")
        (nes / "media" / "labels" / "Game 1.PNG").write_bytes(b"x")      # other case
        (self.labels / "nes" / "Game 2.jpg").write_bytes(b"x")
        for n in ("b.jpg", "a.png", "notes.txt"):
            (base / "data" / "altart" / "nes" / "Game 3" / n).write_bytes(b"x")
        (nes / "gamelist.xml").write_text(
            "<gameList><game><path>./Game 4.nes</path><image>./img/g4.png</image></game></gameList>",
            encoding="utf-8")
        (nes / "img").mkdir()
        (nes / "img" / "g4.png").write_bytes(b"x")

    def tearDown(self):
        self.tmp.cleanup()

    def scan_counting(self):
        counts = collections.Counter()
        real = {name: getattr(os, name) for name in ("stat", "scandir", "listdir")}

        def counted(name):
            def call(*a, **k):
                counts[name] += 1
                return real[name](*a, **k)
            return call
        with mock.patch.multiple(os, **{n: counted(n) for n in real}):
            lib = library.scan(self.roms, self.labels)
        return lib, sum(counts.values())

    def test_calls_do_not_grow_with_the_number_of_games(self):
        lib, calls = self.scan_counting()
        self.assertEqual(len(lib["nes"]), 60)
        # was ~13 per game (~780 here); now a fixed number of folder listings: exactly one look per system folder name
        # (systems grow: 2026-11-30) + the fixed allowance the cap of 60 gave when 26 folder names were scanned (34).
        folders = sum(1 + len(s.folders) for s in systems.SYSTEMS)
        self.assertLess(calls, folders + FIXED_ALLOWANCE, (calls, folders))
        for i in range(5, 60):
            (self.roms / "nes" / f"Game {i}.nes").unlink()
        small, few = self.scan_counting()
        self.assertEqual(len(small["nes"]), 5)
        self.assertLess(calls - few, 5, (calls, few))          # 55 more games: (almost) no more calls

    def test_pictures_are_still_found(self):
        lib, _ = self.scan_counting()
        games = {g.title: g for g in lib["nes"]}
        self.assertEqual(games["Game 1"].label.name, "Game 1.PNG")         # any case, real name
        self.assertEqual(games["Game 2"].label.name, "Game 2.jpg")
        self.assertEqual([p.name for k, p in games["Game 3"].choices if k == "alt"], ["a.png", "b.jpg"])
        self.assertEqual(games["Game 4"].label.name, "g4.png")
        self.assertEqual(games["Game 4"].label_kind, "art")
        self.assertEqual(games["Game 5"].choices, ())


class RescanBarTests(unittest.TestCase):
    """START > Rescan games shows a progress bar and doesn't freeze (2026-11-21)."""

    def setUp(self):
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        self.roms = roms
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def test_progress_is_reported_per_system(self):
        calls = []
        library.scan(self.roms, Path(self.tmp.name) / "labels", progress=lambda *a: calls.append(a))
        self.assertEqual(len(calls), len(library.SYSTEMS) + 1)
        self.assertEqual(calls[-1][:2], (len(library.SYSTEMS), len(library.SYSTEMS)))
        self.assertEqual(calls[-1][3], 1)            # one game found

    def test_rescan_shows_the_bar_then_applies_the_new_games(self):
        import time
        app = self.app
        (self.roms / "gb" / "B.gb").write_bytes(b"x")
        app.rescan_now()
        self.assertIsNotNone(app.scanning)
        app.render()                                  # the bar draws
        app.on_action("start")                        # buttons wait
        self.assertIsNone(app.menu)
        deadline = time.monotonic() + 5
        while app.scanning is not None and time.monotonic() < deadline:
            app.update(1 / 60, time.monotonic())
            app.render()
            time.sleep(0.02)
        self.assertIsNone(app.scanning)
        self.assertEqual(len(app.library["gb"]), 2)
        self.assertEqual(app.toast[0], "Found 2 games")


if __name__ == "__main__":
    unittest.main()

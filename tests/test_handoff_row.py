"""System > Advanced > While playing (owner, 2026-11-29: "#2 as a setting"): one row, on the handheld itself only; 7 rows at most.
And its per-game row on START > This game (owner, 2026-12-01)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, rom_setup  # noqa: E402


class Row(unittest.TestCase):
    def app(self, profile):
        from cartshelf.app import App
        from cartshelf.config import load_config
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms" / "gba"
        roms.mkdir(parents=True)
        (roms / "A.gba").write_bytes(b"x")
        with mock.patch.object(rom_setup, "candidates", lambda: []):
            app = App(load_config(str(roms.parent), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=profile), headless=True)
        self.addCleanup(lambda: app.renderer.art.stop(10.0))
        self.addCleanup(pygame.quit)
        return app

    def labels(self, profile, device):
        app = self.app(profile)
        with mock.patch.object(menus, "on_device", lambda: device):
            return [i.label for i in menus.advanced(app).items]

    def game_labels(self, profile, device):
        app = self.app(profile)
        game = next(g for games in app.library.values() for g in games)
        with mock.patch.object(menus, "on_device", lambda: device):
            return [i.label for i in menus.this_game(app, game).items]

    def test_on_the_handheld_only(self):
        got = self.labels("rg34xx-sp", True)
        self.assertEqual(got[got.index("Show framerate") + 1], "While playing")
        self.assertEqual(got[got.index("While playing") + 1], "In-game menu")      # its On / Off (owner 2026-12-01)
        self.assertLessEqual(len(got), 8)                                           # owner: "Allow 8 rows" on Advanced
        for profile, device in (("rg34xx-sp", False), ("desktop-dev", False), ("pc", False)):
            with self.subTest(profile=profile):
                labels = self.labels(profile, device)
                self.assertNotIn("While playing", labels)
                self.assertNotIn("In-game menu", labels)


    def test_this_game_has_its_own_row_on_the_handheld_only(self):
        """START > This game > While playing (owner 2026-12-01), under Info; This game may have 8 rows (owner: "Allow 8 rows")."""
        got = self.game_labels("rg34xx-sp", True)
        self.assertEqual([r for r in got[got.index("Info") + 1:] if r != "Download art"][0], "While playing")     # (Download art may sit between, 2026-12-21)
        self.assertLessEqual(len(got), 8)
        for profile, device in (("rg34xx-sp", False), ("desktop-dev", False), ("pc", False)):
            with self.subTest(profile=profile):
                self.assertNotIn("While playing", self.game_labels(profile, device))


if __name__ == "__main__":
    unittest.main()

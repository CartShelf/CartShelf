"""System > Advanced > While playing (owner, 2026-11-29: "#2 as a setting"): one row, on the handheld itself only; 7 rows at most."""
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
    def labels(self, profile, device):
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
        with mock.patch.object(menus, "on_device", lambda: device):
            return [i.label for i in menus.advanced(app).items]

    def test_on_the_handheld_only(self):
        got = self.labels("rg34xx-sp", True)
        self.assertEqual(got[got.index("Show framerate") + 1], "While playing")
        self.assertLessEqual(len(got), 7)
        for profile, device in (("rg34xx-sp", False), ("desktop-dev", False), ("pc", False)):
            with self.subTest(profile=profile):
                self.assertNotIn("While playing", self.labels(profile, device))


if __name__ == "__main__":
    unittest.main()

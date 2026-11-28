"""The start-up screen's progress bar (owner, 2026-11-22)."""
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


class BootBarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_each_step_redraws_the_bar_and_it_ends_full(self):
        from cartshelf import app as app_mod, boot_look
        seen = []
        real = boot_look.draw
        with mock.patch.object(boot_look, "draw", lambda c, f, label, y, **k: (seen.append((round(f, 2), label)),
                                                                              real(c, f, label, y, **k))), \
                mock.patch.object(app_mod, "on_device", return_value=False):
            a = app_mod.App(self.cfg, headless=False)
        self.assertEqual([lab for _, lab in seen],
                         ["Starting", "Controllers", "Sounds and theme", "Your games", "Pictures", "Ready"])
        fractions = [f for f, _ in seen]
        self.assertEqual(fractions, sorted(fractions))      # only ever moves forward
        self.assertEqual(fractions[-1], 1.0)
        self.assertIsNone(a._splash_bg)                     # the start-up picture is let go
        a._boot_step(0.5, "late")                           # nothing drawn once it's over

    def test_headless_never_draws_it(self):
        from cartshelf import app as app_mod, boot_look
        with mock.patch.object(boot_look, "draw", side_effect=AssertionError("drawn")):
            app_mod.App(self.cfg, headless=True)


if __name__ == "__main__":
    unittest.main()

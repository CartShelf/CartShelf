"""PC speed fix 2 (2026-11-22): a still PC screen drops to App.PC_IDLE_FPS, never while the mouse / a key was just
used or the pointer still waits on something; the handheld has no pointer and keeps its 15."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import pointer  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class IdleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "A.nes").write_bytes(b"x")
        self.roms, self.data = roms, Path(tmp.name) / "data"
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()),
                  mock.patch("cartshelf.pc.steam.games", lambda *a: {}),
                  mock.patch("cartshelf.pc.epic.games", lambda *a: {}),
                  mock.patch("cartshelf.pc.minecraft.games", lambda *a: {}),
                  mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(pointer.enable, False)

    def app(self, profile):
        return App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile),
                   headless=True)

    def test_pc_slows_down_only_when_truly_idle(self):
        app = self.app("pc")
        app.saver.last_input = app.saver.clock() - 10
        self.assertEqual(app._pc_idle_fps(), App.PC_IDLE_FPS)
        app.saver.last_input = app.saver.clock()          # a key / the mouse just now
        self.assertEqual(app._pc_idle_fps(), 15)
        app.saver.last_input = app.saver.clock() - 10
        app.pointer.down = {"pos": (1, 1)}                 # a press in progress (drag, long-press)
        self.assertEqual(app._pc_idle_fps(), 15)
        app.pointer.down = None
        app.pointer.hover, app.pointer.hover_armed = ("item", 2, 0.0), True   # a hover waiting out its delay
        self.assertEqual(app._pc_idle_fps(), 15)

    def test_the_handheld_has_no_pointer_so_keeps_15(self):
        app = self.app("rg34xx-sp")
        self.assertIsNone(app.pointer)


if __name__ == "__main__":
    unittest.main()

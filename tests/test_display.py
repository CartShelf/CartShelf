"""PC display scaling: sharp whole-number scaling and a window that fits the screen."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class DisplayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def checkerboard(self):
        c = self.app.canvas
        for y in range(0, 480, 1):
            for x in range(0, 720, 7):
                c.set_at((x, y), (255, 255, 255) if (x + y) % 2 else (0, 0, 0))

    def test_sharp_fullscreen_on_1440p_is_exact_3x_blocks(self):
        self.checkerboard()
        self.app.window = pygame.Surface((2560, 1440))   # stand-in for the monitor
        self.app.present()
        win = self.app.window
        left = (2560 - 2160) // 2
        for x, y in ((0, 0), (7, 3), (350, 240), (714, 479)):
            want = self.app.canvas.get_at((x, y))
            for dx in range(3):
                for dy in range(3):
                    self.assertEqual(win.get_at((left + x * 3 + dx, y * 3 + dy)), want, (x, y, dx, dy))
        self.assertEqual(tuple(win.get_at((10, 10)))[:3], (0, 0, 0))  # side bar

    def test_smooth_mode_still_available(self):
        self.cfg.sharp_scaling = False
        self.app.window = pygame.Surface((1080, 720))
        self.app.present()   # 1.5x smooth: must not fail
        self.assertEqual(self.app._scaled.get_size(), (1080, 720))

    def test_window_shrinks_to_fit_small_screens(self):
        with mock.patch("pygame.display.get_desktop_sizes", return_value=[(2560, 1440)]):
            self.assertEqual(self.app.window_scale(), 2)       # 1440 x 960 fits
        with mock.patch("pygame.display.get_desktop_sizes", return_value=[(1366, 768)]):
            self.assertEqual(self.app.window_scale(), 1)       # a small laptop screen
        self.cfg.window_scale = 3
        with mock.patch("pygame.display.get_desktop_sizes", return_value=[(3840, 2160)]):
            self.assertEqual(self.app.window_scale(), 3)       # 4K: 2160 x 1440


    def test_ctrl_v_pastes_into_a_text_field(self):
        app = self.app
        got = []
        app.open_keyboard("TheGamesDB key", "", got.append, secret=True)
        with mock.patch("cartshelf.app.clipboard_text", return_value="  abc123def  "):
            app.entry_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=pygame.KMOD_LCTRL, unicode="v"))
        self.assertEqual(app.entry.value, "abc123def")      # trimmed, nothing else typed
        app.entry_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode=""))
        self.assertEqual(got, ["abc123def"])


if __name__ == "__main__":
    unittest.main()

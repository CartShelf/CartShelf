"""Canvas B (PC, owner 2026-11-25: no strips at the sides): full screen, borderless and the background mode take the screen's
shape at 480 units tall; a window and screens narrower than 3:2 keep 16:9. Every page draws at the new size."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SCRIPT = r"""
import os, sys
from pathlib import Path
root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root))
os.environ.update(SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", CARTSHELF_PROFILE="pc", APPDATA=str(out), LOCALAPPDATA=str(out))
import cartshelf.pc as pc
pc.sources = lambda: []
pc.setup = lambda cfg: None
roms = out / "roms"
(roms / "snes").mkdir(parents=True)
for t in ("Amber Gate", "Brook Lantern", "Cedar Path"):
    (roms / "snes" / f"{t}.sfc").write_bytes(b"x")
import pygame
from cartshelf.app import App
from cartshelf.config import load_config
from cartshelf import display_mode, menus
app = App(load_config(str(roms), str(out / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
assert (app.cfg.width, app.cfg.height) == (1280, 720), (app.cfg.width, app.cfg.height)
for units, want in (((768, 480), (1152, 720)), ((1147, 480), (1720, 720)), ((852, 480), (1280, 720))):
    old = app.renderer
    app._fit_canvas(units)
    app.canvas = pygame.Surface((app.cfg.width, app.cfg.height))
    app._after_canvas_change()
    assert (app.cfg.width, app.cfg.height) == want, (units, app.cfg.width, app.cfg.height)
    assert app.renderer is not old or want == (1280, 720)
    app.mode = "home"
    app.render()
    app.enter_shelf(0)
    app.render()
    app.menu = menus.main_menu(app).load()
    app.render()
    app.menu = None
    app.on_action("y")
    app.render()
    app.close_studio()
    print("ok", want)
"""


class CanvasShapeTests(unittest.TestCase):
    def test_units_follow_the_screen_shape(self):
        from cartshelf.display_mode import canvas_units
        normal = (852, 480)
        self.assertEqual(canvas_units("windowed", (2880, 1800), normal), normal)            # a window: its own 16:9 shape
        self.assertEqual(canvas_units("fullscreen", (2880, 1800), normal), (768, 480))       # 16:10
        self.assertEqual(canvas_units("borderless", (3440, 1440), normal), (1147, 480))      # 21:9
        self.assertEqual(canvas_units("fullscreen", (1600, 1200), normal), normal)          # 4:3: 16:9 with strips
        self.assertEqual(canvas_units("fullscreen", (1440, 960), normal), (720, 480))        # 3:2, the narrowest
        self.assertEqual(canvas_units("fullscreen", None, normal), normal)

    def test_16_9_screens_keep_today_s_canvas(self):
        from cartshelf import scale
        from cartshelf.display_mode import canvas_units
        for area in ((1920, 1080), (2560, 1440), (1366, 768), (3840, 2160), (1280, 720)):
            units = canvas_units("fullscreen", area, (852, 480))
            self.assertEqual(scale.canvas_size(*units, 1.5), (1280, 720), area)

    def test_pages_draw_at_every_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = subprocess.run([sys.executable, "-c", SCRIPT, str(ROOT), tmp], capture_output=True, text=True, timeout=300)
            self.assertEqual(run.returncode, 0, run.stderr[-3000:])
            self.assertEqual(run.stdout.count("ok "), 3, run.stdout)


if __name__ == "__main__":
    unittest.main()

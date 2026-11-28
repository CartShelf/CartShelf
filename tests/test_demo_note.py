"""Windows demo note (2026-11-22, owner): "Demo - games can't be played", top left, demo mode only."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class DemoNoteTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import art
        if hasattr(art, "reset_fonts"):
            art.reset_fonts()
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        (base / "roms" / "gba").mkdir(parents=True)
        (base / "roms" / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)
        self.app.mode = "home"

    def tearDown(self):
        self.tmp.cleanup()

    def amber_dot(self):
        r = self.app.renderer
        got = self.app.canvas.get_at((r.TOAST_AT[0] + 14, r.TOAST_AT[1] + 13))[:3]
        return all(abs(a - b) <= 12 for a, b in zip(got, r.STATUS_AMBER))

    def test_shown_only_in_the_demo(self):
        app = self.app
        app.renderer.draw(app.canvas, app)
        self.assertFalse(self.amber_dot())
        app.cfg.demo = True
        app.renderer.draw(app.canvas, app)
        self.assertTrue(self.amber_dot())


if __name__ == "__main__":
    unittest.main()

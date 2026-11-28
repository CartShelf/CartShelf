"""Volume / brightness / night-light pop-up (2026-11-21, owner chose option C): a card centred
at the top with a coloured icon chip, the level's name, 16 blocks and the percentage."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class LevelCardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_blocks_light_up_with_the_level(self):
        from cartshelf import menu_look as ml
        r = self.app.renderer
        for kind in ("volume", "brightness", "warmth"):
            for value, lit in ((0, 0), (50, 8), (100, 16)):
                card = r._level_card(kind, value)
                self.assertEqual(card.get_size(), (400, 48))
                shown = sum(1 for j in range(16)
                            if card.get_at((150 + j * 12 + 4, 24))[:3] == ml.CREAM)
                self.assertEqual(shown, lit, (kind, value))

    def test_card_is_drawn_centred_at_the_top(self):
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.level_popup = ("brightness", 70, time.monotonic())
        r.draw(app.canvas, app)
        from cartshelf import menu_look as ml
        # the yellow brightness chip sits inside the card's left end
        got = app.canvas.get_at(((720 - 400) // 2 + 14, 14 + 14))[:3]
        for a, b in zip(got, ml.colour(1)):
            self.assertAlmostEqual(a, b, delta=12)


if __name__ == "__main__":
    unittest.main()

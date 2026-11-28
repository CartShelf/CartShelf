"""The START menu's dimmed backdrop is kept between openings (SP perf.log 2026-11-27: every opening's first frame drew 3.4 screens, 81-94 ms
against 45 for the next frames): the same pixels as one made afresh, and made again when what it shows changes (stickers, scene, theme)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class Kept(unittest.TestCase):
    SCENE = "wall"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        base = Path(tmp.name)
        for sid, name in (("gba", "Amber.gba"), ("gb", "Birch.gb")):
            (base / "roms" / sid).mkdir(parents=True)
            (base / "roms" / sid / name).write_bytes(b"x")
        data = base / "data"
        data.mkdir()
        (data / "theme.json").write_text(json.dumps({"scene": self.SCENE}), encoding="utf-8")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(data), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)
        self.app.cfg.animations = False
        self.app.mode = "home"
        for _ in range(3):
            self.app.render()

    def opened(self, fresh=False) -> bytes:
        app = self.app
        app.menu = None
        app.renderer._backdrop = None
        app.render()
        if fresh:
            app.renderer._backdrop_kept = None
        app.open_menu()
        app.render()
        return pygame.image.tobytes(app.canvas, "RGB") if hasattr(pygame.image, "tobytes") else pygame.image.tostring(app.canvas, "RGB")

    def test_kept_is_the_same_picture(self):
        made = self.opened()
        kept = self.renderer_kept()
        self.assertIsNotNone(kept)
        self.assertEqual(self.opened(), made)                        # from the kept one
        self.assertIs(self.renderer_kept()[2], kept[2])              # (it was used, not made again)
        self.assertEqual(self.opened(fresh=True), made)              # and made afresh again: still the same

    def test_its_own_copy_each_time(self):
        self.opened()
        self.opened()
        r = self.app.renderer
        self.assertIsNot(r._backdrop, r._backdrop_kept[2])            # _panel paints into _backdrop: never into the kept one

    def test_made_again_when_the_stickers_change(self):
        app = self.app
        if not app.desk:
            self.skipTest("no stickers on this scene")
        self.opened()
        before = self.renderer_kept()[2]
        app.desk[0].x += 40
        after = self.opened()
        self.assertIsNot(self.renderer_kept()[2], before)
        self.assertEqual(after, self.opened(fresh=True))             # the moved sticker is in it

    def test_made_again_after_a_theme_change(self):
        self.opened()
        before = self.renderer_kept()[2]
        self.app.renderer.reset_theme()
        self.opened()
        self.assertIsNot(self.renderer_kept()[2], before)

    def renderer_kept(self):
        return self.app.renderer._backdrop_kept


class KeptOnTheDesk(Kept):
    SCENE = "desk"


class KeptOnTheShelf(Kept):
    SCENE = "shelf"


if __name__ == "__main__":
    unittest.main()

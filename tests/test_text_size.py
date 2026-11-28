"""Display & Sound > Text size (PC, owner's pick b, 2026-11-25): the letters of every page from 80 to 120 %; printed labels,
badges and a cart's or console's own letters never change; the handheld never has it."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class TextSizeTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        from cartshelf import art
        art._fonts.clear()                                      # fonts made before an earlier pygame.quit() don't work any more
        art.set_text_scale(100)
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for t in ("Amber Gate", "Brook Lantern", "Cedar Path"):
            (roms / "gba" / f"{t}.gba").write_bytes(b"x")
        self.roms, self.data = roms, Path(self.tmp.name) / "data"

    def tearDown(self):
        from cartshelf import art
        art.set_text_scale(100)
        pygame.quit()
        self.tmp.cleanup()

    def _app(self, profile=None, text_size=None):
        from cartshelf.app import App
        from cartshelf.config import load_config
        if text_size is not None:
            self.data.mkdir(parents=True, exist_ok=True)
            (self.data / "config.json").write_text(json.dumps({"text_size": text_size}), encoding="utf-8")
        env = {"CARTSHELF_PROFILE": profile} if profile else {}
        with mock.patch.dict(os.environ, env):
            cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile)
        cfg.animations = False
        return App(cfg, headless=True)

    def test_font_follows_the_size_printed_letters_dont(self):
        from cartshelf import art
        art.set_text_scale(100)
        plain = art.font(20).get_height()
        art.set_text_scale(120)
        self.assertGreater(art.font(20).get_height(), plain)
        self.assertEqual(art.font(20, True).get_height(), plain)
        self.assertGreater(art.text(20, "Menu", (255, 255, 255)).get_height(), art.text(20, "Menu", (255, 255, 255), printed=True).get_height())
        art.set_text_scale(80)
        self.assertLess(art.font(20).get_height(), plain)

    def test_printed_labels_are_the_same_at_every_size(self):
        from cartshelf import art
        def pixels(pct):
            art.set_text_scale(pct)
            return [pygame.image.tobytes(f("Brook Lantern", "GBA", 200, 160, 0.3), "RGB")
                    for f in (art.generated_label, art.disc_label)] + [repr(art.fit_text("Brook Lantern", 120, 40))]
        self.assertEqual(pixels(100), pixels(120))
        self.assertEqual(pixels(100), pixels(80))

    def test_pc_has_the_slider_and_keeps_its_choice(self):
        from cartshelf import art
        from cartshelf.menus import display_sound
        app = self._app("pc", text_size=110)
        self.assertEqual(art.TEXT_SCALE[0], 1.1)
        row = next(i for i in display_sound(app).items if i.label == "Text size")
        self.assertEqual((row.kind, row.lo, row.hi, row.step), ("slider", 80, 140, 10))
        app.set_text_size(160)                                  # never past the ends
        self.assertEqual((app.cfg.text_size, art.TEXT_SCALE[0]), (140, 1.4))
        saved = json.loads((self.data / "config.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["text_size"], 140)
        app.render()                                            # draws at the new size without errors
        ev = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_0, mod=pygame.KMOD_LCTRL, unicode="0", scancode=0)
        with mock.patch.object(app, "_wait", return_value=[ev]), mock.patch.object(app, "present"):
            app.step()
        self.assertEqual((app.cfg.text_size, art.TEXT_SCALE[0]), (100, 1.0))   # Ctrl + 0

    def test_handheld_never_has_it(self):
        from cartshelf import art
        from cartshelf.menus import display_sound
        app = self._app(None, text_size=120)                    # a stray value in the handheld's config: ignored
        self.assertEqual(art.TEXT_SCALE[0], 1.0)
        self.assertNotIn("Text size", [i.label for i in display_sound(app).items])


if __name__ == "__main__":
    unittest.main()

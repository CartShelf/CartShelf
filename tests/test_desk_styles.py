"""The desk styles beside the wood desk (owner, 2026-11-25): brushed metal, drafting table, cutting mat, slate board."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk_styles, scale  # noqa: E402
from cartshelf.theme import DESK_STYLES, Theme  # noqa: E402


class StyleTests(unittest.TestCase):
    def test_every_style_is_in_the_menu_and_draws_the_same_twice(self):
        self.assertEqual([k for k, _ in DESK_STYLES], ["wood", *desk_styles.STYLES])
        for key, (_, draw) in desk_styles.STYLES.items():
            a, b = draw(120, 80), draw(120, 80)
            self.assertEqual(a.get_size(), (120, 80), key)
            self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"), key)   # seeded: no flicker between sizes

    def test_the_lamp_pool_lights_the_middle(self):
        for key, (_, draw) in desk_styles.STYLES.items():
            lit, dark = draw(240, 160, lamp=True), draw(240, 160, lamp=False)
            mid = sum(lit.get_at((120, 77))[:3]) - sum(dark.get_at((120, 77))[:3])
            self.assertGreater(mid, 0, key)

    def test_pc_size_is_the_same_desk(self):
        """1.5x: sized in the handheld's units, so the picture is the 1x one made finer (not a bigger crop)."""
        old = scale.S, scale.ART
        try:
            for key, (_, draw) in desk_styles.STYLES.items():
                scale.set_scale(1.0)
                small = draw(240, 160)
                scale.set_scale(1.5)
                big = pygame.transform.smoothscale(draw(360, 240), (240, 160))
                diff = sum(abs(a - b) for a, b in zip(pygame.image.tobytes(small, "RGB"), pygame.image.tobytes(big, "RGB")))
                self.assertLess(diff / (240 * 160 * 3), 18, key)
        finally:
            scale.set_scale(*old)

    def test_an_old_theme_file_keeps_the_wood_desk(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            path.write_text('{"scene": "desk", "desk_wood": "maple"}', encoding="utf-8")
            t = Theme.load(path)
            self.assertEqual((t.desk_style, t.desk_wood), ("wood", "maple"))
            t.desk_style = "mat"
            t.save()
            self.assertEqual(Theme.load(path).desk_style, "mat")


class MenuAndBackgroundTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Game.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        self.app = App(cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def items(self):
        from cartshelf import menus
        return menus.theme_items(self.app, menus.Menu("Theme", [], preview=True))

    def test_desk_choice_switches_scene_and_draws_that_desk(self):
        app, r = self.app, self.app.renderer
        app.theme.scene = "shelf"
        self.items()["Desk"].set("slate")
        self.assertEqual((app.theme.scene, app.theme.desk_style, app.theme.preset), ("desk", "slate", "custom"))
        got = r.background(app.shelf)
        want = desk_styles.slate(r.w, r.h, lamp=app.theme.bg_glow)
        self.assertEqual(pygame.image.tobytes(got, "RGB"), pygame.image.tobytes(want, "RGB"))
        self.assertIs(r.background(None), got)                 # one desk for every page
        app.render()

    def test_wood_and_its_sliders_bring_the_wood_desk_back(self):
        app, r = self.app, self.app.renderer
        for label, value in (("Desk wood", "maple"), ("Desk colour", 120), ("Desk brightness", 40)):
            self.items()["Desk"].set("metal")
            self.items()[label].set(value)
            self.assertEqual((app.theme.scene, app.theme.desk_style), ("desk", "wood"), label)
        from cartshelf.scene import desk_surface
        want = desk_surface(r.w, r.h, app.theme.desk(), lamp=app.theme.bg_glow)
        self.assertEqual(pygame.image.tobytes(r.background(app.shelf), "RGB"), pygame.image.tobytes(want, "RGB"))

    def test_an_odd_value_in_theme_json_draws_the_wood_desk(self):
        """UI's review: a hand-edited theme.json with desk_style [] (or a number, or a name not known) must not crash."""
        app, r = self.app, self.app.renderer
        app.theme.scene = "desk"
        from cartshelf.scene import desk_surface
        want = pygame.image.tobytes(desk_surface(r.w, r.h, app.theme.desk(), lamp=app.theme.bg_glow), "RGB")
        for odd in ([], {}, 3, None, "velvet"):
            app.theme.desk_style = odd
            r.reset_theme()
            self.assertEqual(pygame.image.tobytes(r.background(app.shelf), "RGB"), want, odd)
            app.render()

    def test_a_preset_goes_back_to_wood(self):
        self.app.theme.desk_style = "blueprint"
        self.app.theme.apply_preset("desk")
        self.assertEqual(self.app.theme.desk_style, "wood")


if __name__ == "__main__":
    unittest.main()

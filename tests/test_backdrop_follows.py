"""wall-3 (2026-11-25) + owner 2026-11-26: the Cart / Console Editor show the theme's scene; start-up and loading one fixed look; stickers on the house wall."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import desk_styles, scene, wall_scene  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402


def same(a, b):
    return pygame.image.tobytes(a, "RGB") == pygame.image.tobytes(b, "RGB")


class FollowTests(unittest.TestCase):
    """Sizes here are the handheld's (1x): an earlier test in the same run may have left another scale set."""

    def setUp(self):
        from cartshelf import scale
        self._scale = (scale.S, scale.ART)
        scale.set_scale(1.0)

    def tearDown(self):
        from cartshelf import scale
        scale.set_scale(*self._scale)
        scene.follow(Theme())

    def test_wood_and_classic_keep_the_walnut_desk(self):
        scene.follow(Theme())
        walnut = scene.editor_backdrop(240, 160)
        for t in (Theme(scene="desk"), Theme(scene="desk", desk_wood="maple"), Theme(scene="shelf"), Theme(scene=[]), Theme(scene="desk", desk_style=[])):
            scene.follow(t)
            self.assertEqual(scene.look(), ("desk", "wood"))
            self.assertIs(scene.editor_backdrop(240, 160), walnut)

    def test_the_editors_follow_the_house_wall_and_desk_styles(self):
        scene.follow(Theme(scene="wall", wall_paint="sage"))
        self.assertTrue(same(scene.editor_backdrop(240, 160), wall_scene.wall(240, 160, "sage", with_brackets=False)))
        scene.follow(Theme(scene="desk", desk_style="mat"))
        self.assertTrue(same(scene.editor_backdrop(240, 160), desk_styles.mat(240, 160, lamp=True)))
        scene.follow(Theme(scene="wall", wall_paint=[]))                 # a hand-edited theme.json
        self.assertTrue(same(scene.editor_backdrop(240, 160), wall_scene.wall(240, 160, "cream", with_brackets=False)))

    def test_start_up_and_loading_never_follow(self):
        """Owner 2026-11-26: start-up / loading are one fixed look (the walnut desk); an old "dark" is ignored."""
        from cartshelf import loading_look
        scene.follow(Theme())
        walnut = scene.backdrop(240, 160)
        b = loading_look._backdrop(240, 160, "walnut")
        for t in (Theme(scene="wall", wall_paint="blue"), Theme(scene="desk", desk_style="slate")):
            scene.follow(t)
            self.assertIs(scene.backdrop(240, 160, "dark"), walnut)
            self.assertIs(loading_look._backdrop(240, 160, "walnut"), b)

    def test_the_editor_cache_follows_a_theme_change(self):
        from cartshelf import studio
        scene.follow(Theme())
        a = studio.mat(240, 160)
        scene.follow(Theme(scene="wall", wall_paint="blue"))
        self.assertFalse(same(studio.mat(240, 160), a))


class ProgramTests(unittest.TestCase):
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
        scene.follow(Theme())

    def test_renderer_tells_the_scene_and_a_theme_change_follows(self):
        app = self.app
        self.assertEqual(scene.look(), ("desk", "wood"))
        app.theme.scene, app.theme.wall_paint = "wall", "terracotta"
        app.renderer.reset_theme()
        self.assertEqual(scene.look(), ("wall", "terracotta"))

    def test_stickers_on_the_house_wall(self):
        from cartshelf import desk_look
        app = self.app
        app.theme.scene = "wall"
        app.renderer.reset_theme()
        from cartshelf import desk as dk
        app.desk = [dk.Placement("heart", 616, 104, -15)]
        drawn = []
        orig = desk_look.draw_stickers
        desk_look.draw_stickers = lambda c, placements, *a, **k: drawn.append(1)
        try:
            app.mode = "home"
            for _ in range(3):
                app.update(1 / 60, 0)
                app.render()
        finally:
            desk_look.draw_stickers = orig
        self.assertTrue(drawn)


if __name__ == "__main__":
    unittest.main()

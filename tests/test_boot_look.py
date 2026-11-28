"""Start-up progress (2026-11-22, owner chose "B cases fill in"): the logo's cases light up one at
a time; with the owner's own splash picture a plain bar is drawn instead."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class BootLookTests(unittest.TestCase):
    def setUp(self):
        import pygame
        from cartshelf import art
        pygame.init()
        if hasattr(art, "reset_fonts"):
            art.reset_fonts()

    def first_case_pixel(self, c):
        from cartshelf import logo
        w, h = c.get_size()
        mw, mh = logo.SIZE
        x = (w - mw) // 2 + 20 + logo.TALL_W // 2
        y = h // 2 - mh - 4 + logo.BASE - 30
        return c.get_at((x, y))[:3]

    def test_cases_light_up_with_progress(self):
        import pygame
        from cartshelf import boot_look, logo
        c = pygame.Surface((720, 480))
        boot_look.draw(c, 0.0, "Starting", 240 + 78)
        dim = self.first_case_pixel(c)
        boot_look.draw(c, 1.0, "Ready", 240 + 78)
        lit = self.first_case_pixel(c)
        red = logo.TALL[0][0]
        self.assertLess(sum(abs(a - b) for a, b in zip(lit, red)), 30)      # first case in full colour
        self.assertGreater(sum(abs(a - b) for a, b in zip(dim, red)), 60)   # faded before

    def test_own_splash_gets_the_plain_bar(self):
        import pygame
        from cartshelf import boot_look
        c = pygame.Surface((720, 480))
        boot_look.draw(c, 1.0, "Ready", 480 - 70)
        x = (720 - boot_look.BAR_W) // 2 + 20
        self.assertEqual(c.get_at((x, 480 - 70 + 4))[:3], boot_look.CREAM)

    def test_a_failing_backdrop_never_stops_start_up(self):
        """2026-11-21: the backdrop is the code-drawn desk wood (scene.backdrop). If it fails, the
        plain bar is drawn instead, and it isn't retried every step."""
        import pygame
        from unittest import mock
        from cartshelf import boot_look, scene
        boot_look._cache.clear()
        c = pygame.Surface((720, 480))
        calls = []

        def broken(w, h, style="walnut"):
            calls.append(style)
            raise pygame.error("no memory")
        try:
            with mock.patch.object(scene, "backdrop", broken):
                boot_look.draw(c, 1.0, "Ready", 240 + 78)
                boot_look.draw(c, 1.0, "Ready", 240 + 78)
            x = (720 - boot_look.BAR_W) // 2 + 20
            self.assertEqual(c.get_at((x, 240 + 78 + 4))[:3], boot_look.CREAM)
            self.assertEqual(len(calls), 1)
        finally:
            boot_look._cache.clear()

    def test_no_picture_files_are_read_and_both_styles_draw(self):
        """No AI pictures left: the start-up look reads no image file; it is one fixed look, whatever the theme (owner 2026-11-26)."""
        import pygame
        from unittest import mock
        from cartshelf import boot_look, logo, scene
        boot_look._cache.clear()
        mw, mh = logo.SIZE
        area = pygame.Rect((720 - mw) // 2, 240 - mh - 4, mw, mh)      # where the logo sits
        from cartshelf.theme import Theme
        with mock.patch("pygame.image.load", side_effect=AssertionError("a file was read")):
            got = []
            for theme in (Theme(), Theme(scene="wall", wall_paint="blue"), Theme(scene="desk", desk_style="slate")):
                scene.follow(theme)
                boot_look._cache.clear()
                c = pygame.Surface((720, 480))
                boot_look.draw(c, 0.5, "Your games", 240 + 78, style="dark")       # an old saved "dark": ignored
                got.append(pygame.image.tobytes(c, "RGB"))
        scene.follow(Theme())
        boot_look._cache.clear()
        self.assertGreater(sum(pygame.transform.average_color(c, area)[:3]), 0)    # the desk is drawn
        self.assertEqual(len(set(got)), 1)                                          # the same for every theme

    def test_any_drawing_error_falls_back_to_the_plain_bar(self):
        import pygame
        from unittest import mock
        from cartshelf import boot_look
        boot_look._cache.clear()
        c = pygame.Surface((720, 480))
        try:
            with mock.patch.object(boot_look, "_logo_progress", side_effect=ValueError("bad")):
                boot_look.draw(c, 0.5, "Pictures", 240 + 78)
        finally:
            boot_look._cache.clear()
        x = (720 - boot_look.BAR_W) // 2 + 20
        self.assertEqual(c.get_at((x, 240 + 78 + 4))[:3], boot_look.CREAM)


if __name__ == "__main__":
    unittest.main()

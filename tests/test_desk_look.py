"""Desk stickers' look (2026-11-22): five approved stickers, Calm die-cut, and the editor screen."""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class DeskLookTests(unittest.TestCase):
    def setUp(self):
        import pygame
        from cartshelf import art, desk_look
        pygame.init()
        if hasattr(art, "reset_fonts"):
            art.reset_fonts()
        desk_look.clear()

    def test_five_stickers_draw_with_a_cream_border(self):
        from cartshelf import desk_look as d
        self.assertEqual(d.STICKERS, ["heart", "star5", "rocket", "ghost", "alien"])
        for name in d.STICKERS:
            s = d.sticker(name)
            w, h = s.get_size()
            self.assertGreater(w, 40)
            # somewhere on the outline there is border cream
            edge = [s.get_at((x, y))[:3] for y in range(h) for x in range(w)
                    if s.get_at((x, y)).a and (x == 0 or not s.get_at((x - 1, y)).a)]
            self.assertIn(d.BORDER, edge, name)

    def test_peeled_heart_shows_the_paper_back(self):
        import pygame
        from cartshelf import desk_look as d
        flat, peeled = d.sticker("heart"), d.sticker("heart", peel=True)
        self.assertNotEqual(pygame.image.tobytes(flat, "RGBA"), pygame.image.tobytes(peeled, "RGBA"))

    def test_editor_draws_every_state(self):
        import pygame
        from cartshelf import desk_look as d
        c = pygame.Surface((720, 480))
        desk = pygame.Surface((720, 480))
        desk.fill((120, 80, 50))
        p = [NS(sticker="heart", x=80, y=150, angle=-15, peel=True), NS(sticker="alien", x=300, y=200, angle=0, peel=False)]
        for state in (NS(placements=p, selected=1, held=True, sheet=False, sheet_sel=0),
                      NS(placements=p, selected=0, held=False, sheet=False, sheet_sel=0),
                      NS(placements=p, selected=None, held=False, sheet=True, sheet_sel=3),
                      NS(placements=[], selected=None, held=False, sheet=False, sheet_sel=0)):
            d.draw_editor(c, state, desk)
        d.draw_stickers(desk, p)
        # the alien's colour shows on the desk where it sits
        self.assertNotEqual(desk.get_at((300, 200))[:3], (120, 80, 50))


    def test_warm_builds_everything_the_editor_needs(self):
        # 2026-11-22: the SP's first Desk Editor frame was slow; warm() builds it all at start-up
        import pygame
        from cartshelf import desk_look as d
        p = [NS(sticker="ghost", x=80, y=150, angle=30, peel=True)]
        d.clear()
        d.warm(p)
        before = len(d._cache)
        c = pygame.Surface((720, 480))
        d.draw_editor(c, NS(placements=p, selected=None, held=False, sheet=True, sheet_sel=0), c.copy())
        d.draw_stickers(c, p)
        self.assertEqual(len(d._cache), before + 1)   # only the hint strip (sized to the screen) is new


if __name__ == "__main__":
    unittest.main()

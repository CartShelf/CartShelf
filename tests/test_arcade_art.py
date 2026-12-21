"""The arcade game board (the arcade "cart", owner's pick A, 2026-11-26) and the upright cabinet, drawn by tools/draw_arcade.py."""
import json
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import pygame  # noqa: E402

from cartshelf import art  # noqa: E402


class ArcadeArtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1, 1))
        import draw_arcade
        from shellstudio import lit, render
        cls.tool = draw_arcade
        cls.spec = render.load(ROOT / "assets" / "shells" / "pcb.json")
        cls.lit = lit

    def test_the_tools_redraw_both_pictures_exactly(self):
        """The board is a lit 3D cart since 2026-12-21 (assets/shells/pcb.json + shellstudio/shapes/pcb.py)."""
        for made, path in ((self.lit.Cart3D(self.spec, None).face(), ROOT / "assets" / "carts" / "pcb.png"),
                           (self.tool.cabinet(), ROOT / "assets" / "consoles_drawn" / "arcade.png")):
            saved = pygame.image.load(str(path))
            self.assertEqual(made.get_size(), saved.get_size(), path.name)
            self.assertEqual(pygame.image.tobytes(made, "RGBA"), pygame.image.tobytes(saved, "RGBA"), path.name)

    def test_media_table_matches_the_picture_and_carts_json(self):
        pic = pygame.image.load(str(ROOT / "assets" / "carts" / "pcb.png"))
        aspect, label, _ = art.MEDIA["pcb"]
        self.assertAlmostEqual(aspect, pic.get_width() / pic.get_height(), places=2)
        spec = json.loads((ROOT / "assets" / "carts" / "carts.json").read_text(encoding="utf-8"))["pcb"]
        self.assertEqual(tuple(spec["label"]), label)
        from shellstudio import render
        self.assertEqual(spec["label"], render.label_fractions(self.spec))
        self.assertIn("pcb", art.OWN_MM)

    def test_the_label_area_is_blank_paper_and_the_edge_has_gold_fingers(self):
        pic = pygame.image.load(str(ROOT / "assets" / "carts" / "pcb.png"))
        w, h = pic.get_size()
        x, y, lw, lh = art.MEDIA["pcb"][1]
        paper = pic.get_at((int((x + lw / 2) * w), int((y + lh / 2) * h)))
        self.assertGreater(sum(paper[:3]), 560)                           # the game's label prints on light paper
        gold = [pic.get_at((xx, h - 4)) for xx in range(w // 4, w // 2, 3)]
        self.assertTrue(any(p[0] > 180 and p[2] < 120 and p[3] > 200 for p in gold))   # gold connector fingers at the foot


if __name__ == "__main__":
    unittest.main()

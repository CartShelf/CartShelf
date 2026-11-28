"""The three 90s demo games' labels (owner, 2026-11-28: Duskridge, Cubeloom, Voltfist), drawn by tools/draw_demo_labels90.py."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import pygame  # noqa: E402


class DemoLabels90Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        import draw_demo_labels90
        cls.tool = draw_demo_labels90

    def test_every_shape_the_demo_uses_in_the_same_sizes(self):
        from cartshelf.pc import demo_games
        self.assertLessEqual({shape for shape, _ in demo_games.GAMES.values()}, set(self.tool.SHAPES))
        folder = ROOT / "assets" / "demo_labels"
        for shape, size in self.tool.SHAPES.items():                     # the same sizes as the app's demo labels of that shape
            older = sorted(folder.glob(f"*--{shape}.png"))
            if older:
                self.assertEqual(pygame.image.load(str(older[0])).get_size(), size, shape)

    def test_the_apps_labels_are_the_tools_exactly(self):
        """The app's own demo games use them (owner 2026-11-28, "Yes, switch them"): assets/demo_labels is exactly what the tool draws."""
        folder = ROOT / "assets" / "demo_labels"
        for game in self.tool.GAMES:
            for shape, size in self.tool.SHAPES.items():
                saved = pygame.image.load(str(folder / f"{game}--{shape}.png"))
                made = self.tool.label(game, shape)
                self.assertEqual(made.get_size(), size, f"{game}--{shape}")
                self.assertEqual(pygame.image.tobytes(made, "RGBA"), pygame.image.tobytes(saved, "RGBA"), f"{game}--{shape}")


if __name__ == "__main__":
    unittest.main()

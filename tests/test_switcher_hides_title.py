"""The "Jump back in" switcher has its own name under the dots: the shelf's title must not show through it (manager, 2026-11-25)."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class SwitcherHidesTitleTests(unittest.TestCase):
    def test_title_alpha_is_zero_while_the_switcher_is_open(self):
        from cartshelf.ui import Renderer
        r = Renderer.__new__(Renderer)
        game = SimpleNamespace()
        self.assertEqual(Renderer._title_alpha(r, SimpleNamespace(game=game, switcher=object())), 0.0)
        self.assertEqual(Renderer._title_alpha(r, SimpleNamespace(game=None, switcher=object())), 1.0)


if __name__ == "__main__":
    unittest.main()

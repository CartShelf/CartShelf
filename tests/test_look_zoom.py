"""Carts shrink on the Look pages so the wall / desk shows (owner 2026-12-16): Renderer.look_zoom."""
import types
import unittest

from cartshelf.ui import Renderer


def _app(menu, t, animations=True):
    return types.SimpleNamespace(menu=menu, t=t, cfg=types.SimpleNamespace(animations=animations))


class LookZoom(unittest.TestCase):
    def setUp(self):
        self.r = Renderer.__new__(Renderer)          # look_zoom keeps only its own state

    def test_full_size_without_a_look_page(self):
        self.assertEqual(self.r.look_zoom(_app(None, 0.0), 1.3), 1.3)
        plain = types.SimpleNamespace(small_carts=False, hold=None)
        self.assertEqual(self.r.look_zoom(_app(plain, 1.0), 1.0), 1.0)

    def test_shrinks_over_time_to_the_same_size_whatever_the_games_size(self):
        page = types.SimpleNamespace(small_carts=True, hold=None)
        self.r.look_zoom(_app(None, 0.0), 1.3)
        mid = self.r.look_zoom(_app(page, Renderer.LOOK_ZOOM_S / 2), 1.3)
        self.assertTrue(Renderer.LOOK_ZOOM < mid < 1.3)
        self.assertAlmostEqual(self.r.look_zoom(_app(page, 1.0), 1.3), Renderer.LOOK_ZOOM)
        self.assertAlmostEqual(self.r.look_zoom(_app(page, 2.0), 0.7), Renderer.LOOK_ZOOM)
        self.assertAlmostEqual(self.r.look_zoom(_app(None, 3.0), 1.0), 1.0)   # and back after closing

    def test_at_once_with_animations_off(self):
        page = types.SimpleNamespace(small_carts=True, hold=None)
        self.assertAlmostEqual(self.r.look_zoom(_app(page, 0.0, animations=False), 1.0), Renderer.LOOK_ZOOM)

    def test_full_size_while_moving_stickers(self):
        page = types.SimpleNamespace(small_carts=True, hold=object())
        self.assertEqual(self.r.look_zoom(_app(page, 0.0, animations=False), 1.0), 1.0)


if __name__ == "__main__":
    unittest.main()

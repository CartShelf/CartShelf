"""3D-turning carts (tilt3d.py, 2026-12-19): the picked cart rests face-on (owner), nothing runs at rest, turns are cached."""
import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import tilt3d  # noqa: E402


class Tilt3D(unittest.TestCase):
    def setUp(self):
        tilt3d.clear()

    def test_the_picked_cart_rests_face_on(self):
        self.assertEqual(tilt3d.angles(0.0, 0.0), (0.0, 0.0))

    def test_it_swings_in_and_leans_while_the_camera_moves(self):
        yaw, pitch = tilt3d.angles(0.0, 0.6)
        self.assertNotEqual(yaw, 0.0)
        self.assertLess(tilt3d.angles(1.0, 0.6)[0], tilt3d.angles(1.0, 0.0)[0])

    def test_neighbours_face_the_middle(self):
        self.assertLess(tilt3d.angles(1.0, 0.0)[0], 0)
        self.assertGreater(tilt3d.angles(-1.0, 0.0)[0], 0)

    def test_one_new_turn_a_frame_at_most(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        tilt3d.new_frame()
        tilt3d.turned(s, "a", "gba", 10.0, 0.0)
        self.assertIsNone(tilt3d.turned(s, "b", "gba", 10.0, 0.0))  # over budget, nothing kept for b: drawn flat
        near = tilt3d.turned(s, "a", "gba", 20.0, 0.0)              # over budget: a's nearest kept angle
        self.assertIsNot(near, s)
        self.assertEqual(len(tilt3d._cache), 1)

    def test_face_on_returns_the_same_picture(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        self.assertIs(tilt3d.turned(s, "k", "gba", 0.4, -0.3), s)

    def test_turned_pictures_are_cached_and_bigger_than_the_face(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        tilt3d.new_frame()
        a = tilt3d.turned(s, "k", "gba", 12.0, 0.0)
        self.assertEqual(len(tilt3d._cache), 1)
        tilt3d.new_frame()
        b = tilt3d.turned(s, "k", "gba", 13.0, 0.0)          # same 3-degree step: kept, not made again
        self.assertEqual(len(tilt3d._cache), 1)
        self.assertEqual(a.get_size(), b.get_size())
        self.assertGreater(a.get_width(), 120)
        self.assertTrue(tilt3d.wanted("gba"))
        self.assertTrue(tilt3d.wanted("snes") and tilt3d.wanted("sfc") and tilt3d.wanted("nes"))   # 0.9.17
        self.assertFalse(tilt3d.wanted("no-such-shape"))


if __name__ == "__main__":
    unittest.main()

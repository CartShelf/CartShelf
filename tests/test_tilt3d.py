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

    def test_face_on_returns_the_same_picture(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        self.assertIs(tilt3d.turned(s, "k", "gba", 0.4, -0.3), s)

    def test_turned_pictures_are_cached_and_bigger_than_the_face(self):
        s = pygame.Surface((120, 70), pygame.SRCALPHA)
        s.fill((60, 60, 60, 255))
        a = tilt3d.turned(s, "k", "gba", 12.0, 0.0)
        self.assertIs(tilt3d.turned(s, "k", "gba", 12.4, 0.0), a)
        self.assertGreater(a.get_width(), 120)
        self.assertTrue(tilt3d.wanted("gba"))
        self.assertFalse(tilt3d.wanted("snes"))


if __name__ == "__main__":
    unittest.main()

"""The wall with its stickers and posters is kept as one picture (ui.Renderer._wall): one blit a moving frame, made again only
when the wall changes (SP 6, 0.9.18 t1: 4 posters + 3 stickers drawn every frame were +3.6 ms a moving frame)."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pygame  # noqa: E402

from cartshelf import desk, desk_look, poster_look, ui  # noqa: E402


class KeptWall(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.r = SimpleNamespace(_walls={})
        self.back = pygame.Surface((720, 480))
        self.back.fill((120, 150, 170))
        self.desk = [desk.Placement("rocket", 100, 100, 0, False, 1.0), desk.Placement("star", 300, 120, 10, False, 1.0)]
        self.drawn = 0
        real = desk_look.draw_stickers

        def count(c, placements):
            self.drawn += 1
            real(c, placements)
        p = mock.patch.object(desk_look, "draw_stickers", count)
        p.start()
        self.addCleanup(p.stop)

    def wall(self):
        return ui.Renderer._wall(self.r, self.back, self.desk)

    def test_made_once_then_kept(self):
        first = self.wall()
        self.assertIsNot(first, self.back)
        self.assertNotEqual(first.get_at((100, 100)), self.back.get_at((100, 100)))   # the sticker is on it
        for _ in range(5):
            self.assertIs(self.wall(), first)
        self.assertEqual(self.drawn, 1)

    def test_made_again_when_the_wall_changes(self):
        first = self.wall()
        self.desk[0] = desk.Placement("rocket", 140, 100, 0, False, 1.0)        # moved
        second = self.wall()
        self.assertIsNot(second, first)
        poster_look.MADE[0] += 1                                                 # a poster finished on its thread
        self.assertIsNot(self.wall(), second)
        self.assertEqual(self.drawn, 3)

    def test_another_background_is_its_own(self):
        first = self.wall()
        other = self.back.copy()
        self.back = other
        self.assertIsNot(self.wall(), first)
        self.assertEqual(len(self.r._walls), 2)
        self.back = pygame.Surface((720, 480))
        self.wall()
        self.assertEqual(len(self.r._walls), 2)                                 # at most two whole screens kept

    def test_a_crossfading_poster_is_drawn_live(self):
        with mock.patch.object(poster_look, "fading", lambda placements: True), mock.patch.dict(poster_look.STATE, {"on": True}):
            a, b = self.wall(), self.wall()
        self.assertIsNot(a, b)
        self.assertEqual(self.r._walls, {})


if __name__ == "__main__":
    unittest.main()

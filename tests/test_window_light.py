"""The 3D room's window light (window_light.py, owner 2026-12-21): a wall item on the sticker sheet in the 3D room only; it never
turns or peels; it is taken off the wall (and out of desk.json) when the look leaves the 3D room (SP 4 r1b)."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import desk, desk_look, window_light  # noqa: E402


class WindowLight(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.dir = Path(tempfile.mkdtemp())
        self.app = SimpleNamespace(desk=[desk.Placement("heart", 100, 100)], cfg=SimpleNamespace(data_dir=self.dir))
        self.addCleanup(window_light.ON.__setitem__, 0, False)

    def names(self):
        return [p.sticker for p in desk.load(desk.path_for(self.dir))] if desk.path_for(self.dir).exists() else None

    def test_on_the_sheet_in_the_room_only(self):
        self.assertNotIn(desk.WINDOW, desk.Editor([]).sheet_items)
        self.assertIn(desk.WINDOW, desk.Editor([], window=True).sheet_items)

    def test_into_the_room_adds_one_and_out_takes_it_off(self):
        window_light.follow(self.app, True)
        self.assertEqual([p.sticker for p in self.app.desk], ["window", "heart"])
        self.assertEqual(self.names(), ["window", "heart"])
        self.assertTrue(window_light.ON[0])
        window_light.follow(self.app, False)
        self.assertEqual([p.sticker for p in self.app.desk], ["heart"])
        self.assertEqual(self.names(), ["heart"])
        self.assertFalse(window_light.ON[0])

    def test_at_start_in_the_room_one_removed_stays_off(self):
        window_light.follow(self.app, True, start=True)
        self.assertEqual([p.sticker for p in self.app.desk], ["heart"])
        self.assertIsNone(self.names())               # nothing to save

    def test_at_start_elsewhere_a_left_over_one_goes(self):
        self.app.desk.insert(0, desk.Placement("window", 540, 126))
        window_light.follow(self.app, False, start=True)
        self.assertEqual(self.names(), ["heart"])

    def test_not_drawn_outside_the_room(self):
        c = pygame.Surface((720, 480))
        c.fill((10, 10, 10))
        window_light.ON[0] = False
        desk_look.draw_stickers(c, [desk.Placement("window", 540, 126)])
        self.assertEqual(c.get_at((540, 126))[:3], (10, 10, 10))
        window_light.ON[0] = True
        desk_look.draw_stickers(c, [desk.Placement("window", 540, 126)])
        self.assertGreater(c.get_at((540, 126))[0], 10)

    def test_never_turns_or_peels(self):
        e = desk.Editor([desk.Placement("window", 540, 126)], window=True)
        e.selected = 0
        e.turn(1)
        e.fold()
        self.assertEqual((e.chosen.angle, e.chosen.peel), (0, False))
        self.assertEqual(desk.Placement("window", 540, 126, angle=30, peel=True).clamp().angle, 0)


if __name__ == "__main__":
    unittest.main()

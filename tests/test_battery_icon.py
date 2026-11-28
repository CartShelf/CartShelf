"""Battery icon (2026-11-22, owner): four segments, red at 20 % or less, and a lightning bolt
inside the battery while charging."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class BatteryIconTests(unittest.TestCase):
    def setUp(self):
        import pygame
        pygame.init()

    def lit(self, surf):
        from cartshelf import battery_icon as b
        return [surf.get_at((4 + k * 6 + 2, 5))[:3] for k in range(4)]

    def test_segments_follow_the_level(self):
        from cartshelf import battery_icon as b
        self.assertEqual([b.segments(v) for v in (0, 1, 25, 26, 50, 75, 80, 100)], [0, 1, 1, 2, 2, 3, 4, 4])
        segs = self.lit(b.icon(60, False))
        self.assertEqual(segs[:3], [b.GREEN] * 3)
        self.assertNotEqual(segs[3], b.GREEN)

    def test_low_battery_is_red(self):
        from cartshelf import battery_icon as b
        self.assertEqual(self.lit(b.icon(15, False))[0], b.RED)

    def test_bolt_sits_inside_the_battery_while_charging(self):
        from cartshelf import battery_icon as b
        plain, charging = b.icon(80, False), b.icon(80, True)
        self.assertEqual(plain.get_size(), charging.get_size())
        bolt = [(x, y) for y in range(16) for x in range(36) if charging.get_at((x, y))[:3] == b.BOLT]
        self.assertTrue(bolt)
        self.assertTrue(all(3 <= x <= 28 and 3 <= y <= 12 for x, y in bolt))   # inside the outline
        # the outline itself is untouched by the bolt
        for x in range(0, 32):
            self.assertEqual(charging.get_at((x, 0)), plain.get_at((x, 0)))


if __name__ == "__main__":
    unittest.main()
